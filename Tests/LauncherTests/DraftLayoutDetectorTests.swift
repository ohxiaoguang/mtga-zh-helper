import HelperCore
import XCTest

final class DraftLayoutDetectorTests: XCTestCase {
    let a = "a.DeckBuilder.ColumnView", b = "b.DeckBuilder.ColumnView"

    func testConflictingRecordsAndSwitches() {
        var detector = DraftLayoutDetector()
        XCTAssertNil(detector.resolve([a: 0, b: 1]))
        XCTAssertEqual(detector.resolve([b: 1, a: 1]), .bottom)
        XCTAssertEqual(detector.resolve([a: 0, b: 1]), .right)
        XCTAssertEqual(detector.resolve([b: 1, a: 0]), .right)
        XCTAssertNil(detector.resolve([a: 1, b: 0]))
        XCTAssertEqual(detector.resolve([b: 0]), .right)
        XCTAssertNil(detector.resolve([a: 1, b: 0]))
    }

    func testMissingAndInvalidFlags() {
        var detector = DraftLayoutDetector()
        XCTAssertNil(detector.resolve(["a.DeckBuilder.LargeCardsInPool": 1]))
        XCTAssertNil(detector.resolve([a: 2, b: 1]))
        XCTAssertNil(detector.resolve([b: "0"]))
        XCTAssertEqual(detector.resolve([a: 1]), .bottom)
    }
}
