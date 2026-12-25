"""諸元表（aircraft.yaml）を読み、矛盾を調べ、足りない寸法を決める。

座標は 右 +X・前 +Y・上 +Z、単位 mm。ここでの高さは**接地面からの高さ**。
"""
from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .util import HOME, REPO, AfError

KIND_NAMES = {"measured": "実測", "official": "公式", "cad": "CAD", "derived": "計算", "estimated": "資料の推定", "photo": "写真", "assumed": "仮置き"}
KINDS = {  # 種類: 照合の許容差（mm, 割合）。大きいほうを使う。None は照合しない
    "measured": (2.0, 0.0),
    "official": (2.0, 0.005),
    "derived": (5.0, 0.01),
    "cad": (1.0, 0.003),
    "estimated": (10.0, 0.05),
    "photo": (10.0, 0.05),
    "assumed": None,
}
UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4}
FACTS = {
    "rotor_count": "ロータの数",
    "rotor_layout": "並び（x / plus）",
    "motor_positions_mm": "各モータの [右, 前]",
    "wheelbase_mm": "対角のモータ中心間",
    "motor_span_width_mm": "左右の端のモータ中心間",
    "motor_span_length_mm": "前後の端のモータ中心間",
    "propeller_diameter_mm": "プロペラ径",
    "blade_count": "羽根の枚数",
    "frame_width_mm": "全幅（展開時・プロペラを含まない）",
    "frame_length_mm": "全長（展開時・プロペラを含まない）",
    "total_width_mm": "全幅（展開時・プロペラの回転円を含む）",
    "total_length_mm": "全長（展開時・プロペラの回転円を含む）",
    "height_mm": "全高（top: propeller か body が要る）",
    "body_width_mm": "胴体の幅", "body_length_mm": "胴体の長さ", "body_height_mm": "胴体の高さ",
    "body_clearance_mm": "接地面〜胴体の下",
    "arm_width_mm": "アームの幅", "arm_thickness_mm": "アームの厚さ",
    "motor_diameter_mm": "モータの直径", "motor_height_mm": "モータの高さ",
    "arm_height_mm": "接地面〜アームの中心", "motor_top_mm": "接地面〜モータの上面", "propeller_plane_mm": "接地面〜プロペラの面",
    "hub_height_mm": "プロペラのハブの厚さ", "gear_pipe_mm": "脚の管の直径", "center_of_mass_height_mm": "接地面〜重心",
    "gear_width_mm": "脚の左右の外幅", "gear_length_mm": "脚の前後の長さ",
    "mass_kg": "重さ（means に、電池・荷物を含むか）",
}
FLIGHT = {                     # 飛ばすとき（af fly）だけ使う値
    "takeoff_mass_kg": "飛ぶときの重さ（電池・荷物込み）", "battery_mass_kg": "電池の重さ", "battery_voltage_v": "電池の電圧", "battery_wh": "電池の容量",
    "motor_mass_kg": "モータ 1 個の重さ", "propeller_mass_kg": "プロペラ 1 枚の重さ", "motor_kv": "モータの KV", "max_thrust_n": "1 発の最大推力",
}
BODY_SHAPES = ("rounded_box", "lofted", "bulged_box", "dome_shell", "profile", "custom")
COLORS = ("white", "dark", "black", "aluminum", "carbon", "yellow", "red", "orange", "electronics")
LOOK = {
    "body_shape": ("rounded_box", BODY_SHAPES),
    "arm_style": ("tapered", ("tapered", "tube")),
    "gear": ("skid", ("skid", "t_skid", "legs", "motor_legs", "none")),
    "camera": ("none", ("none", "gimbal")),
    "mount_shape": ("box", ("box", "round")),
    "guard": (False, (True, False)),
    "lights": (False, (True, False)),
}
LOOK_COLORS = {"body": "white", "arm": "dark", "motor": "dark", "gear": "dark"}


