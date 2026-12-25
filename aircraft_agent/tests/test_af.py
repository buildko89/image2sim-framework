"""af の試験。Blender も Godot も使わない（1 秒ほど）。

    python -m unittest aircraft_agent.tests.test_af
"""
from __future__ import annotations

import copy
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME))
sys.path.insert(0, str(HOME.parent))

from af import flight, plan, spec  # noqa: E402
from af.util import AfError  # noqa: E402
from scripts.drone_model.run_build import load_model_config, validate_and_resolve  # noqa: E402

DEMO = yaml.safe_load((HOME / "examples/demo_quad45.yaml").read_text(encoding="utf-8"))


def make(look=None, publish=False, **facts):
    s = {"id": "t_case", "publish": publish, "sources": {"s1": {"type": "user", "ref": "secret-ref"}}, "facts": {}, "look": look or {}}
    for k, v in facts.items():
        s["facts"][k] = {"from": "s1", "kind": "official", **(v if isinstance(v, dict) else {"value": v})}
    return s


class LayoutTests(unittest.TestCase):
    def test_px4_hex_x_matches_the_flown_aircraft(self):
        # logi_hex6（PX4 で飛行確認済み）: r1 右 CW M1, r2 右前 CCW M5, r3 左前 CW M3, r4 左 CCW M2, r5 左後 CW M6, r6 右後 CCW M4
        c = spec.check(make(rotor_count=6, wheelbase_mm=1070))
        self.assertEqual([(r["dir"], r["px4"]) for r in c.rotors],
                         [("cw", 1), ("ccw", 5), ("cw", 3), ("ccw", 2), ("cw", 6), ("ccw", 4)])
        self.assertAlmostEqual(c.rotors[0]["x"], 535)

    def test_px4_quad_x_matches_the_flown_aircraft(self):
        c = spec.check(make(rotor_count=4, wheelbase_mm=350))
        self.assertEqual([(r["dir"], r["px4"]) for r in c.rotors], [("ccw", 1), ("cw", 3), ("ccw", 2), ("cw", 4)])

    def test_standard_layouts_balance_and_neighbours_alternate(self):
        for name, row in spec.layouts().items():
            dirs = [d for _, d in sorted(map(tuple, row["motors"]))]
            self.assertEqual(dirs.count("cw"), dirs.count("ccw"), name)
            if not name.startswith("octo"):      # PX4 の octo は隣どうしが同じ向きの所がある
                self.assertTrue(all(a != b for a, b in zip(dirs, dirs[1:] + dirs[:1])), name)

    def test_size_can_come_from_any_one_value(self):
        for facts in ({"wheelbase_mm": 450}, {"frame_width_mm": 380}, {"total_length_mm": 600},
                      {"propeller_diameter_mm": {"value": 10, "unit": "in"}}):
            for n in range(3, 9):
                c = spec.check(make(rotor_count=n, **facts))
                self.assertTrue(c.ok, (n, facts, c.errors, c.questions))


