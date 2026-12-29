import CoreGraphics
import Foundation
import HelperCore
import XCTest

final class DraftOverlayTests: XCTestCase {
    func testTDMWindowAndRetina() throws {
        let rect = DraftGrid.contentFrame(window: CGRect(x: 0, y: 0, width: 1280, height: 748),
                                          desktopHeight: 900, titleBar: 28)
        XCTAssertEqual(rect, CGRect(x: 0, y: 152, width: 1280, height: 720))
        let grid = try XCTUnwrap(DraftGrid(size: rect.size, slots: Array(0..<13), options: DraftOptions()))
        for i in 0..<13 {
            XCTAssertEqual(grid.centers[i].x * 2, 526 + CGFloat(i % 8) * 213.3, accuracy: 2)
            XCTAssertEqual(grid.centers[i].y * 2, i < 8 ? 315 : 582, accuracy: 1)
        }
        let external = DraftGrid.contentFrame(window: CGRect(x: -1920, y: -90, width: 1920, height: 1080),
                                              desktopHeight: 900, titleBar: 0)
        XCTAssertEqual(external.origin, CGPoint(x: -1920, y: -90))
    }

    func testFiveColumnsAndOffsets() throws {
        var options = DraftOptions()
        options.layout = .right
        let size = CGSize(width: 1440, height: 900)
        let slots: [Int?] = [5,1,2,3,4,0]
        let grid = try XCTUnwrap(DraftGrid(size: size, slots: slots, options: options))
        XCTAssertEqual(grid.centers[0].x, grid.centers[5].x)
        XCTAssertGreaterThan(grid.centers[0].y, grid.centers[5].y)
        options.offsetX = -6
        options.offsetY = 8
        let adjusted = try XCTUnwrap(DraftGrid(size: size, slots: slots, options: options))
        XCTAssertEqual(adjusted.centers[2].x, grid.centers[2].x - 6)
        XCTAssertEqual(adjusted.centers[2].y, grid.centers[2].y + 8)
        XCTAssertNil(DraftGrid(size: size, slots: Array(0..<16), options: options))
    }

    func testInvalidGridAndPreferences() throws {
        var prefs = Preferences()
        prefs.group = "top"
        let legacy = try JSONDecoder().decode(Preferences.self, from: JSONEncoder().encode(prefs))
        XCTAssertEqual(legacy.overlay.layout, .bottom)
        XCTAssertEqual(legacy.group, "top")
        prefs.overlay.names = true
        prefs.overlay.spacing = 105
        XCTAssertEqual(try JSONDecoder().decode(Preferences.self, from: JSONEncoder().encode(prefs)), prefs)
        for slots: [Int?] in [[], [nil], [0,0], [1,2], [-1,0]] {
            XCTAssertNil(DraftGrid(size: CGSize(width: 1280,height: 720), slots: slots, options: prefs.overlay))
        }
        XCTAssertNil(DraftGrid(size: .zero, slots: [0], options: prefs.overlay))
    }
}
