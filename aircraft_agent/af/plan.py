"""諸元表から、生成用の設定（build_drone.py の YAML）と受け入れ基準を作る。

★ 受け入れ基準の数値は**資料の値（facts）だけ**から作る。推定値や出来上がったモデルからは作らない。
"""
from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .spec import Checked, _num, tolerance
from .util import REPO, AfError, rel, sha256

MARK = "# ★ af plan が作ったファイル。直接直さず、諸元表の overrides に書いて af plan をやり直す。"


@dataclass
class Paths:
    """1 機体のファイルの置き場。publish: false の機体は、全部を git に入れない input/ の下に置く。"""
    id: str
    publish: bool

    @property
    def private(self) -> Path:
        return REPO / "input/aircraft" / self.id

    @property
    def spec(self) -> Path:
        return self.private / "aircraft.yaml"

    @property
    def public_spec(self) -> Path | None:
        return REPO / f"config/aircraft/{self.id}.yaml" if self.publish else None

    @property
    def model(self) -> Path:
        return REPO / f"config/{self.id}_model.yaml" if self.publish else self.private / "model.yaml"

    @property
    def acceptance(self) -> Path:
        return REPO / f"config/acceptance/{self.id}.yaml" if self.publish else self.private / "acceptance.yaml"

    @property
    def parts(self) -> Path:
        """専用部品のスクリプト。公開機体は、諸元表と同じフォルダのものを config/ に写す。"""
        return REPO / f"config/aircraft/{self.id}_parts.py" if self.publish else self.private / "parts_built.py"

    @property
    def out(self) -> Path:
        return REPO / f"output/{self.id}_parametric" if self.publish else self.private / "output"

    @property
    def glb(self) -> Path:
        return self.out / f"{self.id}.glb"


def paths(spec: dict[str, Any]) -> Paths:
    return Paths(spec["id"], spec.get("publish", True))


def _r(v: float) -> float:
    return round(float(v), 3)


def merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """辞書は重ねる。リストは置き換え、`名前+` と書いたリストは後ろに足す。"""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if k.endswith("+"):
            out[k[:-1]] = [*(out.get(k[:-1]) or []), *copy.deepcopy(v)]
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def model_config(c: Checked, p: Paths) -> dict[str, Any]:
    d, look, rot, col = c.dims, c.look, c.rotors, c.look["colors"]
    facts = c.spec["facts"]
    origin = _r(d["body_center_mm"])                      # 原点 = 推定重心 = 胴体の中心の高さ
    z = lambda ground: _r(ground - origin)                # noqa: E731  接地面からの高さ → 設定の Z
    D, hub, pipe = d["propeller_diameter_mm"], d["hub_mm"], d["pipe_mm"]
    bw, bl, bh = d["body_width_mm"], d["body_length_mm"], d["body_height_mm"]
    size = d["wheelbase_mm"]
    motor_top = d["motor_center_mm"] + d["motor_height_mm"] / 2

    cfg: dict[str, Any] = {
        "template_file": "config/drone_templates/multirotor_base.yaml",
        "schema_version": "1.1",
        "subject_id": p.id,
        "units": "mm",
        "dimensions_provisional": True,
        "coordinate_system": {"right_axis": "+X", "front_axis": "+Y", "up_axis": "+Z",
                              "root_origin": "estimated_center_of_mass", "root_height_above_ground_mm": origin},
        "layout": {"mode": "explicit", "motor_axis_z_mm": z(d["propeller_plane_mm"]),
                   "motor_positions_mm": {r["id"]: [r["x"], r["y"]] for r in rot}},
        "body": {"shape": look["body_shape"], "material": col["body"],
                 "width_mm": bw, "length_mm": bl, "height_mm": bh, "center_z_mm": z(d["body_center_mm"])},
        "motor_mount": {"enabled": True, "dimensions_mm": [d["mount_mm"], d["mount_mm"], d["mount_height_mm"]],
                        "center_z_mm": z(d["arm_center_mm"]), "bevel_mm": _r(0.15 * d["mount_height_mm"]), "material": col["arm"],
                        "shape": look["mount_shape"]},
        "motor": {"housing_diameter_mm": d["motor_diameter_mm"], "housing_height_mm": d["motor_height_mm"],
                  "center_z_mm": z(d["motor_center_mm"]), "shaft_diameter_mm": _r(max(1.0, 0.18 * d["motor_diameter_mm"])),
                  # 軸はプロペラ面から下へ伸びる。モータの上面に少し入れて、すき間をなくす
                  "shaft_height_mm": _r(d["propeller_plane_mm"] - motor_top + 0.1 * d["motor_height_mm"]),
                  "material": col["motor"]},
        "propeller": {"diameter_mm": D, "hub_diameter_mm": _r(max(4.0, 0.09 * D)), "hub_height_mm": hub,
                      "blade_count": d["blade_count"], "blade_root_width_mm": _r(0.092 * D), "blade_tip_width_mm": _r(0.05 * D),
                      "blade_thickness_mm": _r(max(0.8, 0.0105 * D)), "blade_root_radius_mm": _r(0.35 * max(4.0, 0.09 * D)),
                      "center_z_mm": z(d["propeller_plane_mm"]),
                      "directions": {r["id"]: r["dir"] for r in rot},
                      "direction_source": "px4_default" if all(r["px4"] for r in rot) else "assumed"},
        "guard": {"enabled": False},
        "landing": {"enabled": False},
        "structure": {"enabled": False, "show_grooves": False, "members": []},
        "equipment": {"struts": [], "boxes": [], "cameras": []},
        "lights": [],
        "physics": {"center_of_mass_mm": [0.0, 0.0, z(d.get("center_of_mass_height_mm", origin))], "center_of_mass_source": "estimated",
                    "mass_g": _r(d["mass_kg"] * 1000) if "mass_kg" in d else None, "inertia_source": "pending"},
        "output": {"directory": rel(p.out), "blend": f"{p.id}.blend", "glb": f"{p.id}.glb", "render_resolution": 640,
                   "render_views_follow_front_axis": True, "render_iso": True, "recalculate_normals": True},
    }
    if all(r["px4"] for r in rot):
        cfg["propeller"]["px4_motor_map"] = {r["id"]: r["px4"] for r in rot}

    # 胴体
    if look["body_shape"] == "rounded_box":
        cfg["body"]["bevel_mm"] = _r(0.22 * min(bw, bl, bh))
    elif look["body_shape"] == "lofted":
        cfg["body"].update(longitudinal_segments=24, radial_segments=36, width_profile_power=0.45,
                           height_profile_power=0.6, cross_section_power=0.7)
    elif look["body_shape"] == "dome_shell":
        cfg["body"]["dome_shell"] = {
            "plan_exponent": 3.2, "plan_segments": 72, "front_width_ratio": 0.92, "bottom_ratio": 0.88,
            "belt_height_mm": _r(0.3 * bh), "corner_steps": 4, "dome_power": 0.55, "top_flat_ratio": 0.3, "dome_steps": 12}

    elif look["body_shape"] == "profile":
        cfg["body"]["sections"] = look["body_sections"]
    if c.spec.get("parts"):
        cfg["custom_parts"] = {"script": rel(p.parts), "params": c.spec["parts"].get("params") or {}}

    # アーム: 付け根は胴体の中から
    radius = min(math.hypot(r["x"], r["y"]) for r in rot)
    root = _r(min(0.5, 0.3 * min(bw, bl) / radius))
    aw, at = d["arm_width_mm"], d["arm_thickness_mm"]
    if look["arm_style"] == "tube":
        cfg["arm"] = {"enabled": True, "style": "tube", "tube_diameter_mm": aw, "root_fraction": root,
                      "center_z_mm": z(d["arm_center_mm"]), "material": col["arm"]}
    else:
        cfg["arm"] = {"enabled": True, "root_width_mm": _r(1.1 * aw), "tip_width_mm": _r(0.9 * aw), "thickness_mm": at,
                      "root_fraction": root, "center_z_mm": z(d["arm_center_mm"]), "solid_material": col["arm"]}

    # 脚。支柱の上の端は、どの胴体の形でも中に入る高さ（中心より少し下）まで差し込む
    gw, gl, top = d["gear_width_mm"], d["gear_length_mm"], z(d["body_center_mm"] - 0.15 * bh)
    members, struts = cfg["structure"]["members"], cfg["equipment"]["struts"]
    if look["gear"] in ("skid", "t_skid"):
        cfg["structure"]["enabled"] = True
        for side, sx in (("r", 1), ("l", -1)):
            x = _r(sx * (gw - pipe) / 2)
            members.append({"id": f"skid_{side}", "shape": "cylinder", "profile": "skid", "material": col["gear"],
                            "dimensions_mm": [pipe, pipe, gl], "location_mm": [x, 0.0, z(pipe / 2)], "rotation_deg": [90.0, 0.0, 0.0]})
            if look["gear"] == "t_skid":
                struts.append({"id": f"skid_strut_{side}", "part_type": "skid_strut", "material": col["gear"], "diameter_mm": _r(1.3 * pipe),
                               "start_mm": [_r(sx * 0.3 * bw), 0.0, top], "end_mm": [x, 0.0, z(pipe / 2)]})
                continue
            for end, sy in (("f", 1), ("r", -1)):
                struts.append({"id": f"skid_strut_{end}{side}", "part_type": "skid_strut", "material": col["gear"],
                               "diameter_mm": _r(0.9 * pipe), "start_mm": [_r(sx * 0.28 * bw), _r(sy * 0.28 * bl), top],
                               "end_mm": [x, _r(sy * min(0.32 * gl, 0.4 * bl)), z(pipe / 2)]})
    elif look["gear"] == "legs":
        cfg["structure"]["enabled"] = True
        foot = 1.6 * pipe
        for side, sx in (("r", 1), ("l", -1)):
            for end, sy in (("f", 1), ("r", -1)):
                x, y = _r(sx * (gw - foot) / 2), _r(sy * (gl - foot) / 2)
                members.append({"id": f"foot_{end}{side}", "shape": "cylinder", "profile": "foot", "material": "black",
                                "dimensions_mm": [_r(foot), _r(foot), _r(1.05 * foot)], "location_mm": [x, y, z(0.525 * foot)]})
                struts.append({"id": f"leg_{end}{side}", "part_type": "landing_leg", "material": col["gear"], "diameter_mm": pipe,
                               "start_mm": [_r(sx * 0.28 * bw), _r(sy * 0.28 * bl), top], "end_mm": [x, y, z(0.6 * foot)]})
    elif look["gear"] == "motor_legs":
        foot_h = 0.8 * pipe
        leg = d["arm_center_mm"] - foot_h * 0.5
        cfg["landing"] = {"enabled": True, "leg_diameter_mm": pipe, "leg_height_mm": _r(leg),
                          "leg_center_z_mm": z(foot_h * 0.5 + leg / 2), "foot_diameter_mm": _r(1.7 * pipe),
                          "foot_height_mm": _r(foot_h), "foot_center_z_mm": z(foot_h / 2), "foot_material": "black"}

    # カメラ: 胴体の下・前寄り。−90〜+30° 傾けても、胴体と地面に当たらない大きさにする
    if look["camera"] == "gimbal":
        plate = 0.03 * bh + 2.0
        clear = d["body_clearance_mm"]
        r_max = (clear - plate - 12.0) / 2
        s = min(0.25 * bw, r_max / 0.72)
        if s < 0.08 * bw:
            raise AfError(f"胴体の下が {clear:.0f} mm しかなく、カメラが入らない（look.camera: none にするか、脚を高くする）")
        rad, y = 0.72 * s, _r(0.24 * bl)
        under = clear - plate
        pivot = under - rad - 2.0
        w = _r(1.1 * s)
        cfg["equipment"]["boxes"] += [
            {"id": "gimbal_mount", "part_type": "gimbal", "material": "dark", "bevel_mm": _r(0.04 * s),
             "dimensions_mm": [_r(w + 0.35 * s), _r(0.8 * s), _r(d["body_center_mm"] - under)],
             "location_mm": [0.0, y, z((d["body_center_mm"] + under) / 2)]},
            *({"id": f"gimbal_yoke_{k}", "part_type": "gimbal", "material": "dark", "bevel_mm": _r(0.02 * s),
               "dimensions_mm": [_r(0.09 * s), _r(0.4 * s), _r(under - pivot + 0.15 * s)],
               "location_mm": [_r(sx * (w / 2 + 0.1 * s)), y, z((under + pivot - 0.15 * s) / 2)]} for k, sx in (("r", 1), ("l", -1)))]
        struts.append({"id": "gimbal_axle", "part_type": "gimbal", "material": "dark", "diameter_mm": _r(0.12 * s),
                       "start_mm": [_r(-w / 2 - 0.1 * s), y, z(pivot)], "end_mm": [_r(w / 2 + 0.1 * s), y, z(pivot)]})
        cfg["equipment"]["cameras"].append(
            {"id": "main", "pivot_name": "gimbal_pitch", "location_mm": [0.0, y, z(pivot)], "shape": "rounded_box",
             "housing_dimensions_mm": [w, _r(s), _r(0.95 * s)], "bevel_mm": _r(0.13 * s), "aim_vector": [0.0, 1.0, 0.0],
             "lens_diameter_mm": _r(0.55 * s), "glass_diameter_mm": _r(0.4 * s), "lens_depth_mm": _r(0.08 * s),
             "lens_center_offset_mm": _r(0.52 * s), "field_of_view_deg": 84.0, "movable": True, "rotation_axis": "+X",
             "tilt_range_deg": 120.0, "pitch_range_deg": [-90.0, 30.0]})
    if look["guard"]:
        tube = _r(max(1.5, 0.02 * D))
        cfg["guard"] = {"enabled": True, "size_mode": "explicit", "outer_diameter_mm": _r(1.06 * D + 2 * tube),
                        "tube_diameter_mm": tube, "center_z_mm": z(d["propeller_plane_mm"]), "strut_count": 3,
                        "strut_radius_mm": _r(0.35 * tube), "strut_start_z_mm": z(d["motor_center_mm"]),
                        "strut_end_z_mm": z(d["propeller_plane_mm"] - tube / 2), "strut_style": "bent",
                        "strut_knee_radius_mm": _r(0.53 * D), "strut_knee_z_mm": z(d["motor_center_mm"])}
    if look["lights"]:
        s = _r(0.33 * d["mount_mm"])
        for r in rot:
            if abs(r["y"]) > 0.1 * size:
                cfg["lights"].append({"id": f"arm_{r['id']}", "part_type": "led", "material": "signal_red" if r["y"] > 0 else "signal_green",
                                      "size_mm": [s, s, _r(0.3 * s)], "bevel_mm": _r(0.08 * s),
                                      "location_mm": [r["x"], r["y"], z(d["arm_center_mm"] - d["mount_height_mm"] / 2)]})

    used = {m["material"] for m in members + struts} | {cfg[k].get("material") for k in ("body", "motor", "motor_mount", "arm")} | {cfg["arm"].get("solid_material")}
    cfg["materials"] = sorted(m for m in used if m and m.startswith("#"))

    # 生成器の自己検査で使う寸法（資料の値だけ）
    cfg["measurements"] = {}
    for name in ("body_width_mm", "body_length_mm", "body_height_mm"):
        if name in facts and tolerance(facts[name], _num(facts, name)) is not None:
            v = _num(facts, name)
            cfg["measurements"][name] = {"value": v, "source": facts[name]["kind"], "tolerance_mm": _r(tolerance(facts[name], v))}
    return merge(cfg, (c.spec.get("overrides") or {}).get("model") or {})


