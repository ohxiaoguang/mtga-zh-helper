import Foundation

public struct Home {
    public let title: String
    public let hint: String
    public let button: String
    public let command: String
    public let canRestore: Bool

    public init(_ reply: Reply?) {
        canRestore = reply?.state == "已汉化" || reply?.state == "部分汉化" || (reply?.state == "原版" && reply?.font == "冬青黑体 W3/W6")
        switch reply?.state {
        case "原版":
            title = "尚未安装汉化"
            hint = "请退出游戏。助手会自动备份原版、安装中文文字和字体。安装后请选择「日本語」。"
            (button, command) = ("安装汉化", "update")
        case "部分汉化":
            title = "汉化不完整"
            hint = "部分文字已恢复原版。退出游戏后，可以补齐汉化或恢复原版。"
            (button, command) = ("修复汉化", "repair")
        case "需要恢复":
            title = "上次操作未完成"
            if let recovery = reply?.recovery, ["font-recover", "recover"].contains(recovery) {
                hint = "请先退出游戏。助手会检查上次操作，保留已完成的更改或撤销未完成的更改。"
                (button, command) = ("修复上次操作", recovery)
            } else {
                hint = "检测到无法自动处理的字体更改。请保留备份，在设置中查看运行日志。"
                (button, command) = ("查看日志", "logs")
            }
        case "已汉化":
            if reply?.font == "原版字体" {
                title = "还差中文字体"
                hint = "中文文字已安装。请退出游戏并安装字体，避免部分文字显示为方框。"
                (button, command) = ("安装中文字体", "font")
            } else if reply?.font != "冬青黑体 W3/W6" {
                title = "中文文字已安装"
                hint = "无法确认字体状态。如果看到方框，请在设置中查看安装详情。"
                (button, command) = ("安装详情", "details")
            } else if reply?.update == true {
                title = "有可用的汉化更新"
                hint = "请退出游戏后更新，已有的字体设置会保留。"
                (button, command) = ("更新汉化", "update")
            } else {
                title = "汉化已安装"
                hint = "从 Steam 启动游戏，在语言设置中选择「日本語」即可显示中文。"
                (button, command) = ("检查汉化更新", "check")
            }
        default:
            title = reply?.state == nil ? "未能读取游戏信息" : "无法识别游戏文件"
            hint = "请确认游戏所在的磁盘已连接，等待 Steam 更新完成后重试。"
            (button, command) = ("重新检查", "status")
        }
    }
}
