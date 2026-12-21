from __future__ import annotations

import math
import unittest

from scripts.drone_model.run_build import REPO, deep_merge, load_model_config, validate_and_resolve


def base_config() -> dict:
    return {
        "measurements": {},
        "layout": {"motor_axis_z_mm": 4.0},
        "propeller": {"diameter_mm": 30.0, "direction_pattern": ["ccw", "cw"]},
        "guard": {"enabled": False},
    }


class TemplateResolutionTests(unittest.TestCase):
    def test_deep_merge_preserves_nested_template_values(self) -> None:
        merged = deep_merge(
            {"body": {"width_mm": 40.0, "height_mm": 20.0}, "count": 4},
            {"body": {"width_mm": 55.0}},
        )
        self.assertEqual(merged["body"], {"width_mm": 55.0, "height_mm": 20.0})
        self.assertEqual(merged["count"], 4)

    def test_square_diagonal_keeps_legacy_rotor_ids(self) -> None:
        config = base_config()
        config["measurements"]["motor_center_diagonal_mm"] = {"value": 100.0}
        config["layout"]["mode"] = "square_diagonal"
        resolved = validate_and_resolve(config)["derived"]
        self.assertEqual(resolved["rotor_ids"], ["fl", "fr", "rl", "rr"])
        spacing = 100.0 / math.sqrt(2.0)
        self.assertAlmostEqual(resolved["motor_center_spacing_x_mm"], spacing)

    def test_radial_layout_supports_six_rotors(self) -> None:
        config = base_config()
        config["layout"].update({"mode": "radial", "rotor_count": 6, "radius_mm": 55.0, "id_prefix": "r"})
        resolved = validate_and_resolve(config)["derived"]
        self.assertEqual(resolved["rotor_ids"], ["r1", "r2", "r3", "r4", "r5", "r6"])
        self.assertEqual(resolved["rotor_count"], 6)

    def test_explicit_layout_accepts_individual_positions(self) -> None:
        config = base_config()
        config["layout"].update({
            "mode": "explicit",
            "motor_positions_mm": {"front": [0.0, -40.0], "rear_left": [-35.0, 30.0, 6.0]},
        })
        resolved = validate_and_resolve(config)["derived"]
        self.assertEqual(resolved["motor_positions_mm"]["front"], [0.0, -40.0, 4.0])
        self.assertEqual(resolved["motor_positions_mm"]["rear_left"], [-35.0, 30.0, 6.0])


class LogiHex6ConfigTests(unittest.TestCase):
    """物流向け 6 発ヘキサ（logi_hex6）の設定。Blender を使わずに解決結果だけを確かめる。"""

    def test_demo_inherits_base_through_two_template_levels(self) -> None:
        config = load_model_config(REPO / "config" / "logi_hex6_demo.yaml")
        self.assertEqual(config["subject_id"], "logi_hex6_demo")
        # base から: 六角形の殻の寸法・ロータ配置
        self.assertEqual(config["body"]["shape"], "hex_canopy")
        self.assertEqual(config["body"]["hex_canopy"]["circumradius_mm"], 175.0)
        self.assertEqual(config["layout"]["radius_mm"], 535.0)
        # multirotor_base から: base に書いていない値
        self.assertIn("inner_gap_deg", config["guard"])
        # demo で上書き
        self.assertFalse(config["body"]["hex_canopy"]["canopy"])
        self.assertEqual(config["arm"]["extend_to_radius_mm"], 800.0)
        self.assertTrue(config["guard"]["enabled"])
        meta = config["template_metadata"]
        self.assertTrue(meta["template_file"].endswith("logi_hex6_base.yaml"))
        self.assertTrue(meta["parent"]["template_file"].endswith("multirotor_base.yaml"))

    def test_base_is_hex_x_with_px4_directions(self) -> None:
        config = validate_and_resolve(load_model_config(REPO / "config" / "logi_hex6_base.yaml"))
        derived = config["derived"]
        self.assertEqual(derived["rotor_ids"], ["r1", "r2", "r3", "r4", "r5", "r6"])
        for index, rotor_id in enumerate(derived["rotor_ids"]):
            x, y = derived["motor_positions_mm"][rotor_id][:2]
            self.assertAlmostEqual(math.hypot(x, y), 535.0, places=6)
            self.assertAlmostEqual(math.degrees(math.atan2(y, x)) % 360.0, 60.0 * index, places=6)
        # PX4 hexa_x: モータ 1, 3, 6 が CW（CA_ROTORn_KM < 0）
        motor_map = config["propeller"]["px4_motor_map"]
        for rotor_id, motor in motor_map.items():
            expected = "cw" if motor in (1, 3, 6) else "ccw"
            self.assertEqual(derived["rotor_directions"][rotor_id], expected, rotor_id)

    def test_demo_guard_clears_the_propeller(self) -> None:
        config = validate_and_resolve(load_model_config(REPO / "config" / "logi_hex6_demo.yaml"))
        derived = config["derived"]
        self.assertAlmostEqual(derived["guard_inner_diameter_mm"], 520.0)
        self.assertAlmostEqual(derived["propeller_radial_clearance_mm"], 5.0)
        # ガードの中心線（半径 265）がアームの先端（中心から 800）と一致する
        centerline = (derived["guard_outer_diameter_mm"] - config["guard"]["tube_diameter_mm"]) / 2.0
        self.assertAlmostEqual(535.0 + centerline, config["arm"]["extend_to_radius_mm"])


if __name__ == "__main__":
    unittest.main()
