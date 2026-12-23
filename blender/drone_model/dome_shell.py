"""底が平らで上面がドームの一体シェルを作る —— `body.shape: dome_shell`。

2026-12-21 新規（白い一体シェルの空撮クアッド shell_quad35 のため）。
★ `build_drone.py` からは `body.shape == "dome_shell"` のときだけ呼ばれる。**既存機体の出力は変わらない。**

形の作り方（+Y が機首・+Z が上。値は `body` と `body.dome_shell` の mm）:
  * 上から見た輪郭は**超楕円**（|x/a|^n + |y/b|^n = 1）。n = `plan_exponent`（2 で楕円、大きいほど角丸の四角）。
    a = width_mm/2、b = length_mm/2。`front_width_ratio` < 1 で機首側（+Y）を細くする。
  * 縦の断面（輪郭の縮み方）:
      - 底面 `bottom_z`（= center_z − height/2）は平ら。輪郭は `bottom_ratio` 倍。
      - 底から `belt_height_mm` までの角を 1/4 円で丸めて、ベルト（最大の輪郭）に入る。
      - ベルトから上端 `bottom_z + height` まではドーム: 縮み率 cos(θ)^`dome_power`、高さ sin(θ)。
        `top_flat_ratio` > 0 なら上面の中央を平らに残す（ドームの頂上が尖らない）。
  * パネルライン（`panel_lines`）: 殻の表面から少しだけ外へ出る細い帯（暗い色）。
    `z_mm` の高さで殻の輪郭に沿って一周する。部品名 `body_panel_line_N`。
  * アームの付け根（`arm_fairing`）: 殻からアームへなめらかに細くなるつなぎ。`angles_deg` の向きごとに 1 個、
    断面は超楕円で、`root_size_mm`（幅・高さ）→ `tip_size_mm` へ 3 次の緩和で変わる。部品名 `body_arm_fairing_N`。
すべてに part_type を付ける（下流の blend2mjcf.py が質量表で引くため）。
"""
from __future__ import annotations

import math
from typing import Any

import bpy


def _mm(v: float) -> float:
    return float(v) / 1000.0


def _outline(a: float, b: float, n: float, segments: int, front_ratio: float) -> list[tuple[float, float]]:
    """超楕円の輪郭（反時計回り、+X から）。front_ratio で +Y 側の幅を絞る。"""
    pts = []
    for j in range(segments):
        t = 2.0 * math.pi * j / segments
        c, s = math.cos(t), math.sin(t)
        x = a * math.copysign(abs(c) ** (2.0 / n), c)
        y = b * math.copysign(abs(s) ** (2.0 / n), s)
        x *= 1.0 + (front_ratio - 1.0) * (y / b + 1.0) / 2.0
        pts.append((x, y))
    return pts


def _lathe(outline, profile, cap_start: bool, cap_end: bool):
    """輪郭 outline を (縮み率, z) の列で積み上げる。両端は中心でふさぐ（外向きの面）。"""
    seg = len(outline)
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    for scale, z in profile:
        for x, y in outline:
            verts.append((x * scale, y * scale, z))
    for i in range(len(profile) - 1):
        for k in range(seg):
            n = (k + 1) % seg
            faces.append((i * seg + k, i * seg + n, (i + 1) * seg + n, (i + 1) * seg + k))
    if cap_start:
        c = len(verts)
        verts.append((0.0, 0.0, profile[0][1]))
        for k in range(seg):
            faces.append((c, (k + 1) % seg, k))
    if cap_end:
        last = (len(profile) - 1) * seg
        c = len(verts)
        verts.append((0.0, 0.0, profile[-1][1]))
        for k in range(seg):
            faces.append((c, last + k, last + (k + 1) % seg))
    return verts, faces


def _mesh_obj(name, verts, faces, collection, material, parent, smooth=True):
    me = bpy.data.meshes.new(f"{name}_mesh")
    me.from_pydata(verts, [], faces)
    me.validate(verbose=False)
    me.update()
    z_min = min(v[2] for v in verts)
    for p in me.polygons:
        # 平らな底面だけは平面のまま（丸い角と法線を混ぜると、底が膨らんで見える）
        flat_bottom = all(me.vertices[i].co.z < z_min + 1e-6 for i in p.vertices)
        p.use_smooth = smooth and not flat_bottom
    obj = bpy.data.objects.new(name, me)
    collection.objects.link(obj)
    obj.data.materials.append(material)
    obj.parent = parent
    return obj


