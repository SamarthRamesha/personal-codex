import Foundation

/// Diagnostics for our verified disposable fixture only; never installed in a personal-app scope.
func fixtureObservationDifference(_ old: Observation, _ new: Observation) -> [String: Any] {
    guard old.window == "Personal Codex Automation Fixture", new.window == old.window,
          !old.browser, !new.browser else { return ["refused_non_fixture": true] }
    let before = Dictionary(old.controls.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    let after = Dictionary(new.controls.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    var changes: [[String: Any]] = []
    for id in Set(before.keys).union(after.keys).sorted() {
        guard before[id] != after[id] else { continue }
        guard changes.count < 4 else { break }
        guard let a = before[id], let b = after[id] else {
            changes.append(["id": id, "fields": [before[id] == nil ? "added" : "removed"]]); continue
        }
        var fields: [String] = []
        if a.role != b.role { fields.append("role") }
        if a.label != b.label { fields.append("label") }
        if a.value != b.value { fields.append("value") }
        if a.enabled != b.enabled { fields.append("enabled") }
        if a.editable != b.editable { fields.append("editable") }
        if a.pressable != b.pressable { fields.append("pressable") }
        if a.sensitive != b.sensitive { fields.append("sensitive") }
        if a.href != b.href { fields.append("href") }
        if a.clipped != b.clipped { fields.append("clipped") }
        var entry: [String: Any] = ["id": id, "fields": fields]
        if !a.sensitive && !b.sensitive {
            func safe(_ value: String?) -> String {
                guard let value, !AutomationPolicy.credentialLike(value) else { return "[omitted]" }
                return String(value.prefix(80))
            }
            entry["before_value"] = safe(a.value); entry["after_value"] = safe(b.value)
        }
        changes.append(entry)
    }
    return ["before_count": old.controls.count, "after_count": new.controls.count,
            "scope_changed": old.scopeID != new.scopeID, "truncation_changed": old.truncated != new.truncated,
            "changes": changes]
}

@MainActor final class FixtureTraceDriver: AutomationDriver {
    let base: NativeDriver
    var previous: Observation?
    var changes: [[String: Any]] = []
    var phase = "initial_read"
    var summary: String {
        guard let last = changes.last else { return "no changed fixture observation recorded" }
        let rows = last["changes"] as? [[String: Any]] ?? []
        return phase + ": " + rows.map { ($0["id"] as? String ?? "?") + ":" + (($0["fields"] as? [String] ?? []).joined(separator: ",")) }.joined(separator: "; ")
    }
    init(_ base: NativeDriver) throws {
        guard base.identifier == "local.personalcodex.automation.fixture" else { throw AutomationError.unsafeTarget }
        self.base = base
    }
    func permitted() -> Bool { base.permitted() }
    func targetValid() -> Bool { base.targetValid() }
    func activate() throws { phase = "after_activation"; try base.activate() }
    func perform(_ step: Step, control: Control) throws { phase = "after_" + step.operation; try base.perform(step, control: control) }
    func observe(scope: String) throws -> Observation {
        let fresh = try base.observe(scope: scope)
        if let previous, previous.digest != fresh.digest {
            var event = fixtureObservationDifference(previous, fresh); event["phase"] = phase
            changes.append(event); if changes.count > 4 { changes.removeFirst() }
        }
        previous = fresh; return fresh
    }
}
