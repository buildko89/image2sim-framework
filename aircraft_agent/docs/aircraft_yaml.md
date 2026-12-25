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
| `parts` | 機体ごとの専用部品（下） |
| `flight` | 飛ばすとき（`af fly`）の重さと動力（下） |
| `conflicts` | 資料にあるが使わなかった値と理由（文のリスト）。`af check` が注意として出す |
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
| `cad` | 公式の CAD から測った | ±1 mm か 0.3 % |
| `derived` | ほかの値から計算した | ±5 mm か 1 % |
| `estimated` | 資料に書いてあるが、資料自身が推定としている値 | ±10 mm か 5 %（値の 20 % まで） |
| `photo` | 写真から読んだ | ±10 mm か 5 %（値の 20 % まで） |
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
| `arm_width_mm`・`arm_thickness_mm` | アーム（`tube` なら幅 = 直径）。`tapered` は付け根が 1.1 倍、先端が 0.9 倍の幅になる | 比率から |
| `arm_height_mm` | 接地面〜アームの中心 | 全高から逆算（`top: body` なら胴体の中心） |
| `motor_top_mm` | 接地面〜モータの上面 | アームの上に載せる |
| `propeller_plane_mm` | 接地面〜プロペラの面（ハブの厚さの中心） | 全高から逆算（`top: body` ならモータの上） |
| `hub_height_mm` | プロペラのハブの厚さ | プロペラ径の 0.06 倍（3〜14） |
| `motor_diameter_mm`・`motor_height_mm` | モータ | プロペラ径から |
| `gear_width_mm`・`gear_length_mm` | 脚の左右の外幅・前後の長さ | 比率から |
| `gear_pipe_mm` | 脚の管の直径 | 軸距の 0.028 倍 |
| `center_of_mass_height_mm` | 接地面〜重心 | 胴体の中心 |
| `mass_kg` | 重さ。`means` に何を含むか | 空欄のまま |

大きさの分かる値（軸距・全幅・全長・プロペラ径のどれか）が 1 つも無いと作れない。

## look

| 名前 | 選べるもの（先頭が既定） |
|---|---|
| `body_shape` | `rounded_box` 角の丸い箱 / `lofted` 卵形 / `bulged_box` 側面がふくらんだ筒 / `dome_shell` 底が平らで上が丸い / `profile` 断面を並べた殻（下） / `custom` 専用の胴体（下） |
| `arm_style` | `tapered` 板 / `tube` 丸パイプ |
| `mount_shape` | `box` 箱 / `round` 円筒（モータ台） |
| `gear` | `skid` そり（支柱は左右 2 本ずつ） / `t_skid` 支柱が左右 1 本ずつの T 字 / `legs` 4 本脚 / `motor_legs` モータの下の脚 / `none` 胴体で接地 |
| `camera` | `none` / `gimbal`（胴体の下・前寄り。Godot で −90〜+30° 傾く） |
| `guard` | `false` / `true` プロペラガード |
| `lights` | `false` / `true` 前のアームに赤、後ろに緑 |
| `colors` | `body` `arm` `motor` `gear` に、`white` `dark` `black` `aluminum` `carbon` `yellow` `red` `orange` `electronics`、または `"#1a6fd0"` のような任意の色 |
| `note` | 形の説明のメモ（公開用の写しには入らない） |

## 断面を並べた胴体（`body_shape: profile`）

写真の輪郭に合わせたい胴体は、これで作る。上の写真から幅、横の写真から上面・下面の高さを、前後の位置ごとに読む。

```yaml
look:
  body_shape: profile
  body_sections:         # 後ろから前へ。5〜8 個で足りる
  - {at: 0.0, width: 0.45, bottom: 0.30, top: 0.62}
  - {at: 0.5, width: 1.00, bottom: 0.00, top: 1.00, belt: 0.3, round_top: 2.6, round_bottom: 5}
  - {at: 1.0, width: 0.40, bottom: 0.28, top: 0.50}
```

