import Darwin
import Foundation

/// 与 Python 维护工具共用同一个 inode。不能删锁文件，也不能通过文件存在与否判断占用。
public enum MaintenanceLock {
    public struct Failure: Error {
        public let event: String
        public let number: Int32
    }

    /// 成功后由调用者持有描述符，普通维护结束须 close，启动器交接时跨 exec 保留。
    public static func acquire(in directory: URL, inheritAcrossExec: Bool = false) throws -> Int32 {
        let path = directory.appendingPathComponent("launcher.lock").path
        let flags = O_RDWR | O_CREAT | O_NOFOLLOW | O_NONBLOCK | (inheritAcrossExec ? 0 : O_CLOEXEC)
        let fd = open(path, flags, 0o600)
        guard fd >= 0 else { throw Failure(event: "lock-open", number: errno) }
        var file = stat()
        guard fstat(fd, &file) == 0, file.st_mode & S_IFMT == S_IFREG,
              file.st_nlink == 1, file.st_uid == getuid(), file.st_mode & 0o077 == 0 else {
            close(fd)
            throw Failure(event: "lock-file", number: EINVAL)
        }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else {
            let number = errno
            close(fd)
            throw Failure(event: number == EWOULDBLOCK ? "busy" : "lock-failed", number: number)
        }
        var current = stat()
        guard lstat(path, &current) == 0, file.st_dev == current.st_dev,
              file.st_ino == current.st_ino, current.st_nlink == 1 else {
            close(fd)
            throw Failure(event: "lock-changed", number: ESTALE)
        }
        return fd
    }
}
