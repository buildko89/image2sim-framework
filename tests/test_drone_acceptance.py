from __future__ import annotations

import unittest

import numpy as np
import yaml

from scripts.drone_model import check_acceptance as ca
from scripts.drone_model.run_build import REPO

SPECS = sorted((REPO / "config" / "acceptance").glob("*.yaml"))


class TransformTests(unittest.TestCase):
    def test_gltf_axes_map_to_blender_axes_in_mm(self) -> None:
        # glTF の -Z（機首）は Blender の +Y、glTF の +Y（上）は Blender の +Z
        nose = ca.GLTF_TO_BLENDER_MM @ np.array([0.0, 0.0, -1.0])
        up = ca.GLTF_TO_BLENDER_MM @ np.array([0.0, 1.0, 0.0])
        np.testing.assert_allclose(nose, [0.0, 1000.0, 0.0])
        np.testing.assert_allclose(up, [0.0, 0.0, 1000.0])

    def test_local_matrix_applies_rotation_then_translation(self) -> None:
        # Y 軸まわり 90°（x → -z）してから (1, 2, 3) 動かす
        s = 2 ** -0.5
        m = ca._local_matrix({"rotation": [0.0, s, 0.0, s], "translation": [1.0, 2.0, 3.0]})
        np.testing.assert_allclose(m @ [1.0, 0.0, 0.0, 1.0], [1.0, 2.0, 2.0, 1.0], atol=1e-12)


class AcceptanceSpecTests(unittest.TestCase):
    def test_specs_exist_and_name_their_glb(self) -> None:
        self.assertTrue(SPECS, "config/acceptance に基準がありません")
        for path in SPECS:
            spec = yaml.safe_load(path.read_text(encoding="utf-8"))
            with self.subTest(spec=path.name):
                self.assertTrue(spec["glb"].endswith(".glb"))
                self.assertIn("checks", spec)

    def test_built_models_meet_their_acceptance_criteria(self) -> None:
        ran = 0
        for path in SPECS:
            spec = yaml.safe_load(path.read_text(encoding="utf-8"))
            if not (REPO / spec["glb"]).exists():
                continue
            ran += 1
            report = ca.run(spec, forbidden_words=[])
            failed = {k: v["actual"] for k, v in report["checks"].items() if not v["pass"]}
            with self.subTest(spec=path.name):
                self.assertEqual(failed, {})
        if not ran:
            self.skipTest("GLB がまだ作られていません")

    def test_swept_disc_check_detects_parts_near_the_propeller(self) -> None:
        # 上下の余裕を広げると、羽根の 50 mm 下にあるガードの支柱が見つかること（検出器が働いている確認）
        spec = yaml.safe_load((REPO / "config/acceptance/logi_hex6_demo.yaml").read_text(encoding="utf-8"))
        if not (REPO / spec["glb"]).exists():
            self.skipTest("GLB がまだ作られていません")
        model = ca.Model(REPO / spec["glb"])
        result = ca.check_propeller_clearance(
            model, {"min_neighbour_gap_mm": 23, "vertical_margin_mm": 60}, spec["rotors"]
        )
        self.assertFalse(result["pass"])
        self.assertIn("guard_r1_strut_02", result["actual"]["swept_disc_intrusions"]["r1"])


if __name__ == "__main__":
    unittest.main()