| 名前 | 意味 |
|---|---|
| `at` | 前後の位置。0 = 後端、1 = 前端（機首） |
| `width` | その位置の幅。全幅（`body_width_mm`）に対する比 |
| `bottom`・`top` | 下面・上面の高さ。胴体の下端 0、上端 1（`body_height_mm` に対する比） |
| `belt` | 断面でいちばん幅の広い高さ。下面 0、上面 1（既定 0.5） |
| `round_top`・`round_bottom` | 上側・下側の角ばり。2 = 楕円、4 = 角の丸い四角、10 = ほぼ平らな面と直角（既定 2.5） |

間はなめらかにつながる。いちばん大きい所が、必ず全幅・全高になる。
上から見て角の丸い四角、上がドーム、底が平らな胴体の例（前後対称。`at` 0.5 から先は折り返す）:

```yaml
  - {at: 0.0, width: 0.42, bottom: 0.14, top: 0.45, belt: 0.5, round_top: 3, round_bottom: 3}
  - {at: 0.03, width: 0.70, bottom: 0.03, top: 0.68, belt: 0.42, round_top: 2.8, round_bottom: 4}
  - {at: 0.12, width: 0.93, bottom: 0.0, top: 0.90, belt: 0.33, round_top: 2.8, round_bottom: 4}
  - {at: 0.3, width: 1.0, bottom: 0.0, top: 1.0, belt: 0.3, round_top: 3, round_bottom: 5}
```

端は平らにふさがる。丸い先端にするときは、端の 3 % ほど手前にも断面を置き、端の幅と高さを急に小さくする。

## 専用の部品（`parts`）

上の形や `overrides` で作れないものだけ、諸元表と同じフォルダの Python に書く。見本は `examples/demo_quad45_parts.py`。

```yaml
parts: {script: parts.py, params: {height_mm: 55}}
```

```python
def build_parts(ctx):                       # 部品を足す
    ctx.rod("antenna", (30, -80, 15), (42, -95, ctx.params["height_mm"]), 5, material="black", part_type="antenna")

def build_body(ctx):                        # body_shape: custom のときの胴体。名前は body_core
    return ctx.loft("body_core", loops, material="white", part_type="body")
```

| `ctx` | |
|---|---|
| `box(名前, 大きさ, 中心, material, bevel, rotation_deg, part_type)` | 角を丸められる箱 |
| `rod(名前, 始点, 終点, 直径, material, part_type)` | 丸棒 |
| `loft(名前, 輪の列, material, smooth, part_type)` | 同じ点数の輪をつないで両端をふさぐ |
| `mesh(名前, 頂点, 面, material, smooth, part_type)` | 自由な形。閉じた形にする |
| `plates(名前, 外形, [(下の Z, 上の Z), …], material, part_type)` | 同じ外形の板を重ねた 1 つの部品。板 2 枚の胴体は `return ctx.plates("body_core", outline, [(-16, -14), (14, 16)], part_type="body")` |
| `z(高さ)` | 接地面からの高さ → Z。**高さはこれで書く**（原点の値を直接書くと、全高を変えたときにずれる） |
| `rotors`・`arm_deg(ロータ)`・`on_arm(ロータ, 外へ, 左へ, z)` | ロータの位置、アームの向き、アームに沿った点。`box(…, on_arm("r1", 200), rotation_deg=(0, 0, ctx.arm_deg("r1")))` |
| `params`・`config` | 諸元表の `params`、生成用の設定（`config["body"]` など） |

material は `look.colors` の名前と `"#rrggbb"`、灯りは `signal_red`・`signal_green`、ほかに `copper`・`translucent`。
三角形は 4 発までで 2 万、5 発以上で 3 万が上限。角を丸めた箱は重いので、小さい部品は `bevel` 0（または `segments` 1）にする。
決まった形の部品を自作に替えるときは、`overrides` で元を消し（`motor_mount: {enabled: false}`）、同じ名前（`motor_mount_r1` …）を付けると検査がそのまま使える。
回る部品（プロペラの付け根の金具など）と、板の穴は、いまは作れない。

