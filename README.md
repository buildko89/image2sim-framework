# image2sim-framework

> **機体作成エージェントの手順書**（ドローンの情報を渡して、Blender・Godot のモデルを作り、PX4 で飛ばす）: [aircraft_agent/docs/manual.md](aircraft_agent/docs/manual.md)

実在の猫（koha）の写真から、ゲームエンジンで動く リグ+アニメーション付き 3D モデルを作るプロジェクト。

現在の成果物は **`output_v2/base/p3_koha9face.glb`**（三毛猫 koha の可動モデル。10アクション内蔵:
Idle×2 / Walk / Walkback / Run / ネコパンチ×2 / Jump / 香箱座り / お座り）と、
**Godot 4.x の操作デモ**（`output_v2/godot/Godot3dcat/`。WASD 移動・ジャンプ・パンチ・座りポーズ）。
このリポジトリには、その生成パイプライン一式と経緯ドキュメントが入っている。

加えて、実測寸法と複数方向の写真を基に、Blender Pythonでドローンを部品単位に
組み立てる**パラメトリックドローン生成機能**、および自動運航船（MASS / MEGURI2040）向けの
船体ロフト・40点浮力サイト・MJCF変換・貴島操縦微係数・箱庭Viewer同期プロファイルを自動生成する
**パラメトリック船舶生成機能**を収録している。ローカル3D生成AIは使用しない。

| 顔（正面, 1440px キャプチャ） | 全アニメ × 4方向 |
|---|---|
| ![face](images/koha9face_head_front.png) | ![overview](images/koha9face_overview.png) |

## 経緯（v1 → v2）

- **v1**（タグ `v1-tripo` まで）: 画像→3D 生成（TripoSR 等のローカル生成、Tripo API 検証）を軸にした
  汎用フレームワーク構想。写真からの直接生成は品質が足りず、方針転換した。
- **v2**（現在, `pipeline_v2/`）: **市販のリグ付き猫ベースモデルを土台に、写真の猫へ「作り替える」**
  アプローチ。再バインド→体型・顔のメッシュ変形→写真実測の三毛柄をテクスチャに焼き込み→髭・毛シェル
  生成→アニメーションのリターゲット、までをすべてスクリプトで決定的に再生成できる。

## v2 パイプラインの構成

すべて `python pipeline_v2/<script>.py` で実行する（Blender 5.0 を `--background` で呼ぶ）。

| 段 | ランナー | 内容 |
|---|---|---|
| P1a〜P2 | `p2_run.py` | ベースモデルの再バインド（Automatic Weights + Data Transfer）→ 頭・体型の整形 → 尻尾カール（Apply as Rest Pose）→ 8アニメのワールド差分リターゲット |
| UVベイク | `p3_uv_bake.py` | UV テクセル→3D位置/支配ボーンのマップ（柄を3D座標で定義するための土台） |
| P3〜P4 | `p3_run_koha9face.py` | 三毛柄の塗り（写真実測パレット）→ 髭生成 → 毛シェル4層 → 尻尾高密度化・細身化・伸長 → 機械ゲート → 1440px キャプチャ |

品質は2本の機械ゲートで回帰検証する:

- `qa_skin_stretch.py` — 全アニメの辺の伸びからスキニング破綻を検出（皮膚 0.5% / 毛シェル 1.0%）
- `qa_belly_bind.py` — 腹のウェイトが脚ボーンに吸われていないか

顔まわりの数値調整の方法は **`FACE_TUNING_GUIDE.md`** にまとめてある。
メッシュ変形時の塗りアンカー追従は `pipeline_v2/p4_remap_anchors.py`（新旧 UV ベイクの同一テクセル対応）。

## パラメトリックドローン生成

### 概要

写真から完成メッシュを直接生成するのではなく、実測寸法をYAMLへ記録し、中央ボディ、アーム、
押出フレーム、主翼、モーター、ESC、プロペラ、プロペラガード、脚部をBlender上で決定的に生成する。

