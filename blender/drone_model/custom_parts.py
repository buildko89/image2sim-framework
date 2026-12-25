"""機体ごとの専用部品の差し込み口 —— `custom_parts: {script: <リポジトリからの場所>, params: {…}}`。

2026-12-25 新規（aircraft_agent の P2）。script には次のどちらか、または両方を書く:

    def build_parts(ctx): ...            # 部品を足す
    def build_body(ctx): return obj      # 胴体を作る（body.shape: custom のとき）

ctx の寸法はすべて mm、+Y が機首・+Z が上、Z は推定重心が 0（設定ファイルと同じ）。
"""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path
from typing import Any, Iterable

import bpy

REPO = Path(__file__).resolve().parents[2]


class Context:
    def __init__(self, config: dict[str, Any], collection, materials: dict[str, Any], root, tools: dict[str, Any]) -> None:
        self.config, self.collection, self.materials, self.root = config, collection, materials, root
        self.params = (config.get("custom_parts") or {}).get("params") or {}
        self._tools = tools

    def _done(self, obj, part_type: str, rotation_deg: Iterable[float] | None = None):
        if rotation_deg:
            obj.rotation_euler = [math.radians(v) for v in rotation_deg]
        obj["part_type"] = part_type
        return obj

    def box(self, name: str, size, location, material="dark", bevel=0.0, rotation_deg=None, part_type="custom"):
        m = lambda t: tuple(v / 1000 for v in t)  # noqa: E731
        return self._done(self._tools["box"](name, m(size), m(location), bevel / 1000, self.collection, self.materials[material], self.root),
                          part_type, rotation_deg)

    def rod(self, name: str, start, end, diameter, material="dark", part_type="custom"):
        """2 点を結ぶ丸棒。"""
        from mathutils import Vector
        a, b = (Vector([v / 1000 for v in p]) for p in (start, end))
        return self._done(self._tools["rod"](name, a, b, diameter / 2000, self.collection, self.materials[material], self.root), part_type)

    def mesh(self, name: str, verts, faces, material="dark", smooth=False, part_type="custom"):
        """頂点（mm）と面から作る。閉じた形にする（面の向きは最後に自動でそろう）。"""
        me = bpy.data.meshes.new(f"{name}_mesh")
        me.from_pydata([tuple(v / 1000 for v in p) for p in verts], [], [tuple(f) for f in faces])
        if me.validate(verbose=True):
            raise ValueError(f"{name}: 面の作り方が正しくない（重複した面・番号の間違い）")
        me.update()
        if smooth:
            for p in me.polygons:
                p.use_smooth = True
            me.set_sharp_from_angle(angle=math.radians(50))
        me.materials.append(self.materials[material])
        obj = bpy.data.objects.new(name, me)
        self.collection.objects.link(obj)
        obj.parent = self.root
        return self._done(obj, part_type)

    def loft(self, name: str, loops, material="dark", smooth=True, part_type="custom"):
        """同じ点数の輪（mm の点の列）を順につなぎ、両端をふさぐ。"""
        n = len(loops[0])
        if any(len(r) != n for r in loops):
            raise ValueError(f"{name}: 輪の点の数がそろっていない")
        faces = [(i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j) for i in range(len(loops) - 1) for j in range(n)]
        faces += [tuple(reversed(range(n))), tuple((len(loops) - 1) * n + j for j in range(n))]
        return self.mesh(name, [p for r in loops for p in r], faces, material, smooth, part_type)


def load(config: dict[str, Any]):
    script = (REPO / config["custom_parts"]["script"]).resolve()
    if REPO not in script.parents or not script.is_file():
        raise ValueError(f"custom_parts.script はリポジトリの中のファイルにする: {script}")
    spec = importlib.util.spec_from_file_location("aircraft_custom_parts", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