@dataclass
class Checked:
    spec: dict[str, Any]
    errors: list[str] = field(default_factory=list)      # 直さないと進めない
    questions: list[str] = field(default_factory=list)   # 資料に無ければ利用者に聞く
    warnings: list[str] = field(default_factory=list)
    dims: dict[str, float] = field(default_factory=dict)
    how: dict[str, str] = field(default_factory=dict)    # fact / calc / guess
    rotors: list[dict[str, Any]] = field(default_factory=list)
    look: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors and not self.questions


def layouts() -> dict[str, Any]:
    return yaml.safe_load((HOME / "templates/rotor_layouts.yaml").read_text(encoding="utf-8"))


def load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise AfError(f"諸元表がない: {path}")
    try:
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise AfError(f"YAML が読めない: {path}\n{e}") from e
    if not isinstance(spec, dict):
        raise AfError(f"諸元表の中身がない: {path}")
    return spec


def tolerance(fact: dict[str, Any], value: float) -> float | None:
    if "tolerance_mm" in fact:
        return float(fact["tolerance_mm"])
    rule = KINDS[fact["kind"]]
    if rule is None:
        return None
    tol = max(rule[0], abs(value) * rule[1])
    return min(tol, 0.2 * abs(value)) if fact["kind"] in ("photo", "estimated") else tol       # 小さい部品で甘くなりすぎないように


def check(spec: dict[str, Any]) -> Checked:
    c = Checked(spec)
    _check_form(c)
    if c.errors:
        return c
    facts = spec["facts"]
    _layout(c, facts)
    if not c.ok:
        return c
    _dims(c, facts)
    if not c.ok:
        return c
    _consistency(c, facts)
    return c


