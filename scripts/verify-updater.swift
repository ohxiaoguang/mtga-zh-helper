import Foundation
import Sparkle

// 对最终应用包执行 Sparkle 的同步启动校验，不运行事件循环或下载安装更新。
let app = Bundle(path: CommandLine.arguments[1])!
let driver = SPUStandardUserDriver(hostBundle: app, delegate: nil)
let updater = SPUUpdater(hostBundle: app, applicationBundle: app, userDriver: driver, delegate: nil)
do {
    try updater.start()
} catch {
    print("Sparkle 启动失败：\(error)")
    exit(1)
}
for key in ["SURequireSignedFeed", "SUVerifyUpdateBeforeExtraction", "SURequireFeedBundleIdentifier"] {
    precondition(app.object(forInfoDictionaryKey: key) as? Bool == true, "缺少更新安全配置 \(key)")
}
print("Sparkle 启动检查通过")
