import Foundation

public struct Preferences: Codable, Sendable, Equatable {
    public var updates = true
    public var ratings = true
    public var advanced = true
    public var disconnect = true
    public var details = true
    public var notes = false
    public var memo: [String:String]? = nil
    public var premier = false
    public var group = "all"
    public var colors = "auto"
    public var sample = 200
    public var onboarded = false
    public var draft: DraftOptions?
    public var overlay: DraftOptions {
        get { draft ?? DraftOptions() }
        set { draft = newValue }
    }
    public var active: Bool { ratings || disconnect || details || notes }
    public init() {}
}

public struct Reply: Decodable, Sendable {
    public var font, recovery, mode, state, installed, latest, version, build, game, date, message, error: String?
    public var backupBytes: Int64?
    public var update: Bool?
    public init(error: String) { self.error = error }
}

public struct Runtime: Sendable {
    public let local: URL
    public let root, bin, app: URL
    public var selected: String?
    public var selectionFile: URL { local.appendingPathComponent("installation.txt") }
    private var savedGame: String? {
        guard let path = try? String(contentsOf: selectionFile, encoding: .utf8), path.hasPrefix("/") else { return nil }
        return path
    }
    public func scanSteam() -> SteamScan {
        SteamScan(paths: Steam.installations, saved: savedGame)
    }
    public var game: String {
        selected ?? savedGame ?? SteamScan(paths: Steam.installations, saved: nil).target ?? ""
    }
    public var backups: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/mtga-zh-helper/Backups")
    }
    public init(_ directory: URL) {
        let contents = directory.deletingLastPathComponent()
        let resources = contents.appendingPathComponent("Resources")
        if directory.lastPathComponent == "MacOS",
           FileManager.default.fileExists(atPath: resources.appendingPathComponent("scripts/maintenance.py").path) {
            bin = directory
            root = resources
            app = contents.deletingLastPathComponent()
            let home = FileManager.default.homeDirectoryForCurrentUser
            let previous = home.appendingPathComponent("Code/mtga-zh-helper/.local")
            // 本机开发版与发布版必须共用维护锁、事务记录及原版基线。
            local = FileManager.default.fileExists(atPath: previous.appendingPathComponent("launcher.lock").path)
                ? previous : home.appendingPathComponent("Library/Application Support/mtga-zh-helper")
            try? FileManager.default.createDirectory(at: local, withIntermediateDirectories: true,
                                                     attributes: [.posixPermissions: 0o700])
        } else {
            local = directory
            bin = directory
            root = contents
            app = directory.appendingPathComponent("mtga-zh-helper.app")
        }
    }
    public var config: URL { local.appendingPathComponent("settings.json") }
    public var preferences: Preferences {
        guard let data = try? Data(contentsOf: config),
              let value = try? JSONDecoder().decode(Preferences.self, from: data) else { return Preferences() }
        return value
    }
    public func save(_ value: Preferences) throws {
        try JSONEncoder().encode(value).write(to: config, options: .atomic)
    }
    public var ready: Bool {
        FileManager.default.fileExists(atPath: root.appendingPathComponent("scripts/maintenance.py").path)
    }
    public var interrupted: Bool {
        guard !game.isEmpty else { return false }
        let parent = URL(fileURLWithPath: game).deletingLastPathComponent()
        return (try? FileManager.default.contentsOfDirectory(atPath: parent.path))?.contains {
            $0.lowercased().hasPrefix(".mtga-cn-")
        } ?? false
    }
    public func process(_ module: String, _ args: [String]) -> Process {
        let task = Process()
        task.currentDirectoryURL = root
        var environment = ProcessInfo.processInfo.environment
        environment["MTGA_HELPER_GAME"] = game
        task.environment = environment
        let bundled = root.appendingPathComponent("python/bin/python3.13")
        let dev = local.appendingPathComponent("font-env/bin/python")
        task.executableURL = root.lastPathComponent == "Resources" ? bundled :
            (FileManager.default.isExecutableFile(atPath: dev.path) ? dev : URL(fileURLWithPath: "/opt/homebrew/bin/python3.13"))
        task.arguments = ["-B","-E","-s","-m","scripts." + module] + args
        task.standardError = FileHandle.nullDevice
        task.standardInput = FileHandle.nullDevice
        return task
    }
    public func run(_ args: [String]) -> Reply {
        guard !game.isEmpty else { return Reply(error: "找不到唯一的 Steam 安装，请选择游戏文件夹。") }
        let child = process("maintenance", args)
        guard FileManager.default.isExecutableFile(atPath: child.executableURL!.path) else {
            return Reply(error: "助手运行环境不完整，请重新安装助手")
        }
        let pipe = Pipe()
        child.standardOutput = pipe
        do {
            try child.run()
            if args.first == "check" {
                DispatchQueue.global().asyncAfter(deadline: .now()+9) {
                    if child.isRunning { child.terminate() }
                }
            }
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            child.waitUntilExit()
            return try JSONDecoder().decode(Reply.self, from: data)
        } catch { return Reply(error: "助手未能完成任务，请检查本地环境和网络") }
    }
}