class CheckTests(unittest.TestCase):
    def has(self, items, word):
        self.assertTrue(any(word in t for t in items), items)

    def test_demo_is_consistent(self):
        c = spec.check(DEMO)
        self.assertTrue(c.ok, c.errors)
        self.assertEqual(c.how["wheelbase_mm"], "fact")
        self.assertEqual(c.how["motor_height_mm"], "guess")

    def test_missing_size_is_a_question(self):
        self.has(spec.check(make(rotor_count=4)).questions, "大きさ")

    def test_height_needs_its_meaning(self):
        self.has(spec.check(make(rotor_count=4, wheelbase_mm=350, height_mm=196)).questions, "全高")

    def test_value_without_source_is_rejected(self):
        s = make(rotor_count=4, wheelbase_mm=350)
        del s["facts"]["wheelbase_mm"]["from"]
        self.has(spec.check(s).errors, "出どころ")

    def test_conflicting_sources_need_a_reason(self):
        s = make(rotor_count=4, wheelbase_mm={"value": 350, "others": [{"value": 340, "from": "s1"}]})
        self.has(spec.check(s).errors, "食い違う")
        s["facts"]["wheelbase_mm"]["reason"] = "公式の仕様表を採った"
        self.assertTrue(spec.check(s).ok)

    def test_width_including_propellers_is_caught(self):
        self.has(spec.check(make(rotor_count=4, wheelbase_mm=350, propeller_diameter_mm=239, frame_width_mm=486.5)).errors, "プロペラ込み")

    def test_total_width_disagreeing_with_wheelbase_is_caught(self):
        self.has(spec.check(make(rotor_count=4, wheelbase_mm=350, propeller_diameter_mm=239, total_width_mm=600)).errors, "合わない")

    def test_overlapping_propellers_are_caught(self):
        self.has(spec.check(make(rotor_count=4, wheelbase_mm=350, propeller_diameter_mm=300)).errors, "ぶつかる")

    def test_folded_size_is_not_used(self):
        c = spec.check(make(rotor_count=4, wheelbase_mm=350, frame_width_mm={"value": 120, "state": "folded"}))
        self.assertTrue(c.ok)
        self.has(c.warnings, "折りたたみ")

    def test_heights_from_the_source_are_kept(self):
        # 力試し②の機体: 全高は胴体の上面まで、アームは胴体の下のほう。いちばん外はモータ
        c = spec.check(make({"arm_style": "tube"}, rotor_count=6, wheelbase_mm=1070, frame_width_mm=1140, motor_diameter_mm=70, motor_height_mm=30,
                            height_mm={"value": 615, "top": "body"}, body_width_mm=340, body_height_mm=145, arm_width_mm=20,
                            arm_height_mm=490, propeller_plane_mm=540, gear_pipe_mm=17))
        self.assertTrue(c.ok, c.errors)
        self.assertEqual((c.dims["arm_center_mm"], c.dims["propeller_plane_mm"], c.dims["pipe_mm"], c.dims["body_clearance_mm"]), (490, 540, 17, 470))
        self.assertLess(c.dims["mount_mm"], 70)

    def test_contradicting_heights_are_reported(self):
        base = dict(rotor_count=4, wheelbase_mm=350, propeller_diameter_mm=239, height_mm={"value": 196, "top": "propeller"}, motor_height_mm=25, body_height_mm=75,
                    body_clearance_mm=100, arm_height_mm=125)
        self.has(spec.check(make(**base, motor_top_mm=165)).warnings, "空く")       # 力試し①の資料の食い違い
        self.has(spec.check(make(**base, motor_top_mm=192)).errors, "低い")
        self.has(spec.check(make(**base, motor_top_mm=165, propeller_plane_mm=172)).errors, "合わない")

    def test_small_photo_values_have_a_small_tolerance(self):
        self.assertEqual(spec.tolerance({"kind": "photo"}, 25), 5)
        self.assertEqual(spec.tolerance({"kind": "photo"}, 400), 20)

    def test_unknown_names_are_caught(self):
        self.has(spec.check(make(rotor_count=4, wheel_base=350)).errors, "知らない名前")
        self.has(spec.check(make({"gear": "wheels"}, rotor_count=4, wheelbase_mm=350)).errors, "look.gear")


