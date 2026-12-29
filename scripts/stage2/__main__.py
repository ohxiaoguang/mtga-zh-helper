"""mtga-zh-helper 离线副本分析。未提供安装、原地更新或启动游戏功能。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import tempfile

from .inputs import ROOT, digest, extract, fetch, identity, metadata, originals, require
from .merge import merge
from .report import render


def run(game):
    package = ROOT / "package.zip"
    sha, _ = metadata(ROOT / "version.json")
    info = identity(game)
    inputs = originals(game)
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=ROOT))
    print("工作目录", run_dir, flush=True)
    info.update(archive_sha256=sha, archive_bytes=package.stat().st_size,
                created=datetime.now().astimezone().isoformat(timespec="seconds"))
    with (tempfile.TemporaryDirectory(dir=run_dir) as folders,
          (run_dir / "rows.jsonl").open("x", encoding="utf-8") as details,
          (run_dir / "review.jsonl").open("x", encoding="utf-8") as review):
        folder = Path(folders)
        translations = extract(package, sha, folder)
        for layer, (path, expected, _, _) in inputs.items():
            snapshot = folder / path.name
            shutil.copyfile(path, snapshot)
            require(digest(snapshot) == expected, "快照与原文件不同")
            output = run_dir / path.name
            info[layer] = merge(snapshot, translations[layer], output, layer, details, review)
            print(layer, info[layer]["groups"]["all"], flush=True)
    require(originals(game) == inputs and identity(game) == {k: info[k] for k in ("version", "build")},
            "源文件或游戏版本发生变化，结果无效")
    info["originals_unchanged"] = True
    (run_dir / "report.md").write_text(render(info), encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n")
    print("验证通过", run_dir / "summary.json")
    return run_dir


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="Steam 安装目录，需先退出游戏")
    parser.add_argument("--fetch", action="store_true", help="从十七地更新本地缓存，否则完全离线")
    args = parser.parse_args()
    os.umask(0o077)
    game = args.game.resolve(strict=True)
    require(ROOT.resolve() == ROOT and not ROOT.is_relative_to(game), "不安全的工作目录")
    ROOT.mkdir(parents=True, exist_ok=True)
    if args.fetch:
        fetch()
    run(game)