- 既存の4ロータX型・ガード付きdrone2を再生成可能
- ローター数、配置、回転方向、各部品の寸法と有無を設定可能
- 4ロータ互換、放射配置、モーター座標の個別指定に対応
- `.blend`、GLB、6方向レンダー、寸法QA、日本語レポートを同じ設定から生成
- 各プロペラは独立ノードを持ち、BlenderやGLB読込先で個別に回転可能

詳しい操作は[パラメトリックドローン生成 詳細利用手順](newplan2/06_パラメトリックドローン生成_詳細利用手順.md)、
設計方針は[テンプレート方式の設計・利用方法](newplan2/05_テンプレート方式設計と利用方法.md)を参照。

### 必要環境

- Windows
- Python 3.x（3.14 と 3.12 で試験を確認。2026-12 からは 3.14 の venv を推奨）
- Blender 5.2 LTS
- `requirements.txt`のPythonパッケージ

```powershell
py -V:3.14 -m venv .venv                       # .venv は git 管理外
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install usd-core mujoco   # USD・NC 加工機の試験を動かすとき（usd-core 26.11・mujoco 3.9.0 で確認）
```

以下の `python` は、この venv の python（`.venv\Scripts\python.exe`）に読み替える。

Blenderを標準パス以外へインストールした場合は、実行時に`--blender`で指定する。

### droneを生成する

公開リポジトリには実物写真を含めていない。写真比較シートも生成する場合は、次の6枚を
`input/raw_photos/drone/`へ配置する。

```text
上.jpg
下.jpg
前.jpg
後.jpg
左.jpg
右.jpg
```

実測値と部品寸法は[`config/drone2_model.yaml`](config/drone2_model.yaml)が参考になる。

生成コマンドは次のとおり。

```powershell
python scripts\drone_model\run_build.py --overwrite
```

写真を配置せず、モデル生成だけを行う場合：

```powershell
python scripts\drone_model\run_build.py --overwrite --skip-contact-sheet
```

主な出力先は`output/drone2_parametric/`である。

| 成果物 | 内容 |
|---|---|
| `drone2.blend` | 編集・確認用Blenderファイル |
| `drone2.glb` | ゲームエンジン・シミュレータ連携用モデル |
| `renders/*.png` | 上下前後左右の6方向レンダー |
| `comparison_sheet.png` | 実物写真とレンダーの比較シート |
| `qa_report.json` | 寸法、ローター数、必須部品名の検査結果 |
| `BUILD_REPORT.md` | 日本語の生成結果レポート |
| `resolved_config.json` | テンプレート継承後の最終設定 |

参照用として、`output/drone2_parametric/`の現行drone2、過去形状の`archive`、6方向レンダー、
および`hex6_radial/`の6ロータ成果物はGitへ収録している。ログ、JSONレポート、比較シート、
Blenderの自動バックアップは引き続きGit管理対象外で、ローカルで再生成する。

### 別のドローンを生成する

機体固有のYAMLから、近いテンプレートを継承する。

```yaml
template_file: config/drone_templates/multirotor_base.yaml
subject_id: new_drone

layout:
  mode: radial
  rotor_count: 6
  radius_mm: 55.0

body:
  width_mm: 42.0
  length_mm: 60.0
  height_mm: 18.0
```

利用できる配置方式：

| `layout.mode` | 用途 |
|---|---|
| `square_diagonal` | 対角モーター中心間距離から4ロータX型を作る |
| `radial` | 任意数のローターを中心から同じ半径へ等間隔配置する |
| `explicit` | 各モーターのX・Y座標を個別指定する |

6ロータの設定例を実行する場合：

```powershell
python scripts\drone_model\run_build.py `
  --config config\examples\hex6_radial_model.yaml `
  --overwrite `
  --skip-contact-sheet