class PlanTests(unittest.TestCase):
    def test_acceptance_uses_only_sourced_values(self):
        s = make(rotor_count=4, wheelbase_mm=350, body_width_mm=150, arm_thickness_mm={"value": 12, "kind": "assumed", "note": "仮"})
        c = spec.check(s)
        checks = plan.acceptance(c, plan.paths(s))["checks"]
        self.assertEqual(set(checks["extents"]), {"body_width"})       # 仮置きと推定は基準にしない
        self.assertNotIn("propeller_diameter", checks)
        self.assertEqual(checks["rotor_radius"]["value_mm"], 175)

    def test_generated_config_is_accepted_by_the_generator(self):
        for look in ({"gear": "skid", "camera": "gimbal"}, {"gear": "legs", "arm_style": "tube"}, {"gear": "t_skid", "mount_shape": "round", "colors": {"arm": "#1a6fd0"}}, {"gear": "motor_legs", "guard": True},
                     {"gear": "none", "body_shape": "lofted", "lights": True}):
            with self.subTest(look), tempfile.TemporaryDirectory() as d:
                s = make(look, rotor_count=6, wheelbase_mm=800, propeller_diameter_mm=330)
                f = Path(d) / "m.yaml"
                f.write_text(yaml.safe_dump(plan.model_config(spec.check(s), plan.paths(s))), encoding="utf-8")
                cfg = validate_and_resolve(load_model_config(f))
                self.assertEqual(cfg["derived"]["rotor_count"], 6)
                self.assertAlmostEqual(math.hypot(*cfg["derived"]["motor_positions_mm"]["r2"][:2]), 400, places=2)

    def test_profile_body_fills_the_given_size_and_catches_bad_sections(self):
        sys.path.insert(0, str(HOME.parent / "blender/drone_model"))
        from profile_shell import rings

        body = {"sections": DEMO["look"]["body_sections"], "width_mm": 150, "length_mm": 280, "height_mm": 80}
        pts = [p for r in rings(body) for p in r]
        for axis, size in enumerate((150, 280, 80)):
            v = [p[axis] for p in pts]
            self.assertAlmostEqual(max(v) - min(v), size, places=2)
            if axis != 1:
                self.assertAlmostEqual(max(v) + min(v), 0, places=2)
        good = DEMO["look"]["body_sections"]
        for bad in (good[1:], good[::-1], [{**good[0], "top": 0.1}, *good[1:]], [{**good[0], "widht": 1}, *good[1:]]):
            c = spec.check(make({"body_shape": "profile", "body_sections": bad}, rotor_count=4, wheelbase_mm=450))
            self.assertTrue(any("body_sections" in e for e in c.errors), bad)

    def test_public_copy_drops_references_and_notes(self):
        s = make(rotor_count=4, wheelbase_mm={"value": 350, "note": "secret-note", "means": "secret-means"})
        s.update(title="secret-title", assumed=["secret-assumed"], look={"note": "secret-look"})
        self.assertNotIn("secret", yaml.safe_dump(plan.public_spec(s)))

    def test_unpublished_aircraft_stays_in_the_ignored_folder(self):
        p = plan.paths(make(publish=False))
        for f in (p.model, p.acceptance, p.out):
            self.assertIn("input", f.relative_to(HOME.parent).parts[0])
        self.assertIsNone(p.public_spec)

    def test_overrides_merge_and_append(self):
        out = plan.merge({"a": {"b": 1, "c": 2}, "l": [1]}, {"a": {"b": 5}, "l+": [2]})
        self.assertEqual(out, {"a": {"b": 5, "c": 2}, "l": [1, 2]})

    def test_hand_edited_files_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(plan, "REPO", Path(d)):
            s = copy.deepcopy(DEMO)
            c = spec.check(s)
            model = plan.write(c, folder=HOME / "examples")[0]
            plan.write(c, folder=HOME / "examples")                 # 作ったままなら何度でも書ける
            model.write_text(model.read_text(encoding="utf-8") + "extra: 1\n", encoding="utf-8")
            with self.assertRaisesRegex(AfError, "手で直されている"):
                plan.write(c, folder=HOME / "examples")
            plan.write(c, force=True, folder=HOME / "examples")


