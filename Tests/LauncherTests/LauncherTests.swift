import Foundation
import XCTest

/// 用临时目录中的脚本充当游戏，不查找或调用真实的 Steam / MTGA。
final class LauncherTests: XCTestCase {
    private let root = FileManager.default.temporaryDirectory
        .appendingPathComponent("模拟 游戏 " + UUID().uuidString)
    private var launcher: URL { root.appendingPathComponent("launcher") }
    private var game: URL { root.appendingPathComponent("MTGA.app/Contents/MacOS/MTGA") }
    private var log: URL { root.appendingPathComponent("launcher.jsonl") }

    override func setUpWithError() throws {
        let products = Bundle(for: Self.self).bundleURL.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: game.deletingLastPathComponent(),
                                                withIntermediateDirectories: true)
        try FileManager.default.copyItem(at: products.appendingPathComponent("launcher"), to: launcher)
        try install(#"""
        #!/bin/sh
        printf '%s\0' "$$" "$PWD" "$SteamAppId" "$TEST_MARKER" "$@"
        exit 37
        """#)
    }

    override func tearDownWithError() throws {
        try FileManager.default.removeItem(at: root)
    }

    private func install(_ script: String) throws {
        try script.write(to: game, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: game.path)
    }

    private func start(_ args: [String], input: Pipe? = nil) throws -> Process {
        let child = Process()
        child.currentDirectoryURL = root
        child.executableURL = launcher
        child.environment = ["SteamAppId": "2141910", "TEST_MARKER": "private-环境 变量"]
        child.arguments = args
        child.standardOutput = Pipe()
        child.standardError = FileHandle.nullDevice
        child.standardInput = input ?? Pipe()
        try child.run()
        return child
    }

    @discardableResult
    private func finish(_ child: Process, _ expected: Int32,
                        file: StaticString = #filePath, line: UInt = #line) throws -> Data {
        let limit = Date().addingTimeInterval(5)
        while child.isRunning && Date() < limit { Thread.sleep(forTimeInterval: 0.01) }
        if child.isRunning {
            kill(child.processIdentifier, SIGKILL)
            XCTFail("模拟进程超时", file: file, line: line)
        }
        child.waitUntilExit()
        XCTAssertEqual(child.terminationStatus, expected, file: file, line: line)
        let output = try XCTUnwrap(child.standardOutput as? Pipe)
        return try output.fileHandleForReading.readToEnd() ?? Data()
    }

    func testArgumentBoundariesEnvironmentWorkingDirectoryAndPID() throws {
        let args = ["", "带 空格", "private-token", "'\"\\", "$(touch unexpected)", "a\nb", "--flag", "*"]
        let child = try start([game.path] + args)
        let output = try finish(child, 37)
        let fields = String(decoding: output, as: UTF8.self).components(separatedBy: "\0")
        XCTAssertEqual(fields.first, String(child.processIdentifier))
        let cwd = try XCTUnwrap(fields.dropFirst().first)
        // macOS 的 /var 与 /private/var 可能指向同一临时目录。
        XCTAssertEqual(URL(fileURLWithPath: cwd).resolvingSymlinksInPath().path,
                       root.resolvingSymlinksInPath().path)
        XCTAssertEqual(Array(fields.dropFirst(2)), ["2141910", "private-环境 变量"] + args + [""])
        XCTAssertFalse(FileManager.default.fileExists(atPath: root.appendingPathComponent("unexpected").path))
        let line = try String(contentsOf: log, encoding: .utf8)
        XCTAssertFalse(line.contains("private"))
        XCTAssertFalse(line.contains(root.path))
        let event = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any])
        XCTAssertEqual(event["event"] as? String, "exec-attempt")
        XCTAssertEqual(event["target"] as? String, "binary")
        XCTAssertEqual(event["steamAppMatches"] as? Bool, true)
        XCTAssertEqual(event["arguments"] as? Int, args.count)
    }

    func testBundleAndRelativeExecutable() throws {
        for command in ["MTGA.app", "./MTGA.app/Contents/MacOS/MTGA"] {
            let output = try finish(start([command, "参数"]), 37)
            XCTAssertTrue(output.suffix(7).elementsEqual(Data("参数\0".utf8)))
        }
    }

    func testRejectsUnexpectedAndRecursiveCommands() throws {
        for args in [[], ["%command%"], ["steam://run/2141910"], [launcher.path],
                     ["/bin/sh", "-c", "exit 42"], ["/usr/bin/open", "MTGA.app"]] {
            try finish(start(args), 64)
        }
        try FileManager.default.removeItem(at: game)
        try finish(start([game.path]), 127)
        try FileManager.default.linkItem(at: launcher, to: game)
        try finish(start([game.path]), 64)
        try FileManager.default.removeItem(at: game)
        try FileManager.default.createSymbolicLink(at: game, withDestinationURL: launcher)
        try finish(start([game.path]), 64)
    }

    func testExecFailureAndRetry() throws {
        try install("invalid executable")
        try finish(start([game.path]), 126)
        XCTAssertTrue(try String(contentsOf: log, encoding: .utf8).contains("exec-failed"))
        try install("#!/bin/sh\nexit 0\n")
        try finish(start([game.path]), 0)
    }

    func testLockAndSignalLifecycle() throws {
        try install("#!/bin/sh\ntouch ready\nread -r line\n")
        let input = Pipe()
        let first = try start([game.path], input: input)
        defer { if first.isRunning { kill(first.processIdentifier, SIGKILL) } }
        let ready = root.appendingPathComponent("ready").path
        let limit = Date().addingTimeInterval(5)
        while !FileManager.default.fileExists(atPath: ready) && first.isRunning && Date() < limit {
            Thread.sleep(forTimeInterval: 0.01)
        }
        XCTAssertTrue(FileManager.default.fileExists(atPath: ready))
        XCTAssertTrue(first.isRunning)
        try finish(start([game.path]), 75)
        XCTAssertEqual(kill(first.processIdentifier, SIGTERM), 0)
        try finish(first, SIGTERM)
        XCTAssertEqual(first.terminationReason, .uncaughtSignal)
        try install("#!/bin/sh\nexit 0\n")
        try finish(start([game.path]), 0)
    }

    func testLogSymlinkDoesNotOverwriteOrBlockLaunch() throws {
        let original = try Data(contentsOf: game)
        try FileManager.default.createSymbolicLink(at: log, withDestinationURL: game)
        try finish(start([game.path]), 37)
        XCTAssertEqual(try Data(contentsOf: game), original)
    }
}