```

テンプレートは[`config/drone_templates/`](config/drone_templates/)にある。新しい機体では、
写真からモーター中心位置と外形を確認し、全幅、全長、ボディ寸法、プロペラ径を実測して
機体固有YAMLへ入力する。既存の部品で表現できないダクト、ジンバル、折り畳み機構などは、
`blender/drone_model/build_drone.py`へ専用の部品生成関数を追加する。

### 定義済みの機体：`logi_hex6` / `shell_quad35`

箱庭（MuJoCo・Godot）で飛ばすところまでそろえた機体。どちらも機首は +Y、原点は推定重心。

| 機体 | 設定 | 内容 | 出力 |
|---|---|---|---|
| `logi_hex6`（標準構成） | `config/logi_hex6_base.yaml` | 物流向け 6 発ヘキサ。ロータ中心の半径 535 mm、キャノピーあり | `output/logi_hex6_parametric/` |
| `logi_hex6`（デモ構成） | `config/logi_hex6_demo.yaml` | 標準構成に円弧ガード・荷物箱・マストと風況センサを追加 | `output/logi_hex6_demo_parametric/` |
| `shell_quad35` | `config/shell_quad35_model.yaml` | 白い一体シェルの空撮クアッド。軸距 350 mm、カメラの傾き用ノード `gimbal_pitch`（−90〜+30°） | `output/shell_quad35_parametric/` |

生成したあと、GLB を実測して寸法・回転方向・接地・部品の干渉などを基準（`config/acceptance/`）と照合する。
結果は GLB の隣の `ACCEPTANCE.md` に出る。

```powershell
python scripts\drone_model\run_build.py --config config\shell_quad35_model.yaml --overwrite --skip-contact-sheet
python scripts\drone_model\check_acceptance.py --spec config\acceptance\shell_quad35.yaml
```

隣のフォルダの hakoniwa-godot-drone へ GLB を配置する（場所は `--godot-repo` で変えられる）：

```powershell
python scripts\drone_model\deploy_to_godot.py --model-id shell_quad35 `
  --files shell_quad35_parametric/shell_quad35.glb --write-import
```

物理モデル（MJCF）は、同じ `.blend` から hakoniwa-mujoco-drone の `tools/blend2mjcf.py` で作る。

### 検証

テンプレート継承と配置計算のテスト：

```powershell
python -m unittest tests.test_drone_model_templates -v
```

---

## パラメトリック船舶生成（MASS / MEGURI2040 向け）

### 概要

日本財団 MEGURI2040 / DFFAS+ および IMO MASS（海上自律航行船）シミュレータ向けに、公開主要目（$L_{PP}, B, d, C_b$）やテンプレートから、Blender 3D モデル、40点波面浮力サイト、マルチボディ MJCF（MuJoCo 物理モデル）、貴島（1990）推定式による MMG 操縦流体微係数、および箱庭 Viewer（Godot / Unreal Engine）同期プロファイルを決定論的に一括生成する。

- **40点マルチステーション波面浮力サイト**: Station 0〜19 の両舷に浮力計測サイト（`<site>`）を自動配置。
- **航海センサマウント & 航海灯**: 航海レーダ（スピン関節）、AIS、LiDAR、船首カメラ、航海灯（紅・緑・白）。
- **レーダ反射断面積 (RCS)**: 船体凸コライダの `geom user` 属性へ RCS $\sigma$ [$\text{m}^2$] を埋め込み。
- **MMG操縦運動流体微係数**: 貴島（1990）推定式により初期 MMG 係数 `hydro_mmg.json` を主要目から自動算出。
- **Viewer同期プロファイル**: Godot 4.7.1 / Unreal Engine 5.8 共通の関節階層定義 `ship_sync.profile.json` を出力。

### 定義済み船舶テンプレート

テンプレートは [`config/ship_templates/`](config/ship_templates/) に収録：

