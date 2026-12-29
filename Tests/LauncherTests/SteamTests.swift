import Foundation
import HelperCore
import XCTest

final class SteamTests: XCTestCase {
    func testLibraries() throws {
        let fm = FileManager.default
        let root = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? fm.removeItem(at: root) }
        let steam = root.appendingPathComponent("Steam")
        let external = root.appendingPathComponent("游戏 库")
        for url in [steam, external] {
            let apps = url.appendingPathComponent("steamapps")
            let game = apps.appendingPathComponent("common/MTGA/MTGA.app/Contents")
            try fm.createDirectory(at:game,withIntermediateDirectories:true)
            try Data().write(to:game.appendingPathComponent("Info.plist"))
            try "\"installdir\"  \"MTGA\"".write(to:apps.appendingPathComponent("appmanifest_2141910.acf"),atomically:true,encoding:.utf8)
        }
        XCTAssertEqual(Steam.candidates(steam:steam,mounted:[]).count,1)
        let vdf = steam.appendingPathComponent("steamapps/libraryfolders.vdf")
        try "\"path\" \"\(external.path)\"".write(to:vdf,atomically:true,encoding:.utf8)
        XCTAssertEqual(Steam.candidates(steam:steam,mounted:[]).count,2)
        try fm.removeItem(at:external.appendingPathComponent("steamapps/appmanifest_2141910.acf"))
        XCTAssertEqual(Steam.candidates(steam:steam,mounted:[]).count,1)
    }
}