def shell_profile(body: dict[str, Any]) -> list[tuple[float, float]]:
    """(縮み率, z[m]) の列。底面 → 角の丸み → ベルト → ドーム → 上面。"""
    cfg = body.get("dome_shell", {})
    height = _mm(body["height_mm"])
    z_bot = _mm(body["center_z_mm"]) - height / 2.0
    belt_h = _mm(cfg.get("belt_height_mm", 20.0))
    bottom_ratio = float(cfg.get("bottom_ratio", 0.9))
    dome_power = float(cfg.get("dome_power", 0.6))
    top_flat = float(cfg.get("top_flat_ratio", 0.0))
    corner_steps = max(1, int(cfg.get("corner_steps", 4)))
    dome_steps = max(3, int(cfg.get("dome_steps", 10)))
    profile = [(bottom_ratio, z_bot)]
    for s in range(1, corner_steps + 1):
        t = (math.pi / 2.0) * s / corner_steps
        profile.append((1.0 - (1.0 - bottom_ratio) * math.cos(t), z_bot + belt_h * math.sin(t)))
    dome_h = height - belt_h
    for s in range(1, dome_steps + 1):
        t = (math.pi / 2.0) * s / dome_steps
        scale = top_flat + (1.0 - top_flat) * (math.cos(t) ** dome_power if s < dome_steps else 0.0)
        profile.append((scale, z_bot + belt_h + dome_h * math.sin(t)))
    return profile


def _scale_at(profile, z: float) -> float:
    """高さ z での殻の縮み率（profile の線形補間）。"""
    for (s0, z0), (s1, z1) in zip(profile, profile[1:]):
        if z0 <= z <= z1 and z1 > z0:
            return s0 + (s1 - s0) * (z - z0) / (z1 - z0)
    return profile[-1][0] if z > profile[-1][1] else profile[0][0]


def create_dome_shell_body(name: str, body: dict[str, Any], collection: bpy.types.Collection,
                           material: bpy.types.Material, parent: bpy.types.Object,
                           material_lookup: dict[str, bpy.types.Material]) -> bpy.types.Object:
    cfg = body.get("dome_shell", {})
    a = _mm(body["width_mm"]) / 2.0
    b = _mm(body["length_mm"]) / 2.0
    outline = _outline(a, b, float(cfg.get("plan_exponent", 3.0)), int(cfg.get("plan_segments", 64)),
                       float(cfg.get("front_width_ratio", 1.0)))
    profile = shell_profile(body)
    verts, faces = _lathe(outline, profile, cap_start=True, cap_end=True)
    shell = _mesh_obj(name, verts, faces, collection, material, parent)
    shell["body_shape"] = "dome_shell"
    shell["measured_width_mm"] = float(body["width_mm"])
    shell["measured_length_mm"] = float(body["length_mm"])
    shell["measured_height_mm"] = float(body["height_mm"])

    # ── パネルライン（殻の輪郭に沿う細い帯。外へ `offset_mm` だけ出す）
    for idx, line in enumerate(cfg.get("panel_lines", []), start=1):
        z = _mm(line["z_mm"])
        half = _mm(line.get("width_mm", 2.0)) / 2.0
        out = _mm(line.get("offset_mm", 0.6))
        line_mat = material_lookup.get(str(line.get("material", "dark")), material)
        s_lo, s_hi = _scale_at(profile, z - half), _scale_at(profile, z + half)
        # 輪郭の縮み率を「外へ out だけ出す」ぶん大きくする（a に対する比で近似）
        grow = out / min(a, b)
        band = [(s_lo - grow, z - half), (s_lo + grow, z - half), (s_hi + grow, z + half), (s_hi - grow, z + half)]
        verts, faces = _lathe(outline, band, cap_start=False, cap_end=False)
        # 帯は 4 段の輪で、最後の段と最初の段をつないで閉じた管にする
        seg = len(outline)
        for k in range(seg):
            n = (k + 1) % seg
            faces.append((3 * seg + k, 3 * seg + n, n, k))
        obj = _mesh_obj(f"{name.replace('_core', '')}_panel_line_{idx}", verts, faces, collection, line_mat, parent)
        obj["part_type"] = "panel_line"

    # ── アームの付け根のつなぎ
    fairing = cfg.get("arm_fairing")
    if fairing:
        r0, r1 = (_mm(v) for v in fairing["radius_range_mm"])
        w0, h0 = (_mm(v) for v in fairing["root_size_mm"])
        w1, h1 = (_mm(v) for v in fairing["tip_size_mm"])
        cz = _mm(fairing["center_z_mm"])
        steps, seg = int(fairing.get("steps", 10)), int(fairing.get("segments", 24))
        for idx, deg in enumerate(fairing["angles_deg"], start=1):
            c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
            verts, faces = [], []
            for i in range(steps + 1):
                t = i / steps
                e = 1.0 - t * t * (3.0 - 2.0 * t)
                r = r0 + (r1 - r0) * t
                section = _outline((w1 + (w0 - w1) * e) / 2.0, (h1 + (h0 - h1) * e) / 2.0, 4.0, seg, 1.0)
                verts += [(r * c - u * s, r * s + u * c, cz + v) for u, v in section]
            for i in range(steps):
                for k in range(seg):
                    n = (k + 1) % seg
                    faces.append((i * seg + k, i * seg + n, (i + 1) * seg + n, (i + 1) * seg + k))
            faces.append(tuple(reversed(range(seg))))
            faces.append(tuple(steps * seg + k for k in range(seg)))
            obj = _mesh_obj(f"{name.replace('_core', '')}_arm_fairing_{idx}", verts, faces, collection, material, parent)
            for p in list(obj.data.polygons)[-2:]:
                p.use_smooth = False
            obj["part_type"] = "arm_fairing"

    return shell
