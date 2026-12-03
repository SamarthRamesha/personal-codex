import AppKit
import ApplicationServices
import CoreGraphics

let browserIdentifiers: Set<String> = ["com.apple.Safari", "com.google.Chrome", "org.mozilla.firefox", "app.zen-browser.zen", "company.thebrowser.Browser", "com.microsoft.edgemac"]

/// Failure metadata contains no window titles, addresses or page contents.
struct BrowserAttemptFailure: Error {
    let reason: AutomationError
    let stage: String
    let existingWindows: Int
    let newWindows: Int
    var originAvailable = false
    var expectedOrigin = false
    var focused = false
    var targetState: [String: Bool] = [:]
    var description: String {
        let navigation = stage == "verify_origin" ? "; origin available: \(originAvailable); expected origin: \(expectedOrigin); focused: \(focused)" : ""
        let state = targetState.keys.sorted().map { "\($0): \(targetState[$0]!)" }.joined(separator: "; ")
        return "\(reason.rawValue) (browser stage: \(stage); existing windows: \(existingWindows); new windows: \(newWindows)\(navigation)\(state.isEmpty ? "" : "; " + state))"
    }
}

/// An empty first AXWindows result can precede Safari's restored windows. Do not treat that
/// transient result as proof that all subsequently observed windows belong to our Cmd-N.
struct BrowserBaselineReadiness {
    let began: TimeInterval
    private var count: Int?
    private var stableSince: TimeInterval?
    init(began: TimeInterval) { self.began = began }
    mutating func ready(windowCount: Int?, at now: TimeInterval) -> Bool {
        guard now >= began, let windowCount, windowCount >= 0 else {
            count = nil; stableSince = nil; return false
        }
        if count != windowCount { count = windowCount; stableSince = now }
        guard let stableSince, now - stableSince >= 0.3 else { return false }
        // Zero windows is legitimate for a running browser whose last window was closed, but
        // only after giving its accessibility tree/restoration a bounded chance to initialize.
        return windowCount > 0 || now - began >= 2
    }
}

func accessibleBrowserWindows(_ application: AXUIElement) -> [AXUIElement]? {
    var array: CFArray?
    guard AXUIElementCopyAttributeValues(application, kAXWindowsAttribute as CFString, 0, 21, &array) == .success,
          let windows = array as? [AXUIElement] else { return nil }
    return windows
}

@MainActor func settledBrowserWindows(_ application: AXUIElement, app: NSRunningApplication) async throws -> [AXUIElement] {
    let began = ProcessInfo.processInfo.systemUptime
    var readiness = BrowserBaselineReadiness(began: began)
    while ProcessInfo.processInfo.systemUptime - began < 3 {
        refreshAppKitMetadata()
        guard !app.isTerminated else { throw AutomationError.targetChanged }
        let windows = app.isFinishedLaunching ? accessibleBrowserWindows(application) : nil
        if readiness.ready(windowCount: windows?.count, at: ProcessInfo.processInfo.systemUptime), let windows { return windows }
        try await Task.sleep(nanoseconds: 50_000_000)
    }
    throw AutomationError.targetChanged
}

@MainActor func focusedWindow(_ application: AXUIElement, equals window: AXUIElement) -> Bool {
    guard let focused = axValue(application, kAXFocusedWindowAttribute) else { return false }
    return CFEqual(focused, window)
}
// The address control belongs to browser chrome. A text field in page content must
// never receive the reviewed URL, even if the focused window did not change.
func browserChromeControl(_ field: AXUIElement, window: AXUIElement) -> Bool {
    var element = field
    for _ in 0..<16 {
        if CFEqual(element, window) { return true }
        let role = axString(element, kAXRoleAttribute)
        if role == "AXWebArea" || role == "AXWindow" { return false }
        guard let parent = axValue(element, kAXParentAttribute), CFGetTypeID(parent) == AXUIElementGetTypeID() else { return false }
        element = unsafeBitCast(parent, to: AXUIElement.self)
    }
    return false
}

@MainActor func browserKey(_ pid: pid_t, code: CGKeyCode, command: Bool = false) throws {
    let application = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(application, 0.35)
    guard CGPreflightPostEventAccess() else { throw AutomationError.permissionRequired }
    guard applicationIsFrontmost(application, pid: pid) else { throw AutomationError.windowNotFocused }
    guard let down = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: true),
          let up = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: false) else { throw AutomationError.unsupported }
    if command { down.flags = .maskCommand; up.flags = .maskCommand }
    down.postToPid(pid); up.postToPid(pid)
}
func permittedBrowserURL(_ raw: String) -> Bool {
    guard AutomationPolicy.plain(raw, max: 2048), let url = URLComponents(string: raw),
          url.user == nil, url.password == nil, let host = url.host,
          url.scheme == "https" || url.scheme == "http" && ["127.0.0.1", "localhost", "::1"].contains(host) else { return false }
    return !(url.queryItems ?? []).contains { item in
        ["token", "password", "secret", "api_key", "access_token"].contains(item.name.lowercased())
    }
}

