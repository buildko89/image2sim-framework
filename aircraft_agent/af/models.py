"""このリポジトリで管理している機体の一覧（MODELS.md）と、配った先の写しが古くないかの確認。"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

from .util import HOME, REPO, run, sha256

MODELS = HOME / "MODELS.md"
COPIES = ("hakoniwa-godot-drone", "hakoniwa-godot-4dst")      # 隣にあれば、GLB の写しを探す


def tracked() -> set[str]:
    code, log = run(["git", "-c", "core.quotepath=off", "ls-files", "output", "config"], cwd=REPO)
    return set(log.splitlines()) if code == 0 else set()


def aircraft() -> list[dict[str, Any]]:
    """git に入っている機体。生成用の設定（config/*.yaml）と、その GLB の組。"""
    files, rows = tracked(), []
    for f in sorted((REPO / "config").glob("*.yaml")):
        data = yaml.safe_load(f.read_text(encoding="utf-8"))
        out = data.get("output") if isinstance(data, dict) else None
        if not isinstance(out, dict) or "glb" not in out or "subject_id" not in data:
            continue
        glb = f"{out.get('directory')}/{out['glb']}"
        if glb in files and f"config/{f.name}" in files:
            rows.append({"id": Path(out["glb"]).stem, "config": f"config/{f.name}", "glb": glb,
                         "blend": b if (b := f"{out['directory']}/{out.get('blend')}") in files else None,
                         "image": next((i for v in ("iso", "front", "top") if (i := f"{out['directory']}/renders/{v}.png") in files), None),
                         "spec": s if (s := f"config/aircraft/{Path(out['glb']).stem}.yaml") in files else None})
    return rows


def measure(glb: Path) -> dict[str, Any]:
    folder = str(REPO / "scripts/drone_model")
    if folder not in sys.path:
        sys.path.append(folder)
    import numpy as np
    from check_acceptance import Model
    m = Model(glb)
    pts = np.vstack([v for n, v in m.vertices.items() if not n.startswith("collision_")])
    return {"rotors": sum(n.startswith("rotor_") and n.endswith("_spin") for n in m.nodes),
            "size": [round(float(v)) for v in np.ptp(pts, axis=0)],
            "triangles": sum(t for n, t in m.triangles.items() if not n.startswith("collision_"))}


def text() -> str:
    lines = ["# 機体の一覧", "", "<!-- af status が作るファイル。直接直さない -->", "",
             "このリポジトリで管理している機体。**正本はここの設定と `.blend`・GLB** で、Godot などのリポジトリにあるものは写し。", "",
             "| 機体 | 画像 | ロータ | 外形（左右 × 前後 × 高さ mm、羽根を含む） | 三角形 | ファイル | GLB の指紋 |", "|---|---|---|---|---|---|---|"]
    for a in aircraft():
        d = measure(REPO / a["glb"])
        link = lambda name, path: f"[{name}](../{path})"  # noqa: E731
        files = [link("設定", a["config"]), *([link("諸元表", a["spec"])] if a["spec"] else []), *([link("blend", a["blend"])] if a["blend"] else []), link("GLB", a["glb"])]
        img = f'<img src="../{a["image"]}" width="160">' if a["image"] else "―"
        lines.append(f"| `{a['id']}` | {img} | {d['rotors']} | {' × '.join(map(str, d['size']))} | {d['triangles']:,} | {'・'.join(files)} "
                     f"| `{sha256((REPO / a['glb']).read_bytes())[:12]}` |")
    return "\n".join(lines) + "\n"


def copies() -> list[tuple[str, str, bool]]:
    """(機体, 写しの場所, 正本と同じか)。"""
    known = {Path(a["glb"]).name: sha256((REPO / a["glb"]).read_bytes()) for a in aircraft()}
    known |= {f.name: sha256(f.read_bytes()) for f in (REPO / "input/aircraft").glob("*/output/*.glb")}
    found = []
    for name in COPIES:
        root = REPO.parent / name
        for f in sorted(root.rglob("*.glb")) if root.is_dir() else []:
            if ".godot" not in f.parts and f.name in known:
                found.append((f.stem, f.relative_to(REPO.parent).as_posix(), sha256(f.read_bytes()) == known[f.name]))
    return found