def _check_form(c: Checked) -> None:
    s = c.spec
    known = {"id", "kind", "publish", "purpose", "title", "sources", "facts", "conflicts", "look", "parts", "assumed", "overrides", "flight"}
    for k in s.keys() - known:
        c.errors.append(f"知らない項目: {k}")
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,40}", str(s.get("id", ""))):
        c.errors.append("id は英小文字で始まる英小文字・数字・_ だけ（例 scout_quad45）")
    if s.get("kind", "multirotor") != "multirotor":
        c.errors.append("kind は、いまは multirotor だけ")
    if not isinstance(s.get("publish", True), bool):
        c.errors.append("publish は true か false")
    sources = s.get("sources") or {}
    for k, v in sources.items():
        if not isinstance(v, dict) or v.get("type") not in ("url", "photo", "file", "user"):
            c.errors.append(f"sources.{k}.type は url / photo / file / user")
    facts = s.get("facts")
    if not isinstance(facts, dict) or not facts:
        c.errors.append("facts（分かっている値）が空")
        return
    flight = s.get("flight") or {}
    for name, f in flight.items():
        if name not in FLIGHT:
            c.errors.append(f"flight.{name} は知らない名前（{' / '.join(FLIGHT)}）")
        elif not isinstance(f, dict) or isinstance(f.get("value"), bool) or not isinstance(f.get("value"), (int, float)) or f["value"] <= 0:
            c.errors.append(f"flight.{name} は {{value: 正の数, from: 出どころ, kind: 種類}}")
        elif f.get("kind") not in KINDS:
            c.errors.append(f"flight.{name}.kind は {' / '.join(KINDS)}")
        elif not f.get("note") if f["kind"] == "assumed" else f.get("from") not in sources:
            c.errors.append(f"flight.{name} は、from（sources の名前）か、kind: assumed と note（理由）が要る")
    for name, f in facts.items():
        if name not in FACTS:
            c.errors.append(f"facts.{name} は知らない名前（docs/aircraft_yaml.md の一覧から選ぶ）")
            continue
        if not isinstance(f, dict) or f.get("value") is None:
            c.errors.append(f"facts.{name} に value がない")
            continue
        if f.get("kind") not in KINDS:
            c.errors.append(f"facts.{name}.kind は {' / '.join(KINDS)}")
        if f.get("kind") == "assumed":
            if not f.get("note"):
                c.errors.append(f"facts.{name} は仮置きなので、note に理由が要る")
        elif f.get("from") not in sources:
            c.errors.append(f"facts.{name}.from が sources にない（出どころの分からない値は使わない。仮置きなら kind: assumed）")
        if f.get("unit", "mm") not in UNITS:
            c.errors.append(f"facts.{name}.unit は {' / '.join(UNITS)}")
        if name not in ("rotor_layout", "motor_positions_mm"):
            for v in [f["value"], *[o.get("value") for o in f.get("others", [])]]:
                if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
                    c.errors.append(f"facts.{name} の値は正の数: {v}")
        others = [o for o in f.get("others", []) if o.get("value") != f["value"]]
        if others and not f.get("reason"):
            c.errors.append(f"facts.{name}: 資料で値が食い違う（{f['value']} と {[o['value'] for o in others]}）。採った理由を reason に書く")
    if facts.get("height_mm") and facts["height_mm"].get("top") not in ("propeller", "body"):
        c.questions.append("全高は、どこまでの高さか（height_mm.top: プロペラの上端なら propeller、胴体の上面なら body）")
    if facts.get("mass_kg") and not facts["mass_kg"].get("means"):
        c.warnings.append("mass_kg.means がない（電池・荷物を含む重さか）。報告に書く")
    elif facts.get("mass_kg") and "電池" not in facts["mass_kg"]["means"]:
        c.warnings.append("mass_kg に電池を含むかが分からない。飛行の計算に使う前に、飛ぶときの重さに直す")
    for x in s.get("conflicts") or []:
        c.warnings.append(f"使わなかった資料の値: {x}")
    look = dict(s.get("look") or {})
    colors = dict(look.pop("colors", None) or {})
    look.pop("note", None)
    sections = look.pop("body_sections", None)
    shape = look.get("body_shape")
    if (shape == "profile") != bool(sections):
        c.errors.append("look.body_sections は、body_shape: profile のときに（だけ）書く")
    elif sections:
        c.errors += _section_errors(sections)
    script = (s.get("parts") or {}).get("script")
    if s.get("parts") is not None and (not isinstance(script, str) or not re.fullmatch(r"\w+\.py", script) or s["parts"].keys() - {"script", "params"}):
        c.errors.append("parts は {script: 諸元表と同じフォルダの .py の名前, params: {…}}")
    if shape == "custom" and not script:
        c.errors.append("body_shape: custom には parts.script（build_body を書いた .py）が要る")
    for k, v in look.items():
        if k not in LOOK:
            c.errors.append(f"look.{k} は知らない名前")
        elif v not in LOOK[k][1]:
            c.errors.append(f"look.{k} は {' / '.join(map(str, LOOK[k][1]))}")
    for k, v in colors.items():
        if k not in LOOK_COLORS or not (v in COLORS or re.fullmatch(r"#[0-9a-fA-F]{6}", str(v))):
            c.errors.append(f"look.colors.{k}: {v} は使えない（部位 {' / '.join(LOOK_COLORS)}、色 {' / '.join(COLORS)} か \"#rrggbb\"）")
    c.look = {k: look.get(k, d) for k, (d, _) in LOOK.items()}
    c.look["colors"] = {**LOOK_COLORS, **colors}
    c.look["body_sections"] = sections


def _section_errors(sections: Any) -> list[str]:
    folder = str(REPO / "blender/drone_model")
    if folder not in sys.path:
        sys.path.append(folder)
    from profile_shell import DEFAULTS, KEYS, rings          # 生成器と同じ計算で確かめる
    try:
        for s in sections:
            if s.keys() - {"at", *KEYS} or {"at", "width", "bottom", "top"} - s.keys():
                return [f"look.body_sections: 項目は at・width・bottom・top（必須）と {'・'.join(DEFAULTS)}: {s}"]
        rings({"sections": sections, "width_mm": 100, "length_mm": 100, "height_mm": 100})
    except (ValueError, TypeError, AttributeError) as e:
        return [f"look.body_sections: {e}"]
    return []


