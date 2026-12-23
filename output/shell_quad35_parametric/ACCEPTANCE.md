# 受け入れ確認: shell_quad35

- 判定: **PASS**
- GLB: `output/shell_quad35_parametric/shell_quad35.glb`
- 実行: 2026-12-21T11:19:13.699552+00:00

| 項目 | 基準 | 実測 | 判定 |
|---|---|---|---|
| 1_rotor_radius | "175 ± 0.5" | {"r1": 175.0, "r2": 175.0, "r3": 175.0, "r4": 175.0} | PASS |
| 2_propeller_diameter | "239 ± 2" | {"r1": 239.56, "r2": 239.56, "r3": 239.56, "r4": 239.56} | PASS |
| 3_outer_width | "289.5 ± 2" | 289.49 | PASS |
| 3_outer_length | "289.5 ± 2" | 289.49 | PASS |
| 3b_rotation_directions | {"r1": "ccw", "r2": "cw", "r3": "ccw", "r4": "cw"} | {"r1": "ccw", "r2": "cw", "r3": "ccw", "r4": "cw"} | PASS |
| 4_overall | "196 ± 2" | 196.0 | PASS |
| 6_propeller_clearance | {"min_neighbour_gap_mm": 5, "swept_disc_intrusions": "none"} | {"min_neighbour_gap_mm": 7.93, "swept_disc_intrusions": "none"} | PASS |
| 6c_gimbal_sweep | {"range_deg": [-90, 30], "min_gap_mm": 1.5, "min_ground_mm": 20} | {"gap_mm": {"body_core": 8.49, "equipment_gimbal_mount": 2.49, "equipment_gimbal_yoke_l": 2.0, "equipment_gimbal_yoke_r": 2.0}, "lowest_above_ground_mm": 38.18, "moving_parts": 3} | PASS |
| 6d_inside_shell | {"min_margin_mm": 1} | {"margin_mm": {"equipment_battery": 4.24, "equipment_battery_strap_1": 9.46, "equipment_battery_strap_2": 10.61, "equipment_battery_tray": 8.37, "equipment_fc_housing": 2.56, "equipment_flight_computer": 5.65, "equipment_power_board": 3.72}} | PASS |
| 6e_stack_contacts | "すき間なし" | {"pairs": 16, "floating_mm": "none"} | PASS |
| 7_ground_contact | {"feet": 2, "level_tolerance_mm": 0.5, "origin_height_mm": 120} | {"feet_above_lowest_point_mm": {"frame_skid_l": 0.0, "frame_skid_r": 0.0}, "origin_height_mm": 120.0} | PASS |
| 8_node_names | {"required": ["rotor_r[1-4]_spin", "gimbal_pitch", "range_finder_anchor", "collision_.*", "center_of_mass", "drone_root"], "counts": {"rotor_r[1-4]_spin": 4, "collision_.*": 7}} | {"missing": [], "counts": {"rotor_r[1-4]_spin": 4, "collision_.*": 7}} | PASS |
| 9_triangles | "<= 20000" | {"visual": 17236, "collision": 84} | PASS |
| 12_rights | {"images": 0, "forbidden_words": "none", "words_checked": 10} | {"images": 0, "forbidden_words": "none"} | PASS |
