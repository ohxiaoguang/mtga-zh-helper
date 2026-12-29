import XCTest
import HelperCore

final class HomeTests: XCTestCase {
    func testBackupSize() throws {
        let decoder = JSONDecoder()
        let data = Data(#"{"backupBytes":4294967296}"#.utf8)
        XCTAssertEqual(try decoder.decode(Reply.self, from: data).backupBytes, 4_294_967_296)
        XCTAssertNil(try decoder.decode(Reply.self, from: Data("{}".utf8)).backupBytes)
    }

    func testNextAction() throws {
        for (state,font,update,command) in [
            ("原版","原版字体",false,"update"),
            ("部分汉化","原版字体",false,"repair"),
            ("已汉化","原版字体",false,"font"),
            ("已汉化","冬青黑体 W3/W6",false,"check"),
            ("已汉化","冬青黑体 W3/W6",true,"update"),
            ("已汉化","未知",false,"details"),
            ("未知版本","原版字体",false,"status")
        ] {
            var reply = Reply(error:"")
            reply.state = state
            reply.font = font
            reply.update = update
            XCTAssertEqual(Home(reply).command,command)
        }
        XCTAssertFalse(Home(nil).canRestore)
    }

    func testRecovery() {
        var reply = Reply(error:"")
        reply.state = "需要恢复"
        for command in ["recover","font-recover","update","manual"] {
            reply.recovery = command
            let home = Home(reply)
            XCTAssertFalse(home.canRestore)
            XCTAssertEqual(home.command,command.hasSuffix("recover") ? command : "logs")
        }
    }
}
