import CoreGraphics
import Foundation

public enum DraftLayout: String, Codable, Sendable, CaseIterable {
    case automatic, bottom, right, list
    public var title: String {
        switch self {
        case .automatic: "自动检测 · 实验性"
        case .bottom: "牌库在下方 · 8 列"
        case .right: "牌库在右侧 · 5 列"
        case .list: "评分列表"
        }
    }
}

public struct DraftOptions: Codable, Equatable, Sendable {
    public var layout: DraftLayout = .bottom
    public var names = false
    public var originalOrder = false
    public var offsetX = 0
    public var offsetY = 0
    public var spacing = 100
    public init() {}
}

public struct DraftGrid {
    public let width: CGFloat
    public let centers: [CGPoint]
    private let step: CGSize

    // 相对游戏内容区左上角定位，单位为系统点。底部牌库以 2560 × 1440 截图为基准。
    public init?(size: CGSize, slots: [Int?], options: DraftOptions) {
        let bottom = options.layout == .bottom
        let columns = bottom ? 8 : 5
        guard options.layout != .list, options.layout != .automatic, size.width >= 640, size.height >= 360,
              (1...(bottom ? 16 : 15)).contains(slots.count),
              slots.compactMap({ $0 }).sorted() == Array(slots.indices) else { return nil }
        let scale = size.height / 1440
        let pitch = (bottom ? 213.3 : 261) * scale * CGFloat(options.spacing) / 100
        let rowHeight = (bottom ? 267 : 360) * scale * CGFloat(options.spacing) / 100
        let centerX = size.width / 2 - (bottom ? 7 : 320) * scale + CGFloat(options.offsetX)
        let top = size.height / 2 - (bottom ? 405 : 297) * scale + CGFloat(options.offsetY)
        let badgeWidth = min(148, pitch * 0.86)
        guard badgeWidth >= 44 else { return nil }
        var points: [CGPoint] = []
        for case let slot? in slots {
            let x = centerX + (CGFloat(slot % columns) - CGFloat(columns - 1) / 2) * pitch
            let y = top + CGFloat(slot / columns) * rowHeight
            guard x >= badgeWidth / 2, x <= size.width - badgeWidth / 2,
                  y >= 36, y <= size.height - 36 else { return nil }
            points.append(CGPoint(x: x, y: y))
        }
        centers = points
        width = badgeWidth
        step = CGSize(width: pitch, height: rowHeight)
    }

    // 评分位于插画上，牌面向下延伸更多。放大牌可能向两侧展开，预留相邻列。
    public func hoverConflicts(at point: CGPoint) -> Set<Int> {
        guard let card = centers.first(where: {
            abs(point.x - $0.x) <= step.width * 0.46 &&
            (-0.34...0.62).contains((point.y - $0.y) / step.height)
        }) else { return [] }
        return Set(centers.indices.filter {
            abs(centers[$0].x - card.x) <= step.width * 1.6 &&
            abs(centers[$0].y - card.y) <= step.height * 1.25
        })
    }

    // 窗口服务器以主屏左上角为原点，AppKit 以主屏左下角为原点。
    public static func contentFrame(window: CGRect, desktopHeight: CGFloat, titleBar: CGFloat) -> CGRect {
        CGRect(x: window.minX, y: desktopHeight - window.maxY,
               width: window.width, height: window.height - titleBar)
    }
}
