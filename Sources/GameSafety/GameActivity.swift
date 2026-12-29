import AppKit
import Darwin

/// 在应用注册之前也检查内核进程名。只导出判断结果，不记录参数或进程列表。
public struct GameActivity: Encodable {
    public let bundle: Bool
    public let executable: Bool

    public static func sample() throws -> Self {
        let bundle = !NSRunningApplication.runningApplications(withBundleIdentifier: "com.wizards.mtga").isEmpty
        return Self(bundle: bundle, executable: try hasGameProcess())
    }

    private static func hasGameProcess() throws -> Bool {
        var mib = [CTL_KERN, KERN_PROC, KERN_PROC_ALL]
        let stride = MemoryLayout<kinfo_proc>.stride
        for _ in 0..<3 {
            var bytes = 0
            guard sysctl(&mib, 3, nil, &bytes, nil, 0) == 0 else {
                throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO)
            }
            var rows = [kinfo_proc](repeating: kinfo_proc(), count: bytes / stride + 32)
            bytes = rows.count * stride
            let result = rows.withUnsafeMutableBytes {
                sysctl(&mib, 3, $0.baseAddress, &bytes, nil, 0)
            }
            if result != 0 && errno == ENOMEM { continue }
            guard result == 0 else { throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
            guard bytes % stride == 0 else { throw POSIXError(.EIO) }
            let active = rows.prefix(bytes / stride)
            // 受限环境可能返回空表，至少要能看见调用者和本进程。
            guard active.contains(where: { $0.kp_proc.p_pid == getpid() }),
                  active.contains(where: { $0.kp_proc.p_pid == getppid() }) else {
                throw POSIXError(.EACCES)
            }
            return active.contains { row in
                withUnsafeBytes(of: row.kp_proc.p_comm) {
                    $0.prefix(while: { $0 != 0 }).elementsEqual("MTGA".utf8)
                }
            }
        }
        throw POSIXError(.EAGAIN)
    }
}