| テンプレートID | 船種・代表船 | 主要目 ($L_{PP} \times B \times d$) | RCS $\sigma$ | AIS |
|---|---|---|---|---|
| `container_749gt` | 749GT型内航コンテナ船（「みかげ」「すざく」級） | $90.0\text{ m} \times 14.0\text{ m} \times 3.8\text{ m}$ | $2,500\text{ m}^2$ | Class A |
| `container_700teu` | 700TEU型コンテナ船（「げんぶ」級） | $124.0\text{ m} \times 21.0\text{ m} \times 6.5\text{ m}$ | $8,000\text{ m}^2$ | Class A |
| `ferry_seto` | 瀬戸内旅客フェリー（「それいゆ」級） | $60.0\text{ m} \times 14.0\text{ m} \times 3.2\text{ m}$ | $1,200\text{ m}^2$ | Class A |
| `fishing_boat` | 小型沿岸漁船（非AIS / 低RCS） | $10.5\text{ m} \times 3.2\text{ m} \times 0.9\text{ m}$ | $5\text{ m}^2$ | なし |

### 船舶モデルを生成する

全4隻を一括生成する場合：

```powershell
python scripts\ship_model\run_build.py all
```

特定船（例: 749GTコンテナ船）のみを生成する場合：

```powershell
python scripts\ship_model\run_build.py container_749gt
```

PowerShell ラッパー経由で実行する場合（UTF-8 BOM 対応）：

```powershell
.\scripts\ship_model\run_build.ps1 -Target container_749gt
```

主な出力先は `output/<ship_id>/`（例: `output/container_749gt/`）である。

| 成果物 | 内容 |
|---|---|
| `<ship>.blend` | 船殻ロフト・構造物・マウント・航海灯を含むBlenderファイル |
| `<ship>.glb` | Godot / Unreal Engine 向け glTF 2.0 モデル（PBRマテリアル） |
| `<ship>.xml` | 40点浮力サイト・RCS属性・関節ツリーを含む MuJoCo MJCF モデル |
| `hydro_mmg.json` | 貴島（1990）推定式による MMG 操縦流体微係数・付加質量・プロペラ舵干渉係数 |
| `ship_sync.profile.json` | 箱庭 Viewer（Godot / Unreal）向けロボット・関節同期プロファイル |
| `renders/*.png` | 6方向正投影（front, back, port, starboard, top, iso）レンダリング画像 |
| `BUILD_REPORT.md` | 主要目・署名・成果物リンクを含む日本語ビルドレポート |

### 船舶パイプラインの検証

```powershell
pytest tests\test_ship_templates.py tests\test_ship_kijima_mmg.py tests\test_ship_build.py -v
```

Blender生成コードの構文確認：

```powershell
python -m compileall scripts\drone_model blender\drone_model
```

## パラメトリック加工機生成（協働ロボットのマシンテンディング向け）

船舶生成と同じ流れ（テンプレートYAML → Blender → GLB／MJCF／同期プロファイル → QA）で、
NC 加工機（横形旋盤・複合加工機）・ロボット台車・パレットを生成する。生成物は
hakoniwa-ncmachine（`tools/import_model.py`）が取り込み、hakoniwa-cobot の MuJoCo 世界に入れる。
寸法はメーカーの公開仕様（外形・チャック径・ストローク）と写真からの推定値（扉開口・主軸位置）で、区分は `provenance` に記録する。実測値が手に入ったら YAML を差し替える。

| テンプレートID | 内容 |
|---|---|
| `turning_h_k1` | 1サドルCNC旋盤（1主軸・3爪チャック・前面自動扉・タレット） |
| `turning_h_k2` | 複合加工機（1主軸・B軸ミーリングヘッド・心押台。外形 4175 × 2700 × 2715 mm） |
| `turning_h_k2s` | 複合加工機の第2主軸付き（`turning_h_k2` を継承し、心押台を第2主軸に置き換え） |
| `cart_large` | ロボット台車（1000 × 800 × 505 mm） |
| `cart_mobile` | 移動式ロボット架台（810 × 1345 × 800 mm） |
| `pallet_M`・`pallet_L` | パレット台＋パレット（840 × 740 mm、Φ90〜150 用 20 個・Φ150〜200 用 12 個） |
| `stand_temp` | 仮置き台（Φ200 級 2 個用） |