def acceptance(c: Checked, p: Paths) -> dict[str, Any]:
    facts, look, rot = c.spec["facts"], c.look, c.rotors
    ids = [r["id"] for r in rot]

    def item(name: str, **extra: Any) -> dict[str, Any] | None:
        v = _num(facts, name)
        tol = None if v is None else tolerance(facts[name], v)
        return None if tol is None else {**extra, "value_mm": _r(v), "tolerance_mm": _r(tol)}

    checks: dict[str, Any] = {}
    wb = item("wheelbase_mm")
    if wb and "motor_positions_mm" not in facts and len(rot) % 2 == 0:
        checks["rotor_radius"] = {"value_mm": _r(wb["value_mm"] / 2), "tolerance_mm": _r(wb["tolerance_mm"] / 2)}
    if facts.get("motor_positions_mm", {}).get("kind") not in (None, "assumed"):
        checks["rotor_positions"] = {"positions_mm": {r["id"]: [r["x"], r["y"]] for r in rot},
                                     "tolerance_mm": tolerance(facts["motor_positions_mm"], 0.0)}
    if item("propeller_diameter_mm"):
        checks["propeller_diameter"] = item("propeller_diameter_mm")
    mounts = [r"motor_mount_r\d+", r"motor_r\d+"]
    feet = {"skid": [r"frame_skid_[lr]"], "t_skid": [r"frame_skid_[lr]"], "legs": [r"frame_foot_.*"], "motor_legs": [r"foot_r\d+"], "none": ["body_core"]}[look["gear"]]
    ext = {
        "frame_width": item("frame_width_mm", parts=mounts, axis="x"), "frame_length": item("frame_length_mm", parts=mounts, axis="y"),
        "body_width": item("body_width_mm", parts=["body_core"], axis="x"), "body_length": item("body_length_mm", parts=["body_core"], axis="y"),
        "body_height": item("body_height_mm", parts=["body_core"], axis="z"),
        "arm_thickness": item("arm_thickness_mm", parts=["arm_r1"], axis="z"),
        "motor_diameter": item("motor_diameter_mm", parts=["motor_r1"], axis="x"), "motor_height": item("motor_height_mm", parts=["motor_r1"], axis="z"),
        "gear_width": item("gear_width_mm", parts=feet, axis="x") if look["gear"] in ("skid", "t_skid", "legs") else None,
        "gear_length": item("gear_length_mm", parts=feet, axis="y") if look["gear"] in ("skid", "t_skid", "legs") else None,
    }
    checks["extents"] = {k: v for k, v in ext.items() if v}
    top = facts.get("height_mm", {}).get("top")
    if item("height_mm"):
        checks["top_heights"] = {"height": item("height_mm", parts=[r"rotor_r\d+_.*"] if top == "propeller" else ["body_.*"])}
    if item("motor_top_mm"):
        checks.setdefault("top_heights", {})["motor_top"] = item("motor_top_mm", parts=[r"motor_r\d+"])
    if item("body_clearance_mm") and look["gear"] != "none":
        checks["bottom_heights"] = {"body_clearance": item("body_clearance_mm", parts=["body_core"])}
    # ここから下は寸法ではなく、組み立てとして正しいか
    checks["rotation_directions"] = {r["id"]: r["dir"] for r in rot}
    checks["propeller_clearance"] = {"min_neighbour_gap_mm": 1.0, "vertical_margin_mm": 1.0}
    if look["guard"]:
        checks["guard_clearance"] = {"min_gap_mm": 1.0}
        checks["propeller_clearance"]["ignore_parts"] = [r"guard_r\d+.*"]   # ガードは guard_clearance で見る
    if look["camera"] == "gimbal":
        checks["gimbal_sweep"] = {"node": "gimbal_pitch", "axis": "X", "range_deg": [-90, 30],
                                  "static_parts": [r"equipment_gimbal_mount", "body_core"], "min_gap_mm": 1.0, "min_ground_mm": 5.0}
    checks["stack_contacts"] = [["motor_mount_{r}", "motor_{r}"], ["motor_{r}", "motor_{r}_shaft"], ["motor_{r}_shaft", "rotor_{r}_hub"]]
    checks["ground_contact"] = {"feet": feet, "count": {"skid": 2, "t_skid": 2, "legs": 4, "motor_legs": len(rot), "none": 1}[look["gear"]],
                                "tolerance_mm": 0.5, "origin_height_mm": _r(c.dims["body_center_mm"])}
    spins = r"rotor_r\d+_spin"
    checks["names"] = {"required": [spins, "body_core", "collision_.*", "center_of_mass", "drone_root",
                                    *(["gimbal_pitch"] if look["camera"] == "gimbal" else [])], "counts": {spins: len(rot)}}
    checks["triangles"] = {"max_visual": 20000 if len(rot) <= 4 else 30000}
    checks["surfaces"] = {"ignore_parts": []}
    checks["connected"] = {"root": "body_core", "tolerance_mm": 0.3}
    spec = {"subject_id": p.id, "glb": rel(p.glb), "rotors": ids, "checks": checks}
    return merge(spec, (c.spec.get("overrides") or {}).get("acceptance") or {})