def _num(facts: dict[str, Any], name: str) -> float | None:
    f = facts.get(name)
    if f is None or f.get("state") == "folded":
        return None
    return float(f["value"]) * (UNITS[f.get("unit", "mm")] if name.endswith("_mm") else 1.0)


def _unit_positions(c: Checked, n: int, style: str) -> list[dict[str, Any]]:
    """半径 1 の並び。r1 から反時計回り。PX4 の標準にある並びは、モータ番号と回転方向もそこから取る。"""
    key = {4: "quad", 6: "hex", 8: "octo"}.get(n)
    if key:
        motors = layouts()[f"{key}_{style}"]["motors"]
        rows = sorted((a, d, i + 1) for i, (a, d) in enumerate(motors))
    else:
        start = 90.0 if style == "plus" else 90.0 + 180.0 / n
        rows = [((start + 360.0 * i / n) % 360.0, "ccw" if i % 2 == 0 else "cw", None) for i in range(n)]
        rows.sort()
        c.warnings.append(f"{n} 発は PX4 の標準の並びがないので、回転方向は交互の仮置き")
    return [{"id": f"r{i + 1}", "x": math.cos(math.radians(a)), "y": math.sin(math.radians(a)), "dir": d, "px4": m}
            for i, (a, d, m) in enumerate(rows)]


def _layout(c: Checked, facts: dict[str, Any]) -> None:
    pos = facts.get("motor_positions_mm")
    if pos:
        pts = pos["value"]
        if not (isinstance(pts, list) and len(pts) >= 3 and all(isinstance(p, list) and len(p) == 2 for p in pts)):
            c.errors.append("motor_positions_mm は [右, 前] を 3 個以上並べる")
            return
        k = UNITS[pos.get("unit", "mm")]
        pts = sorted(([p[0] * k, p[1] * k] for p in pts), key=lambda p: math.atan2(p[1], p[0]) % (2 * math.pi))
        n = len(pts)
        if _num(facts, "rotor_count") not in (None, n):
            c.errors.append(f"rotor_count と motor_positions_mm の数（{n}）が違う")
        style = "plus" if any(abs(p[0]) < 0.05 * abs(p[1]) and p[1] > 0 for p in pts) else "x"
        rows = _unit_positions(c, n, style)
        for r, p in zip(rows, pts):
            off = abs((math.degrees(math.atan2(p[1], p[0]) - math.atan2(r["y"], r["x"])) + 180) % 360 - 180)
            if off > 30:
                c.warnings.append(f"{r['id']} の向きが標準の並びから {off:.0f}° ずれている。回転方向を確かめる")
            r["x"], r["y"] = p
        c.rotors = rows
        c.how["rotor_positions"] = "fact"
        return
    n = _num(facts, "rotor_count")
    if n is None:
        c.questions.append("ロータは何発か")
        return
    if n != int(n) or not 3 <= n <= 8:
        c.errors.append("rotor_count は 3〜8")
        return
    style = str(facts.get("rotor_layout", {}).get("value", "x"))
    if style not in ("x", "plus"):
        c.errors.append("rotor_layout は x / plus（それ以外は motor_positions_mm を使う）")
        return
    if "rotor_layout" not in facts:
        c.warnings.append("rotor_layout がないので X 配置とした（機首の正面にアームがない形）")
    c.rotors = _unit_positions(c, int(n), style)


def _neighbour(rotors: list[dict[str, Any]]) -> float:
    return min(math.dist((a["x"], a["y"]), (b["x"], b["y"])) for i, a in enumerate(rotors) for b in rotors[i + 1:])


