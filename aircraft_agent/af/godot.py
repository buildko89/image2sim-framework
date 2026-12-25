"""GLB を Godot のプロジェクトへ置き、確認用のシーンを作って、自己テストまで行う。"""
from __future__ import annotations

import json
import math
import re
import shutil
import struct
import sys
from pathlib import Path
from typing import Any

from .plan import Paths
from .spec import Checked
from .util import HOME, REPO, AfError, find_godot, rel, run, sha256

ERRORS = re.compile(r"Failed loading resource|Cannot open file|Node not found|Parse Error|Compile Error|Failed to load script"
                    r"|Attempt to open script .* failed|Invalid access to property|not found:", re.I)
IGNORE = re.compile(r"hakoniwa|asset register|Can not register", re.I)
SIDES = ("右", "右前", "前", "左前", "左", "左後", "後", "右後")


def default_project() -> Path:
    return REPO.parent / "hakoniwa-godot-drone"


def glb_json(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    size, kind = struct.unpack_from("<II", data, 12)
    if data[:4] != b"glTF" or kind != 0x4E4F534A:
        raise AfError(f"GLB ではない: {path}")
    return json.loads(data[20:20 + size].decode("utf-8"))


def _camera(eye: tuple[float, float, float], target: tuple[float, float, float]) -> str:
    """target を見る Camera3D の Transform3D（Godot: カメラは -Z を向く）。"""
    def norm(v):
        n = math.sqrt(sum(a * a for a in v))
        return [a / n for a in v]
    zc = norm([e - t for e, t in zip(eye, target)])
    xc = norm([zc[2], 0.0, -zc[0]])                                # up × z
    yc = [zc[1] * xc[2] - zc[2] * xc[1], zc[2] * xc[0] - zc[0] * xc[2], zc[0] * xc[1] - zc[1] * xc[0]]
    rows = [v for i in range(3) for v in (xc[i], yc[i], zc[i])]
    return "Transform3D(" + ", ".join(f"{v:.6g}" for v in [*rows, *eye]) + ")"


def scene_text(c: Checked, model_id: str, glb: Path, plain: bool) -> str:
    """実際に出来た GLB の印（回転方向・モータ番号）からシーンを作る。"""
    nodes = {n.get("name"): n.get("extras", {}) for n in glb_json(glb)["nodes"]}
    rot = sorted(c.rotors, key=lambda r: r["px4"] or int(r["id"][1:]))
    for r in rot:
        if nodes.get(f"rotor_{r['id']}_spin", {}).get("rotation_direction") != r["dir"]:
            raise AfError(f"GLB の rotor_{r['id']}_spin の回転方向が諸元表と違う。af build をやり直す")
    d = c.dims
    size = (max(math.hypot(r["x"], r["y"]) for r in rot) * 2 + d["propeller_diameter_mm"]) / 1000
    height = max(d["height_mm"], d["propeller_plane_mm"]) / 1000
    look_at = (0.0, 0.45 * height, 0.0)
    eye = tuple(round(t + size * k, 4) for t, k in zip(look_at, (0.85, 0.62, -1.15)))
    lines = []
    for ch, r in enumerate(rot):
        side = SIDES[round(math.degrees(math.atan2(r["y"], r["x"])) / 45) % 8]
        num = f" = PX4 のモータ{r['px4']}" if r["px4"] else ""
        lines.append(f";     ch{ch}{num} = rotor_{r['id']}（{side}） {r['dir'].upper()}")
    gimbal = "gimbal_pitch" in nodes
    values = {
        "ID": model_id, "NODE": "".join(w.capitalize() for w in model_id.split("_")), "CHANNELS": "\n".join(lines),
        "ORIGIN": f"{d['body_center_mm'] / 1000:.6g}", "CAMERA": _camera(eye, look_at), "TOP": f"{size * 1.75 + height:.4g}",
        "LOOK_HEIGHT": f"{0.45 * height:.4g}",
        "NAMES": ", ".join(f'"rotor_{r["id"]}_spin"' for r in rot),
        "DIRS": ", ".join("1" if r["dir"] == "ccw" else "-1" for r in rot),
        "STEPS": str(9 if gimbal and not plain else 8),
        "SHADOW": f"{size * 6:.4g}",
        "FAR": f"{max(100.0, size * 40):.4g}", "NEAR": f"{min(0.05, size * 0.05):.4g}",
    }
    text = (HOME / "templates/godot" / ("plain_viz.tscn" if plain else "hakoniwa_viz.tscn")).read_text(encoding="utf-8")
    # {{#GIMBAL}} … {{/GIMBAL}} は、傾くカメラがある機体だけに残す
    text = re.sub(r"\{\{#GIMBAL\}\}\n(.*?)\{\{/GIMBAL\}\}\n", r"\1" if gimbal else "", text, flags=re.S)
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    if left := re.findall(r"\{\{.*?\}\}", text):
        raise AfError(f"シーンのひな型に埋まっていない所がある: {left}")
    return text


def _bad_lines(log: str) -> list[str]:
    return sorted({ln.strip() for ln in log.splitlines() if ERRORS.search(ln) and not IGNORE.search(ln)})


def _build_csharp(project: Path) -> None:
    """C# のスクリプトが DLL より新しければビルドする（古い DLL のままだと、シーンが動かずに止まる）。"""
    dll = max((f.stat().st_mtime for f in (project / ".godot/mono/temp/bin/Debug").glob("*.dll")), default=0.0)
    if max((f.stat().st_mtime for f in (project / "Scripts").rglob("*.cs")), default=0.0) <= dll:
        return
    solution = next(iter(sorted(project.glob("*.sln"))), None)
    code, log = run(["dotnet", "build", str(solution or project), "-v", "q"], timeout=300)
    if code:
        raise AfError(f"Godot のプロジェクトの C# をビルドできない:\n{log[-1500:]}")


def deploy(c: Checked, p: Paths, project: Path, shot: bool = True) -> dict[str, Any]:
    if not (project / "project.godot").is_file():
        raise AfError(f"Godot のプロジェクトがない: {project}")
    if not p.glb.is_file():
        raise AfError(f"GLB がない（先に af build）: {rel(p.glb)}")
    exe = find_godot()
    if not exe:
        raise AfError("Godot が見つからない（環境変数 GODOT_BIN に実行ファイルを書く）")
    plain = not (project / "Scripts/Drone/DronePropellerDemoDriver.cs").is_file()
    dst = project / "Models" / p.id / f"{p.id}.glb"
    scene = project / "Scenes" / f"{p.id}_viz.tscn"
    if scene.is_file() and "af godot が作ったシーン" not in scene.read_text(encoding="utf-8"):
        raise AfError(f"同じ名前の、手で作ったシーンがある。上書きしない: {scene}")
    text = scene_text(c, p.id, p.glb, plain)
    # GLB と .import は既存の配置スクリプトに任せる（collision_* を表示に出さない設定も作る）
    code, log = run([sys.executable, str(REPO / "scripts/drone_model/deploy_to_godot.py"), "--model-id", p.id, "--source", str(p.out),
                     "--files", p.glb.name, "--godot-repo", str(project), "--write-import"])
    if code:
        raise AfError(f"GLB を置けなかった:\n{log[-1500:]}")
    scene.parent.mkdir(exist_ok=True)
    scene.write_text(text, encoding="utf-8", newline="\n")
    if plain:
        (project / "Scripts").mkdir(exist_ok=True)
        shutil.copyfile(HOME / "templates/godot/rotor_spin.gd", project / "Scripts/rotor_spin.gd")

    if not plain:
        _build_csharp(project)
    res = f"res://Scenes/{scene.name}"
    code, log = run([exe, "--headless", "--path", str(project), "--import"], timeout=600)
    if code:
        raise AfError(f"Godot の取り込みに失敗:\n{log[-2000:]}")
    n = len(c.rotors)
    result: dict[str, Any] = {"scene": scene, "glb": dst, "glb_sha256": sha256(dst.read_bytes()), "errors": []}
    tests = [("ロータの回転", ["--selftest"], rf"SELFTEST: {n}/{n} OK")]
    if c.look["camera"] == "gimbal" and not plain:
        tests.append(("カメラの傾き", ["--gimbal-test"], r"GIMBALTEST: (\d+)/\1 OK"))
    for name, args, want in tests:
        code, log = run([exe, "--headless", "--path", str(project), res, "--", *args], timeout=90)
        bad = _bad_lines(log)
        good = code == 0 and re.search(want, log) and not bad
        result[name] = "OK" if good else "NG"
        if not good:
            result["errors"] += [f"{name}: 終了コード {code}", *bad, *log.strip().splitlines()[-8:]]
    if shot:
        png = p.private / "godot.png"
        png.parent.mkdir(parents=True, exist_ok=True)
        png.unlink(missing_ok=True)
        run([exe, "--path", str(project), "--resolution", "1280x720", res, "--", f"--screenshot={png.as_posix()}",
             "--screenshot-at=1.5", "--quit-after=2.5", "--spin-scale=0.02"], timeout=90)
        result["画面の写し"] = png if png.is_file() else "撮れなかった（画面のない PC では撮れない）"
    return result