```powershell
python scripts\nc_machine\run_build.py all                  # Blender が無ければ GLB・レンダーを省いて続ける
python scripts\nc_machine\run_build.py turning_h_k1 --require-blender
```

出力先は `output/nc_machine/<id>/`（Git 管理外）：`<id>.xml`（MJCF）、`<id>.glb`・`<id>.blend`・`renders/`（Blender 使用時）、
`robot_interface.json`（装着位置・進入点）、`machine_sync.profile.json`、`resolved_config.json`、`qa_report.json`、`BUILD_REPORT.md`。
形は `scripts/nc_machine/nc_geometry.py` の 1 か所で計算し、Blender と MJCF の両方が使う。

```powershell
pytest tests\test_nc_machine_templates.py -v
```

## パラメトリックカメラ生成（ロボット手首のビジョンカメラ → Isaac Sim 用 USD）

Isaac Sim のアセットに無いカメラを、hakoniwa-mujoco-sensor の設定 JSON（光学・外形・質量の正本）と
テンプレート YAML（見た目の細部）から生成する。流れは加工機と同じ（テンプレート → Blender → GLB／USD → QA）。

| テンプレートID | 内容 |
|---|---|
| `irvision_2d` | FANUC iRVision 2D（グレースケール 1280×1024・8 mm・赤色 LED、外形 80×131.8×74 mm、0.6 kg）。正本は `hakoniwa-mujoco-sensor/config/irvision/irvision_2d_gray_8mm.json` |

```powershell
python scripts\camera_model\run_build.py irvision_2d                         # 兄弟フォルダの hakoniwa-mujoco-sensor を読む
python scripts\camera_model\run_build.py irvision_2d --sensor-config <json>  # 設定 JSON を指定する
python scripts\camera_model\run_build.py irvision_2d --publish <フォルダ>    # QA に合格したら USD 一式をコピーする
```

出力先は `output/camera_model/<id>/`（Git 管理外）：`<id>.usda`（Isaac Sim 用。Z 上・m）、`<id>_visual.usdc`（見た目）、
`<id>.glb`・`<id>.blend`・`renders/`、`resolved_config.json`、`qa_report.json`、`BUILD_REPORT.md`。

USD の中身：`/<root>/Visual`（見た目）、`/<root>/Collision`（外形の箱・質量）、`/<root>/OpticalFrame/Camera`
（UsdGeom.Camera。焦点距離・撮像の大きさは mm。属性 `irvision:*` に解像度・形式・内部パラメータ）、
`/<root>/OpticalFrame/LED`（赤色の DiskLight＋ShapingAPI）。本体の座標は原点＝光学中心、+x＝光軸、+z＝上。
QA（23 項目）は外形・衝突・質量・カメラの向きと画角・LED を設定 JSON と照合する（Blender 同梱の pxr と Isaac Sim 5.0 の pxr の両方で合格を確認）。

```powershell
pytest tests\test_camera_templates.py -v
```

## リポジトリ構成