class ConnectedCheckTests(unittest.TestCase):
    def test_floating_parts_are_found(self):
        import numpy as np

        sys.path.insert(0, str(HOME.parent / "scripts/drone_model"))
        from check_acceptance import check_connected

        corners = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=float)
        faces = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
        box = lambda size, at: corners * size + np.array(at)  # noqa: E731
        parts = {"body_core": box(10, (0, 0, 0)), "on_top": box(4, (3, 3, 10)), "on_that": box(2, (4, 4, 13.5)),
                 "inside": box(2, (4, 4, 4)), "through": box((2, 30, 2), (4, -10, 4)), "floating": box(2, (4, 4, 17))}
        m = mock.Mock(vertices=parts, faces={n: faces for n in parts})
        self.assertEqual(check_connected(m, {})["actual"]["floating"], ["floating"])


class SurfaceCheckTests(unittest.TestCase):
    def test_inverted_and_open_meshes_are_found(self):
        import numpy as np

        sys.path.insert(0, str(HOME.parent / "scripts/drone_model"))
        from check_acceptance import check_surfaces

        points = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]], dtype=float)
        good = np.array([[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]])
        one_flipped = good.copy()
        one_flipped[0] = one_flipped[0][::-1]
        for faces, ok in ((good, True), (good[:, ::-1], False), (good[1:], False), (one_flipped, False)):
            m = mock.Mock(vertices={"part": points}, faces={"part": faces})
            self.assertEqual(check_surfaces(m, {})["pass"], ok)


class Flight(unittest.TestCase):
    def checked(self, flight_values=None, **mass):
        s = copy.deepcopy(DEMO)
        s["facts"]["mass_kg"].update(mass)
        if flight_values:
            s["flight"] = flight_values
        return spec.check(s)

    def test_mass_needs_battery(self):
        for means, ok in (("電池・プロペラ込み", True), ("電池と荷物を含む最大の重さ", True), ("全備", True), ("電池なし・荷物込み", False),
                          ("フレームだけ（電池は別売りで含まない）", False), ("機体の重さ", False)):
            c = self.checked(means=means)
            if ok:
                self.assertEqual(flight.values(c)["takeoff_mass_kg"][0], 1.6, means)
            else:
                with self.assertRaises(AfError, msg=means):
                    flight.values(c)

    def test_given_values_win_and_are_labelled(self):
        c = self.checked({"battery_mass_kg": {"value": 0.4, "from": "s1", "kind": "official"},
                          "takeoff_mass_kg": {"value": 2.0, "kind": "assumed", "note": "x"}})
        self.assertTrue(c.ok, c.errors)
        v = flight.values(c)
        self.assertEqual(v["battery_mass_kg"], (0.4, "公式"))
        self.assertEqual(v["takeoff_mass_kg"], (2.0, "仮置き"))
        self.assertIn("見積り", v["motor_mass_kg"][1])

    def test_bad_values_are_refused(self):
        for bad in ({"takeoff_kg": {"value": 1}}, {"battery_wh": {"value": -1, "from": "s1", "kind": "official"}},
                    {"battery_wh": {"value": 50, "kind": "assumed"}}, {"battery_wh": {"value": 50, "from": "s9", "kind": "official"}}):
            self.assertTrue(self.checked(bad).errors, bad)
        for heavy in ({"battery_mass_kg": {"value": 1.5, "from": "s1", "kind": "official"}}, {"max_thrust_n": {"value": 2, "from": "s1", "kind": "official"}}):
            with self.assertRaises(AfError):
                flight.values(self.checked(heavy))

    def test_public_copy_has_no_note(self):
        s = copy.deepcopy(DEMO)
        s["flight"] = {"takeoff_mass_kg": {"value": 2.0, "kind": "assumed", "note": "secret-ref"}}
        self.assertEqual(plan.public_spec(s)["flight"], {"takeoff_mass_kg": {"value": 2.0, "kind": "assumed"}})

    def test_wind_and_host_are_checked(self):
        for wind, host in (("0;reboot", "h:/x"), ("0,3", "-oProxyCommand=x:/x"), ("0,3", "h:/x y"), ("0,3", "h")):
            with self.assertRaises(AfError):
                flight.fly_px4(Path("x"), "t", wind, host)


if __name__ == "__main__":
    unittest.main()
