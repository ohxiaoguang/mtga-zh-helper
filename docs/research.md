# 参考项目与致谢

以下是设计参考、数据来源和实际使用的依赖。参考项目的作者没有为本项目提供兼容性保证。

## 设计参考

- [hsjx945/mtga-mac-cn-auto-updater](https://github.com/hsjx945/mtga-mac-cn-auto-updater/tree/f5f1a3dcf469e25424d159cdfe5fb72aae2f21d6) 提供了从十七地清单取得数据、离线合并日语槽、增量读取游戏日志和用非激活面板显示轮抽信息的思路。参考快照未见明确源码许可。本项目没有将其安装脚本或程序打入 DMG。
- [1996Neil/mtga-chinese-updates](https://github.com/1996Neil/mtga-chinese-updates/tree/a2922de392bd8daf48b7283888ed476abee792c6) 的版本匹配、输入输出指纹、互斥锁、回滚和格式校验设计启发了本项目。其源码使用 MIT 许可，版权归 1996Neil。见[原许可](https://github.com/1996Neil/mtga-chinese-updates/blob/a2922de392bd8daf48b7283888ed476abee792c6/LICENSE)。
- 旧版社区 Mac 手动补丁用于比较字体映射、静态图集和动态回退，未分发其文件。字体加载机制参考 [Unity TextCore](https://github.com/Unity-Technologies/UnityCsReference/tree/6000.3/Modules/TextCoreTextEngine)。

- [17-buddy](https://github.com/ratek-20/17-buddy) 和 [MTGA WinRateOverlay](https://github.com/HaderaAine/MTGA_WinRateOverlayFrom17Lands) 提供按窗口尺寸布置标签和区分轮抽布局的思路。本项目使用 Swift 原生窗口和本机卡牌库排序字段独立实现。

## 数据与组件

- [十七地](https://shiqidi.lenitatis.com/mod) 提供社区中文翻译。助手读取其[版本清单](https://package.lenitatis.com/version.json)，只取所需的两份数据，不运行 Windows MOD。感谢翻译、校对及维护者。
- [17Lands](https://www.17lands.com/) 提供轮抽统计。排序逻辑由本项目实现。
- [Sparkle](https://github.com/sparkle-project/Sparkle) 提供 macOS 应用更新。随包提供其许可证与第三方声明。
- [UnityPy](https://github.com/K0lb3/UnityPy) 用于在本机解析、生成及复验 Unity 字体配置。发行包使用 [python-build-standalone](https://github.com/astral-sh/python-build-standalone) 提供的 CPython 3.13.18，随包保留运行库许可。仅使用 UnityPy 的资源解析能力，不包含音频解码后端。
- 游戏、图标、文本、字体和数据的权利属于各自权利人。项目代码的许可不包含这些第三方材料。
