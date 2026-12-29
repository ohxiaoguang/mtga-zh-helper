# 隐私和本机数据

助手默认将设置、轮抽缓存和维护记录保存在 `~/Library/Application Support/mtga-zh-helper`。若已有开发版的 `~/Code/mtga-zh-helper/.local/launcher.lock`，则复用该目录以共享维护锁与原版基线。使用期间不要移动它。

- 检查或安装汉化包会访问十七地清单及其下载地址。助手自身更新访问 GitHub Releases。
- 开启轮抽评分时会查询 17Lands，参数包含系列、赛制、分段或色组等。网络服务可看到常规连接信息。
- 游戏辅助在本机读取 Player.log。牌表转换只在用户操作时使用剪贴板。请勿把完整日志、牌表、个人配置或游戏资源附到公开问题中。
- 启动器随游戏会话工作。助手不安装后台服务，不要求关闭 SIP 或 Gatekeeper，不会自动重签游戏。
