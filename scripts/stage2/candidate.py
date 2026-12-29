"""阶段 2A 候选的版本、哈希与逐行差异复核。"""
import json

from .inputs import require
from .inventory import paths
from .merge import readonly, verify
from .storage import fingerprint, regular


def candidates(run, version):
    regular(run / "summary.json")
    info = json.loads((run / "summary.json").read_bytes())
    require(info["originals_unchanged"] is True and all(
        info[k] == version[k] for k in ("build", "version")), "候选库版本不匹配")
    sources = {}
    for k, path in paths(version).items():
        data = info[k]
        require(data["input_sha256"] == version["files"][k]["sha256"]
                and data["filename"] == path.name and data["integrity_check"] == "ok",
                f"候选库基线不一致：{k}")
        sources[k] = run / path.name
        require(not any(run.glob(path.name + "-*")), f"候选库存在 SQLite 旁文件：{k}")
        require(fingerprint(sources[k]) == data["output_sha256"], f"候选库摘要不符：{k}")
    return sources, info


def expected_updates(run, layer):
    # 只接受阶段 2A 实际计划写入的行，后续仍独立逐表比较副本。
    updates = {}
    regular(run / "rows.jsonl")
    with (run / "rows.jsonl").open(encoding="utf-8") as rows:
        for line in rows:
            row = json.loads(line)
            if row["layer"] != layer or row["reason"] != "changed":
                continue
            key = tuple(row["key"])
            require(key not in updates and isinstance(row["after"], str) and row["after"].strip(),
                    "变更键重复或译文异常")
            updates[key] = row["after"]
    return updates


def verify_candidate(run, k, baseline, staged):
    updates = expected_updates(run, k)
    require(k != "card" or all(len(key) == 2 and key[1] == 1 for key in updates),
            "当前候选只允许卡牌 F1 变更")
    with readonly(baseline) as mac, readonly(staged) as translated:
        verify(mac, translated, k, updates)
    return len(updates)