def public_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """公開用の写し。出どころは種類だけを残し、URL・ファイル名・自由文を外す。"""
    types = {k: v["type"] for k, v in (spec.get("sources") or {}).items()}
    facts = {}
    for name, f in spec["facts"].items():
        facts[name] = {k: v for k, v in f.items() if k in ("value", "unit", "kind", "top", "state", "tolerance_mm")}
        if f.get("from") in types:
            facts[name]["from"] = types[f["from"]]
    out = {"id": spec["id"], "kind": spec.get("kind", "multirotor"), "facts": facts}
    look = {k: v for k, v in (spec.get("look") or {}).items() if k != "note"}
    if look:
        out["look"] = look
    if spec.get("flight"):
        out["flight"] = {name: {**{k: f[k] for k in ("value", "kind") if k in f}, **({"from": types[f["from"]]} if f.get("from") in types else {})}
                         for name, f in spec["flight"].items()}
    if spec.get("parts"):
        out["parts"] = {**spec["parts"], "script": f"{spec['id']}_parts.py"}
    if spec.get("overrides"):
        out["overrides"] = spec["overrides"]
    return out


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: Any) -> bool:
        return True


def _text(data: dict[str, Any], note: str) -> str:
    return _marked(yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=140, default_flow_style=None), note)


