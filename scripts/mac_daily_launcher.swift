import AppKit
import PDFKit
import Darwin

func supportsPythonRuntime(_ executable: String) -> Bool {
    guard FileManager.default.isExecutableFile(atPath: executable) else { return false }
    let probe = Process()
    probe.executableURL = URL(fileURLWithPath: executable)
    probe.arguments = ["-I", "-B", "-c", "import sys;sys.exit(0 if sys.version_info >= (3,11) else 1)"]
    probe.environment = ["PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"]
    probe.standardOutput = FileHandle.nullDevice; probe.standardError = FileHandle.nullDevice
    do { try probe.run() } catch { return false }
    let deadline = ProcessInfo.processInfo.systemUptime + 2
    while probe.isRunning && ProcessInfo.processInfo.systemUptime < deadline { Thread.sleep(forTimeInterval: 0.01) }
    if probe.isRunning {
        probe.terminate()
        let stopDeadline = ProcessInfo.processInfo.systemUptime + 0.2
        while probe.isRunning && ProcessInfo.processInfo.systemUptime < stopDeadline { Thread.sleep(forTimeInterval: 0.01) }
        if probe.isRunning { _ = Darwin.kill(probe.processIdentifier, SIGKILL) }
        probe.waitUntilExit()
        return false
    }
    return probe.terminationStatus == 0
}

func compatiblePython(_ candidates: [String]) -> String? {
    candidates.first(where: supportsPythonRuntime)
}

func checkPythonSelection() throws {
    let files = FileManager.default
    let root = files.temporaryDirectory.appendingPathComponent("personal-codex-python-check-" + UUID().uuidString)
    try files.createDirectory(at: root, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
    defer { try? files.removeItem(at: root) }
    func fixture(_ name: String, _ body: String) throws -> String {
        let path = root.appendingPathComponent(name)
        try ("#!/bin/sh\n" + body + "\n").write(to: path, atomically: false, encoding: .utf8)
        try files.setAttributes([.posixPermissions: 0o700], ofItemAtPath: path.path)
        return path.path
    }
    let old = try fixture("old-python", "exit 1")
    let supported = try fixture("supported-python", "exit 0")
    let blocked = try fixture("blocked-python", "exec /bin/sleep 10")
    guard compatiblePython([old, supported]) == supported,
          compatiblePython([root.appendingPathComponent("missing").path, old]) == nil,
          compatiblePython([blocked, supported]) == supported else {
        throw LauncherError.message("Python selection regression failed")
    }
    print("{\"python_selection_checks_passed\":3,\"owner_data_used\":false}")
}

@MainActor final class DailyLauncher: NSObject, NSApplicationDelegate {
    private var process: Process?
    private var log: URL?
    private var stopping = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        do {
            try launch()
        } catch {
            showFailure(error.localizedDescription)
        }
    }

    private func launch() throws {
        let files = FileManager.default
        let (runtime, app) = try launcherPaths()
        let support = try files.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                   appropriateFor: nil, create: true)
        let environment = ProcessInfo.processInfo.environment
        let profile: URL
        if let isolated = environment["PERSONAL_CODEX_DAILY_DATA_DIR"] {
            guard isolated.hasPrefix("/") else {
                throw LauncherError.message("The explicit Daily data directory must be an absolute path.")
            }
            profile = URL(fileURLWithPath: isolated, isDirectory: true)
        } else {
            profile = support.appendingPathComponent("Personal Codex Daily", isDirectory: true)
        }
        let port = environment["PERSONAL_CODEX_DAILY_PORT"] ?? "8787"
        guard let number = Int(port), (1024...65535).contains(number) else {
            throw LauncherError.message("The explicit Daily port must be between 1024 and 65535.")
        }
        if !files.fileExists(atPath: profile.path) {
            try files.createDirectory(at: profile, withIntermediateDirectories: false,
                                      attributes: [.posixPermissions: 0o700])
        }
        try validatePrivateProfile(profile.path)

        let path = "/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        let candidates = ["/opt/homebrew/bin/python3", "/usr/local/bin/python3"]
        guard let python = compatiblePython(candidates) else {
            throw LauncherError.message("Install Python 3.11 or later using python.org or Homebrew, then reopen Personal Codex Daily.")
        }

        let logURL = profile.appendingPathComponent("launch-\(UUID().uuidString).log")
        guard files.createFile(atPath: logURL.path, contents: nil, attributes: [.posixPermissions: 0o600]) else {
            throw LauncherError.message("Could not create a local startup log.")
        }
        log = logURL
        let output = try FileHandle(forWritingTo: logURL)
        let child = Process()
        child.executableURL = URL(fileURLWithPath: python)
        child.arguments = ["-I", "-B", runtime.appendingPathComponent("scripts/offline_workstation.py").path,
                           "--auto-ollama", "--parent-pid", String(ProcessInfo.processInfo.processIdentifier), "--app", app.path, "--data-dir", profile.path, "--backend-port", port]
        child.currentDirectoryURL = runtime
        guard let executable = Bundle.main.executableURL else {
            throw LauncherError.message("The Daily launcher executable is unavailable.")
        }
        child.environment = ["HOME": files.homeDirectoryForCurrentUser.path, "PATH": path, "LANG": "en_US.UTF-8",
                             "PERSONAL_CODEX_PDF_HELPER": executable.path, "PERSONAL_CODEX_ENABLE_JARVIS": "1"]
        for key in ["SSL_CERT_FILE", "SSL_CERT_DIR", "SSH_AUTH_SOCK"] {
            if let value = environment[key] { child.environment?[key] = value }
        }
        child.standardOutput = output
        child.standardError = output
        child.terminationHandler = { [weak self] ended in
            DispatchQueue.main.async {
                guard let self else { return }
                self.process = nil
                try? output.close()
                if self.stopping {
                    NSApp.reply(toApplicationShouldTerminate: true)
                } else if ended.terminationStatus == 0 {
                    try? FileManager.default.removeItem(at: logURL)
                    NSApp.terminate(nil)
                } else {
                    let handle = try? FileHandle(forReadingFrom: logURL)
                    let data = try? handle?.read(upToCount: 8_192)
                    try? handle?.close()
                    let message = data.flatMap { String(data: $0, encoding: .utf8) }
                    self.showFailure(message ?? "Could not start local services. Check the startup log.")
                }
            }
        }
        try child.run()
        process = child
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        guard let (_, target) = try? launcherPaths() else { return false }
        for running in NSRunningApplication.runningApplications(withBundleIdentifier: "local.personalcodex.desktop")
            where running.bundleURL?.standardizedFileURL == target.standardizedFileURL {
            running.activate(options: [.activateAllWindows])
        }
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard let process, process.isRunning else { return .terminateNow }
        stopping = true
        process.terminate()
        return .terminateLater
    }

    private func showFailure(_ message: String) {
        NSApp.activate(ignoringOtherApps: true)
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Personal Codex could not start"
        alert.informativeText = String(message.suffix(1600))
        alert.addButton(withTitle: "Close")
        if log != nil { alert.addButton(withTitle: "Show Log in Finder") }
        if alert.runModal() == .alertSecondButtonReturn, let log {
            NSWorkspace.shared.activateFileViewerSelecting([log])
        }
        NSApp.terminate(nil)
    }
}

