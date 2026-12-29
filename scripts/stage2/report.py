"""从已验证的统计快照生成可重现的中文报告，不包含游戏原文。"""
from .match import MATCHES, REASONS


def render(info):
    card, ui = info["card"], info["ui"]
    groups = card["groups"]
    ui_all = ui["groups"]["all"]
    business = card["cards"]
    lines = [
        "# mtga-zh-helper · 轻量汉化副本验证",
        "",
        f"生成于 {info['created']}。MTGA {info['version']}，Steam build {info['build']}。",
        f"十七地 ZIP 共 {info['archive_bytes']:,} 字节，与版本接口 SHA-256 一致。",
        f"\n`{info['archive_sha256']}`",
        "",
        "**仅对新建副本写入。** 两份 Mac 原文件在运行前后均与本地资源清单一致，"
        "文件身份、修改时间和游戏版本未变。未安装，未在游戏中验证显示。",
        "",
        "## 覆盖率",
        "",
        "可用率 =（实际写入 + 已相同）/ Mac 目标行数。写入率只计发生变化的行。"
        "“可用”表示通过本次规则，不能代替语义、字体或搜索实测。",
        "",
        "| Mac 范围 | 行数 | 包内同键 | 实际写入 | 已相同 | 跳过 | 可用率 | 写入率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    scopes = [("卡牌日语槽合计", groups["all"])]
    scopes.extend((k, groups[k]) for k in sorted(groups) if k.startswith("F"))
    scopes.extend([("其中 F1 卡名", groups["title"]), ("其中 F1 异能文本", groups["ability"]),
                   ("界面 Loc", ui_all)])
    for title, group in scopes:
        reason = group["reason"]
        total = sum(reason.values())
        same, changed = reason.get("same", 0), reason.get("changed", 0)
        used = changed + same
        matched = total - reason.get("missing", 0)
        lines.append(f"| {title} | {total:,} | {matched:,} | {changed:,} | {same:,} | "
                     f"{total-used:,} | {used/total:.2%} | {changed/total:.2%} |")
    lines += [
        "",
        "F 指 Formatted。卡名与异能分别取 Cards.TitleId、Abilities.TextId 指向的去重 F1 行，"
        "两组可重叠，不能相加。包中缺少的格式不从 F1 推导。全表覆盖率不代表屏幕可见比例。",
        "",
        "## 匹配与差异",
        "",
        f"包内卡牌日语行 {card['package']:,}，仅包内 {card['package_only']:,}。"
        f"界面行 {ui['package']:,}，仅包内 {ui['package_only']:,}。包独有行均未新增。",
    ]
    for field, labels, heading in [("match", MATCHES, "英文匹配结果"), ("reason", REASONS, "最终处理结果")]:
        lines.extend(["", f"| {heading} | 卡牌 F1 | 界面 |", "|---|---:|---:|"])
        for key, label in labels.items():
            lines.append(f"| {label} | {groups['F1'][field].get(key,0):,} | {ui_all[field].get(key,0):,} |")
    hints = card["difference_hints"]
    lines += [
        "",
        "每张表按第一项命中原因互斥计数。英文相同时仍需核对中文候选。"
        "卡牌只对指定的展示标签、行内空白和竞技场前缀做等价判断，"
        "将匹配的 A- 前缀还原为原始 arena_a 图标。英文中的数字、大小写及换行边界不忽略。"
        "译文须含可见汉字且无假名，控制标记须一致，复杂嵌套保留原值。"
        "译文可能缺少英文的斜体和缩进等样式。",
        "",
        f"卡牌英文不一致中，{hints.get('accent_quote',0):,} 行经宽松的重音或引号归一化后相同，"
        f"{hints.get('markup',0):,} 行经更宽松的标签或空白处理后相同，"
        f"其余 {hints.get('other',0):,} 行。仅作诊断，全部跳过。",
        "",
        "## 结构和数据验证",
        "",
        f"Mac 卡库 {len(card['verified_rows'])} 表，包内 {len(card['package_tables'])} 表。"
        "下列 Mac 独有表全部保留并逐行核对。",
        "",
        "、".join(f"`{name}`" for name in card["mac_only_tables"]),
        "",
        f"Cards 行数分别为 {business['mac']:,} 和 {business['package']:,}。"
        f"仅 Mac 的 GrpId 数量 {len(business['mac_only'])}，仅包内 {len(business['package_only'])}。"
        f"共用 GrpId 中 TitleId 或 ExpansionCode 不同的有 {business['title_or_set_changed']} 行。"
        "未将包内 Cards 数据写入 Mac 副本。",
        "",
        "原始快照、包内两库和输出均通过 SQLite integrity_check。"
        "对照建表与索引定义、rowid、所有字段值及类型，仅允许预定键上的 "
        "Localizations_jaJP.Loc 和 Loc.jaJP 变化。无计划外差异。",
        "",
        "| 库 | 校验表数 | 逐行校验数 |",
        "|---|---:|---:|",
    ]
    for label, db in (("卡牌", card), ("界面", ui)):
        verified = db["verified_rows"]
        lines.append(f"| {label} | {len(verified)} | {sum(verified.values()):,} |")
    for label, db in (("卡牌", card), ("界面", ui)):
        lines.extend(["", f"### {label} SHA-256", "", f"- 原文件 `{db['input_sha256']}`",
                      f"- 包内库 `{db['source_sha256']}`", f"- 新副本 `{db['output_sha256']}`"])
    lines.extend(["", "## 本地明细", "",
                  "- summary.json 为机器可读统计，含逐表行数和业务键差异。",
                  "- rows.jsonl 每个 Mac 目标键一行，写入行附前后值。",
                  "- review.jsonl 列出待复核的同键跳过项、界面缺键、F1 缺键及包独有键。"
                  "其他格式批量缺失只在 rows.jsonl 列出。",
                  "- 所有副本与逐条明细仅供本地分析，不要直接安装或提交到 Git。", ""])
    return "\n".join(lines)
