import Foundation
import GameSafety
import CoreText

if CommandLine.arguments.dropFirst().first == "--fonts" {
    let names = CTFontManagerCopyAvailablePostScriptNames() as? [String] ?? []
    exit(["HiraginoSansGB-W3", "HiraginoSansGB-W6"].allSatisfy(names.contains) ? 0 : 1)
}

do {
    let snapshot = try GameActivity.sample()
    FileHandle.standardOutput.write(try JSONEncoder().encode(snapshot))
} catch {
    FileHandle.standardError.write(Data("无法确认 MTGA 进程状态：\(error)\n".utf8))
    exit(1)
}