```text
pipeline_v2/   v2 パイプライン本体（USD自動ビルドランナー・猫モデル生成）
docs/          OpenUSDパイプライン手順書、物理・センサー仕様書、Isaac Sim導入ガイド
newplan/       v2 の経緯・結果ドキュメント（P0仕様、各段の結果、セッションログ）
newplan2/      パラメトリックドローンの設計・採寸・テンプレート利用方法
newplan4/      2 機体（logi_hex6・shell_quad35）の作成記録（計画書・進捗・採寸・QA）
blender/       猫モデルおよびドローン部品生成用のBlenderスクリプト群
scripts/       画像処理、検証、ドローン生成、USD/GLBエクスポートランナー
config/        猫用パレット、ドローン機体設定、ドローンテンプレート
output_v2/     生成物（p3_koha9face の glb/blend/テクスチャ、USDマスター、派生GLB）
output/        ドローン生成物（パラメトリックUSDマスター、USDZ、派生GLB）
output_v2/godot/Godot3dcat/   Godot 4.6 プロジェクト（猫コントローラ+ビューア。下記）
images/        README 用プレビュー画像
video_agent/   動画作成フレームワーク（台本 video.yaml → 動画。エージェント用スキル make-video。下記）
voice_agent/   声の解説エージェント（解説の台本 narration.yaml → 声つきの動画。スキル make-narration。下記）
aircraft_agent/ 機体作成エージェント（諸元表 → .blend・GLB・Godot のシーン。スキル make-aircraft。下記）
FACE_TUNING_GUIDE.md   顔の数値調整ガイド
```

## 動画を作る（video_agent）

生成したモデルやシミュレーションの録画から、字幕付きのデモ動画・解説動画を作る仕組み。
AI エージェント（Claude Code・Codex）に「〜の動画を作って」と頼むと、素材探し・録画・台本・作成・確認まで進む。
頼み方は [video_agent/docs/how_to_ask.md](video_agent/docs/how_to_ask.md)、仕組みとコマンドは [video_agent/README.md](video_agent/README.md)。

## 動画に声の解説を付ける（voice_agent）

動画を作った後に「声の解説を付けて」と頼むと、解説の文を書き、読みと時刻を合わせて、声つきの動画を作る。動画の担当とは別に動き、続けて使える。
使い方とコマンドは [voice_agent/README.md](voice_agent/README.md)、台本の書き方は [voice_agent/docs/narration_yaml.md](voice_agent/docs/narration_yaml.md)。

## 機体を作る（aircraft_agent）

機体の情報・寸法・URL・写真から、Blender ファイルと Godot 用のアセットを作る仕組み（3〜8 発のマルチロータ）。
AI エージェントに「この機体を作って」と頼むと、資料探し・諸元表・生成・検査・Godot での確認まで進む。「PX4 で飛ばして」と言えば、PX4 のシミュレーションで飛ばす。
使い方は [手順書](aircraft_agent/docs/manual.md)、頼み方は [aircraft_agent/docs/how_to_ask.md](aircraft_agent/docs/how_to_ask.md)、仕組みとコマンドは [aircraft_agent/README.md](aircraft_agent/README.md)、いまある機体は [aircraft_agent/MODELS.md](aircraft_agent/MODELS.md)。

## OpenUSD パイプライン（SimReady & マルチエンジン配信）

本フレームワークは、**OpenUSD（Universal Scene Description）をマスターアセット（Single Source of Truth: SSoT）** とする新パイプラインに対応しています。

- **SimReady 物理統合（UsdPhysics）**: ドローンの回転ジョイント（`PhysicsRevoluteJoint`）、剛体・質量・慣性、凸包コライダ、猫の尻尾ジョイントおよび足裏接触球コライダを標準搭載。
- **VariantSets（バリアント）**: プロペラガード着脱、バッテリー交換、毛柄切り替え、LOD切り替えを非破壊で動的に変更可能。
- **センサー & BOM**: FPVカメラ（`UsdGeomCamera`）、6軸IMUセンサー、部品台帳（BOM）メタデータを Prim に統合。
- **マルチエンジン自動派生**: マスター USD から、自己完結型 SimReady パッケージ（`.usdz`）と Godot 4.x 向け最適化 GLB（`.glb`）をワンコマンドで自動一括生成。

### USD ビルドと確認コマンド

