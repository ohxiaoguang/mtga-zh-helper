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

开发版位于 `.local/mtga-zh-helper.app`。打包会更新同目录的启动器和辅助程序。请先关闭旧版助手。需要检查磁盘映像时运行 `scripts/dmg.sh 0.6.0`，产物在 dist。签名发布流程见[助手更新](updates.md)。

## 验证边界

Swift 测试使用模拟启动目标，Python 测试使用临时目录和合成数据库。测试通过不能代替 Steam 实机验收。scripts 下的维护、安装及字体实验命令可能写入真实游戏，不能当作示例执行。

## 后续重点

- 支持选择其他 Steam 库，并用实际安装清单验证，避免猜测目标目录。
- 给新安装提供可验证的同版本备份和恢复途径。
- 在本机生成并核验字体候选，减少对历史实验文件的依赖。
- 完善新游戏版本兼容性测试和 macOS 发布签名。
