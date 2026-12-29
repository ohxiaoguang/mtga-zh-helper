import AppKit
import Darwin
import HelperCore
import Foundation

enum Target: String {
    case missing, placeholder, bundle, binary, openTool, unsupported

    init(_ command: String?) {
        guard let command, !command.isEmpty else { self = .missing; return }
        switch command {
        case "%command%": self = .placeholder
        case "open", "/usr/bin/open": self = .openTool
        default:
            let path = URL(fileURLWithPath: command).standardizedFileURL
            if path.lastPathComponent == "MTGA.app" {
                self = .bundle
            } else if path.path.hasSuffix("/MTGA.app/Contents/MacOS/MTGA") {
                self = .binary
            } else {
                self = .unsupported
            }
        }
    }
}

guard let launcher = Bundle.main.executableURL?.resolvingSymlinksInPath() else { exit(70) }
let command = CommandLine.arguments.dropFirst().first
let target = Target(command)
let runtime = Runtime(launcher.deletingLastPathComponent())
let probe = Probe(directory: runtime.local, kind: target.rawValue)
guard let command, target == .bundle || target == .binary else {
    probe.stop("invalid-command")
}

// 只接受游戏本身。Steam URL、启动器自己、shell 和未知包装命令一律不执行。
let path = target == .bundle ? command + "/Contents/MacOS/MTGA" : command
let resolved = URL(fileURLWithPath: path).resolvingSymlinksInPath()
guard Target(resolved.path) == .binary else { probe.stop("invalid-target") }
var game = stat()
var me = stat()
guard stat(path, &game) == 0, stat(launcher.path, &me) == 0 else {
    probe.stop("stat-failed", code: 127, error: errno)
}
guard game.st_dev != me.st_dev || game.st_ino != me.st_ino else { probe.stop("recursive") }
guard game.st_mode & S_IFMT == S_IFREG, access(path, X_OK) == 0 else {
    probe.stop("not-executable", code: 126)
}


let actual = resolved.deletingLastPathComponent().deletingLastPathComponent()
    .deletingLastPathComponent().deletingLastPathComponent()
var session = runtime
session.selected = actual.path
let managed = runtime.ready && actual.deletingLastPathComponent().lastPathComponent == "common"
    && actual.deletingLastPathComponent().deletingLastPathComponent().lastPathComponent == "steamapps"
if managed { prepareLaunch(session, probe: probe) }
probe.lockSession()
if managed && session.interrupted {
    let warning = NSAlert()
    warning.messageText = "存在未恢复的汉化事务"
    warning.informativeText = "请打开 mtga-zh-helper，按首页提示修复上次未完成的操作。"
    warning.runModal()
    probe.stop("pending", code: 75)
}
if !NSRunningApplication.runningApplications(withBundleIdentifier: "com.wizards.mtga").isEmpty {
    probe.stop("already-running", code: 75)
}

// 仅为当前会话创建助手，execv 保持 PID，辅助进程通过内核退出事件停止。
if managed && runtime.preferences.active {
    let helper = Process()
    helper.executableURL = runtime.bin.appendingPathComponent("Companion")
    helper.environment = ProcessInfo.processInfo.environment.merging(["MTGA_HELPER_GAME":actual.path]) { _, new in new }
    helper.arguments = [String(getpid()), String(Date().timeIntervalSince1970)]
    helper.standardInput = FileHandle.nullDevice
    helper.standardOutput = FileHandle.nullDevice
    helper.standardError = FileHandle.nullDevice
    do { try helper.run() } catch { probe.record("assistant-unavailable") }
}
probe.record("exec-attempt")
// 从原始 argv 跳过 launcher。无 shell、无参数重组、无环境变量增删。
let argv = CommandLine.unsafeArgv.advanced(by: 1)
if target == .binary {
    execv(argv[0]!, argv)
} else {
    path.withCString { executable in
        let original = argv[0]
        argv[0] = UnsafeMutablePointer(mutating: executable)
        execv(executable, argv)
        let number = errno
        argv[0] = original
        probe.stop("exec-failed", code: 126, error: number)
    }
}
probe.stop("exec-failed", code: 126, error: errno)