```powershell
# ドローンおよび猫アセットの USD / USDZ / 派生GLB を一括生成
python pipeline_v2\run_usd_build.py --asset all

# 生成されたモデルを Blender GUI でマテリアル表示・目視確認
python scripts\usd\open_in_blender_gui.py --asset drone
python scripts\usd\open_in_blender_gui.py --asset cat

# USD 物理・バリアント・CI/CD パイプラインの全テストを実行
python -m pytest tests/test_usd_physics.py tests/test_usd_variants_sensors.py tests/test_usd_pipeline_phase4.py -v
```

詳しい仕様と操作手順は **[OpenUSD パイプライン利用手順書 (docs/usd_pipeline_guide.md)](docs/usd_pipeline_guide.md)**、NVIDIA Isaac Sim 環境の導入手順は **[docs/isaac_sim_setup_guide.md](docs/isaac_sim_setup_guide.md)** を参照してください。

## Godot で動かす

`output_v2/godot/Godot3dcat/` は Godot 4.6 のプロジェクト。モデル glb はリポジトリ肥大を
避けるため未収録なので、最初に `output_v2/base/` からコピーする（インポート設定
`p3_koha9face.glb.import`（ループ指定入り）はコミット済み）。

```powershell
Copy-Item output_v2\base\p3_koha9face.glb output_v2\godot\Godot3dcat\
godot --path output_v2/godot/Godot3dcat res://scenes/PlayTest.tscn
```

| シーン | 内容 |
|---|---|
| `scenes/PlayTest.tscn` | 操作デモ。WASD=移動 Shift=走る S=後退 Space=ジャンプ J/K=ネコパンチ C=お座り V=香箱 Q/E=カメラ |
| `scenes/ViewFace.tscn` | 全10アクションのビューア（1〜9,0 で切替） |
| `scenes/JumpTest.tscn` | ジャンプの放物線+着地補正の検証（T で補正 ON/OFF 比較） |
| `scripts/cat_controller.gd` | キャラ本体。入力を持たない「意図 API」設計（プレイヤーでも AI でも駆動可能） |

## 含めていないもの（公開リポジトリのため）

- `input/` — 実物の猫の写真 **再配布不可のため除外**
- `output_v2/` の大部分 — パイプラインで決定的に再生成できる中間生成物・バックアップ
- v1 期のゲームエンジン作業フォルダ（godot / unity / unreal）と設計・タスク文書（docs）— ローカル管理
  （現行の Godot プロジェクトは `output_v2/godot/Godot3dcat/` として公開している）
- `png/`、Godot が自動展開したテクスチャ

**アセットの利用について**: コミットされている `p3_koha9face.*`（GLB/blend/テクスチャ）は、プレビュー・学習目的での閲覧を想定しており、**素材としての再配布・再利用はできません**。

## ライセンス

ソースコード（スクリプト・Blender 生成コード・設定 YAML・ドキュメント）は [MIT License](LICENSE) で公開します。

ただし、上記「アセットの利用について」に書いた猫のモデル資産（`p3_koha9face.*` とその派生物、市販ベースモデル由来のデータ）および実物の写真は MIT License の対象外です。

## 再生成のしかた（ローカル）

前提: Windows / Blender 5.2 / Python 3.x / `input/` に素材と写真がある環境。

```powershell
python pipeline_v2\p2_run.py                                   # 上流（バインド〜リターゲット）
python pipeline_v2\p3_uv_bake.py --glb output_v2\base\p2_koha.glb
python pipeline_v2\p3_run_koha9face.py                         # 柄・髭・毛・ゲート・キャプチャ
```

結果画像: `output_v2/reports/p1_shots/p3k9f_head_*.png`（顔4方向）、
`output_v2/reports/p1_contact_p3k9f_overview.png`（全アニメ×4方向）。

## v1 のドキュメント

v1 期のタスク仕様・レビュー運用の文書はローカル管理に移した（公開対象外）。
v1 最終時点のコードはタグ `v1-tripo` を参照。
