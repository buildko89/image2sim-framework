# 諸元表 `aircraft.yaml` の書き方

置き場は `input/aircraft/<id>/aircraft.yaml`（git に入らない）。`af plan` がここから次を作る。

| 作るもの | 場所（`publish: false` なら全部 `input/aircraft/<id>/` の中） |
|---|---|
| 生成用の設定 | `config/<id>_model.yaml` |
| 受け入れ基準 | `config/acceptance/<id>.yaml` |
| 諸元表の公開用の写し（URL・ファイル名・メモを外したもの） | `config/aircraft/<id>.yaml` |

`af build` の出力は `output/<id>_parametric/`、見る画像は `input/aircraft/<id>/sheet.png`・`compare.png`。

## 全体

| 項目 | 内容 |
|---|---|
| `id` | 英小文字で始まる英小文字・数字・`_`。社名・型番を入れない |
| `publish` | `false` なら、モデルも設定も git に入れない |
| `sources` | 資料。`s1: {type: url / photo / file / user, ref: …}`。写真は `view`（front / back / left / right / top / bottom / iso）を書くと、モデルと並べた `compare.png` ができる。`ref` はこのフォルダからの相対パス |
| `facts` | 資料で分かっている値（下の表） |
| `look` | 形と色（下の表） |
| `overrides` | 生成用の設定・受け入れ基準への上書き |

## facts

```yaml
wheelbase_mm: {value: 450, from: s1, kind: official}
propeller_diameter_mm: {value: 10, unit: in, from: s1, kind: official}     # unit: mm（既定）/ cm / m / in
body_width_mm: {value: 150, from: s2, kind: photo, tolerance_mm: 15}
height_mm: {value: 180, from: s1, kind: official, top: propeller}
mass_kg: {value: 1.6, from: s1, kind: official, means: 電池込み・荷物なし}
arm_width_mm: {value: 22, kind: assumed, note: 似た大きさの機体から}
total_width_mm: {value: 800, from: s1, kind: official, others: [{value: 780, from: s2}], reason: 公式の仕様表を採った}
frame_width_mm: {value: 210, from: s1, kind: official, state: folded}      # 折りたたみ時の値は使わない
```

| kind | 意味 | 検査の許容差（大きいほう。`tolerance_mm` で変えられる） |
|---|---|---|
| `measured` | 実物を測った | ±2 mm |
| `official` | 公式・カタログ | ±2 mm か 0.5 % |
| `derived` | ほかの値から計算した | ±5 mm か 1 % |
| `photo` | 写真から読んだ | ±10 mm か 5 % |
| `assumed` | 仮置き（`note` に理由） | 検査しない |

| 名前 | 意味 | 書かないとき |
|---|---|---|
| `rotor_count` | ロータの数（3〜8） | **聞く** |
| `rotor_layout` | `x`（機首の正面にアームがない）/ `plus` | `x` |
| `motor_positions_mm` | 等間隔でないとき。`value: [[右, 前], …]` | 等間隔 |
| `wheelbase_mm` | 対角のモータ中心間。3・5・7 発では中心からの半径の 2 倍 | 下のどれかから計算 |
| `motor_span_width_mm`・`motor_span_length_mm` | 左右・前後の端のモータ中心間（長方形の並び） | |
| `frame_width_mm`・`frame_length_mm` | 展開時の全幅・全長。**プロペラを含まない**（モータ台の外側まで） | |
| `total_width_mm`・`total_length_mm` | 同。**プロペラの回転円を含む** | |
| `propeller_diameter_mm`・`blade_count` | プロペラ | 隣との間隔の 0.9 倍、2 枚 |
| `height_mm` | 接地面からの全高。`top: propeller` か `top: body` が必須 | 軸距の 0.45 倍ほど |
| `body_width_mm`・`body_length_mm`・`body_height_mm` | 胴体 | 比率から |
| `body_clearance_mm` | 接地面〜胴体の下 | アームの高さに合わせる |
| `arm_width_mm`・`arm_thickness_mm` | アーム（`tube` なら幅 = 直径） | 比率から |
| `motor_diameter_mm`・`motor_height_mm` | モータ | プロペラ径から |
| `gear_width_mm`・`gear_length_mm` | 脚の左右の外幅・前後の長さ | 比率から |
| `mass_kg` | 重さ。`means` に何を含むか | 空欄のまま |

大きさの分かる値（軸距・全幅・全長・プロペラ径のどれか）が 1 つも無いと作れない。

## look

| 名前 | 選べるもの（先頭が既定） |
|---|---|
| `body_shape` | `rounded_box` 角の丸い箱 / `lofted` 卵形 / `bulged_box` 側面がふくらんだ筒 / `dome_shell` 底が平らで上が丸い |
| `arm_style` | `tapered` 板 / `tube` 丸パイプ |
| `gear` | `skid` そり / `legs` 4 本脚 / `motor_legs` モータの下の脚 / `none` 胴体で接地 |
| `camera` | `none` / `gimbal`（胴体の下・前寄り。Godot で −90〜+30° 傾く） |
| `guard` | `false` / `true` プロペラガード |
| `lights` | `false` / `true` 前のアームに赤、後ろに緑 |
| `colors` | `body` `arm` `motor` `gear` に、`white` `dark` `black` `aluminum` `carbon` `yellow` `red` `orange` `electronics` |
| `note` | 形の説明のメモ（公開用の写しには入らない） |

## overrides

上で表せない部品や形を足す。中身は `config/*_model.yaml` と同じ書き方（右 +X・前 +Y・上 +Z、mm）。
**Z は接地面からではなく、原点（胴体の中心の高さ）からの値**。原点の高さは、作られた設定の `root_height_above_ground_mm`。

```yaml
overrides:
  model:
    body: {bevel_mm: 20}                      # 辞書は重ねる
    equipment:
      boxes+:                                 # 名前の後ろに + を付けると、リストの後ろに足す（付けないと置き換え）
      - {id: antenna, part_type: antenna, dimensions_mm: [30, 30, 40], location_mm: [0, -60, 55], material: dark}
```
