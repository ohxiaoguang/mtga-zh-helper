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
