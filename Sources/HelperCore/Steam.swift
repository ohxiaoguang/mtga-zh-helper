import Foundation

public enum Steam {
    public static func candidates(steam: URL, mounted: [URL]) -> [String] {
        var roots = [steam] + mounted.map { $0.appendingPathComponent("SteamLibrary") }
        let vdf = steam.appendingPathComponent("steamapps/libraryfolders.vdf")
        if let text = try? String(contentsOf: vdf, encoding: .utf8) {
            for line in text.split(separator: "\n") {
                let fields = line.split(separator: "\"", omittingEmptySubsequences: false)
                if fields.count >= 5, fields[1] == "path", fields[3].hasPrefix("/") {
                    roots.append(URL(fileURLWithPath: String(fields[3])))
                }
            }
        }
        return Set(roots.compactMap { root -> String? in
            let apps = root.appendingPathComponent("steamapps")
            let acf = apps.appendingPathComponent("appmanifest_2141910.acf")
            guard let text = try? String(contentsOf: acf, encoding: .utf8) else { return nil }
            for line in text.split(separator: "\n") {
                let fields = line.split(separator: "\"", omittingEmptySubsequences: false)
                guard fields.count >= 5, fields[1].lowercased() == "installdir" else { continue }
                let name = String(fields[3])
                guard !name.isEmpty, !name.contains("/"), ![".",".."].contains(name) else { return nil }
                let game = apps.appendingPathComponent("common").appendingPathComponent(name)
                if FileManager.default.fileExists(atPath: game.appendingPathComponent("MTGA.app/Contents/Info.plist").path) {
                    return game.standardizedFileURL.path
                }
            }
            return nil
        }).sorted()
    }

    public static var installations: [String] {
        let fm = FileManager.default
        return candidates(steam: fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Steam"),
                          mounted: fm.mountedVolumeURLs(includingResourceValuesForKeys:nil) ?? [])
    }
}

public struct SteamScan: Sendable {
    public let paths: [String]
    public let saved: String?

    public init(paths: [String], saved: String?) {
        self.paths = paths
        self.saved = saved
    }

    // 外接磁盘断开时仍保留手动选择，避免静默切到另一份安装。
    public var target: String? { saved ?? (paths.count == 1 ? paths.first : nil) }

    public var summary: String {
        if saved != nil { return "手动选择" }
        switch paths.count {
        case 0: return "未找到游戏"
        case 1: return "自动识别"
        default: return "找到 \(paths.count) 个游戏目录"
        }
    }
}
