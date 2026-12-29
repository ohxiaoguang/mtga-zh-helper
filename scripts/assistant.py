"""仅本机的游戏会话与手动牌表工具。网络请求只含公开的轮抽分组参数。"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Lock
import json
import os
from pathlib import Path
import re
import select
import sys
import tempfile
import time
from urllib.parse import urlencode

from .maintenance import LOCAL, GAME, download
from .font_experiment import LOG
from .stage2.inventory import resource_files, paths
from .stage2.merge import readonly
from .stage2.inputs import require

CACHE = LOCAL/"ratings"
FORMATS = ("PremierDraft","QuickDraft","TradDraft","PickTwoDraft")
COLORS = "WUBRG"
RARITY = ["", "基本地","普通","非普通","稀有","秘稀"]
SQL = """SELECT c.GrpId,c.ExpansionCode,c.CollectorNumber,c.Rarity,c.Colors,e.Loc,j.Loc,
 c.Order_MythicToCommon,c.Order_LandLast,c.Order_ColorOrder
 FROM Cards c JOIN Localizations_enUS e ON c.TitleId=e.LocId AND e.Formatted=1
 JOIN Localizations_jaJP j ON c.TitleId=j.LocId AND j.Formatted=1 WHERE c.IsToken=0"""


def config():
    try:
        return json.loads((LOCAL/"settings.json").read_bytes())
    except (OSError,ValueError):
        return {}


def cards():
    path = paths({"files":resource_files(GAME)})["card"]
    with readonly(path) as db:
        return {i:(exp,num,rarity,colors or "",en,ja or en,order,land,color)
                for i,exp,num,rarity,colors,en,ja,order,land,color in db.execute(SQL) if en}


def convert(text, table, chinese):
    # 仅匹配带数量的整行名称，保留标题、数量、系列、收藏编号和换行。
    require(len(text) <= 200000, "牌表过大")
    by_name = {}
    for exp,num,_,_,en,ja,*_ in table.values():
        source,dest = (en,ja) if chinese else (ja,en)
        if not dest or any(ch in dest for ch in "<>\r\n"):
            continue
        for s in ("",f" ({exp}) {num}"):
            by_name.setdefault((source+s).casefold(),set()).add(dest+s)
    def replace(m):
        choices = by_name.get(m[2].casefold(),())
        return m[1]+next(iter(choices)) if len(choices)==1 else m[0]
    return re.sub(r"(?m)^([ \t]*\d+[xX]?[ \t]+)([^\r\n]*?)(?=[ \t]*\r?$)",replace,text)


def numbers(value):
    if isinstance(value,str):
        value=value.split(",")
    if not isinstance(value,list):
        return []
    return [int(str(x).strip()) for x in value[:100] if re.fullmatch(r"\d{1,9}",str(x).strip())]


def unpack(value, depth=0):
    if depth>5:
        return
    if isinstance(value,str):
        try:
            value=json.loads(value)
        except ValueError:
            return
    if isinstance(value,dict):
        yield value
        for key in ("Payload","payload","request","Request","params","data","result","DraftStatus"):
            if key in value:
                yield from unpack(value[key],depth+1)


class Monitor:
    def __init__(self):
        self.picked=[]
        self.fmt="PremierDraft"
        self.down=False
        self.event=""
        self.last=None
        self.partial=""
        self.left_draft=False

    def parse(self,line):
        if re.search(r"ConnectionLost|Disconnected from|ConnectionState changed: Disconnected|Lost connection to",line,re.I):
            if not self.down:
                self.down=True
                return dict(kind="offline")
        if re.search(r"Reconnected|ConnectionState changed: Connected|ConnectionRestored",line,re.I):
            if self.down:
                self.down=False
                return dict(kind="online")
        if re.search("GameRoomStateType_Playing|DraftComplete|Draft_Complete|Event_Resign|DraftStatus.{0,8}Completed",line):
            self.last=None
            return dict(kind="hide")
        # 切回首页不一定结束轮抽。独立解析场景事件，避免被未收完的牌包吞掉。
        if "toSceneName" in line and "fromSceneName" in line and "{" in line:
            try:
                scene=json.JSONDecoder().raw_decode(line[line.index("{"):])[0]
            except (ValueError,RecursionError):
                scene=None
            if isinstance(scene,dict):
                source=scene.get("fromSceneName")
                target=scene.get("toSceneName")
                if isinstance(source,str) and isinstance(target,str) and target:
                    self.partial=""
                    if target=="Draft":
                        self.left_draft=False
                    elif source=="Draft" or self.last is not None:
                        self.left_draft=True
                        self.last=None
                        return dict(kind="hide")
                    return
        match=re.search(r"(PremierDraft|QuickDraft|TradDraft|PickTwoDraft|BotDraft)_[A-Za-z0-9_]+",line)
        if match and match[0]!=self.event:
            self.event=match[0]
            self.fmt="QuickDraft" if match[1]=="BotDraft" else match[1]
            self.picked=[]
            self.last=None
        # 离开后忽略后台牌包，保留已抓牌和断线检测；没有场景事件的旧日志仍可正常使用。
        if self.left_draft:
            return
        if "{" not in line and not self.partial:
            return
        raw=self.partial+line.strip() if self.partial else line[line.index("{"):]
        if len(raw)>1000000:
            self.partial=""
            return
        try:
            value=json.JSONDecoder().raw_decode(raw)[0]
        except (ValueError,RecursionError):
            self.partial=raw if not raw.endswith("}") and ("Draft" in raw or raw=="{") else ""
            return
        self.partial=""
        for obj in unpack(value):
            for key in ("PickGrpId","GrpId","GrpIds","PickGrpIds"):
                if key in obj and ("DraftPick" in line or "PickGrp" in key):
                    self.picked.extend(numbers(obj[key] if isinstance(obj[key],list) else [obj[key]]))
                    break
            ids=numbers(obj.get("DraftPack") or obj.get("PackCards") or obj.get("DraftPackCards"))
            if not ids:
                continue
            pack=obj.get("PackNumber",obj.get("SelfPack",1))
            pick=obj.get("PickNumber",obj.get("SelfPick",1))
            if not all(re.fullmatch("[0-9]{1,2}",str(v)) for v in (pack,pick)):
                continue
            if "PickedCards" in obj:
                self.picked=numbers(obj["PickedCards"])
            elif int(pack)==1 and int(pick)==1:
                self.picked=[]
            data=dict(kind="pack",ids=ids,pack=pack,pick=pick,picked=self.picked[:],fmt=self.fmt)
            if data!=self.last:
                self.last=data
                return data


def color_pair(picks,table):
    counts=Counter()
    for i in picks:
        if i in table:
            for value in table[i][3].split(","):
                if value in ("1","2","3","4","5"):
                    counts[COLORS[int(value)-1]]+=1
    top=counts.most_common(2)
    if len(top)<2 or top[1][1]<2:
        return ""
    return "".join(c for c in COLORS if c in dict(top))


def ratings(exp,fmt,group="all",colors=""):
    require(re.fullmatch("[A-Z0-9]{2,6}",exp) and fmt in FORMATS and
            group in ("all","top","middle","bottom") and re.fullmatch("[WUBRG]{0,2}",colors),
            "轮抽分组无效")
    CACHE.mkdir(mode=0o700,exist_ok=True)
    file=CACHE/f"{exp}-{fmt}-{group}-{colors}.json"
    query=dict(expansion=exp,event_type=fmt,time_period="ALL_TIME")
    if group!="all":
        query["user_group"]=group
    if colors:
        query["colors"]=colors
    stale=False
    if not file.exists() or time.time()-file.stat().st_mtime>86400:
        try:
            with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
                temp=Path(tmp)/"data"
                download("https://www.17lands.com/api/card_data?"+urlencode(query),temp,16000000,8)
                data=json.loads(temp.read_bytes())
                rows=data["data"] if isinstance(data,dict) else data
                require(isinstance(rows,list) and rows and all(isinstance(r,dict) and "name" in r for r in rows),
                        "暂无该组数据")
                temp.replace(file)
        except Exception:
            if not file.is_file():
                return {},True
            stale=True
    data=json.loads(file.read_bytes())
    rows=data["data"] if isinstance(data,dict) else data
    return {r["name"]:r for r in rows},stale


def metric(row,limit):
    n=row.get("ever_drawn_game_count") or 0
    wr=row.get("ever_drawn_win_rate")
    if n<limit or wr is None:
        return None
    return (wr,row.get("drawn_improvement_win_rate"),row.get("avg_pick"),n)


def rank(score, paired, advanced):
    """本地排序。只对样本达标的牌使用胜率、色组及抓位信息。"""
    if not score:
        return -1
    wr, iwd, ata, n = score
    if not advanced:
        return wr
    if paired:
        wr = .7 * wr + .3 * paired[0]
    return wr + .15 * (iwd or 0) + .001 * (7 - min(14, ata)) if ata else wr + .15 * (iwd or 0)


def arena_slots(ids, table):
    """用客户端排序字段估计牌位。重复牌按出现次数保留，缺牌时整包退回列表。"""
    if len(ids) > 16 or any(i not in table for i in ids):
        return {}
    keys = []
    for i in ids:
        fields = table[i][6:9]
        if len(fields) != 3 or not all(type(v) is int for v in fields):
            return {}
        keys.append((*fields, i))
    return {index:slot for slot,index in enumerate(sorted(range(len(ids)),key=keys.__getitem__))}


def render(event,table,prefs,with_scores):
    found=[table[i] for i in event["ids"] if i in table]
    if not found:
        return dict(kind="hide")
    exp=Counter(card[0] for card in found).most_common(1)[0][0]
    fmt=event["fmt"]
    if fmt=="QuickDraft" and prefs.get("premier",False):
        fmt="PremierDraft"
    group=prefs.get("group","all")
    color=prefs.get("colors","auto")
    if color=="auto":
        color=color_pair(event["picked"],table)
    advanced=prefs.get("advanced",True)
    limit=prefs.get("sample",200)
    overall,pair={},{}
    title=f"{exp} · 第 {event['pack']} 包 / 第 {event['pick']} 手"
    footer=fmt+" · "+group
    if with_scores:
        overall,stale=ratings(exp,fmt,group)
        if advanced and color:
            pair,old=ratings(exp,fmt,"all",color)
            footer+=f" · {color} 全体"
            stale=stale or old
        if stale:
            footer+=" · 离线缓存或样本不可用"
        footer+=" · 17Lands"
    elif prefs.get("ratings",True):
        footer+=" · 正在查询"
    notes=prefs.get("memo",{}) if prefs.get("notes") else {}
    rows=[]
    slots = arena_slots(event["ids"],table)
    for index,(code,num,rarity,_,en,ja,*_) in enumerate(found):
        score=metric(overall.get(en,{}),limit)
        paired=metric(pair.get(en,{}),limit)
        label=""
        if prefs.get("details",True):
            label=f"{code} {num} "+(RARITY[rarity] if rarity in range(6) else "")
        if notes.get(ja):
            label+=" · "+str(notes[ja])[:45]
        stats="—"
        if score:
            wr,iwd,ata,n=score
            stats=f"{wr:.1%}"
            if advanced:
                stats+=f"  {iwd:+.1%}" if iwd is not None else "  —"
                stats+=f"  {ata:.1f}" if ata is not None else "  —"
                if color:
                    stats+=f"  {paired[0]:.1%}" if paired else "  —"
        rows.append(dict(name=ja,detail=label,slot=slots.get(index),packIndex=index if len(found)==len(event["ids"]) else None,
                         pairWinRate=paired[0] if score and paired else None,
                         improvement=score[1] if score else None,averagePick=score[2] if score else None,
                         winRate=score[0] if score else None,stats=stats if prefs.get("ratings",True) else "",
                         score=rank(score,paired,advanced)))
    rows.sort(key=lambda r:r["score"],reverse=True)
    legend=("上手胜率    上手提升    平均抓位"+("    "+color+"胜率" if color else "")) if advanced else "上手胜率"
    return dict(kind="pack",title=title,footer=footer,rows=rows,advanced=advanced,pair=color if advanced and color else None,
                legend=legend if prefs.get("ratings",True) else "")


def lines(file):
    # 目录事件处理首次创建和轮转，文件事件处理新增内容。无轮询计时器。
    with closing(select.kqueue()) as queue:
        handles=[]
        stream=None
        def watch(fd):
            queue.control([select.kevent(fd,filter=select.KQ_FILTER_VNODE,
                flags=select.KQ_EV_ADD|select.KQ_EV_CLEAR,
                fflags=select.KQ_NOTE_WRITE|select.KQ_NOTE_RENAME|select.KQ_NOTE_DELETE|select.KQ_NOTE_EXTEND)],0)
        try:
            handles.append(os.open(file.parent,os.O_RDONLY))
            watch(handles[0])
            buf=b""
            while True:
                if file.exists():
                    info=file.stat()
                    if stream is None or not os.path.samestat(os.fstat(stream.fileno()),info):
                        if stream:
                            stream.close()
                        stream=file.open("rb")
                        watch(stream.fileno())
                        if info.st_mtime < float(sys.argv[2]):
                            stream.seek(0,2)
                        buf=b""
                        yield None
                    if info.st_size<stream.tell():
                        stream.seek(0)
                        buf=b""
                        yield None
                    while chunk:=stream.read(65536):
                        parts=(buf+chunk).split(b"\n")
                        buf=parts.pop()
                        if len(buf)>1000000:
                            buf=b""
                        for part in parts:
                            yield part.decode(errors="replace")
                queue.control(None,8,None)
        finally:
            if stream:
                stream.close()
            for fd in handles:
                os.close(fd)


def session():
    prefs=config()
    table=cards()
    monitor=Monitor()
    sequence=0
    write_lock=Lock()
    def send(event, token=None):
        with write_lock:
            if token is None or sequence==token:
                print(json.dumps(event,ensure_ascii=False),flush=True)
    def enriched(event,token):
        if token==sequence:
            send(render(event,table,prefs,True), token)
    pool=ThreadPoolExecutor(max_workers=1)
    for line in lines(LOG):
        if line is None:
            sequence+=1
            monitor=Monitor()
            send(dict(kind="hide"))
            continue
        try:
            event=monitor.parse(line)
        except (ValueError,TypeError,RecursionError):
            monitor.partial=""
            continue
        if not event:
            continue
        if event["kind"] in ("offline","online"):
            if prefs.get("disconnect",True):
                send(event)
        elif event["kind"]=="hide":
            sequence+=1
            send(event)
        elif prefs.get("ratings",True) or prefs.get("details",True) or prefs.get("notes",False):
            sequence+=1
            send(render(event,table,prefs,False))
            if prefs.get("ratings",True):
                pool.submit(enriched,event,sequence)


if __name__=="__main__":
    os.umask(0o077)
    if sys.argv[1]=="session":
        session()
    elif sys.argv[1] in ("zh","en"):
        sys.stdout.write(convert(sys.stdin.read(200001),cards(),sys.argv[1]=="zh"))
