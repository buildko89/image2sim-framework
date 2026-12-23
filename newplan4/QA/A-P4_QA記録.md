# A-P4 QA 記録（`logi_hex6`）

- 実施日: 2026-12-21
- 対象: `image2sim-framework` ブランチ `feat/logi-hex6`
  - 標準構成 `output/logi_hex6_parametric/logi_hex6.glb`
  - デモ構成 `output/logi_hex6_demo_parametric/logi_hex6_demo.glb`
- 方法: 新しく作った `scripts/drone_model/check_acceptance.py` で **書き出した GLB を直接測る**（Godot に渡るものそのもの）。基準は `config/acceptance/logi_hex6_base.yaml`・`logi_hex6_demo.yaml`。Blender 内の `qa_report.json`（24 項目）も両方 PASS
- 禁止語（社名・ロゴなど）の一覧は社名を含むのでリポジトリに入れず、このフォルダの `forbidden_words.txt` から渡した

```
python scripts/drone_model/check_acceptance.py --spec config/acceptance/logi_hex6_demo.yaml \
    --forbidden-words-file ../devai_aircraft/QA/forbidden_words.txt
```

## 結果（計画書 §7）

| # | 項目 | 基準 | 標準構成 | デモ構成 | 判定 |
|---|---|---|---|---|---|
| 1 | ロータ位置（中心からの半径） | 535 ± 2 | 535.0 × 6 | 535.0 × 6 | ✅ |
| 2 | プロペラ径（羽根の回転円） | 510 ± 2 | 510.7 | 510.7 | ✅ |
| 3 | 全幅（モータ外縁） | 1,140 ± 5 | 1,140.0 | 1,140.0 | ✅ |
| 3 | 全長（モータ外縁） | 999 ± 5 | 996.7 | 996.7 | ✅ |
| 3 | アーム先端間 | 1,600 ± 5（デモ）／1,140（標準は延長なし） | 1,140.0 | 1,600.0 | ✅ |
| 3b | 回転方向 | PX4 Hexa-X（r1 cw, r2 ccw, …） | 一致 | 一致 | ✅ |
| 4 | 全高（足〜白い六角形の上面） | 615 ± 5 | 615.1 | —（キャノピーなし） | ✅ |
| 4 | 殻の上端（キャノピーなし） | 530 ± 5（A18） | — | 530.1 | ✅ |
| 4 | 全高（マスト込み） | 1,530 ± 5 | — | 1,530.1 | ✅ |
| 5 | 荷物箱 | 240×335×240 ± 2、地上 50 ± 2 | 240×335×240、50.1 | 同左 | ✅ |
| 6 | 隣のプロペラとの隙間 | 25 前後（≥ 23） | 24.3 | 24.3 | ✅ |
| 6 | 回転円板に入る他の部品 | なし（羽根の上下 ±2 mm） | なし | なし | ✅ |
| 6 | 円弧ガードとの隙間 | ≥ 3（設計 5） | — | 4.7 | ✅（注 1） |
| 7 | 接地 | 4 本の足の下端が同じ高さ、原点は地上 440 | 4 本とも 0.0、440.05 | 同左 | ✅ |
| 8 | ノード名 | `rotor_r1..6_spin`、`collision_*`（12 個）、`center_of_mass`、`wind_sensor_anchor`（デモ） | すべてあり | すべてあり | ✅ |
| 9 | 三角形（表示用） | ≤ 30,000 | 10,460 | 14,480 | ✅ |
| 10 | Godot | 機首 −Z、大きさ、6 発が回る | GLB を配置・import 済み | 機首 −Z、ロータ位置一致、`--selftest` 6/6 OK（A-P5） | ✅ |
| 11 | 回帰 | 既存機体の出力が変わらない | A-P3 で確認済み（drone2 一致、mars_hex6 は丸め誤差のみ）。A-P4 は生成器を変えていない | 同左 | ✅ |
| 12 | 権利 | ロゴ・社名・登録記号なし | 画像 0 枚、禁止語なし | 同左 | ✅ |

注 1: 羽根の先端には幅があるため、先端の角が描く円は φ510.7 になり、ガードとの隙間は設計値 5 mm より 0.3 mm 小さい 4.7 mm。BUILD_REPORT の「プロペラ先端の半径方向隙間 5.000 mm」は呼び径 510 での値。見た目・衝突には影響しないので直さない（I-14）。

## 測り方のメモ

- 高さは「表示用メッシュで最も低い点 = 地面」から測る。最も低いのは脚の管の下端（赤い筒は Z 60〜120 の目印で、接地点ではない）
- 回転円板の検査は頂点で判定している。余裕を 60 mm に広げるとガードの支柱（羽根の 50 mm 下）を検出することを確かめた（テスト `test_swept_disc_check_detects_parts_near_the_propeller`）。アームは羽根の 37 mm 下
- 出力: 各出力フォルダの `acceptance_report.json` と `ACCEPTANCE.md`

## テスト

`tests/test_drone_acceptance.py`（4 件）を追加。既存と合わせて 21 件 OK（5 件スキップは従来どおり）。
