"""逐键比对两端英文，再检查候选译文。未通过的行保持 Mac 原值。"""
import re
import unicodedata
from dataclasses import dataclass

ARENA = '<sprite="SpriteSheet_MiscIcons" name="arena_a">'
DISPLAY = re.compile(r"</?(?:i|b|nobr)>|<indent=4%>|</indent>")
TAGS = re.compile(r"<[^<>\n]+>")
BRACES = re.compile(r"\{[^{}\n]+\}")
CONTROL = re.compile(r"\{[^{}\n]+\}|<[^<>\n]+>|CARDNAME|\[[A-Z0-9_+/-]+\]|"
                     r"%(?:[0-9]+\$)?[dsif]|\\[nr]")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
KANA = re.compile(r"[\u3040-\u30ff\uff66-\uff9f]")

REASONS = {
    "changed": "写入中文", "same": "原值相同，未写入",
    "missing": "包中无同键日语行", "no_source": "英文缺失或为空",
    "different": "英文不一致", "bundle": "界面 Bundle 不同",
    "empty": "译文为空", "invalid": "占位或异常译文",
    "non_zh": "英文照抄、无汉字或含假名", "complex": "嵌套或异常花括号",
    "controls": "图标、标签或占位符不一致",
}
MATCHES = {"exact": "完全一致", "format": "展示标签或空白等价", "arena": "竞技场图标等价",
           "different": "不一致", "no_source": "英文缺失或为空", "missing": "包中无同键日语行"}


@dataclass(frozen=True)
class Decision:
    match: str
    reason: str
    value: str | None = None


def plain(text):
    # 只对已知且正确嵌套的展示标签做比较归一化。保留单词边界及换行。
    stack = []
    for item in DISPLAY.findall(text):
        if item.startswith("</"):
            if not stack or stack.pop() != item[2:-1]:
                return None
        else:
            stack.append(item[1:-1].split("=")[0])
    if stack:
        return None
    text = DISPLAY.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(re.sub(r"[ \t]+", " ", line.strip(" \t")) for line in text.split("\n"))


def english_match(mac, win, card):
    if not mac or not win or not mac.strip() or not win.strip():
        return "no_source"
    if mac == win:
        return "exact"
    if card:
        a, b = plain(mac), plain(win)
        if a and a == b:
            return "format"
        if a and b and a.startswith(ARENA) and b.startswith("A-") and a[len(ARENA):] == b[2:]:
            return "arena"
    return "different"


def difference_hint(mac, win):
    """只对未通过的行分组，绝不以弱化后的比较结果放行。"""
    def visible(text):
        return " ".join(TAGS.sub("", text.replace(ARENA, "A-")).split())

    def fold(text):
        text = re.sub("[‘’ʻ]", "'", text)
        return "".join(c for c in unicodedata.normalize("NFD", text)
                       if not unicodedata.combining(c))

    a, b = visible(mac), visible(win)
    if a == b:
        return "markup"
    return "accent_quote" if fold(a) == fold(b) else "other"


def decide(mac, old, win, zh, card, same_bundle=True):
    kind = english_match(mac, win, card)
    if kind in ("different", "no_source"):
        return Decision(kind, kind)
    if not same_bundle:
        return Decision(kind, "bundle")
    if not zh or not zh.strip():
        return Decision(kind, "empty")
    if zh.lstrip().startswith("#") or "\0" in zh or "\ufffd" in zh:
        return Decision(kind, "invalid")
    visible = BRACES.sub("", TAGS.sub("", zh))
    if zh == win or not HAN.search(visible) or KANA.search(visible):
        return Decision(kind, "non_zh")
    if kind == "arena":
        if not zh.startswith("A-"):
            return Decision(kind, "controls")
        zh = ARENA + zh[2:]
    # 暂不猜测复数分支。简单参数、法术力、图标、链接等必须按顺序一致。
    for text in (mac, zh):
        residue = BRACES.sub("", text)
        if "{" in residue or "}" in residue:
            return Decision(kind, "complex")
    source = DISPLAY.sub("", mac) if kind in ("format", "arena") else mac
    if CONTROL.findall(source) != CONTROL.findall(zh):
        return Decision(kind, "controls")
    return Decision(kind, "same" if old == zh else "changed", zh)
