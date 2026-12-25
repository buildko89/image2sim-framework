# aircraft-agent

AI エージェントに機体の情報・寸法・URL・写真を渡すと、Blender ファイル（`.blend`）と Godot 用のアセット（GLB・確認用シーン）を作る仕組み。
モデルを作るのは、このリポジトリの `scripts/drone_model/`・`blender/drone_model/`。ここにはエージェントへの指示と、つなぐ道具 `af` を置く。

> 作れるのは 3〜8 発のマルチロータ。胴体は、写真の輪郭に合わせて断面を並べる殻か、既存の部品で作る。

```mermaid
flowchart LR
  U["情報・寸法・URL・写真"] --> Y["諸元表 aircraft.yaml<br/>値と出どころ"]
  Y --> C["af check<br/>矛盾を調べる"]
  C --> B["af build<br/>Blender で生成・検査"]
  B -->|画像を見て直す| Y
  B --> G["af godot<br/>置く・シーン・自己テスト"]
```

| コマンド | すること |
|---|---|
| `af new <id>` | 諸元表のひな型を作る |
| `af check <id>` | 矛盾・不足を調べ、決まった寸法を「資料・計算・推定」に分けて出す |
| `af plan <id>` | 生成用の設定と受け入れ基準を作る（`af build` が中で行う） |
| `af build <id>` | Blender で作り、検査し、見る画像を作る |
| `af godot <id> [--project <場所>]` | Godot に置き、確認用シーンを作り、ロータの向きを確かめる |
| `af status` | 機体の一覧 [MODELS.md](MODELS.md) を作り直し、Godot 側の写しが古くないかを調べる |
| `af install [--remove]` | Claude Code と Codex に登録する・外す |
| `af doctor` | 必要なソフトと登録を確かめる |

`af` は、Bash なら `bash aircraft_agent/af.sh`、PowerShell なら `aircraft_agent\af.cmd`。`<id>` の代わりに諸元表の場所も書ける。

```bash
bash aircraft_agent/af.sh build aircraft_agent/examples/demo_quad45.yaml     # 見本（出力は input/aircraft/demo_quad45/。git に入らない）
```

## 入れ方

```bash
git clone https://github.com/buildko89/image2sim-framework.git && cd image2sim-framework
python -m venv .venv                                        # Python 3.12 以上
.venv/bin/pip install numpy pillow pyyaml                   # Windows は .venv\Scripts\pip
bash aircraft_agent/af.sh install                           # どのフォルダからでも「機体を作って」で動くようになる
bash aircraft_agent/af.sh doctor
```

- **clone は main にしておく**（別のブランチに切り替えると、スキルが呼ぶ道具も切り替わる）
- `skill/SKILL.md`・`agents/` を直したとき、置き場を変えたときは、`af install` をやり直す
- Blender・Godot の場所が見つからないときは、環境変数 `BLENDER`・`GODOT_BIN` か、`~/.config/hakoniwa/blender_bin`・`godot_bin`（1 行に実行ファイルの場所）に書く
- Linux の Blender は、[公式の配布](https://download.blender.org/release/Blender5.2/) の `linux-x64.tar.xz` を展開して使う。`/usr/local/bin/blender-5*/` にあれば自動で見つける

必要なもの: リポジトリの `.venv`（[README](../README.md) のとおり）、Blender 5.2、Godot 4.7 mono（`af godot` だけ）。

- **頼み方**: [docs/how_to_ask.md](docs/how_to_ask.md)
- 指示の正本: [skill/SKILL.md](skill/SKILL.md)
- 諸元表の書き方: [docs/aircraft_yaml.md](docs/aircraft_yaml.md)
- 試験: `python -m unittest aircraft_agent.tests.test_af`（1 秒）、`python aircraft_agent/tests/regress.py`（生成器を変えたとき。既存の機体を Blender で作り直し、保存してある出力と比べる）
