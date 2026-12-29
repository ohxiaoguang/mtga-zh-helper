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
    // 旧版配置没有指标字段，保留原有布局和微调值。
    private var selectedMetric: DraftMetric?
    public var metric: DraftMetric {
        get { selectedMetric ?? .winRate }
        set { selectedMetric = newValue }
    }
    public var names = false
    public var originalOrder = false
    public var offsetX = 0
    public var offsetY = 0
    public var spacing = 100
    public init() {}
}

public struct DraftGrid {
    public let width: CGFloat
    public let bottomAnchors: [CGPoint]

    // 相对游戏内容区左上角定位，单位为系统点。底部牌库以 2560 × 1440 截图为基准。
    public init?(size: CGSize, slots: [Int?], options: DraftOptions) {
        let bottom = options.layout == .bottom
        let columns = bottom ? 8 : 5
        guard options.layout != .list, options.layout != .automatic, size.width >= 640, size.height >= 360,
              (1...(bottom ? 16 : 15)).contains(slots.count),
              slots.compactMap({ $0 }).sorted() == Array(slots.indices) else { return nil }
        let scale = size.height / 1440
        // 右侧牌库按 2880 × 1796 截图校准，五列中心相对窗口中心左移约 337 像素。
        let pitch = (bottom ? 213.3 : 262) * scale * CGFloat(options.spacing) / 100
        let rowHeight = (bottom ? 267 : 358) * scale * CGFloat(options.spacing) / 100
        let centerX = size.width / 2 - (bottom ? 7 : 270) * scale + CGFloat(options.offsetX)
        // 标签底边对齐第一排牌的下沿，展开详情时向上增长。间距微调只改变后续行距。
        let firstBottom = (bottom ? 478 : 582) * scale + CGFloat(options.offsetY)
        let badgeWidth = min(148, pitch * 0.86)
        guard badgeWidth >= 44 else { return nil }
        var points: [CGPoint] = []
        for case let slot? in slots {
            let x = centerX + (CGFloat(slot % columns) - CGFloat(columns - 1) / 2) * pitch
            let y = firstBottom + CGFloat(slot / columns) * rowHeight
            guard x >= badgeWidth / 2, x <= size.width - badgeWidth / 2,
                  y >= 36, y <= size.height - 2 else { return nil }
            points.append(CGPoint(x: x, y: y))
        }
        bottomAnchors = points
        width = badgeWidth
    }

    // 窗口服务器以主屏左上角为原点，AppKit 以主屏左下角为原点。
    public static func contentFrame(window: CGRect, desktopHeight: CGFloat, titleBar: CGFloat) -> CGRect {
        CGRect(x: window.minX, y: desktopHeight - window.maxY,
               width: window.width, height: window.height - titleBar)
    }
}

// 临时隐藏不修改菜单中的显示开关或常显详情设置。
public enum DraftDisplay: Equatable {
    case hidden, normal, expanded

    public init(visible: Bool, pinned: Bool, shift: Bool, option: Bool) {
        if !visible || shift {
            self = .hidden
        } else {
            self = pinned || option ? .expanded : .normal
        }
    }
}
