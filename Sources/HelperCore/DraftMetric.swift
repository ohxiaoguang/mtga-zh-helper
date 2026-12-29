import Foundation

public enum DraftMetric: String, Codable, CaseIterable, Sendable {
    case winRate, improvement, averagePick

    public var title: String {
        switch self {
        case .winRate: "上手胜率"
        case .improvement: "上手提升"
        case .averagePick: "平均抓位"
        }
    }

    public func format(_ value: Double?) -> String {
        guard let value else { return "—" }
        switch self {
        case .winRate: return String(format: "%.1f%%", value * 100)
        case .improvement: return String(format: "%+.1f%%", value * 100)
        case .averagePick: return String(format: "%.1f", value)
        }
    }

    public func precedes(_ lhs: Double?, _ rhs: Double?) -> Bool {
        guard let lhs else { return false }
        guard let rhs else { return true }
        return self == .averagePick ? lhs < rhs : lhs > rhs
    }

    // 按当包评分顺序取前两张，不能按牌面所在行或原始牌位取名次。
    public func highlightRank(sortedIndex: Int, value: Double?) -> Int? {
        guard self == .improvement, (0..<2).contains(sortedIndex),
              let value, value > 0, format(value) != "+0.0%" else { return nil }
        return sortedIndex + 1
    }

    public func columns(advanced: Bool) -> [DraftMetric] {
        advanced ? [self] + Self.allCases.filter { $0 != self } : [self]
    }
}
