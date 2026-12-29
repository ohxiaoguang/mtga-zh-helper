import SwiftUI
import HelperCore

@MainActor
final class BadgeHover: ObservableObject {
    @Published private(set) var hidden: Set<Int> = []
    private var target: Set<Int> = []
    private var delay: Task<Void, Never>?
    private var monitor: Any?

    func start(grid: DraftGrid, frame: CGRect) {
        stop()
        monitor = NSEvent.addGlobalMonitorForEvents(matching: .mouseMoved) { [weak self] _ in
            Task { @MainActor in self?.update(grid: grid, frame: frame) }
        }
        update(grid: grid, frame: frame)
    }

    private func update(grid: DraftGrid, frame: CGRect) {
        guard monitor != nil else { return }
        let mouse = NSEvent.mouseLocation
        let local = CGPoint(x: mouse.x - frame.minX, y: frame.maxY - mouse.y)
        let next = grid.hoverConflicts(at: local)
        guard next != target else { return }
        target = next
        delay?.cancel()
        if !hidden.isEmpty { hidden = [] }
        guard !next.isEmpty else { return }
        delay = Task { @MainActor [weak self] in
            do { try await Task.sleep(for: .milliseconds(220)) } catch { return }
            self?.hidden = next
        }
    }

    func stop() {
        if let monitor { NSEvent.removeMonitor(monitor) }
        monitor = nil
        delay?.cancel()
        target = []
        if !hidden.isEmpty { hidden = [] }
    }
}

struct Badges: View {
    @ObservedObject var hover: BadgeHover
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
                if !hover.hidden.contains(index) {
                    badge(rows[index]).position(grid.centers[index])
                }
            }
        }
        .frame(width: size.width, height: size.height)
        .allowsHitTesting(false)
    }

    func tint(_ rate: Double?) -> Color {
        guard let rate else { return .gray }
        if rate >= 0.58 { return .mint }
        if rate >= 0.55 { return .yellow }
        return .white
    }

    func badge(_ row: Item) -> some View {
        let fields = row.stats.split(separator: " ").map(String.init)
        let color = tint(row.winRate)
        let textSize = min(13, max(10, grid.width / 7))
        return VStack(spacing: 2) {
            if names || expanded || fields.isEmpty {
                Text(row.name).font(.system(size: textSize - 1, weight: .medium))
            }
            if let rate = fields.first {
                Text(expanded && row.winRate != nil ? "上手胜率 \(rate)" : rate).font(.system(size: textSize, weight: .bold, design: .rounded))
                    .foregroundStyle(color)
            }
            if expanded {
                if fields.count >= 3 {
                    Text("上手提升 \(fields[1])").foregroundStyle(.white.opacity(0.85))
                    Text("平均抓位 \(fields[2])").foregroundStyle(.white.opacity(0.85))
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
