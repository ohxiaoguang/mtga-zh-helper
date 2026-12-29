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
            XCTAssertEqual(grid.bottomAnchors[i].x * 2, 526 + CGFloat(i % 8) * 213.3, accuracy: 2)
            XCTAssertEqual(grid.bottomAnchors[i].y * 2, i < 8 ? 478 : 745, accuracy: 1)
        }
        let external = DraftGrid.contentFrame(window: CGRect(x: -1920, y: -90, width: 1920, height: 1080),
                                              desktopHeight: 900, titleBar: 0)
        XCTAssertEqual(external.origin, CGPoint(x: -1920, y: -90))
    }

    func testFullscreenAndWideWindow() throws {
        for factor: CGFloat in [1, 2] {
            let size = CGSize(width: 2878 / factor, height: 1798 / factor)
            let grid = try XCTUnwrap(DraftGrid(size: size, slots: Array(0..<13), options: DraftOptions()))
            XCTAssertEqual(grid.bottomAnchors[0].x * factor, 500, accuracy: 5)
            XCTAssertEqual(grid.bottomAnchors[7].x * factor, 2367, accuracy: 5)
            XCTAssertEqual((grid.bottomAnchors[1].x - grid.bottomAnchors[0].x) * factor, 267, accuracy: 1)
            XCTAssertEqual((grid.bottomAnchors[8].y - grid.bottomAnchors[0].y) * factor, 334, accuracy: 1)
        }
        let wide = try XCTUnwrap(DraftGrid(size: CGSize(width: 3440, height: 1440),
                                           slots: [0,1], options: DraftOptions()))
        XCTAssertEqual(wide.bottomAnchors[0].x, 966.45, accuracy: 0.1)
        XCTAssertNil(DraftGrid(size: CGSize(width: 800, height: 900),
                               slots: Array(0..<8), options: DraftOptions()))
    }

    func testRightDeckScreenshot() throws {
        var options = DraftOptions()
        options.layout = .right
        for factor: CGFloat in [1, 2] {
            let size = CGSize(width: 2880 / factor, height: 1796 / factor)
            let grid = try XCTUnwrap(DraftGrid(size: size, slots: Array(0..<12), options: options))
            let columns: [CGFloat] = [450, 777, 1103, 1430, 1757]
            let bottoms: [CGFloat] = [727, 1174, 1620]
            for (slot, point) in grid.bottomAnchors.enumerated() {
                XCTAssertEqual(point.x * factor, columns[slot % 5], accuracy: 2)
                XCTAssertEqual(point.y * factor, bottoms[slot / 5], accuracy: 2)
            }
        }
    }

    func testBottomAnchorsAndOverflow() throws {
        var options = DraftOptions()
        options.layout = .right
        let size = CGSize(width: 1280, height: 720)
        let grid = try XCTUnwrap(DraftGrid(size: size, slots: Array(0..<15), options: options))
        XCTAssertEqual(grid.bottomAnchors[0].y, 291)
        XCTAssertEqual(grid.bottomAnchors[14].y, 649)
        options.spacing = 95
        let adjusted = try XCTUnwrap(DraftGrid(size: size, slots: Array(0..<15), options: options))
        XCTAssertEqual(adjusted.bottomAnchors[0].y, grid.bottomAnchors[0].y)
        XCTAssertEqual(adjusted.bottomAnchors[14].y, 631.1, accuracy: 0.01)
        options.offsetY = 100
        XCTAssertNil(DraftGrid(size: size, slots: Array(0..<15), options: options))
    }

    func testFiveColumnsAndOffsets() throws {
        var options = DraftOptions()
        options.layout = .right
        let size = CGSize(width: 1440, height: 900)
        let slots: [Int?] = [5,1,2,3,4,0]
        let grid = try XCTUnwrap(DraftGrid(size: size, slots: slots, options: options))
        XCTAssertEqual(grid.bottomAnchors[0].x, grid.bottomAnchors[5].x)
        XCTAssertGreaterThan(grid.bottomAnchors[0].y, grid.bottomAnchors[5].y)
        options.offsetX = -6
        options.offsetY = 8
        let adjusted = try XCTUnwrap(DraftGrid(size: size, slots: slots, options: options))
        XCTAssertEqual(adjusted.bottomAnchors[2].x, grid.bottomAnchors[2].x - 6)
        XCTAssertEqual(adjusted.bottomAnchors[2].y, grid.bottomAnchors[2].y + 8)
        XCTAssertNil(DraftGrid(size: size, slots: Array(0..<16), options: options))
    }

    func testTemporaryHideOverridesDetailsAndRespectsMenu() {
        for pinned in [true, false] {
            for option in [true, false] {
                XCTAssertEqual(DraftDisplay(visible: true, pinned: pinned, shift: true, option: option), .hidden)
                XCTAssertEqual(DraftDisplay(visible: true, pinned: pinned, shift: false, option: option),
                               pinned || option ? .expanded : .normal)
                XCTAssertEqual(DraftDisplay(visible: false, pinned: pinned, shift: false, option: option), .hidden)
            }
        }
    }

    func testStarsFollowSelectedMetricAndStayWithCards() {
        func stars(_ values: [Double?], metric: DraftMetric = .improvement) -> [Int] {
            values.enumerated().sorted { metric.precedes($0.element, $1.element) }
                .enumerated().compactMap { index, card in
                    metric.shouldHighlight(sortedIndex: index, value: card.element) ? card.offset : nil
                }
        }
        XCTAssertEqual(stars([0.01, nil, 0.06, 0.04, -0.02]), [2, 3])
        XCTAssertEqual(stars([0.03, 0.03, 0.03]), [0, 1])
        XCTAssertEqual(stars([0, 0.02, -0.01]), [1])
        XCTAssertEqual(stars([nil, 0, -0.01, 0.0001]), [])
        XCTAssertEqual(stars([0.53, 0.61, nil, 0.58], metric: .winRate), [1, 3])
        XCTAssertEqual(stars([5, nil, 3, 1], metric: .averagePick), [3, 2])
        for metric in DraftMetric.allCases {
            XCTAssertEqual(stars([nil, 0.6], metric: metric), [1])
            XCTAssertEqual(stars([nil, nil], metric: metric), [])
        }
    }

    func testMetricSelectionAndLegacySettings() throws {
        let old = Data(#"{"layout":"right","names":true,"originalOrder":false,"spacing":103,"offsetX":4,"offsetY":8}"#.utf8)
        var options = try JSONDecoder().decode(DraftOptions.self, from: old)
        XCTAssertEqual(options.metric, .winRate)
        XCTAssertEqual(options.layout, .right)
        XCTAssertEqual(options.spacing, 103)
        for metric in DraftMetric.allCases {
            options.metric = metric
            XCTAssertEqual(try JSONDecoder().decode(DraftOptions.self, from: JSONEncoder().encode(options)), options)
            XCTAssertEqual(metric.columns(advanced: false), [metric])
            XCTAssertEqual(metric.columns(advanced: true).first, metric)
            XCTAssertEqual(Set(metric.columns(advanced: true)).count, 3)
            XCTAssertEqual(metric.format(nil), "—")
            XCTAssertFalse(metric.precedes(nil, 0))
            XCTAssertTrue(metric.precedes(0, nil))
        }
        XCTAssertEqual(DraftMetric.winRate.format(0.588), "58.8%")
        XCTAssertEqual(DraftMetric.improvement.format(0.063), "+6.3%")
        XCTAssertEqual(DraftMetric.improvement.format(-0.012), "-1.2%")
        XCTAssertEqual(DraftMetric.averagePick.format(3.8), "3.8")
        XCTAssertTrue(DraftMetric.averagePick.precedes(3.8, 6.2))
        XCTAssertTrue(DraftMetric.improvement.precedes(-0.01, -0.05))
        XCTAssertTrue(DraftMetric.winRate.precedes(0.58, 0.53))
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