寸法は mm、右 +X・前 +Y・上 +Z、Z は胴体の中心の高さが 0。部品は胴体か、胴体につながる部品に少し差し込む（離れていると検査 `11_connected` で NG）。

## flight（飛ばすときだけ）

```yaml
flight:
  takeoff_mass_kg: {value: 1.68, kind: assumed, note: フレーム 0.61 kg に電池・モータ・電装を足した}
  battery_wh: {value: 74, from: s2, kind: official}
```

| 名前 | 意味 | 書かないとき |
|---|---|---|
| `takeoff_mass_kg` | 飛ぶときの重さ（電池・荷物込み） | `mass_kg` の `means` に「電池込み」「全備」などとあればその値。**なければ止まる** |
| `battery_mass_kg`・`battery_voltage_v`・`battery_wh` | 電池 | 重さの 3 割、重さに応じて 14.8 / 22.2 / 44.4 V、148 Wh/kg |
| `motor_mass_kg`・`propeller_mass_kg` | 1 個・1 枚の重さ | 大きさから |
| `motor_kv` | モータの KV | 回転数を翼端の速さで決める |
| `max_thrust_n` | 1 発の最大推力 [N] | 全開で重さの 2 倍 |

飛行制御装置・GPS の位置は、`part_type` が `flight_controller`・`gps` の部品から取る（なければ胴体の中心と上面）。

## overrides

上で表せない部品や形を足す。中身は `config/*_model.yaml` と同じ書き方（右 +X・前 +Y・上 +Z、mm）。
**Z は接地面からではなく、原点（胴体の中心の高さ）からの値**。原点の高さは、作られた設定の `root_height_above_ground_mm`。

```yaml
overrides:
  model:
    body: {bevel_mm: 20}                      # 辞書は重ねる
    propeller: {blade_shape: scimitar, blade_max_chord_mm: 42, blade_root_width_mm: 20, blade_tip_width_mm: 14, display_angles_deg: {r1: 75}}
    arm: {extend_to_radius_mm: 800}           # tube だけ。モータの先まで伸ばす
    equipment:
      boxes+:                                 # 名前の後ろに + を付けると、リストの後ろに足す（付けないと置き換え）
      - {id: antenna, part_type: antenna, dimensions_mm: [30, 30, 40], location_mm: [0, -60, 55], material: dark}
      struts+:                                # 2 点を結ぶ丸棒
      - {id: brace, part_type: brace, diameter_mm: 6, start_mm: [0, 0, 0], end_mm: [0, 90, 20], material: carbon}
    structure:
      members+:                               # 部品名は frame_<id>
      - {id: rail, shape: cylinder, profile: rail, dimensions_mm: [10, 10, 250], location_mm: [30, 0, -30], rotation_deg: [90, 0, 0], material: carbon}
```

よく使う項目:

| 項目 | 注意 |
|---|---|
| `propeller.blade_shape` | `flat`（既定）/ `scimitar`・`tapered_pointed`（先細りで後ろへ曲がる）。先細りは翼端の角の分だけ径が 1 % ほど大きくなるので、検査が NG なら `diameter_mm` を少し小さく書く |
| `propeller.display_angles_deg` | 止まっているときの羽根の向き（ロータごと） |
| `motor_mount.dimensions_mm` | モータ台の大きさ。**前後寄りのロータ（\|前後\| > \|左右\|）では、箱の X と Y が入れ替わる**。`rotation_deg_by_rotor` を書くときは、アームの角度から 90 を引く |
| `physics` | `mass_g`、`center_of_mass_mm` など。慣性は箱庭・PX4 につなぐときに決める |

ほかの項目は、作られた `*_model.yaml` に全部出ている。`config/*_model.yaml` の既存の機体も見本になる。

受け入れ基準（`overrides.acceptance`）で変えてよいのは、**測る部品の名前と数だけ**。値と許容差は変えない（値を直すのは `facts`）。

```yaml
  acceptance:
    checks:
      extents:
        gear_width: {parts: ["foam_.*"]}      # 自作の部品で測る
      ground_contact: {feet: ["foam_.*"], count: 24}
```
