import SwiftUI
import HelperCore

struct Badges: View {
    let metric: DraftMetric
    let rows: [Item]
    let grid: DraftGrid
    let size: CGSize
    let names: Bool
    let expanded: Bool
    let pair: String?

    var body: some View {
        ZStack(alignment: .topLeading) {
            Color.clear
            ForEach(rows.indices, id: \.self) { index in
                badge(rows[index])
                    .frame(height: 0, alignment: .bottom)
                    .position(grid.bottomAnchors[index])
            }
        }
        .frame(width: size.width, height: size.height)
        .allowsHitTesting(false)
    }

    func tint(_ rate: Double?) -> Color {
        guard let rate else { return .gray }
        if metric == .improvement { return rate > 0 ? .mint : (rate < 0 ? .orange : .white) }
        if metric == .averagePick { return .white }
        if rate >= 0.58 { return .mint }
        if rate >= 0.55 { return .yellow }
        return .white
    }

    func badge(_ row: Item) -> some View {
        let fields = row.stats.split(separator: " ").map(String.init)
        let color = tint(row.value(metric))
        let textSize = min(13, max(10, grid.width / 7))
        return VStack(spacing: 2) {
            if names || expanded || fields.isEmpty {
                Text(row.name).font(.system(size: textSize - 1, weight: .medium))
            }
            if let rate = fields.first {
                Text(expanded ? "\(metric.title) \(rate)" : rate).font(.system(size: textSize, weight: .bold, design: .rounded))
                    .foregroundStyle(color)
            }
            if expanded {
                if fields.count >= 3 {
                    let columns = metric.columns(advanced: true)
                    Text("\(columns[1].title) \(fields[1])").foregroundStyle(.white.opacity(0.85))
                    Text("\(columns[2].title) \(fields[2])").foregroundStyle(.white.opacity(0.85))
                }
                if let pair, fields.count >= 4 { Text("\(pair)胜率 \(fields[3])") }
                if !row.detail.isEmpty { Text(row.detail).lineLimit(2) }
            }
        }
        .font(.system(size: max(9, textSize - 2)))
        .foregroundStyle(.white).monospacedDigit()
        .lineLimit(1).minimumScaleFactor(0.72)
        .frame(maxWidth: names || expanded || fields.isEmpty ? grid.width - 10 : min(46, grid.width - 10))
        .fixedSize(horizontal: false, vertical: true)
        .padding(.horizontal, 5).padding(.vertical, 3)
        .background(Color(red: 0.035, green: 0.06, blue: 0.09).opacity(0.91), in: RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(color.opacity(0.48), lineWidth: 1))
        .shadow(color: .black.opacity(0.5), radius: 2, y: 1)
        .environment(\.colorScheme, .dark)
    }
}

// 只读前台游戏进程的窗口边界，无需截屏或读取窗口标题。
@MainActor
enum GameWindow {
    static func frame(pid: pid_t) -> CGRect? {
        guard let primary = NSScreen.screens.first,
              let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements],
                                                        kCGNullWindowID) as? [[String: Any]] else { return nil }
        let candidates = windows.compactMap { info -> CGRect? in
            guard info[kCGWindowOwnerPID as String] as? Int32 == pid,
                  info[kCGWindowLayer as String] as? Int == 0,
                  let bounds = info[kCGWindowBounds as String] as? [String: Any],
                  let rect = CGRect(dictionaryRepresentation: bounds as CFDictionary),
                  rect.width >= 640, rect.height >= 360 else { return nil }
            return rect
        }
        guard let window = candidates.max(by: { $0.width * $0.height < $1.width * $1.height }) else { return nil }
        let outer = DraftGrid.contentFrame(window: window, desktopHeight: primary.frame.height, titleBar: 0)
        let full = NSScreen.screens.contains { outer.insetBy(dx: -2, dy: -2).contains($0.frame) }
        // 窗口化 16:9 内容可能带不同高度的系统标题栏，优先用宽高差校正。
        let excess = window.height - window.width * 9 / 16
        let standard = window.height - NSWindow.contentRect(forFrameRect: window, styleMask: .titled).height
        let titleBar: CGFloat = full ? 0 : ((0...48).contains(excess) ? excess : standard)
        return DraftGrid.contentFrame(window: window, desktopHeight: primary.frame.height, titleBar: titleBar)
    }
}