def _dims(c: Checked, facts: dict[str, Any]) -> None:
    d, how, rot = c.dims, c.how, c.rotors

    def put(name: str, guess: float, tag: str = "guess") -> float:
        v = _num(facts, name)
        d[name] = round(guess if v is None else v, 2)
        how[name] = tag if v is None else ("guess" if facts[name]["kind"] == "assumed" else "fact")
        return d[name]

    span = lambda k: max(r[k] for r in rot) - min(r[k] for r in rot)  # noqa: E731
    prop = _num(facts, "propeller_diameter_mm")
    motor_d = _num(facts, "motor_diameter_mm")
    if "rotor_positions" not in how:
        # 大きさを決める。資料の値を、確かな順に使う
        ux, uy, near = span("x"), span("y"), _neighbour(rot)
        sx, sy = _num(facts, "motor_span_width_mm"), _num(facts, "motor_span_length_mm")
        wb = _num(facts, "wheelbase_mm")
        fw, fl = _num(facts, "frame_width_mm"), _num(facts, "frame_length_mm")
        tw, tl = _num(facts, "total_width_mm"), _num(facts, "total_length_mm")
        # モータ台の幅 = プロペラ径の 0.18 倍、プロペラ径 = 隣との間隔の 0.9 倍、が標準の比率
        mount = (motor_d * 1.5 if motor_d else (prop * 0.18 if prop else None))
        src = "calc"
        if sx and sy:
            rx, ry = sx / ux, sy / uy
        elif wb:
            rx = ry = wb / 2
        elif fw or fl:
            def from_frame(size, u):
                return (size - mount) / u if mount else size / (u + 0.9 * near * 0.18)
            rx = from_frame(fw, ux) if fw else None
            ry = from_frame(fl, uy) if fl else None
            rx, ry, src = rx or ry, ry or rx, "guess"
        elif (tw or tl) and prop:
            rx = (tw - prop) / ux if tw else None
            ry = (tl - prop) / uy if tl else None
            rx, ry = rx or ry, ry or rx
        elif tw or tl:
            r1 = tw / (ux + 0.9 * near) if tw else tl / (uy + 0.9 * near)
            rx = ry = r1
            src = "guess"
        elif prop:
            rx = ry = prop / (0.9 * near)
            src = "guess"
        else:
            c.questions.append("大きさの分かる値が 1 つ要る（対角のモータ中心間・全幅・プロペラ径など）")
            return
        if rx <= 0 or ry <= 0:
            c.errors.append("全幅・全長が、プロペラ径やモータの大きさより小さい。含む範囲を確かめる")
            return
        for r in rot:
            r["x"], r["y"] = r["x"] * rx, r["y"] * ry
        how["rotor_positions"] = src
    for r in rot:
        r["x"], r["y"] = round(r["x"], 3), round(r["y"], 3)
    near = _neighbour(rot)
    n = len(rot)
    size = 2 * max(math.hypot(r["x"], r["y"]) for r in rot)
    d["wheelbase_mm"] = round(size, 2)
    how["wheelbase_mm"] = "fact" if _num(facts, "wheelbase_mm") else how["rotor_positions"]

    D = put("propeller_diameter_mm", 0.9 * near)
    d["blade_count"] = int(_num(facts, "blade_count") or 2)
    how["blade_count"] = "fact" if "blade_count" in facts else "guess"
    md = put("motor_diameter_mm", 0.12 * D)
    mh = put("motor_height_mm", 0.10 * D)
    fw = _num(facts, "frame_width_mm")
    d["mount_mm"], how["mount_mm"] = round(1.5 * md, 2), "guess"
    if fw:
        m = fw - span("x")
        if 0.8 * md <= m <= 1.15 * md:
            d["mount_mm"], how["mount_mm"] = round(0.85 * md, 2), "guess"       # いちばん外はモータ
        elif 0.8 * md <= m <= 4 * md:
            d["mount_mm"], how["mount_mm"] = round(m, 2), "calc"
        else:
            c.errors.append(f"全幅 {fw:g} とモータ中心間 {span('x'):.1f} の差が {m:.1f} で、モータ（φ{md:g}）と合わない。"
                            "プロペラ込みか、折りたたみ時の寸法でないか")
    bw = put("body_width_mm", (0.42 if n <= 4 else 0.34) * size)
    bl = put("body_length_mm", 1.1 * bw)
    bh = put("body_height_mm", 0.38 * bw)
    aw = put("arm_width_mm", (0.09 if n <= 4 else 0.045) * size)
    at = put("arm_thickness_mm", aw if c.look["arm_style"] == "tube" else 0.6 * aw)
    given = {k: _num(facts, k) for k in ("arm_height_mm", "motor_top_mm", "propeller_plane_mm")}
    mount_h = 1.3 * at
    if given["arm_height_mm"] and given["motor_top_mm"]:
        mount_h = 2 * (given["motor_top_mm"] - mh - given["arm_height_mm"])      # モータ台がアームとモータの間を埋める
        if mount_h < 0.5 * at:
            c.errors.append(f"モータの上面 {given['motor_top_mm']:g} − モータの高さ {mh:g} が、アームの中心 {given['arm_height_mm']:g} に近すぎる")
            return
    d["mount_height_mm"], how["mount_height_mm"] = round(mount_h, 2), "guess"

    # 高さ: アームの中心 → モータ台 → モータ → ハブ（上端 = プロペラの上端）
    hub = put("hub_height_mm", min(max(3.0, 0.06 * D), 14.0))
    stack = d["mount_height_mm"] / 2 + mh + 1.25 * hub
    no_gear = c.look["gear"] == "none"
    clear = 0.0 if no_gear else _num(facts, "body_clearance_mm")
    H = _num(facts, "height_mm")
    top = facts.get("height_mm", {}).get("top", "propeller")
    if H is None:
        # 全高が分からなければ、アームが胴体の中心の高さに付くように決める
        H = stack + (max(0.45 * size - stack, 0.6 * bh + 0.1 * size) if clear is None else clear + bh / 2)
        how["height_mm"] = "guess"
    else:
        how["height_mm"] = "guess" if facts["height_mm"]["kind"] == "assumed" else "fact"
    d["height_mm"] = round(H, 2)
    # プロペラ面・アームは、資料の値 → 全高・ほかの部品からの順に決める
    plane, motor_top = given["propeller_plane_mm"], given["motor_top_mm"]
    if plane is None and top == "propeller":
        plane = H - hub / 2
    if given["arm_height_mm"]:
        arm_z = given["arm_height_mm"]
    elif motor_top:
        arm_z = motor_top - mh - d["mount_height_mm"] / 2
    elif plane is not None:
        arm_z = plane + hub / 2 - stack
    else:
        arm_z = H - bh / 2
    motor_center = motor_top - mh / 2 if motor_top else arm_z + d["mount_height_mm"] / 2 + mh / 2
    if plane is None:
        plane = motor_center + mh / 2 + 0.75 * hub
    if top == "body":
        body_z = H - bh / 2
    else:
        body_z = arm_z if clear is None else clear + bh / 2
    gap = plane - hub / 2 - motor_center - mh / 2
    if gap < 0:
        c.errors.append(f"プロペラのハブの下（{plane - hub / 2:.1f}）が、モータの上面（{motor_center + mh / 2:.1f}）より低い。高さの値を見直す")
    elif gap > max(hub, 0.4 * mh):
        c.warnings.append(f"モータの上面とプロペラのハブの間が {gap:.0f} mm 空く。全高・アーム・モータの高さの資料が食い違っていないか")
    if top == "propeller" and "height_mm" in facts and abs(plane + hub / 2 - H) > max(5.0, 0.5 * hub):
        c.errors.append(f"全高 {H:g} と、プロペラ面 {plane:g} ＋ハブの半分 {hub / 2:g} が合わない（ハブの厚さは hub_height_mm）")
    if clear is not None and top == "body" and abs(body_z - bh / 2 - clear) > 5:
        c.errors.append(f"全高 {H:g} − 胴体の高さ {bh:g} が、胴体の下のすき間 {clear:g} と合わない")
    d["body_center_mm"], d["arm_center_mm"] = round(body_z, 2), round(arm_z, 2)
    d["body_clearance_mm"] = round(body_z - bh / 2, 2)
    how["body_clearance_mm"] = "fact" if _num(facts, "body_clearance_mm") is not None else "calc"
    d["hub_mm"] = round(hub, 2)
    d["motor_center_mm"] = round(motor_center, 2)
    for k, v in (("arm_height_mm", arm_z), ("motor_top_mm", motor_center + mh / 2), ("propeller_plane_mm", plane)):
        put(k, v, "calc")
    pipe = put("gear_pipe_mm", max(3.0, 0.028 * size))
    d["pipe_mm"] = pipe
    if "center_of_mass_height_mm" in facts:
        put("center_of_mass_height_mm", 0.0)
    put("gear_width_mm", max(1.0 * bw, 0.5 * size))
    put("gear_length_mm", max(1.0 * bl, 0.5 * size))
    if "mass_kg" in facts:
        d["mass_kg"] = _num(facts, "mass_kg")
        how["mass_kg"] = "fact"

    if not no_gear and d["body_clearance_mm"] < 2 * pipe:
        c.errors.append(f"胴体の下が地面から {d['body_clearance_mm']:.0f} mm しかなく、脚が入らない。全高・胴体の高さ・モータの高さを見直す"
                        "（脚のない機体なら look.gear: none）")
    if abs(arm_z - body_z) > bh / 2 - at / 4:
        c.errors.append(f"アームの高さ（接地面から {arm_z:.0f}）が胴体（{body_z - bh / 2:.0f}〜{body_z + bh / 2:.0f}）から外れる。"
                        "body_clearance_mm・motor_height_mm・body_height_mm のどれかを見直す")