def _marked(body: str, note: str) -> str:
    return f"{MARK}\n# {note}\n# 中身の指紋: {sha256(body.encode())[:16]}\n{body}"


def _writable(path: Path) -> str | None:
    """上書きしてよいか。だめなら理由。"""
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    if not text.startswith(MARK):
        return "af plan が作ったものではない"
    m = re.search(r"^# 中身の指紋: (\w+)\n", text, re.M)
    if not m or sha256(text[m.end():].encode())[:16] != m.group(1):
        return "手で直されている（直した内容を諸元表の overrides に移す）"
    return None


def write(c: Checked, force: bool = False, folder: Path | None = None) -> list[Path]:
    """folder: 諸元表のあるフォルダ（parts.script を探す。既定は input/aircraft/<id>）。"""
    p = paths(c.spec)
    files = [(p.model, _text(model_config(c, p), f"{p.id} の生成用の設定。Z は推定重心（接地面から {c.dims['body_center_mm']:g} mm）が 0")),
             (p.acceptance, _text(acceptance(c, p), f"{p.id} の受け入れ基準。寸法の基準は資料にある値だけ"))]
    if p.public_spec:
        files.append((p.public_spec, _text(public_spec(c.spec), f"{p.id} の諸元表（公開用の写し）")))
    if c.spec.get("parts"):
        src = (folder or p.private) / c.spec["parts"]["script"]
        if not src.is_file():
            raise AfError(f"parts.script がない: {src}")
        files.append((p.parts, _marked(src.read_text(encoding="utf-8").replace("\r\n", "\n"), f"{p.id} の専用部品（{src.name} の写し）")))
    blocked = [f"{rel(f)}: {why}" for f, _ in files if (why := _writable(f))]
    if blocked and not force:
        raise AfError("上書きしない:\n  " + "\n  ".join(blocked))
    for f, text in files:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")
    return [f for f, _ in files]
