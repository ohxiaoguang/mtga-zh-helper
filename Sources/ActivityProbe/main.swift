import Foundation
import GameSafety

do {
    let snapshot = try GameActivity.sample()
    FileHandle.standardOutput.write(try JSONEncoder().encode(snapshot))
} catch {
    FileHandle.standardError.write(Data("无法确认 MTGA 进程状态：\(error)\n".utf8))
    exit(1)
}
