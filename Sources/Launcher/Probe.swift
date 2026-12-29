import Darwin
import Foundation
import GameSafety

/// 原型只在自身旁边写探针。记录类型和数量，不写路径、原始参数或环境值。
struct Probe {
    let directory: URL
    let kind: String

    func record(_ event: String, error: Int32? = nil) {
        var fields: [String: Any] = [
            "time": ISO8601DateFormatter().string(from: Date()),
            "pid": getpid(), "event": event, "target": kind,
            "arguments": max(0, CommandLine.argc - 2),
            "steamAppMatches": getenv("SteamAppId").map { String(cString: $0) == "2141910" } ?? false
        ]
        if let error { fields["errno"] = error }
        do {
            var data = try JSONSerialization.data(withJSONObject: fields, options: [.sortedKeys])
            data.append(0x0a)
            let path = directory.appendingPathComponent("launcher.jsonl").path
            let fd = open(path, O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC, 0o600)
            guard fd >= 0 else { return warn("log-open", errno) }
            defer { close(fd) }
            var info = stat()
            guard fstat(fd, &info) == 0, info.st_mode & S_IFMT == S_IFREG,
                  info.st_nlink == 1, info.st_uid == getuid() else { return warn("log-file", EINVAL) }
            let file = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
            try file.write(contentsOf: data)
        } catch {
            warn("log-write", Int32((error as NSError).code))
        }
    }

    private func warn(_ operation: String, _ number: Int32) {
        FileHandle.standardError.write(Data("mtga-zh-helper: \(operation) (\(number))\n".utf8))
    }

    func stop(_ reason: String, code: Int32 = 64, error: Int32? = nil) -> Never {
        record(reason, error: error)
        warn(reason, error ?? code)
        exit(code)
    }

    func lockSession() {
        do {
            _ = try MaintenanceLock.acquire(in: directory, inheritAcrossExec: true)
        } catch let failure as MaintenanceLock.Failure {
            stop(failure.event, code: failure.event == "busy" ? 75 : 73, error: failure.number)
        } catch {
            stop("lock-failed", code: 73)
        }
    }
}
