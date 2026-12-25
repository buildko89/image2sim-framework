"""機体を飛ばす準備（MJCF・推進系・PX4 のエアフレーム）と、飛行の確認。

計算と変換は、隣の hakoniwa-mujoco-drone の道具を使う。元のリポジトリには何も書かない。
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

from .plan import Paths
from .spec import KIND_NAMES, Checked
from .util import HOME, REPO, AfError, find_blender, rel, run

AIRFRAME = "10094_none_af"
TOOLS = ("blend2mjcf.py", "planet_airframe.py", "mjcf_fcinfo.py", "gen_px4_params.py")
FIGURE_OF_MERIT = 0.61         # ロータの効率。hakoniwa-mujoco-drone の小型機（公開の飛行時間に合わせた値）と同じ
Values = dict[str, tuple[float | None, str]]
Results = list[tuple[str, bool, str]]


def workspace() -> Path:
    return Path(os.environ.get("AF_WORKSPACE") or REPO.parent)


def px4_host() -> str | None:
    """PX4 のある Linux。`ssh の名前:/リポジトリを並べたフォルダ`。"""
    saved = Path.home() / ".config/hakoniwa/px4_host"
    return os.environ.get("AF_PX4_HOST") or (saved.read_text(encoding="utf-8").strip() if saved.is_file() else None) or None


def find_swarm_app() -> str | None:
    name = "swarm_app.exe" if os.name == "nt" else "swarm_app"
    platform = "windows-msvc-x64" if os.name == "nt" else "linux-gcc-x64"
    ws = workspace()
    places = [os.environ.get("SWARM_APP"), ws / f"devai_drone/build/{platform}/hakoniwa-mujoco-drone/{name}",
              ws / f"hakoniwa-mujoco-drone/build/{name}"]
    return next((str(p) for p in places if p and Path(p).is_file()), None)


def has_battery(means: str) -> bool:
    return bool(re.search(r"電池.{0,8}込|電池.{0,8}を含[むめ]|全備", means)) and not re.search(r"電池(なし|抜き|別|は別|を含まな|を除)", means)


def values(c: Checked) -> Values:
    """飛行に使う値と決め方。諸元表の flight にあるものはその値、なければ大きさ・重さから見積もる。"""
    given = c.spec.get("flight") or {}
    out: Values = {}

    def put(name: str, guess: float | None, how: str) -> float | None:
        f = given.get(name)
        out[name] = (float(f["value"]), KIND_NAMES[f["kind"]]) if f else (guess, how)
        return out[name][0]

    mass = c.spec["facts"].get("mass_kg") or {}
    if "takeoff_mass_kg" not in given and not has_battery(str(mass.get("means", ""))):
        raise AfError("飛ぶときの重さ（電池込み）が分からない。諸元表の flight.takeoff_mass_kg に書く"
                      "（資料になければ kind: assumed と note で仮置きし、報告に書く）")
    total = put("takeoff_mass_kg", mass.get("value"), KIND_NAMES.get(mass.get("kind"), ""))
    d, n = c.dims, len(c.rotors)
    motor = put("motor_mass_kg", math.pi / 4 * d["motor_diameter_mm"] ** 2 * d["motor_height_mm"] * 3.2e-6, "見積り（モータの体積 × 3.2 g/cm³）")
    prop = put("propeller_mass_kg", 0.012 * (d["propeller_diameter_mm"] / 254) ** 2.2, "見積り（10 インチで 12 g）")
    battery = put("battery_mass_kg", 0.3 * total, "見積り（全備の 3 割）")
    put("battery_voltage_v", 14.8 if total < 2.5 else 22.2 if total < 15 else 44.4, "見積り（重さから）")
    put("battery_wh", 148 * battery, "見積り（電池 148 Wh/kg）")
    put("motor_kv", None, "なし（回転数は翼端の速さで決める）")
    thrust = put("max_thrust_n", None, "見積り（全開で重さの 2 倍）")
    frame = total - battery - n * (motor + prop)
    if frame < 0.1 * total:
        raise AfError(f"全備 {total:g} kg から電池 {battery:.2f}・モータ {n}×{motor:.3f}・プロペラ {n}×{prop:.3f} kg を引くと、"
                      f"機体の分が {frame:.2f} kg しか残らない。flight の重さを見直す")
    if thrust and thrust * n < 1.3 * total * 9.81:
        raise AfError("max_thrust_n（1 発）では、重さの 1.3 倍も出ない。飛べないので値を見直す")
    return out


def _tool(cmd: list[str], cwd: Path, what: str) -> str:
    code, log = run(cmd, cwd=cwd)
    if code:
        raise AfError(f"{what}に失敗:\n{log[-2500:]}")
    return log


def prepare(c: Checked, p: Paths) -> tuple[Path, Values, dict[str, Any]]:
    """MJCF・推進系・エアフレームを作る。出力は input/aircraft/<id>/flight/（git に入らない）。"""
    if not all(r["px4"] for r in c.rotors):
        raise AfError("PX4 の標準の並びにあるのは 4・6・8 発だけ。この機体は飛ばせない")
    v = values(c)
    blend = p.out / f"{p.id}.blend"
    if not blend.is_file():
        raise AfError(f"先に af build: {rel(blend)} がない")
    source = workspace() / "hakoniwa-mujoco-drone/tools"
    if missing := [t for t in TOOLS if not (source / t).is_file()]:
        raise AfError(f"hakoniwa-mujoco-drone が隣にない: {source}（{', '.join(missing)}）")
    blender = find_blender()
    if not blender:
        raise AfError("Blender 5.2 が見つからない（環境変数 BLENDER に実行ファイルを書く）")
    out = p.private / "flight"
    if out.exists():
        shutil.rmtree(out)                              # 前の結果が残って、今の機体の結果に見えないように
    model, tools = out / "models" / p.id, out / "tools"
    for f in (model, tools, out / "px4"):
        f.mkdir(parents=True)
    for t in TOOLS:                                     # 道具は「自分の隣の models/」に書くので、写しを使う
        shutil.copy2(source / t, tools / t)
    table, meta_file = model / f"{p.id}_mass.json", model / f"{p.id}_meta.json"
    job = {"tools": str(tools), "mass_table": str(table), "rotor_count": len(c.rotors),
           "propeller_diameter_mm": c.dims["propeller_diameter_mm"], "mass_kg": v["takeoff_mass_kg"][0],
           **{k: v[k][0] for k in ("battery_mass_kg", "motor_mass_kg", "propeller_mass_kg")}}
    (tools / "job.json").write_text(json.dumps(job), encoding="utf-8")
    os.environ["AF_FLIGHT"] = str(tools / "job.json")
    try:
        log = _tool([blender, "--background", str(blend), "--python-exit-code", "3", "--python", str(HOME / "scripts/flight_table.py"),
                     "--python", str(tools / "blend2mjcf.py"), "--", "--mass", str(table), "--out", str(model / f"{p.id}.mjcf.xml"),
                     "--meta", str(meta_file), "--model-name", p.id], out, "MJCF への変換")
        if "AF_OK" not in log or not meta_file.is_file():
            raise AfError(f"MJCF への変換に失敗:\n{log[-2500:]}")
        total = json.loads(meta_file.read_text(encoding="utf-8"))["total_mass_kg_estimated"]
        if abs(total - v["takeoff_mass_kg"][0]) > 0.01 * v["takeoff_mass_kg"][0]:
            raise AfError(f"質量の合計が合わない: {total} / {v['takeoff_mass_kg'][0]} kg")
        cmd = [sys.executable, str(tools / "planet_airframe.py"), p.id, "--planet", "earth", "--battery-v", str(v["battery_voltage_v"][0]),
               "--battery-wh", f"{v['battery_wh'][0]:.1f}", "--figure-of-merit", str(FIGURE_OF_MERIT)]
        for name, option in (("motor_kv", "--motor-kv"), ("max_thrust_n", "--max-thrust-n")):
            if v[name][0]:
                cmd += [option, str(v[name][0])]
        _tool(cmd, out, "推進系の計算")
        _tool([sys.executable, str(tools / "mjcf_fcinfo.py"), p.id], out, "慣性の計算")
        # 小さい機体ほど姿勢の制御を速くする（1.4 kg で 12、14 kg で 6 rad/s）
        bandwidth = min(12.0, max(6.0, 12.0 - 6.0 * math.log10(max(v["takeoff_mass_kg"][0], 0.1) / 1.4)))
        _tool([sys.executable, str(tools / "gen_px4_params.py"), "--fcinfo", str(model / f"{p.id}_fcinfo.json"), "--name", p.id,
               "--airframe", str(out / "px4" / AIRFRAME), "--out", str(tools / "px4.params"), "--rate-bw", f"{bandwidth:.1f}", "--scale-id",
               "--set", "MC_YAWRATE_MAX=60", "--set", "MPC_XY_VEL_MAX=12", "--set", "MPC_XY_CRUISE=5"], out, "PX4 の設定作り")
    finally:
        os.environ.pop("AF_FLIGHT", None)
        shutil.rmtree(tools, ignore_errors=True)
    return out, v, json.loads((model / f"{p.id}_fcinfo.json").read_text(encoding="utf-8"))


def _rows(path: Path) -> list[list[float]]:
    def number(x: str) -> float:
        try:
            return float(x)
        except ValueError:
            return math.nan
    with path.open(encoding="utf-8") as f:
        return [[number(x) for x in r] for r in list(csv.reader(f))[1:]]


def fly_builtin(app: str, out: Path, name: str) -> Results:
    """内蔵の飛行制御で、浮く・向きを変える・水平に動く。"""
    m = out / "models" / name
    base = [app, str(m / "test_world.xml"), str(m / f"{name}_meta.json"), str(m / f"{name}_actuator.json"), "--atmosphere", "earth", "--quiet"]
    data = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, options in enumerate((["--formation", "none", "--yaw-step", "90:30"], ["--formation", "circle", "--radius", "15"])):
            f = Path(tmp) / f"{i}.csv"
            code, log = run([*base, "--sec", "60", "--alt", "15", *options, "--csv", str(f)], timeout=120)
            if code or not f.is_file():
                raise AfError(f"内蔵の飛行制御での試験が動かない（終了 {code}）:\n{log[-1500:]}")
            data.append(_rows(f))
    still, move = data                                  # 列: 0 時刻、1〜3 位置、8〜10 ロール・ピッチ・ヨー
    hover = [r for r in still if 20 <= r[0] < 29]
    alt = sum(r[3] for r in hover) / max(1, len(hover))
    drift = max((math.hypot(r[1], r[2]) for r in hover), default=math.inf)
    turned = next((r[0] - 30 for r in still if r[0] >= 30 and abs(90 - r[10]) < 5), math.inf)
    end = move[-1]
    far, tilt = math.hypot(end[1], end[2]), max(max(abs(r[8]), abs(r[9])) for r in move)
    return [("15 m で浮く", abs(alt - 15) < 1, f"高度 {alt:.2f} m"), ("その場に留まる", drift < 0.3, f"ずれ {drift:.2f} m"),
            ("90 度向きを変える", turned < 10, f"{turned:.1f} s"),
            ("15 m 横へ動いて止まる", abs(far - 15) < 0.5 and abs(end[3] - 15) < 1 and tilt < 45, f"到着 {far:.2f} m、最大の傾き {tilt:.0f}°")]


def _fly_remote(out: Path, name: str, winds: str, host: str, script: bytes, limit: int) -> tuple[int, str]:
    if not re.fullmatch(r"[\w.@-]+:/[\w./-]+", host) or host.startswith("-"):
        raise AfError(f"PX4 の Linux は「ssh の名前:/リポジトリを並べたフォルダ」: {host}")
    server, ws = host.split(":", 1)
    remote = ('D=$(mktemp -d /tmp/af_fly.XXXXXX) && trap \'rm -rf "/tmp/af_fly.${D#/tmp/af_fly.}"\' EXIT && tar xz -C "$D" && mkdir "$D/px4_run" && '
              f'{{ bash "$D/fly_px4.sh" "$D" {name} {shlex.quote(ws)} {winds} >"$D/log" 2>&1; echo $? >"$D/code"; '
              'tar cz -C "$D" --exclude=bridge.csv --exclude="*.xml" log code px4_run; }')
    with tempfile.TemporaryDirectory() as tmp:
        sh, send, back = Path(tmp) / "fly_px4.sh", Path(tmp) / "send.tgz", Path(tmp) / "back.tgz"
        sh.write_bytes(script)
        with tarfile.open(send, "w:gz") as t:
            for f, arc in ((sh, "fly_px4.sh"), (out / "models", "models"), (out / "px4", "px4")):
                t.add(f, arc)
        with send.open("rb") as i, back.open("wb") as o:
            try:
                r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", server, remote], stdin=i, stdout=o,
                                   stderr=subprocess.PIPE, timeout=limit)
            except (OSError, subprocess.TimeoutExpired) as e:
                raise AfError(f"PX4 の Linux（{server}）で飛ばせない: {e}") from e
        if r.returncode or not back.stat().st_size:
            raise AfError(f"PX4 の Linux（{server}）で飛ばせない:\n{r.stderr.decode('utf-8', 'replace')[-800:]}")
        with tarfile.open(back) as t:
            t.extractall(tmp, filter="data")
        shutil.copytree(Path(tmp) / "px4_run", out / "px4_run")
        return int((Path(tmp) / "code").read_text()), (Path(tmp) / "log").read_text(encoding="utf-8")


def fly_px4(out: Path, name: str, winds: str, host: str | None) -> Results:
    """PX4 SITL で風況デモの経路を飛ばす。host があれば、その Linux へ送って飛ばし、結果を持ち帰る。"""
    if not re.fullmatch(r"\d+(\.\d+)?(,\d+(\.\d+)?)*", winds):
        raise AfError("--wind は 0,3 のように、風の倍率を , で並べる（0 は風なし）")
    script = (HOME / "scripts/fly_px4.sh").read_bytes().replace(b"\r\n", b"\n")
    limit = 300 + 1300 * len(winds.split(","))
    if host:
        code, log = _fly_remote(out, name, winds, host, script, limit)
    else:
        code, log = run(["bash", str(HOME / "scripts/fly_px4.sh"), str(out), name, str(workspace()), winds], timeout=limit)
    checks: Results = []
    for k in winds.split(","):
        title = "PX4・風なし" if k == "0" else f"PX4・風 {k} 倍"
        summary = out / "px4_run" / k / "summary.json"
        if not summary.is_file():
            checks.append((title, False, "完走しなかった"))
            continue
        s = json.loads(summary.read_text(encoding="utf-8"))
        checks.append((title, s["landing_error_m"] < 2 and s["cross_track_max_m"] < 3,
                       f"離陸〜着陸を完走。最大の風 {s['wind_max_mps']:.1f} m/s、経路からのずれ {s['cross_track_max_m']:.2f} m、着陸のずれ {s['landing_error_m']:.2f} m"))
    if code:
        checks.append(("PX4 の記録", False, "\n" + log[-1500:]))
    return checks