@MainActor func newBrowserWindow(bundle: String, destination: String) async throws -> NativeDriver {
    var stage = "permission"
    var existingCount = 0
    var newCount = 0
    var originAvailable = false
    var expectedOrigin = false
    var navigationFocused = false
    var lastTargetState: [String: Bool] = [:]
    do {
    guard AXIsProcessTrusted(), CGPreflightPostEventAccess() else { throw AutomationError.permissionRequired }
    _ = NSApplication.shared
    refreshAppKitMetadata()
    stage = "destination"
    guard browserIdentifiers.contains(bundle), AutomationPolicy.permittedApp(bundle), permittedBrowserURL(destination), let url = URL(string: destination) else { throw AutomationError.unsafeTarget }
    let app: NSRunningApplication
    let running = NSWorkspace.shared.runningApplications.first(where: { $0.bundleIdentifier == bundle && !$0.isTerminated })
    if let running { app = running }
    else {
        guard let location = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundle) else { throw AutomationError.unsupported }
        let options = NSWorkspace.OpenConfiguration(); options.activates = false
        app = try await NSWorkspace.shared.openApplication(at: location, configuration: options)
    }
    let application = AXUIElementCreateApplication(app.processIdentifier); AXUIElementSetMessagingTimeout(application, 0.35)
    stage = "activate"
    guard app.activate(options: []) else { throw AutomationError.targetChanged }
    let focusDeadline = ProcessInfo.processInfo.systemUptime + 1
    while !applicationIsFrontmost(application, pid: app.processIdentifier) && ProcessInfo.processInfo.systemUptime < focusDeadline {
        try await Task.sleep(nanoseconds: 20_000_000)
    }
    // A cold browser can publish a startup window after activation. Include it in the
    // baseline so only the window created by the reviewed action can receive navigation.
    if running == nil {
        let startupDeadline = ProcessInfo.processInfo.systemUptime + 2
        while ProcessInfo.processInfo.systemUptime < startupDeadline {
            refreshAppKitMetadata()
            if app.isFinishedLaunching && axValue(application, kAXFocusedWindowAttribute) != nil { break }
            try await Task.sleep(nanoseconds: 50_000_000)
        }
    }
    stage = "baseline_windows"
    let before = try await settledBrowserWindows(application, app: app)
    existingCount = before.count; stage = "window_limit"
    guard before.count <= 19 else { throw AutomationError.unsafeTarget }
    try browserKey(app.processIdentifier, code: 45, command: true)
    stage = "identify_new_window"
    let windowDeadline = ProcessInfo.processInfo.systemUptime + 2
    var created: (Int, AXUIElement)?
    while ProcessInfo.processInfo.systemUptime < windowDeadline {
        let windows = axElements(application, kAXWindowsAttribute, max: 20)
        let new = windows.enumerated().filter { candidate in !before.contains { CFEqual($0, candidate.element) } }
        newCount = new.count
        if new.count > 1 { throw AutomationError.unsafeTarget }
        if let first = new.first { created = (first.offset, first.element); break }
        try await Task.sleep(nanoseconds: 30_000_000)
    }
    guard let (_, window) = created, focusedWindow(application, equals: window) else { throw AutomationError.targetChanged }
    stage = "bind_window"
    let driver = try NativeDriver(app: app, application: application, observedWindow: window)
    guard CFEqual(driver.window, window), focusedWindow(application, equals: window) else { throw AutomationError.targetChanged }
    try browserKey(app.processIdentifier, code: 37, command: true)
    stage = "address_field"
    try await Task.sleep(nanoseconds: 80_000_000)
    guard applicationIsFrontmost(application, pid: app.processIdentifier),
          focusedWindow(application, equals: window), let focus = axValue(application, kAXFocusedUIElementAttribute),
          CFGetTypeID(focus) == AXUIElementGetTypeID() else { throw AutomationError.targetChanged }
    let field = unsafeBitCast(focus, to: AXUIElement.self)
    guard browserChromeControl(field, window: window),
          ["AXTextField", "AXComboBox"].contains(axString(field, kAXRoleAttribute)),
          !AutomationPolicy.sensitive(axString(field, kAXRoleAttribute), axString(field, kAXSubroleAttribute), axString(field, kAXTitleAttribute)),
          AXUIElementSetAttributeValue(field, kAXValueAttribute as CFString, url.absoluteString as CFString) == .success else { throw AutomationError.unsupported }
    guard focusedWindow(application, equals: window),
          let confirmed = axValue(application, kAXFocusedUIElementAttribute), CFEqual(confirmed, field)
          else { throw AutomationError.targetChanged }
    try browserKey(app.processIdentifier, code: 36)
    stage = "verify_origin"
    let navigationDeadline = ProcessInfo.processInfo.systemUptime + 4
    while ProcessInfo.processInfo.systemUptime < navigationDeadline {
        driver.scopedOrigin = nil
        lastTargetState = driver.diagnostics()
        navigationFocused = lastTargetState["frontmost_target"] == true && lastTargetState["focused_window_matches"] == true
        let snapshot: Observation? = navigationFocused ? (try? driver.observe(scope: "browser-start")) : nil
        originAvailable = snapshot?.origin != nil
        expectedOrigin = snapshot?.origin != nil && snapshot?.origin == AutomationPolicy.origin(url.absoluteString)
        if navigationFocused, expectedOrigin, let snapshot {
            driver.scopedOrigin = snapshot.origin; return driver
        }
        try await Task.sleep(nanoseconds: 50_000_000)
    }
    throw AutomationError.verificationFailed
    } catch let error as AutomationError {
        var failure = BrowserAttemptFailure(reason: error, stage: stage, existingWindows: existingCount, newWindows: newCount,
                                            originAvailable: originAvailable, expectedOrigin: expectedOrigin, focused: navigationFocused)
        failure.targetState = lastTargetState
        throw failure
    }
}
