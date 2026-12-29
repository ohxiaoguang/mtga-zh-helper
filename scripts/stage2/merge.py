"""只从快照生成全新的候选库，逐表验证精确的预期变更集。"""
import json
import shutil
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from itertools import zip_longest

from .inputs import digest, require
from .match import Decision, decide, difference_hint

SCHEMA = "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name"
TARGET = {"card": ("Localizations_jaJP", "Loc", ("LocId", "Formatted")),
          "ui": ("Loc", "jaJP", ("Key",))}


@contextmanager
def readonly(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        yield db


def check(db, layer):
    schema = db.execute(SCHEMA).fetchall()
    require(all(t in ("table", "index") and not (sql or "").upper().startswith("CREATE VIRTUAL")
                for t, _, _, sql in schema), "出现非预期视图、触发器或虚表")
    tables = sorted(name for t, name, _, _ in schema if t == "table")
    target, value, keys = TARGET[layer]
    for table in ([target, "Localizations_enUS"] if layer == "card" else [target]):
        require(table in tables, f"表缺失：{table}")
        info = list(db.execute(f'PRAGMA table_info("{table}")'))
        pk = tuple(r[1] for r in sorted(info, key=lambda r: r[5]) if r[5])
        required = {value} if layer == "card" else {value, "enUS", "Bundle"}
        require(pk == keys and required <= {r[1] for r in info}, f"键或字段不符合预期：{table}")
    result = list(db.execute("PRAGMA integrity_check"))
    require(result == [("ok",)], f"SQLite 完整性检查失败：{result[:5]}")
    return tables


def rows(db, layer):
    if layer == "card":
        query = """SELECT j.LocId,j.Formatted,e.Loc,j.Loc FROM Localizations_jaJP j
                   LEFT JOIN Localizations_enUS e USING (LocId,Formatted)
                   ORDER BY j.LocId,j.Formatted"""
        for loc_id, fmt, en, val in db.execute(query):
            require(type(loc_id) is int and type(fmt) is int, "卡牌键类型异常")
            yield (loc_id, fmt), (en, val, None)
    else:
        for key, en, val, bundle in db.execute("SELECT Key,enUS,jaJP,Bundle FROM Loc ORDER BY Key"):
            require(isinstance(key, str), "界面键类型异常")
            yield (key,), (en, val, bundle)


def counts():
    return {"match": Counter(), "reason": Counter()}


def analyze(mac, win, layer, details, review):
    card = layer == "card"
    roles = {}
    if card:
        for name, query in [("title", "SELECT DISTINCT TitleId FROM Cards WHERE TitleId>0"),
                            ("ability", "SELECT DISTINCT TextId FROM Abilities WHERE TextId>0")]:
            roles[name] = {r[0] for r in mac.execute(query)}
    candidates = dict(rows(win, layer))
    summary = {"package": len(candidates), "difference_hints": Counter()}
    if card:
        # 业务表只作版本差异诊断，不用这些 ID 决定译文是否可用。
        query = "SELECT GrpId,TitleId,ExpansionCode FROM Cards"
        local, remote = [{gid: (title, code) for gid, title, code in db.execute(query)}
                         for db in (mac, win)]
        summary["cards"] = {
            "mac": len(local), "package": len(remote),
            "mac_only": sorted(local.keys() - remote.keys()),
            "package_only": sorted(remote.keys() - local.keys()),
            "title_or_set_changed": sum(local[k] != remote[k] for k in local.keys() & remote.keys()),
        }
    stats = defaultdict(counts)
    updates = {}
    for key, (en, old, bundle) in rows(mac, layer):
        incoming = candidates.pop(key, None)
        if incoming is None:
            decision = Decision("missing", "missing")
        else:
            original, zh, group = incoming
            decision = decide(en, old, original, zh, card, bundle == group)
        groups = ["all"]
        if card:
            groups.append(f"F{key[1]}")
            if key[1] == 1:
                groups.extend(name for name, ids in roles.items() if key[0] in ids)
        for group in groups:
            stats[group]["match"][decision.match] += 1
            stats[group]["reason"][decision.reason] += 1
        item = {"layer": layer, "key": key, "match": decision.match, "reason": decision.reason}
        if decision.reason == "different":
            item["hint"] = difference_hint(en, original)
            summary["difference_hints"][item["hint"]] += 1
        if decision.reason == "changed":
            updates[key] = decision.value
            item.update(before=old, after=decision.value)
        elif decision.reason != "same" and (incoming or not card or key[1] == 1):
            item.update(mac_en=en, mac_ja=old)
            if incoming:
                item.update(package_en=original, package_zh=zh)
            review.write(json.dumps(item, ensure_ascii=False) + "\n")
        details.write(json.dumps(item, ensure_ascii=False) + "\n")
    for key in candidates:
        review.write(json.dumps({"layer": layer, "key": key, "reason": "package_only"},
                                ensure_ascii=False) + "\n")
    summary.update(package_only=len(candidates), groups=dict(stats))
    return updates, summary


def apply(snapshot, output, layer, updates):
    # 排他创建，无现有目标覆盖路径，写权限只用于新的 Mac 副本。
    with snapshot.open("rb") as src, output.open("xb") as dst:
        shutil.copyfileobj(src, dst, 1024**2)
    table, col, keys = TARGET[layer]
    where = " AND ".join(f'"{k}"=?' for k in keys)
    with closing(sqlite3.connect(output)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        with db:
            db.executemany(f'UPDATE "{table}" SET "{col}"=? WHERE {where}',
                           ((v, *k) for k, v in updates.items()))
            require(db.total_changes == len(updates), "实际写入行数与计划不符")


def verify(before, after, layer, updates):
    tables = check(after, layer)
    require(list(before.execute(SCHEMA)) == list(after.execute(SCHEMA)), "结构或索引变化")
    for pragma in ("user_version", "application_id", "encoding"):
        require(before.execute("PRAGMA " + pragma).fetchone() ==
                after.execute("PRAGMA " + pragma).fetchone(), f"数据库属性变化：{pragma}")
    target, field, keys = TARGET[layer]
    checked = {}
    seen = set()
    for table in tables:
        # 当前 Mac 库全部是 rowid 表。含 rowid 对照可发现插删与非目标行漂移。
        quoted = '"' + table.replace('"', '""') + '"'
        query = f"SELECT rowid,* FROM {quoted} ORDER BY rowid"
        a, b = before.execute(query), after.execute(query)
        if table == target:
            cols = [c[0] for c in a.description]
            indices = [cols.index(k) for k in keys]
            value = cols.index(field)
        n = 0
        for left, right in zip_longest(a, b):
            n += 1
            require(left is not None and right is not None, f"{table} 行数变化")
            if table == target:
                key = tuple(left[i] for i in indices)
                if key in updates:
                    require(left[value] != updates[key], "计划含无效更新")
                    left = left[:value] + (updates[key],) + left[value+1:]
                    seen.add(key)
            if left != right or not all(type(x) is type(y) for x, y in zip(left, right)):
                raise ValueError(f"{table} 出现计划外差异，rowid={left[0]}")
        checked[table] = n
    require(seen == updates.keys(), "实际变更键集合不符")
    return checked


def merge(snapshot, source, output, layer, details, review):
    with readonly(snapshot) as mac, readonly(source) as win:
        tables, provided = check(mac, layer), check(win, layer)
        updates, summary = analyze(mac, win, layer, details, review)
        apply(snapshot, output, layer, updates)
        with readonly(output) as after:
            verified = verify(mac, after, layer, updates)
        summary.update(verified_rows=verified, mac_only_tables=sorted(set(tables)-set(provided)),
                       package_tables=provided, input_sha256=digest(snapshot),
                       source_sha256=digest(source), output_sha256=digest(output),
                       filename=output.name, integrity_check="ok")
        return summary
