# 开发与测试

玩家请先阅读[安装指南](../README.md)。贡献代码前请确认不包含游戏资源、个人目录、日志、下载包及凭据。

## 本地构建

使用 Apple Silicon Mac、Swift 6、Xcode 命令行工具和 Homebrew Python 3.13。首次构建需联网获取 Package.resolved 锁定的 Sparkle。请在仓库根目录执行。

```sh
swift test -c release
python3.13 -m unittest discover -s Tests/Stage2
python3.13 -m unittest discover -s Tests/Native
scripts/package.sh
```

开发版位于 `.local/mtga-zh-helper.app`。打包会更新同目录的启动器和辅助程序。开发版和发行版均由 scripts/app-icon.swift 绘制多尺寸图标，再用 iconutil 生成 AppIcon.icns。请先关闭旧版助手。需要检查磁盘映像时运行 `scripts/dmg.sh 0.8.0`，产物在 dist。签名发布流程见[助手更新](updates.md)。

## 验证边界

Swift 测试使用模拟启动目标，Python 测试使用临时目录和合成数据库。测试通过不能代替 Steam 实机验收。scripts 下的维护、安装及字体实验命令可能写入真实游戏，不能当作示例执行。

## 发行版

打包脚本下载并核对 Apple Silicon 独立 CPython 归档，按 config/runtime.txt 中的哈希锁定依赖，测试时仅使用应用内的解释器加载维护与字体模块。开发版使用本机解释器，字体开发可在 .local/font-env 创建隔离环境。正式版无需预装 Python。

后续重点是新游戏版本适配、跨机器验收和 macOS 发布签名。