def _consistency(c: Checked, facts: dict[str, Any]) -> None:
    """資料どうしの突き合わせ。値を 2 通りの道から出して比べる。"""
    d, rot = c.dims, c.rotors
    span = {"width": max(r["x"] for r in rot) - min(r["x"] for r in rot),
            "length": max(r["y"] for r in rot) - min(r["y"] for r in rot)}
    pairs = []
    for axis, s in span.items():
        pairs += [(f"motor_span_{axis}_mm", s), (f"frame_{axis}_mm", s + max(d["mount_mm"], d["motor_diameter_mm"])),
                  (f"total_{axis}_mm", s + d["propeller_diameter_mm"])]
    pairs.append(("wheelbase_mm", d["wheelbase_mm"]))
    for name, calc in pairs:
        v = _num(facts, name)
        if v is None or facts[name]["kind"] == "assumed":
            continue
        tol = 2 * tolerance(facts[name], v)
        if abs(v - calc) > tol:
            c.errors.append(f"{FACTS[name]} の資料の値 {v:g} が、ほかの値からの計算 {calc:.1f} と合わない（許容 ±{tol:.1f}）")
    for name, f in facts.items():
        if f.get("state") == "folded":
            c.warnings.append(f"{name} は折りたたみ時の値なので使わない")
    gap = _neighbour(rot) - d["propeller_diameter_mm"]
    if gap <= 0:
        c.errors.append(f"隣のプロペラがぶつかる（{-gap:.1f} mm 重なる）。単位（インチ）・軸距を確かめる")
    elif gap < 0.02 * d["propeller_diameter_mm"]:
        c.warnings.append(f"隣のプロペラとのすき間が {gap:.1f} mm しかない")
    body_top = d["body_center_mm"] + d["body_height_mm"] / 2
    if body_top > d["propeller_plane_mm"] - d["hub_mm"] / 2:
        for r in rot:
            inner = math.hypot(max(abs(r["x"]) - d["body_width_mm"] / 2, 0), max(abs(r["y"]) - d["body_length_mm"] / 2, 0))
            if inner < d["propeller_diameter_mm"] / 2:
                c.errors.append(f"プロペラが胴体に当たる（{r['id']}。胴体の上面 {body_top:.0f}、プロペラ面 {d['propeller_plane_mm']:.0f}）")
                break
    if c.look["guard"] and _neighbour(rot) < 1.14 * d["propeller_diameter_mm"]:
        c.warnings.append("ガードどうしが重なる")
