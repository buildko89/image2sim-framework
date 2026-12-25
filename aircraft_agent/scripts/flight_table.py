"""Blender の中で動く。blend2mjcf.py の前に、飛行に要る目印を置き、質量表を作る（.blend は保存しない）。

    blender --background <機体.blend> --python flight_table.py --python blend2mjcf.py -- …（blend2mjcf.py の引数）
環境変数 AF_FLIGHT に、af が書いた JSON の場所を渡す。

質量: 電池・モータ・プロペラは与えられた値。残りの 3 割は配線・ESC などとして胴体に置き、7 割を、殻・板・管なので部品の表面積に比例させて分ける。
"""
import json
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

job = json.loads(Path(os.environ["AF_FLIGHT"]).read_text(encoding="utf-8"))
sys.path.insert(0, job["tools"])
import blend2mjcf as b2m  # noqa: E402

bpy.context.view_layer.update()


def box(objects):
    pts = [o.matrix_world @ Vector(c) for o in objects for c in o.bound_box]
    return Vector([min(p[i] for p in pts) for i in range(3)]), Vector([max(p[i] for p in pts) for i in range(3)])


def middle(types, default):
    found = [o for o in bpy.data.objects if o.type == "MESH" and o.get("part_type") in types]
    if not found:
        return default
    a, b = box(found)
    return (a + b) / 2


def anchor(name, position):
    if name not in bpy.data.objects:
        o = bpy.data.objects.new(name, None)
        bpy.context.scene.collection.objects.link(o)
        o.location = position


lo, hi = box([bpy.data.objects["body_core"]])
center = (lo + hi) / 2
anchor("equipment_flight_computer", middle(("flight_controller", "flight_computer"), center))
anchor("equipment_gps_left_head", middle(("gps",), Vector((center.x, center.y, hi.z))))
anchor("range_finder_anchor", Vector((center.x, center.y, lo.z - 0.005)))
bpy.data.objects["drone_root"]["propeller_diameter_mm"] = job["propeller_diameter_mm"]
bpy.context.view_layer.update()

# 質量 1 の表で変換器に部品を拾わせ、同じ数え方で割り振る
def surface(name):
    """見た目の部品の表面積 [m²]。当たり判定の箱なら、元の部品で測る。"""
    visual = b2m.COLLISION_TO_VISUAL_OVERRIDE.get(name, name.replace("collision_", "", 1))
    o = bpy.data.objects.get(visual) or bpy.data.objects[name]
    scale = o.matrix_world.to_scale()
    return sum(p.area for p in o.data.polygons) * abs(scale.x * scale.y * scale.z) ** (2 / 3)


profiles = {str(o["profile"]) for o in bpy.data.objects if o.get("profile")}
path = Path(job["mass_table"])
path.write_text(json.dumps({"linear_density_kg_per_m": {p: {"value": 1.0} for p in profiles}, "part_mass_kg": {},
                            "default_part_mass_kg": {"value": 1.0}}), encoding="utf-8")
table = b2m.MassTable(str(path))
collision, accounted = b2m.collect_collision_geoms(table)
groups = {}      # (part か line, 名前) → 個数か長さの合計、表面積の合計
for g in [*collision, *b2m.collect_inertial_geoms(table, accounted)]:
    source = g.get("mass_source") or ""
    kind, key = "part", g.get("part_type") or source.split("=", 1)[-1]
    if source and not source.startswith("part_type="):
        kind, key = "line", source.split(" ", 1)[0]
    if key in ("None", ""):
        key = "body"
    amount, area = groups.get((kind, key), (0.0, 0.0))
    groups[kind, key] = (amount + g["mass"], area + surface(g["name"]))

n = job["rotor_count"]
carrier = "battery" if ("part", "battery") in groups else "body"
rest = job["mass_kg"] - job["battery_mass_kg"] - n * (job["motor_mass_kg"] + job["propeller_mass_kg"])
own = ("motor_housing", "battery")                # 表面積の割り振りに入れない種類
area = sum(a for (_, key), (_, a) in groups.items() if key not in own)
parts, lines = {}, {}
for (kind, key), (amount, a) in groups.items():
    total = 0.0 if key in own else 0.7 * rest * a / area
    if (kind, key) == ("part", "body"):
        total += 0.3 * rest
    if key == "motor_housing":
        total = n * job["motor_mass_kg"]
    if (kind, key) == ("part", carrier):
        total += job["battery_mass_kg"]
    (lines if kind == "line" else parts)[key] = {"value": total / amount, "source": "af", "note": f"合計 {total:.4f} kg"}
if ("part", "body") not in groups or ("part", "motor_housing") not in groups:
    raise SystemExit("AF_ERROR 胴体かモータの部品が見つからない")
parts["rotor"] = {"value": job["propeller_mass_kg"], "source": "af", "note": "プロペラ 1 枚"}
path.write_text(json.dumps({
    "_comment": ["af fly が作った質量表。直接直さず、諸元表の flight に書く。",
                 f"全備 {job['mass_kg']} kg から電池・モータ・プロペラを引いた残り {rest:.3f} kg の 3 割を胴体に置き、7 割を部品の表面積に比例させて分けた見積り。"],
    "provisional": True, "schema_version": 1, "part_mass_kg": parts, "linear_density_kg_per_m": lines,
    "default_part_mass_kg": {"value": 0.0001}}, ensure_ascii=False, indent=1), encoding="utf-8")
print("AF_OK 質量表")
