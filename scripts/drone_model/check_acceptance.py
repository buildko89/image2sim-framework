"""出来上がった GLB を直接測って、機体ごとの受け入れ基準（寸法・回転方向・名前など）を確かめる。

qa_report.json は Blender 内の値を見るが、こちらは書き出した GLB だけを読むので、
Godot に渡るものそのものを確かめられる。

使い方:
    python scripts/drone_model/check_acceptance.py --spec config/acceptance/logi_hex6_demo.yaml
    （任意）--forbidden-words-file <1 行 1 語のテキスト>  名前・材質名に含まれてはいけない語

座標: GLB（Y 上、-Z 機首、m）を Blender/YAML と同じ向き（+Y 機首、+Z 上、mm）に直して測る。
高さは「最も低い点 = 地面」からの値。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_glb_semantics import read_glb  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- GLB の読み込み

def _quat_matrix(q: list[float]) -> np.ndarray:
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def _local_matrix(node: dict[str, Any]) -> np.ndarray:
    if "matrix" in node:
        return np.array(node["matrix"], dtype=float).reshape(4, 4).T
    m = np.eye(4)
    s = np.array(node.get("scale", [1, 1, 1]), dtype=float)
    m[:3, :3] = _quat_matrix(node.get("rotation", [0, 0, 0, 1])) * s
    m[:3, 3] = node.get("translation", [0, 0, 0])
    return m


def _positions(document: dict[str, Any], binary: bytes, index: int) -> np.ndarray:
    accessor = document["accessors"][index]
    if accessor["componentType"] != 5126 or accessor["type"] != "VEC3" or "sparse" in accessor:
        raise ValueError(f"POSITION accessor {index} は float VEC3 ではありません")
    view = document["bufferViews"][accessor["bufferView"]]
    count = int(accessor["count"])
    stride = int(view.get("byteStride", 12))
    start = int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
    raw = np.frombuffer(binary, dtype=np.uint8, count=stride * (count - 1) + 12, offset=start)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(count, 12), strides=(stride, 1))
    return np.frombuffer(rows.copy().tobytes(), dtype="<f4").reshape(count, 3).astype(float)


def _indices(document: dict[str, Any], binary: bytes, primitive: dict[str, Any]) -> np.ndarray:
    """三角形ごとの頂点番号（N×3）。"""
    if "indices" not in primitive:
        return np.arange(document["accessors"][primitive["attributes"]["POSITION"]]["count"]).reshape(-1, 3)
    accessor = document["accessors"][primitive["indices"]]
    view = document["bufferViews"][accessor["bufferView"]]
    kind = {5121: "u1", 5123: "<u2", 5125: "<u4"}[accessor["componentType"]]
    start = int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
    return np.frombuffer(binary, kind, int(accessor["count"]), start).astype(int).reshape(-1, 3)


def _triangle_count(document: dict[str, Any], mesh_index: int) -> int:
    total = 0
    for primitive in document["meshes"][mesh_index]["primitives"]:
        if primitive.get("mode", 4) != 4:
            continue
        if "indices" in primitive:
            total += int(document["accessors"][primitive["indices"]]["count"]) // 3
        else:
            total += int(document["accessors"][primitive["attributes"]["POSITION"]]["count"]) // 3
    return total


# glTF（Y 上・-Z 前）→ Blender（Z 上・+Y 前）、m → mm
GLTF_TO_BLENDER_MM = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=float) * 1000.0


class Model:
    def __init__(self, path: Path) -> None:
        self.document, binary = read_glb(path)
        nodes = self.document["nodes"]
        self.nodes = {n.get("name", f"<node:{i}>"): n for i, n in enumerate(nodes)}
        self.world: dict[str, np.ndarray] = {}
        self.vertices: dict[str, np.ndarray] = {}
        self.triangles: dict[str, int] = {}
        self.faces: dict[str, np.ndarray] = {}

        def visit(index: int, parent: np.ndarray) -> None:
            node = nodes[index]
            name = node.get("name", f"<node:{index}>")
            matrix = parent @ _local_matrix(node)
            self.world[name] = matrix
            if "mesh" in node:
                points = [
                    _positions(self.document, binary, p["attributes"]["POSITION"])
                    for p in self.document["meshes"][node["mesh"]]["primitives"]
                ]
                local = np.vstack(points)
                world = local @ matrix[:3, :3].T + matrix[:3, 3]
                self.vertices[name] = world @ GLTF_TO_BLENDER_MM.T
                self.triangles[name] = _triangle_count(self.document, node["mesh"])
                offsets = np.cumsum([0, *[len(p) for p in points]])
                self.faces[name] = np.vstack([
                    _indices(self.document, binary, p) + o
                    for p, o in zip(self.document["meshes"][node["mesh"]]["primitives"], offsets)
                ])
            for child in node.get("children", []):
                visit(child, matrix)

        scene = self.document["scenes"][self.document.get("scene", 0)]
        for root in scene["nodes"]:
            visit(root, np.eye(4))

        visual = [v for n, v in self.vertices.items() if not n.startswith("collision_")]
        self.ground_z = float(np.vstack(visual)[:, 2].min())

    def location(self, name: str) -> np.ndarray:
        return GLTF_TO_BLENDER_MM @ self.world[name][:3, 3]

    def axis(self, name: str) -> np.ndarray:
        """ノードの局所 +Y（glTF でのプロペラ軸）を Blender 座標で返す。"""
        return GLTF_TO_BLENDER_MM @ self.world[name][:3, 1] / 1000.0

    def select(self, patterns: list[str], exclude: list[str] | None = None) -> list[str]:
        regs = [re.compile(p) for p in patterns]
        excl = [re.compile(p) for p in (exclude or [])]
        return sorted(
            n for n in self.vertices
            if any(r.fullmatch(n) for r in regs) and not any(r.fullmatch(n) for r in excl)
        )

    def points(self, names: list[str]) -> np.ndarray:
        if not names:
            raise ValueError("対象のメッシュがありません")
        return np.vstack([self.vertices[n] for n in names])


# ---------------------------------------------------------------- 個々の確認

def _result(expected: Any, actual: Any, ok: bool, **extra: Any) -> dict[str, Any]:
    return {"expected": expected, "actual": actual, "pass": bool(ok), **extra}


def _within(actual: float, target: float, tol: float) -> bool:
    return abs(actual - target) <= tol + 1e-6


def check_rotor_radius(m: Model, spec: dict[str, Any], rotors: list[str]) -> dict[str, Any]:
    radii = {r: round(float(np.hypot(*m.location(f"rotor_{r}_spin")[:2])), 2) for r in rotors}
    ok = all(_within(v, spec["value_mm"], spec["tolerance_mm"]) for v in radii.values())
    return _result(f"{spec['value_mm']} ± {spec['tolerance_mm']}", radii, ok)


def check_rotor_positions(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    """ロータごとの [右, 前]（等間隔でない機体用）。"""
    actual = {r: [round(float(v), 2) for v in m.location(f"rotor_{r}_spin")[:2]] for r in spec["positions_mm"]}
    ok = all(_within(a, e, spec["tolerance_mm"]) for r, p in spec["positions_mm"].items() for a, e in zip(actual[r], p))
    return _result(spec, actual, ok)


def _blade_diameter(m: Model, rotor: str) -> float:
    center = m.location(f"rotor_{rotor}_spin")
    pts = m.points([f"rotor_{rotor}_blades"])
    return 2.0 * float(np.hypot(pts[:, 0] - center[0], pts[:, 1] - center[1]).max())


def check_propeller_diameter(m: Model, spec: dict[str, Any], rotors: list[str]) -> dict[str, Any]:
    dia = {r: round(_blade_diameter(m, r), 2) for r in rotors}
    ok = all(_within(v, spec["value_mm"], spec["tolerance_mm"]) for v in dia.values())
    return _result(f"{spec['value_mm']} ± {spec['tolerance_mm']}", dia, ok)


def check_extent(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    names = m.select(spec["parts"], spec.get("exclude"))
    pts = m.points(names)
    axis = {"x": 0, "y": 1, "z": 2}[spec["axis"]]
    actual = round(float(pts[:, axis].max() - pts[:, axis].min()), 2)
    ok = _within(actual, spec["value_mm"], spec["tolerance_mm"])
    return _result(f"{spec['value_mm']} ± {spec['tolerance_mm']}", actual, ok, parts=len(names))


def check_rotation_directions(m: Model, expected: dict[str, str]) -> dict[str, Any]:
    actual = {}
    for rotor in expected:
        extras = m.nodes[f"rotor_{rotor}_spin"].get("extras", {})
        actual[rotor] = extras.get("rotation_direction")
    return _result(expected, actual, actual == expected)


def check_top_height(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    names = m.select(spec["parts"], spec.get("exclude"))
    top = round(float(m.points(names)[:, 2].max() - m.ground_z), 2)
    ok = _within(top, spec["value_mm"], spec["tolerance_mm"])
    return _result(f"{spec['value_mm']} ± {spec['tolerance_mm']}", top, ok, parts=len(names))


def check_bottom_height(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    names = m.select(spec["parts"], spec.get("exclude"))
    bottom = round(float(m.points(names)[:, 2].min() - m.ground_z), 2)
    ok = _within(bottom, spec["value_mm"], spec["tolerance_mm"])
    return _result(f"{spec['value_mm']} ± {spec['tolerance_mm']}", bottom, ok, parts=len(names))


def check_box(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    pts = m.points([spec["part"]])
    size = [round(float(v), 2) for v in pts.max(axis=0) - pts.min(axis=0)]
    bottom = round(float(pts[:, 2].min() - m.ground_z), 2)
    tol = spec["tolerance_mm"]
    ok = all(_within(a, e, tol) for a, e in zip(size, spec["size_mm"]))
    ok = ok and _within(bottom, spec["bottom_above_ground_mm"], tol)
    return _result(
        {"size_mm": spec["size_mm"], "bottom_above_ground_mm": spec["bottom_above_ground_mm"], "tolerance_mm": tol},
        {"size_mm": size, "bottom_above_ground_mm": bottom},
        ok,
    )


def check_propeller_clearance(m: Model, spec: dict[str, Any], rotors: list[str]) -> dict[str, Any]:
    """隣のプロペラ円板との隙間と、回転円板（羽根の上下の厚み）に入り込む他部品の頂点を調べる。"""
    centers = {r: m.location(f"rotor_{r}_spin") for r in rotors}
    radii = {r: _blade_diameter(m, r) / 2.0 for r in rotors}
    gaps = {}
    for i, a in enumerate(rotors):
        for b in rotors[i + 1:]:
            gap = float(np.hypot(*(centers[a][:2] - centers[b][:2]))) - radii[a] - radii[b]
            gaps[f"{a}-{b}"] = round(gap, 2)
    neighbour_gap = min(gaps.values())

    intrusions: dict[str, list[str]] = {}
    margin = float(spec.get("vertical_margin_mm", 2.0))
    ignore = [re.compile(p) for p in spec.get("ignore_parts", [])]
    for r in rotors:
        blades = m.points([f"rotor_{r}_blades"])
        z_lo, z_hi = blades[:, 2].min() - margin, blades[:, 2].max() + margin
        own = re.compile(rf"(rotor_{r}_.*|motor_{r}.*|motor_mount_{r})")
        hits = []
        for name, pts in m.vertices.items():
            if name.startswith("collision_") or own.fullmatch(name) or any(p.fullmatch(name) for p in ignore):
                continue
            d = np.hypot(pts[:, 0] - centers[r][0], pts[:, 1] - centers[r][1])
            inside = (d < radii[r]) & (pts[:, 2] > z_lo) & (pts[:, 2] < z_hi)
            if inside.any():
                hits.append(name)
        if hits:
            intrusions[r] = hits

    ok = neighbour_gap >= spec["min_neighbour_gap_mm"] - 1e-6 and not intrusions
    return _result(
        {"min_neighbour_gap_mm": spec["min_neighbour_gap_mm"], "swept_disc_intrusions": "none"},
        {"min_neighbour_gap_mm": round(neighbour_gap, 2), "swept_disc_intrusions": intrusions or "none"},
        ok,
    )


def check_guard_clearance(m: Model, spec: dict[str, Any], rotors: list[str]) -> dict[str, Any]:
    gaps = {}
    for r in rotors:
        center = m.location(f"rotor_{r}_spin")
        pts = m.points([f"guard_{r}"])
        inner = float(np.hypot(pts[:, 0] - center[0], pts[:, 1] - center[1]).min())
        gaps[r] = round(inner - _blade_diameter(m, r) / 2.0, 2)
    ok = all(v >= spec["min_gap_mm"] - 1e-6 for v in gaps.values())
    return _result(f">= {spec['min_gap_mm']}", gaps, ok)


def check_ground_contact(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    names = m.select(spec["feet"])
    lows = {n: round(float(m.vertices[n][:, 2].min() - m.ground_z), 3) for n in names}
    ground_in_origin = round(m.ground_z, 2)
    ok = (
        len(names) == spec["count"]
        and max(lows.values()) <= spec["tolerance_mm"]
        and _within(-ground_in_origin, spec["origin_height_mm"], spec["tolerance_mm"])
    )
    return _result(
        {"feet": spec["count"], "level_tolerance_mm": spec["tolerance_mm"], "origin_height_mm": spec["origin_height_mm"]},
        {"feet_above_lowest_point_mm": lows, "origin_height_mm": -ground_in_origin},
        ok,
    )


def check_names(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    names = set(m.nodes)
    missing = [p for p in spec["required"] if not any(re.fullmatch(p, n) for n in names)]
    counts = {p: sum(1 for n in names if re.fullmatch(p, n)) for p, _ in spec.get("counts", {}).items()}
    bad_counts = {p: c for p, c in counts.items() if c != spec["counts"][p]}
    return _result(
        {"required": spec["required"], "counts": spec.get("counts", {})},
        {"missing": missing, "counts": counts},
        not missing and not bad_counts,
    )


def check_triangles(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    visual = sum(t for n, t in m.triangles.items() if not n.startswith("collision_"))
    collision = sum(t for n, t in m.triangles.items() if n.startswith("collision_"))
    return _result(f"<= {spec['max_visual']}", {"visual": visual, "collision": collision}, visual <= spec["max_visual"])


def check_surfaces(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    """面の裏返りと穴。Godot では裏向きの面が消えて、穴が開いて見える。

    閉じた面が全部外を向いていれば、どの辺も隣どうしの面が逆向きに 1 回ずつ通り、囲む体積は正になる。
    """
    bad: dict[str, str] = {}
    for name, faces in m.faces.items():
        if name.startswith("collision_") or any(re.fullmatch(p, name) for p in spec.get("ignore_parts", [])):
            continue
        # 法線や UV の違いで分かれた頂点を、位置でまとめる（0.001 mm）
        points, index = np.unique(np.round(m.vertices[name], 3), axis=0, return_inverse=True)
        tri = index.reshape(-1)[faces]
        tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 2] != tri[:, 0])]
        edges = np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
        keys = edges[:, 0] * len(points) + edges[:, 1]
        back = edges[:, 1] * len(points) + edges[:, 0]
        k, n = np.unique(keys, return_counts=True)
        count = dict(zip(k.tolist(), n.tolist()))
        open_edges = sum(1 for a, b in zip(keys.tolist(), back.tolist()) if count.get(b, 0) != count[a])
        p = points[tri] - points.mean(axis=0)
        volume = float(np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() / 6.0)
        if open_edges:
            bad[name] = f"穴か裏返りの辺 {open_edges}"
        elif volume <= 0:
            bad[name] = "全体が裏返し"
    return _result("すべての部品の面が閉じて外向き", bad or "OK", not bad)


def _edges_cross(a: np.ndarray, b: np.ndarray) -> bool:
    """三角形の集まり a の辺が、b の三角形を貫くか。"""
    for i in range(3):
        o, d = a[:, i], a[:, (i + 1) % 3] - a[:, i]
        e1, e2 = b[:, 1] - b[:, 0], b[:, 2] - b[:, 0]
        for s in range(0, len(o), 256):
            oo, dd = o[s:s + 256, None], d[s:s + 256, None]
            h = np.cross(dd, e2[None])
            det = (e1[None] * h).sum(-1)
            inv = 1.0 / np.where(np.abs(det) < 1e-9, np.inf, det)
            t0 = oo - b[None, :, 0]
            u = (t0 * h).sum(-1) * inv
            q = np.cross(t0, e1[None])
            v, t = (dd * q).sum(-1) * inv, (e2[None] * q).sum(-1) * inv
            if ((np.abs(det) >= 1e-9) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= 1)).any():
                return True
    return False


def _touches(points: np.ndarray, tri: np.ndarray, tol: float) -> bool:
    """点のどれかが、三角形の面から tol 以内にあるか（面が重なって置かれた部品のため）。"""
    a, e1, e2 = tri[:, 0], tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    n = np.cross(e1, e2)
    size = np.linalg.norm(n, axis=1)
    keep = size > 1e-9
    a, e1, e2, n, size = a[keep], e1[keep], e2[keep], n[keep], size[keep]
    for s in range(0, len(points), 512):
        w = points[s:s + 512, None] - a[None]
        dist = np.abs((w * n[None]).sum(-1)) / size
        u = (np.cross(w, e2[None]) * n[None]).sum(-1) / size**2
        v = (np.cross(e1[None], w) * n[None]).sum(-1) / size**2
        if ((dist <= tol) & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)).any():
            return True
    return False


def _inside(point: np.ndarray, tri: np.ndarray) -> bool:
    """点が閉じた面の中にあるか（立体角の合計）。"""
    a, b, c = (tri[:, i] - point for i in range(3))
    la, lb, lc = (np.linalg.norm(x, axis=1) for x in (a, b, c))
    num = (a * np.cross(b, c)).sum(1)
    den = la * lb * lc + (a * b).sum(1) * lc + (b * c).sum(1) * la + (c * a).sum(1) * lb
    return abs(float(np.arctan2(num, den).sum())) > np.pi


def check_connected(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    """浮いた部品。接する・貫く・中に入っている部品どうしをつないで、胴体までたどれない部品を探す。"""
    tol = float(spec.get("tolerance_mm", 0.3))
    names = [n for n in m.vertices if not n.startswith("collision_")]
    tris = {n: m.vertices[n][m.faces[n]] for n in names}
    lo = {n: m.vertices[n].min(axis=0) - tol for n in names}
    hi = {n: m.vertices[n].max(axis=0) + tol for n in names}

    def joined(a: str, b: str) -> bool:
        low, high = np.maximum(lo[a], lo[b]), np.minimum(hi[a], hi[b])
        if (low > high).any():
            return False
        # 重なる範囲にある三角形だけを調べる
        near = [t[((t.max(axis=1) >= low) & (t.min(axis=1) <= high)).all(axis=1)] for t in (tris[a], tris[b])]
        if len(near[0]) and len(near[1]):
            if _edges_cross(near[0], near[1]) or _edges_cross(near[1], near[0]):
                return True
            for i in (0, 1):
                pts = np.unique(near[i].reshape(-1, 3), axis=0)
                pts = pts[((pts >= low) & (pts <= high)).all(axis=1)]
                if len(pts) and _touches(pts, near[1 - i], tol):
                    return True
        return _inside(m.vertices[a][0], tris[b]) or _inside(m.vertices[b][0], tris[a])

    root = spec.get("root", "body_core")
    reached, todo, rest = {root}, [root], set(names) - {root}
    while todo:
        cur = todo.pop()
        found = {n for n in rest if joined(cur, n)}
        rest -= found
        reached |= found
        todo += sorted(found)
    floating = sorted(n for n in rest if not any(re.fullmatch(p, n) for p in spec.get("ignore_parts", [])))
    return _result(f"全部品が {root} につながる", {"parts": len(names), "floating": floating or "none"}, not floating)


def check_rights(m: Model, words: list[str]) -> dict[str, Any]:
    doc = m.document
    texts: list[str] = []
    for key in ("nodes", "meshes", "materials", "images", "textures"):
        for item in doc.get(key, []):
            texts.append(json.dumps(item.get("name", ""), ensure_ascii=False))
            texts.append(json.dumps(item.get("extras", {}), ensure_ascii=False))
    blob = "\n".join(texts).lower()
    hits = sorted({w for w in words if w.lower() in blob})
    images = len(doc.get("images", []))
    return _result(
        {"images": 0, "forbidden_words": "none", "words_checked": len(words)},
        {"images": images, "forbidden_words": hits or "none"},
        images == 0 and not hits,
    )


# ---------------------------------------------------------------- 実行

def _descendant_meshes(m: Model, name: str) -> list[str]:
    nodes = m.document["nodes"]
    index = next(i for i, n in enumerate(nodes) if n.get("name") == name)
    out: list[str] = []
    stack = list(nodes[index].get("children", []))
    while stack:
        node = nodes[stack.pop()]
        if "mesh" in node:
            out.append(node.get("name", ""))
        stack.extend(node.get("children", []))
    return sorted(out)


def _distance_to_box(points: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> float:
    d = np.maximum(np.maximum(lo - points, points - hi), 0.0)
    return float(np.sqrt((d * d).sum(axis=1)).min())


def check_gimbal_sweep(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    """回転ノードを範囲の端から端まで回し、カメラが周りの部品・地面に当たらないか（頂点で判定）。

    ★ 2026-12-21（shell_quad35）。固定側の部品は境界箱で近似する（板・箱なので十分）。
    """
    pivot = spec["node"]
    moving = _descendant_meshes(m, pivot)
    if not moving:
        return _result("回転ノードの下にメッシュがある", "なし", False)
    origin = m.location(pivot)
    axis_gltf = m.world[pivot][:3, int("XYZ".index(spec.get("axis", "X")))]
    axis = GLTF_TO_BLENDER_MM @ axis_gltf / 1000.0
    axis = axis / np.linalg.norm(axis)
    pts0 = m.points(moving) - origin
    static = {n: (m.vertices[n].min(axis=0), m.vertices[n].max(axis=0)) for n in m.select(spec["static_parts"])}
    lo_deg, hi_deg = spec["range_deg"]
    min_gap = {n: float("inf") for n in static}
    min_ground = float("inf")
    for deg in np.linspace(lo_deg, hi_deg, int(spec.get("steps", 25))):
        t = np.radians(deg)
        k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        rot = np.eye(3) + np.sin(t) * k + (1 - np.cos(t)) * (k @ k)   # ロドリゲスの回転
        pts = pts0 @ rot.T + origin
        min_ground = min(min_ground, float(pts[:, 2].min() - m.ground_z))
        for n, (lo, hi) in static.items():
            min_gap[n] = min(min_gap[n], _distance_to_box(pts, lo, hi))
    gaps = {n: round(v, 2) for n, v in min_gap.items()}
    ok = all(v >= spec["min_gap_mm"] for v in gaps.values()) and min_ground >= spec["min_ground_mm"]
    return _result(
        {"range_deg": [lo_deg, hi_deg], "min_gap_mm": spec["min_gap_mm"], "min_ground_mm": spec["min_ground_mm"]},
        {"gap_mm": gaps, "lowest_above_ground_mm": round(min_ground, 2), "moving_parts": len(moving)},
        ok,
    )


def check_inside(m: Model, spec: dict[str, Any]) -> dict[str, Any]:
    """中の部品が殻から出ていないか。殻は凸形なので、多数の向きで一番外の位置を比べればよい。"""
    n = 4000
    k = np.arange(n) + 0.5
    phi, theta = np.arccos(1 - 2 * k / n), np.pi * (1 + 5 ** 0.5) * k
    dirs = np.stack([np.sin(phi) * np.cos(theta), np.sin(phi) * np.sin(theta), np.cos(phi)], axis=1)
    outer = (m.vertices[spec["shell"]] @ dirs.T).max(axis=0)
    names = m.select(spec["parts"])
    margin = {p: round(float((outer - (m.vertices[p] @ dirs.T).max(axis=0)).min()), 2) for p in names}
    ok = bool(names) and all(v >= spec["min_margin_mm"] for v in margin.values())
    return _result({"min_margin_mm": spec["min_margin_mm"]}, {"margin_mm": margin}, ok)


def check_stack(m: Model, spec: list[list[str]], rotors: list[str]) -> dict[str, Any]:
    """[下の部品, 上の部品] の間が空いていない（宙に浮いていない）か。{r} はロータ ID。"""
    gaps = {}
    for lower, upper in spec:
        for r in rotors:
            lo, up = lower.format(r=r), upper.format(r=r)
            gaps[f"{lo} -> {up}"] = round(float(m.vertices[up][:, 2].min() - m.vertices[lo][:, 2].max()), 2)
    floating = {k: v for k, v in gaps.items() if v > 0.05}
    return _result("すき間なし", {"pairs": len(gaps), "floating_mm": floating or "none"}, bool(gaps) and not floating)


def run(spec: dict[str, Any], forbidden_words: list[str]) -> dict[str, Any]:
    glb = REPO / spec["glb"]
    m = Model(glb)
    rotors = spec["rotors"]
    c = spec["checks"]
    checks: dict[str, Any] = {}
    if "rotor_radius" in c:
        checks["1_rotor_radius"] = check_rotor_radius(m, c["rotor_radius"], rotors)
    if "rotor_positions" in c:
        checks["1b_rotor_positions"] = check_rotor_positions(m, c["rotor_positions"])
    if "propeller_diameter" in c:
        checks["2_propeller_diameter"] = check_propeller_diameter(m, c["propeller_diameter"], rotors)
    for key, item in c.get("extents", {}).items():
        checks[f"3_{key}"] = check_extent(m, item)
    if "rotation_directions" in c:
        checks["3b_rotation_directions"] = check_rotation_directions(m, c["rotation_directions"])
    for key, item in c.get("top_heights", {}).items():
        checks[f"4_{key}"] = check_top_height(m, item)
    for key, item in c.get("bottom_heights", {}).items():
        checks[f"4b_{key}"] = check_bottom_height(m, item)
    if "payload_box" in c:
        checks["5_payload_box"] = check_box(m, c["payload_box"])
    if "propeller_clearance" in c:
        checks["6_propeller_clearance"] = check_propeller_clearance(m, c["propeller_clearance"], rotors)
    if "guard_clearance" in c:
        checks["6b_guard_clearance"] = check_guard_clearance(m, c["guard_clearance"], rotors)
    if "gimbal_sweep" in c:
        checks["6c_gimbal_sweep"] = check_gimbal_sweep(m, c["gimbal_sweep"])
    if "inside_shell" in c:
        checks["6d_inside_shell"] = check_inside(m, c["inside_shell"])
    if "stack_contacts" in c:
        checks["6e_stack_contacts"] = check_stack(m, c["stack_contacts"], rotors)
    if "ground_contact" in c:
        checks["7_ground_contact"] = check_ground_contact(m, c["ground_contact"])
    if "names" in c:
        checks["8_node_names"] = check_names(m, c["names"])
    if "triangles" in c:
        checks["9_triangles"] = check_triangles(m, c["triangles"])
    if "surfaces" in c:
        checks["10_surfaces"] = check_surfaces(m, c["surfaces"] or {})
    if "connected" in c:
        checks["11_connected"] = check_connected(m, c["connected"] or {})
    checks["12_rights"] = check_rights(m, forbidden_words)
    return {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "subject_id": spec["subject_id"],
        "glb": spec["glb"],
        "status": "PASS" if all(v["pass"] for v in checks.values()) else "FAIL",
        "checks": checks,
    }


def to_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# 受け入れ確認: {report['subject_id']}",
        "",
        f"- 判定: **{report['status']}**",
        f"- GLB: `{report['glb']}`",
        f"- 実行: {report['created_at']}",
        "",
        "| 項目 | 基準 | 実測 | 判定 |",
        "|---|---|---|---|",
    ]
    for key, value in report["checks"].items():
        exp = json.dumps(value["expected"], ensure_ascii=False)
        act = json.dumps(value["actual"], ensure_ascii=False)
        lines.append(f"| {key} | {exp} | {act} | {'PASS' if value['pass'] else '**FAIL**'} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="GLB を直接測って受け入れ基準を確かめます。")
    parser.add_argument("--spec", required=True, help="config/acceptance/*.yaml")
    parser.add_argument("--forbidden-words-file", help="1 行 1 語。名前・材質名に含まれていないことを確かめる")
    args = parser.parse_args()

    spec = yaml.safe_load((REPO / args.spec).read_text(encoding="utf-8"))
    words: list[str] = []
    if args.forbidden_words_file:
        words = [
            w.strip() for w in Path(args.forbidden_words_file).read_text(encoding="utf-8").splitlines()
            if w.strip() and not w.startswith("#")
        ]
    report = run(spec, words)
    out_dir = (REPO / spec["glb"]).parent
    (out_dir / "acceptance_report.json").write_bytes(
        (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )
    (out_dir / "ACCEPTANCE.md").write_bytes(to_markdown(report).encode("utf-8"))
    for key, value in report["checks"].items():
        print(f"{'PASS' if value['pass'] else 'FAIL'}  {key}: {json.dumps(value['actual'], ensure_ascii=False)}")
    print(f"status: {report['status']}")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
