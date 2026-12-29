import Foundation

public struct DraftLayoutDetector {
    private var previous: [String: Int] = [:]
    private var selected: String?

    public init() {}

    public mutating func readGameLayout() -> DraftLayout? {
        let domain = "com.wizards.mtga" as CFString
        let values = CFPreferencesCopyMultiple(nil, domain, kCFPreferencesCurrentUser,
                                               kCFPreferencesAnyHost) as? [String: Any]
        return resolve(values ?? [:])
    }

    // 不依赖记录顺序或账号格式，只在内存中比较布局字段。
    public mutating func resolve(_ preferences: [String: Any]) -> DraftLayout? {
        var current: [String: Int] = [:]
        for (key, value) in preferences where key.hasSuffix(".DeckBuilder.ColumnView") {
            guard let flag = value as? Int, flag == 0 || flag == 1 else {
                previous = [:]
                selected = nil
                return nil
            }
            current[key] = flag
        }
        if current.keys != previous.keys {
            selected = nil
        } else {
            let changes = current.keys.filter { previous[$0] != current[$0] }
            if !changes.isEmpty { selected = changes.count == 1 ? changes.first : nil }
        }
        previous = current
        let consensus = Set(current.values)
        guard let flag = selected.flatMap({ current[$0] }) ?? (consensus.count == 1 ? consensus.first : nil)
        else { return nil }
        return flag == 1 ? .bottom : .right
    }
}
