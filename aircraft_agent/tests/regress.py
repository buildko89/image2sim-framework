"""生成器を変えたとき、既存の機体の形が変わらないことを確かめる（Blender が要る。10 秒ほど）。

    python aircraft_agent/tests/regress.py [機体の id …]

保存してある output/<id>_parametric/<id>.glb と、一時フォルダに作り直したものを、部品ごとに比べる。リポジトリの出力には書かない。
"""
from __future__ import annotations

import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
REPO = HOME.parent
sys.path[:0] = [str(HOME), str(REPO / "scripts/drone_model")]

import numpy as np  # noqa: E402

from af.util import find_blender, run  # noqa: E402
from check_acceptance import Model  # noqa: E402

DEFAULT = ("drone2", "mars_hex6", "shell_quad35", "hula")


def compare(aircraft: str, folder: Path) -> str:
    code, log = run([sys.executable, str(REPO / "scripts/drone_model/run_build.py"), "--config", f"config/{aircraft}_model.yaml", "--blender",
                     find_blender() or "", "--output-directory", str(folder / aircraft), "--overwrite", "--skip-contact-sheet"], cwd=REPO)
    if code:
        return f"NG 生成に失敗\n{log[-800:]}"
    old, new = Model(REPO / f"output/{aircraft}_parametric/{aircraft}.glb"), Model(folder / aircraft / f"{aircraft}.glb")
    if set(old.nodes) != set(new.nodes):
        return f"NG 部品が違う: {sorted(set(old.nodes) ^ set(new.nodes))[:8]}"
    bad = [n for n in old.vertices if old.vertices[n].shape != new.vertices[n].shape or old.faces[n].shape != new.faces[n].shape
           or np.abs(old.vertices[n] - new.vertices[n]).max() > 1e-3 or (old.faces[n] != new.faces[n]).any()]
    return f"NG 形が違う: {bad[:8]}" if bad else f"OK {len(old.vertices)} 部品が一致"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ids = sys.argv[1:] or DEFAULT
    with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda a: compare(a, Path(d)), ids))
    for a, r in zip(ids, results):
        print(f"{a}: {r}")
    raise SystemExit(any(r.startswith("NG") for r in results))
