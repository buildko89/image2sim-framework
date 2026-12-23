"""上から見て正六角形の殻（トレイ＋キャノピー）を作る —— `body.shape: hex_canopy`。

2026-12-21 新規（物流向け 6 発ヘキサ logi_hex6 のため）。
★ `build_drone.py` からは `body.shape == "hex_canopy"` のときだけ呼ばれる。**既存機体の出力は変わらない。**

形の作り方（+Y が機首・+Z が上。値は `body.hex_canopy` の mm）:
  * **トレイ**（`body_core`）: 正六角形（外接半径 `circumradius_mm`、頂点の向き `vertex_angle_deg`）の
    断面を高さ方向に並べた器。下端は `bottom_inset_mm` だけ絞り、上端に外へ張り出す縁
    （`lip_out_mm` × `lip_height_mm`）を付け、内側は厚み `wall_mm` で床 `floor_z_mm` まで掘る。
    → キャノピーを外したとき、上から電池と配線が見える。
  * **キャノピー**（`body_canopy`、`canopy: true` のときだけ）: 縁の上に載る六角形の蓋。
    上面は `top_inset_mm` だけ小さく、角を `rounding_steps` 段で丸める。
  * **ドーム**（`body_canopy_dome_N`、キャノピーがあるときだけ）: 蓋の上面に載る扁平な半球。
    頂点の高さが全高の上端（`overall_height`）になる。
  * **電池**（`body_battery_N`）: トレイの床に置く箱。キャノピーの有無にかかわらず作る（質量表のため）。
  * **アームのクランプ**（`body_arm_clamp_N`）: 六角形の各頂点に付くアルミの台座。
    `accent` を書くと、すぐ外側に差し色の帯（`body_arm_clamp_N_accent`）を付ける。
  すべてに part_type を付ける（下流の blend2mjcf.py が質量表で引くため）。
"""
from __future__ import annotations

import math
from typing import Any

import bpy


def _mm(v: float) -> float:
    return float(v) / 1000.0


def _link(obj: bpy.types.Object, collection: bpy.types.Collection, material: bpy.types.Material,
          parent: bpy.types.Object) -> bpy.types.Object:
    collection.objects.link(obj)
    if obj.type == "MESH":
        obj.data.materials.append(material)
    obj.parent = parent
    return obj


def _mesh(name: str, verts, faces, smooth: bool = False) -> bpy.types.Object:
    me = bpy.data.meshes.new(f"{name}_mesh")
    me.from_pydata(verts, [], faces)
    me.validate(verbose=False)
    me.update()
    for p in me.polygons:
        p.use_smooth = smooth
    return bpy.data.objects.new(name, me)


def _hex_lathe(profile: list[tuple[float, float]], vertex_angle: float,
               cap_start: bool, cap_end: bool) -> tuple[list, list]:
    """(外接半径, z) の列を正六角形の輪にして順につなぐ。両端は中心点でふさぐ。

    面の向き: 列を下（外側）から上・内側へたどると外向きになる。
    """
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    for r, z in profile:
        for k in range(6):
            a = vertex_angle + math.radians(60.0 * k)
            verts.append((r * math.cos(a), r * math.sin(a), z))
    for i in range(len(profile) - 1):
        for k in range(6):
            n = (k + 1) % 6
            faces.append((i * 6 + k, i * 6 + n, (i + 1) * 6 + n, (i + 1) * 6 + k))
    if cap_start:
        c = len(verts)
        verts.append((0.0, 0.0, profile[0][1]))
        for k in range(6):
            faces.append((c, (k + 1) % 6, k))
    if cap_end:
        last = (len(profile) - 1) * 6
        c = len(verts)
        verts.append((0.0, 0.0, profile[-1][1]))
        for k in range(6):
            faces.append((c, last + k, last + (k + 1) % 6))
    return verts, faces


def _dome(radius: float, height: float, center, rings: int = 6, segments: int = 24) -> tuple[list, list]:
    """底が平らな扁平半球（底面は閉じる）。"""
    cx, cy, cz = center
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    for i in range(rings):
        t = (math.pi / 2.0) * i / rings
        r = radius * math.cos(t)
        z = cz + height * math.sin(t)
        for j in range(segments):
            a = 2.0 * math.pi * j / segments
            verts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))
    for i in range(rings - 1):
        for j in range(segments):
            n = (j + 1) % segments
            faces.append((i * segments + j, i * segments + n, (i + 1) * segments + n, (i + 1) * segments + j))
    top = len(verts)
    verts.append((cx, cy, cz + height))
    last = (rings - 1) * segments
    for j in range(segments):
        faces.append((last + j, last + (j + 1) % segments, top))
    bottom = len(verts)
    verts.append((cx, cy, cz))
    for j in range(segments):
        faces.append((bottom, (j + 1) % segments, j))
    return verts, faces


def _box(sx: float, sy: float, sz: float, center, yaw: float = 0.0) -> tuple[list, list]:
    cx, cy, cz = center
    c, s = math.cos(yaw), math.sin(yaw)
    verts = []
    for dz in (-sz / 2.0, sz / 2.0):
        for dx, dy in ((-sx / 2, -sy / 2), (sx / 2, -sy / 2), (sx / 2, sy / 2), (-sx / 2, sy / 2)):
            verts.append((cx + dx * c - dy * s, cy + dx * s + dy * c, cz + dz))
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return verts, faces


