# 受け入れ確認: logi_hex6

- 判定: **PASS**
- GLB: `output/logi_hex6_parametric/logi_hex6.glb`
- 実行: 2026-12-25T09:32:33.599958+00:00

| 項目 | 基準 | 実測 | 判定 |
|---|---|---|---|
| 1_rotor_radius | "535 ± 2" | {"r1": 535.0, "r2": 535.0, "r3": 535.0, "r4": 535.0, "r5": 535.0, "r6": 535.0} | PASS |
| 2_propeller_diameter | "510 ± 2" | {"r1": 510.68, "r2": 510.68, "r3": 510.68, "r4": 510.68, "r5": 510.68, "r6": 510.68} | PASS |
| 3_motor_outer_width | "1140 ± 5" | 1140.0 | PASS |
| 3_motor_outer_length | "999 ± 5" | 996.65 | PASS |
| 3_arm_tip_width | "1140 ± 5" | 1140.0 | PASS |
| 3_skid_length | "480 ± 2" | 480.0 | PASS |
| 3_skid_outer_width | "477 ± 2" | 477.0 | PASS |
| 3b_rotation_directions | {"r1": "cw", "r2": "ccw", "r3": "cw", "r4": "ccw", "r5": "cw", "r6": "ccw"} | {"r1": "cw", "r2": "ccw", "r3": "cw", "r4": "ccw", "r5": "cw", "r6": "ccw"} | PASS |
| 4_canopy_top | "615 ± 5" | 615.0 | PASS |
| 5_payload_box | {"size_mm": [240, 335, 240], "bottom_above_ground_mm": 50, "tolerance_mm": 2} | {"size_mm": [240.0, 335.0, 240.0], "bottom_above_ground_mm": 50.0} | PASS |
| 6_propeller_clearance | {"min_neighbour_gap_mm": 23, "swept_disc_intrusions": "none"} | {"min_neighbour_gap_mm": 24.32, "swept_disc_intrusions": "none"} | PASS |
| 7_ground_contact | {"feet": 2, "level_tolerance_mm": 0.5, "origin_height_mm": 440} | {"feet_above_lowest_point_mm": {"frame_skid_l": 0.0, "frame_skid_r": 0.0}, "origin_height_mm": 440.0} | PASS |
| 8_node_names | {"required": ["rotor_r[1-6]_spin", "collision_.*", "center_of_mass", "drone_root"], "counts": {"rotor_r[1-6]_spin": 6, "collision_.*": 14}} | {"missing": [], "counts": {"rotor_r[1-6]_spin": 6, "collision_.*": 14}} | PASS |
| 9_triangles | "<= 30000" | {"visual": 13212, "collision": 168} | PASS |
| 12_rights | {"images": 0, "forbidden_words": "none", "words_checked": 18} | {"images": 0, "forbidden_words": "none"} | PASS |
