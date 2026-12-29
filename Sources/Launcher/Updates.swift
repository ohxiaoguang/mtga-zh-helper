import AppKit
import HelperCore

@MainActor
func prepareLaunch(_ runtime: Runtime, probe: Probe) {
    if runtime.interrupted {
        let recovery = runtime.run(["recover"])
        probe.record(recovery.error == nil ? "recovered" : "recovery-deferred")
        if runtime.interrupted { return }
    }
    guard runtime.preferences.updates else { return }
    let result = runtime.run(["check"])
    guard result.update == true, let sha = result.latest else {
        probe.record(result.error == nil ? "checked" : "offline")
        return
    }
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    app.activate(ignoringOtherApps: true)
    let alert = NSAlert()
    alert.messageText = "有新的十七地汉化包"
    alert.informativeText = "版本 \(sha.prefix(10))。更新会在启动前重建并校验两份数据库。"
    alert.addButton(withTitle: "立即更新")
    alert.addButton(withTitle: "稍后")
    alert.buttons.last?.keyEquivalent = "\u{1b}"
    if alert.runModal() == .alertFirstButtonReturn {
        let reply = runtime.run(["update",sha])
        probe.record(reply.error == nil ? "updated" : "update-deferred")
        if let error = reply.error {
            let warning = NSAlert()
            warning.messageText = "更新未完成"
            warning.informativeText = error
            warning.runModal()
        }
    }
}
