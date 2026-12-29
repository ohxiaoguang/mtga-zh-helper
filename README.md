# mtga-zh-helper

为 Apple Silicon Mac 上的 Steam 版《万智牌竞技场》提供简体中文界面、卡牌翻译和可选的轮抽辅助。非官方项目，与 Wizards of the Coast、Steam 和数据提供方无隶属关系。

[下载最新版](https://github.com/ohxiaoguang/mtga-zh-helper/releases/latest) · [安装与常见问题](docs/local-app.md) · [兼容性](docs/preflight.md) · [参考与致谢](docs/research.md)

## 先确认是否适合你

**目前是有限适配的测试版。** 需要 macOS 13 以上、Apple Silicon、Steam 版 MTGA 和 Homebrew 的 Python 3.13。维护功能仅适配 `/Volumes/MacData/SteamLibrary/steamapps/common/MTGA`。检测到其他目录不代表可以安装。请勿为此移动游戏。

- 曾验证的客户端为 2026.66.20，Steam Build 27298173。游戏更新后请等待兼容性确认。
- DMG 不含游戏、字体资源、翻译包或原版备份。安装时下载十七地数据，在本机合并。
- **全新安装可能缺少中文字形。** 目前字体按钮依赖同版本、本机已验证的字体副本，DMG 无法在新机器上直接生成该副本。没有原版基线也无法用助手更新或恢复已修改的文字。请先阅读[备份说明](docs/stage2b.md)。
- 助手没有通过 Apple 公证。字体适配会修改游戏应用内资源，可能影响原厂签名。请自行评估使用第三方修改工具的风险。

## 如何使用

1. 安装依赖 `brew install python@3.13`。下载 Apple Silicon DMG，将助手拖到「应用程序」，再从那里打开。
2. 退出游戏，等 Steam 完成更新。确认备份可用后，在首页点击「安装汉化」。如果提示安装中文字体，请先查看[字体限制](docs/font-experiments.md)。
3. 从 Steam 启动游戏，将游戏语言设为 **日本語**。需要轮抽评分、掉线提醒或启动时检查汉化包时，再配置 [Steam 启动选项](docs/steam-probe.md)。

首页会提示下一步操作。要切回日文，请退出游戏后选择「恢复原版文字」。Steam 验证完整性可能只恢复一部分文件。

## 更多说明

- [助手更新与版本发布](docs/updates.md) · [隐私与安全](docs/decisions.md)
- [汉化匹配规则](docs/stage2.md) · [恢复与故障处理](docs/stage2d.md)
- [开发、测试与路线图](docs/plan.md) · [反馈问题](https://github.com/ohxiaoguang/mtga-zh-helper/issues)

反馈时请提供助手版本、游戏版本和复现步骤。不要上传完整日志、账号、游戏数据库或字体文件。

## 许可

本项目自有代码按 [MIT 许可证](LICENSE) 发布。感谢 [hsjx945](https://github.com/hsjx945/mtga-mac-cn-auto-updater)、[1996Neil](https://github.com/1996Neil/mtga-chinese-updates)、[十七地](https://shiqidi.lenitatis.com/mod) 和 [17Lands](https://www.17lands.com/)。具体参考范围和第三方许可见[参考与致谢](docs/research.md)。