def create_hex_canopy_body(name: str, body: dict[str, Any], collection: bpy.types.Collection,
                           material: bpy.types.Material, parent: bpy.types.Object,
                           material_lookup: dict[str, bpy.types.Material]) -> bpy.types.Object:
    cfg = body.get("hex_canopy", {})
    R = _mm(cfg.get("circumradius_mm", 175.0))
    va = math.radians(float(cfg.get("vertex_angle_deg", 0.0)))
    z_bot = _mm(cfg.get("tray_bottom_z_mm", -10.0))
    z_top = _mm(cfg.get("tray_top_z_mm", 90.0))
    z_floor = _mm(cfg.get("floor_z_mm", z_bot * 1000.0 + 8.0))
    inset = _mm(cfg.get("bottom_inset_mm", 20.0))
    inset_h = _mm(cfg.get("bottom_inset_height_mm", 25.0))
    lip = _mm(cfg.get("lip_out_mm", 8.0))
    lip_h = _mm(cfg.get("lip_height_mm", 12.0))
    wall = _mm(cfg.get("wall_mm", 6.0))

    # ── トレイ（外側の下端 → 縁 → 内側の床）。床の中心でふさぐ。
    tray_profile = [
        (R - inset, z_bot),
        (R, z_bot + inset_h),
        (R, z_top - lip_h),
        (R + lip, z_top - lip_h),
        (R + lip, z_top),
        (R - wall, z_top),
        (R - wall, z_floor),
    ]
    verts, faces = _hex_lathe(tray_profile, va, cap_start=True, cap_end=True)
    tray = _link(_mesh(name, verts, faces), collection, material, parent)
    tray["body_shape"] = "hex_canopy"
    tray["circumradius_mm"] = round(R * 1000.0, 3)

    # ── 電池（床に置く。キャノピーが無いと上から見える）
    battery_mat = material_lookup.get(str(cfg.get("battery_material", "battery")), material)
    for idx, bat in enumerate(cfg.get("batteries", []), start=1):
        sx, sy, sz = (_mm(v) for v in bat["dimensions_mm"])
        bx, by = (_mm(v) for v in bat.get("location_xy_mm", [0.0, 0.0]))
        verts, faces = _box(sx, sy, sz, (bx, by, z_floor + sz / 2.0))
        obj = _link(_mesh(f"body_battery_{idx}", verts, faces), collection, battery_mat, parent)
        obj["part_type"] = "battery"

    # ── アームのクランプ（各頂点）
    clamp = cfg.get("arm_clamp")
    if clamp:
        clamp_mat = material_lookup.get(str(clamp.get("material", "aluminum")), material)
        cl, cw, ch = (_mm(v) for v in clamp["dimensions_mm"])
        cz = _mm(clamp["center_z_mm"])
        cr = R + _mm(clamp.get("radial_offset_mm", 0.0))
        for k in range(6):
            a = va + math.radians(60.0 * k)
            verts, faces = _box(cl, cw, ch, (cr * math.cos(a), cr * math.sin(a), cz), yaw=a)
            obj = _link(_mesh(f"body_arm_clamp_{k + 1}", verts, faces), collection, clamp_mat, parent)
            obj["part_type"] = "arm_clamp"
            # 差し色の帯（クランプのすぐ外側でアームを巻く。写真のオレンジの留め具）
            accent = clamp.get("accent")
            if accent:
                al, aw, ah = (_mm(v) for v in accent["dimensions_mm"])
                ar = cr + _mm(accent.get("radial_offset_mm", 0.0))
                accent_mat = material_lookup.get(str(accent.get("material", "orange")), clamp_mat)
                verts, faces = _box(al, aw, ah, (ar * math.cos(a), ar * math.sin(a), cz), yaw=a)
                obj = _link(_mesh(f"body_arm_clamp_{k + 1}_accent", verts, faces), collection, accent_mat, parent)
                obj["part_type"] = "arm_clamp"

    # ── キャノピー（蓋）とドーム
    if bool(cfg.get("canopy", True)):
        canopy_mat = material_lookup.get(str(cfg.get("canopy_material", body.get("material", "white"))), material)
        z_can = _mm(cfg.get("canopy_top_z_mm", 140.0))
        top_in = _mm(cfg.get("top_inset_mm", 30.0))
        steps = max(1, int(cfg.get("rounding_steps", 4)))
        r0 = R + lip
        rise = z_can - z_top
        profile = [(r0, z_top)]
        # 下は縁と同じ大きさで立ち上がり、上の角を 1/4 楕円で丸めて上面へ入る。
        straight = rise * 0.35
        for s in range(steps + 1):
            t = (math.pi / 2.0) * s / steps
            profile.append((r0 - top_in + top_in * math.cos(t),
                            z_top + straight + (rise - straight) * math.sin(t)))
        verts, faces = _hex_lathe(profile, va, cap_start=True, cap_end=True)
        canopy = _link(_mesh("body_canopy", verts, faces), collection, canopy_mat, parent)
        canopy["part_type"] = "canopy"
        for idx, dome in enumerate(cfg.get("domes", []), start=1):
            dx, dy = (_mm(v) for v in dome["location_xy_mm"])
            radius = _mm(dome["diameter_mm"]) / 2.0
            height = _mm(dome["top_z_mm"]) - z_can
            verts, faces = _dome(radius, height, (dx, dy, z_can))
            obj = _link(_mesh(f"body_canopy_dome_{idx}", verts, faces, smooth=True),
                        collection, canopy_mat, parent)
            obj["part_type"] = "canopy"

    return tray