enum LauncherError: LocalizedError {
    case message(String)
    var errorDescription: String? {
        switch self { case .message(let text): return text }
    }
}

// Foundation's attributesOfItem also reads extended attributes, which can block launch on
// a filesystem provider. Only POSIX type/owner/mode are needed; never follow a profile link.
func validatePrivateProfile(_ path: String) throws {
    var metadata = stat()
    guard Darwin.lstat(path, &metadata) == 0,
          (metadata.st_mode & mode_t(S_IFMT)) == mode_t(S_IFDIR),
          (metadata.st_mode & mode_t(0o7777)) == mode_t(0o700), metadata.st_uid == getuid() else {
        throw LauncherError.message("The Daily profile must be an owner-only folder in Application Support.")
    }
}

func launcherPaths() throws -> (URL, URL) {
    guard let resources = Bundle.main.resourceURL else {
        throw LauncherError.message("Extract the complete Personal Codex Daily app before launching it.")
    }
    let runtime = resources.appendingPathComponent("runtime", isDirectory: true)
    let app = Bundle.main.bundleURL.appendingPathComponent("Contents/Applications/Personal Codex.app")
    let files = FileManager.default
    guard files.isReadableFile(atPath: runtime.appendingPathComponent("scripts/offline_workstation.py").path),
          files.isReadableFile(atPath: runtime.appendingPathComponent("app/server.py").path),
          files.isExecutableFile(atPath: app.appendingPathComponent("Contents/MacOS/personal-codex").path) else {
        throw LauncherError.message("The app is incomplete. Extract a fresh copy from the release archive.")
    }
    return (runtime, app)
}

struct PDFExcerpt: Encodable {
    var pages: [String]
    var omitted: Bool
}

func extractPDF(_ path: String) throws {
    guard let document = PDFDocument(url: URL(fileURLWithPath: path)), !document.isLocked else {
        throw LauncherError.message("Choose a readable, unlocked PDF.")
    }
    let limit = min(document.pageCount, 48)
    var result = PDFExcerpt(pages: [], omitted: document.pageCount > limit)
    var remaining = 12_000
    for index in 0..<limit {
        let body = document.page(at: index)?.string?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let clipped = body.utf8.prefix(remaining)
        result.pages.append(String(decoding: clipped, as: UTF8.self))
        remaining -= clipped.count
        if remaining == 0 {
            result.omitted = true
            break
        }
    }
    FileHandle.standardOutput.write(try JSONEncoder().encode(result))
}

if CommandLine.arguments.count == 3 && CommandLine.arguments[1] == "--extract-pdf" {
    do { try extractPDF(CommandLine.arguments[2]); exit(0) }
    catch { exit(1) }
}
if CommandLine.arguments.count == 3 && CommandLine.arguments[1] == "--check-profile" {
    do { try validatePrivateProfile(CommandLine.arguments[2]); exit(0) }
    catch { exit(1) }
}
if CommandLine.arguments.dropFirst().first == "--check-layout" {
    _ = try launcherPaths()
    exit(0)
}
if CommandLine.arguments.dropFirst().first == "--self-test-python" {
    do { try checkPythonSelection(); exit(0) }
    catch { exit(1) }
}
// The executable entry point runs on the main thread. Keep the headless
// PDF command above independent of AppKit's event loop.
MainActor.assumeIsolated {
    let launcher = DailyLauncher()
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    app.delegate = launcher
    withExtendedLifetime(launcher) { app.run() }
}
