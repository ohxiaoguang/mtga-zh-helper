# mtga-zh-helper

为 Apple Silicon Mac 上的 Steam 版《万智牌竞技场》提供简体中文界面、卡牌翻译和可选的轮抽辅助。非官方项目，与 Wizards of the Coast、Steam 和数据提供方无隶属关系。

[下载最新版](https://github.com/ohxiaoguang/mtga-zh-helper/releases/latest) · [安装与常见问题](docs/local-app.md) · [兼容性](docs/preflight.md) · [参考与致谢](docs/research.md)

## 一键安装

适用于 Apple Silicon、macOS 13 以上和 Steam 版 MTGA。**已内置 Python 和 UnityPy，无需安装 Homebrew 或配置开发环境。**

1. [下载最新版 DMG](https://github.com/ohxiaoguang/mtga-zh-helper/releases/latest)，把助手拖到「应用程序」，从那里打开。
2. 等 Steam 和游戏资源下载完成，退出游戏。在首页确认自动识别的游戏路径。可点击「重新扫描」或「更换目录」，选择包含 MTGA.app 的游戏文件夹。
3. 点击「安装汉化」并确认。助手会备份原版、下载并校验十七地翻译，在本机生成中文字体配置，安装并复核。
4. 从 Steam 启动游戏，将语言设为 **日本語**。仅使用翻译无需修改 Steam 启动选项。需要轮抽、掉线提醒或启动时检查汉化包时，再配置[游戏辅助](docs/steam-probe.md)。

轮抽评分显示在卡牌下沿，随窗口或全屏高度缩放。可选上手胜率、上手提升或平均抓位。按住 Option 展开详情，按住 Shift 暂时隐藏覆盖层。首次使用建议在「设置 → 辅助功能 → 轮抽覆盖层」打开卡名，核对顺序。默认使用八列，可手动选择五列或试用布局自动检测。[查看校准与列表切换说明](docs/local-app.md#轮抽覆盖层)。

## 兼容性和恢复

- 当前字体配置已验证客户端 **2026.66.20 / Steam Build 27298173**。未知版本、字体资源不匹配或 Steam 正在更新时会停止操作。
- 首页「恢复原版」可还原文字和字体。安装成功后默认只保留当前版本的无损压缩备份。在「设置 → 安装详情 → 原版备份」查看大小或[清理旧备份](docs/stage2b.md)。Steam 验证完整性可能只恢复部分文件。
- 需要联网下载翻译。DMG 不包含游戏资源、翻译数据或系统字体。助手未经 Apple 公证，修改游戏内部字体资源可能影响游戏原厂签名。请自行评估使用第三方修改工具的风险。

## 更多说明

- [助手更新与版本发布](docs/updates.md) · [隐私与安全](docs/decisions.md)
- [汉化匹配规则](docs/stage2.md) · [恢复与故障处理](docs/stage2d.md)
- [开发、测试与路线图](docs/plan.md) · [反馈问题](https://github.com/ohxiaoguang/mtga-zh-helper/issues)

反馈时请提供助手版本、游戏版本和复现步骤。不要上传完整日志、账号、游戏数据库或字体文件。

## 许可

本项目自有代码按 [MIT 许可证](LICENSE) 发布。感谢 [hsjx945](https://github.com/hsjx945/mtga-mac-cn-auto-updater)、[1996Neil](https://github.com/1996Neil/mtga-chinese-updates)、[十七地](https://shiqidi.lenitatis.com/mod) 和 [17Lands](https://www.17lands.com/)。具体参考范围和第三方许可见[参考与致谢](docs/research.md)。
