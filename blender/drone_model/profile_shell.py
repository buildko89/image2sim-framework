"""断面を前後に並べて、なめらかにつないだ胴体を作る —— `body.shape: profile`。

2026-12-25 新規（aircraft_agent の P2）。`build_drone.py` からは `body.shape == "profile"` のときだけ呼ばれる。
+Y が機首・+Z が上。大きさは `body` の width_mm・length_mm・height_mm、形は `body.sections`（後ろから前へ）の比率で決める:

  at      … 前後の位置（0 = 後端、1 = 前端）
  width   … その位置の幅（全幅に対する比）
  bottom, top … 下面・上面の高さ（胴体の下端 0、上端 1）
  belt    … いちばん幅の広い高さ（下面 0〜上面 1。既定 0.5）
  round_top, round_bottom … 上側・下側の角ばり（2 = 楕円、4 = 角丸、10 = ほぼ平らな面と直角。既定 2.5）

間は行き過ぎのない 3 次曲線（PCHIP）でつなぐ。最後に、いちばん大きい所が全幅・全高に合うように全体を合わせる。
"""
from __future__ import annotations

import math
from bisect import bisect_right
from typing import Any

DEFAULTS = {"belt": 0.5, "round_top": 2.5, "round_bottom": 2.5}
KEYS = ("width", "bottom", "top", "belt", "round_top", "round_bottom")


def pchip(xs: list[float], ys: list[float]):
    """単調性を保つ 3 次補間（Fritsch–Carlson）。端点の間に、与えた値を超える山や谷を作らない。"""
    n = len(xs)
    h = [b - a for a, b in zip(xs, xs[1:])]
    s = [(b - a) / k for a, b, k in zip(ys, ys[1:], h)]
    d = [0.0] * n
    for i in range(1, n - 1):
        if s[i - 1] * s[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            d[i] = (w1 + w2) / (w1 / s[i - 1] + w2 / s[i])

    def end(h0: float, h1: float, s0: float, s1: float) -> float:
        v = ((2 * h0 + h1) * s0 - h0 * s1) / (h0 + h1)
        if v * s0 <= 0:
            return 0.0
        return 3 * s0 if s0 * s1 < 0 and abs(v) > 3 * abs(s0) else v
    if n == 2:
        d = [s[0], s[0]]
    else:
        d[0], d[-1] = end(h[0], h[1], s[0], s[1]), end(h[-1], h[-2], s[-1], s[-2])

    def f(x: float) -> float:
        i = min(max(bisect_right(xs, x) - 1, 0), n - 2)
        t = (x - xs[i]) / h[i]
        return (ys[i] * (1 + 2 * t) * (1 - t) ** 2 + h[i] * d[i] * t * (1 - t) ** 2
                + ys[i + 1] * t * t * (3 - 2 * t) + h[i] * d[i + 1] * t * t * (t - 1))
    return f


def rings(body: dict[str, Any]) -> list[list[tuple[float, float, float]]]:
    """断面の輪（mm、胴体の中心が原点）。後ろから前へ。"""
    sections = [{**DEFAULTS, **s} for s in body["sections"]]
    at = [float(s["at"]) for s in sections]
    if len(at) < 2 or at[0] != 0 or at[-1] != 1 or any(b <= a for a, b in zip(at, at[1:])):
        raise ValueError("body.sections は at: 0 から at: 1 まで、小さい順に 2 個以上並べる")
    if any(s["width"] <= 0 or s["top"] <= s["bottom"] for s in sections):
        raise ValueError("body.sections は width > 0、top > bottom にする")
    f = {k: pchip(at, [float(s[k]) for s in sections]) for k in KEYS}
    n, seg = int(body.get("length_segments", 32)), int(body.get("ring_segments", 48))
    # 端ほど細かく刻む（丸い先端のため）。与えた断面の位置は必ず通す
    marks = sorted({*(round((1 - math.cos(math.pi * i / n)) / 2, 6) for i in range(n + 1)), *at})
    kept = [marks[0]]
    for m in marks[1:]:
        if m - kept[-1] < 0.002 and m not in at:
            continue
        if m in at and m - kept[-1] < 0.002 and kept[-1] not in at:
            kept.pop()
        kept.append(m)
    width, length, height = (float(body[k]) for k in ("width_mm", "length_mm", "height_mm"))
    v = [{k: f[k](t) for k in KEYS} for t in kept]
    w_max, lo, hi = max(s["width"] for s in v), min(s["bottom"] for s in v), max(s["top"] for s in v)
    out = []
    for t, s in zip(kept, v):
        half = width / 2 * s["width"] / w_max
        z0, z1 = ((s[k] - lo) / (hi - lo) * height - height / 2 for k in ("bottom", "top"))
        zb = z0 + (z1 - z0) * min(max(s["belt"], 0.02), 0.98)
        ring = []
        for j in range(seg):
            a = 2 * math.pi * j / seg
            c, sn = math.cos(a), math.sin(a)
            p = 2.0 / (s["round_top"] if sn >= 0 else s["round_bottom"])
            up = (z1 - zb) if sn >= 0 else (zb - z0)
            ring.append((half * math.copysign(abs(c) ** p, c), length * (t - 0.5), zb + up * math.copysign(abs(sn) ** p, sn)))
        out.append(ring)
    return out


def create_profile_body(name: str, body: dict[str, Any], collection, material, parent):
    import bpy

    loops = rings(body)
    seg, cz = len(loops[0]), float(body["center_z_mm"])
    verts = [(x / 1000, y / 1000, (z + cz) / 1000) for ring in loops for x, y, z in ring]
    faces: list[tuple[int, ...]] = []
    for i in range(len(loops) - 1):
        for j in range(seg):
            k = (j + 1) % seg
            faces.append((i * seg + j, (i + 1) * seg + j, (i + 1) * seg + k, i * seg + k))
    last = (len(loops) - 1) * seg
    faces.append(tuple(range(seg)))
    faces.append(tuple(last + j for j in reversed(range(seg))))
    mesh = bpy.data.meshes.new(f"{name}_mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for p in mesh.polygons:
        p.use_smooth = True
    mesh.set_sharp_from_angle(angle=math.radians(50))     # 角ばった所は角のまま見せる
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    mesh.materials.append(material)
    obj.parent = parent
    for k in ("width_mm", "length_mm", "height_mm"):
        obj[f"measured_{k}"] = float(body[k])
    return obj
