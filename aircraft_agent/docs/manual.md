# 機体作成エージェントの手順書

機体の情報を渡して、Blender ファイルと Godot 用アセットを作り、PX4 のシミュレーションで飛ばすまで。Windows・Linux 共通。

| やりたいこと | 読む所 |
|---|---|
| 初めて使う PC | [1. 準備](#1-準備pc-ごとに-1-回) |
| 機体を作る | [2. 作る](#2-作る) |
| 作った機体を直す | [3. 直す](#3-直す) |
| PX4 で飛ばす | [4. 飛ばす](#4-飛ばすpx4) |
| 自分でコマンドを打つ | [5. コマンド](#5-エージェントを使わずにコマンドで) |
| 動かない | [7. 困ったとき](#7-困ったとき) |

## 1. 準備（PC ごとに 1 回）

### ① 必要なもの

| | 作るだけ | Godot で見る | 飛ばす |
|---|:-:|:-:|:-:|
| Python 3.12 以上、git、Blender 5.2 | ○ | ○ | ○ |
| Claude Code か Codex（ログイン済み） | ○ | ○ | ○ |
| Godot 4.7 mono と .NET 8、隣に `hakoniwa-godot-drone` | | ○ | |
| 隣に `hakoniwa-mujoco-drone`（ビルド済み） | | | ○ |
| PX4 の入った Linux（この PC でも、ssh でつながる別の PC でもよい） | | | ○ |

リポジトリは、同じフォルダに並べる。

```
work_git/
├─ image2sim-framework/      ← このリポジトリ（main にしておく）
├─ hakoniwa-godot-drone/
├─ hakoniwa-mujoco-drone/
└─ hakoniwa-simenv-4dst/     ← PX4 で飛ばす Linux だけ
```

### ② 入れる

Windows（PowerShell）:

```powershell
git clone https://github.com/buildko89/image2sim-framework.git
cd image2sim-framework
python -m venv .venv
.venv\Scripts\pip install numpy pillow pyyaml
aircraft_agent\af.cmd install
aircraft_agent\af.cmd doctor
```

Linux:

```bash
git clone https://github.com/buildko89/image2sim-framework.git
cd image2sim-framework
python3 -m venv .venv
.venv/bin/pip install numpy pillow pyyaml
bash aircraft_agent/af.sh install
bash aircraft_agent/af.sh doctor
```

- `install` は、どのフォルダからでも「機体を作って」で動くように、Claude Code と Codex に登録する。**登録した後に開いた会話から**使える
- `doctor` の「NG」は直す。「なし」は、右に書いてある機能を使わないなら、そのままでよい
- Blender・Godot が見つからないときは、環境変数 `BLENDER`・`GODOT_BIN` か、`~/.config/hakoniwa/blender_bin`・`godot_bin`（1 行に実行ファイルの場所）に書く
- Linux の Blender は、[公式の配布](https://download.blender.org/release/Blender5.2/) の `linux-x64.tar.xz` を展開する。`/usr/local/bin/blender-5*/` にあれば自動で見つける

### ③ 飛ばす準備（PX4 を使うときだけ）

`hakoniwa-mujoco-drone` と `hakoniwa-simenv-4dst` は非公開のリポジトリなので、閲覧できる GitHub アカウントが要る（権限がないと、下のリンクも 404 になる）。

1. 飛ばすデータを作る PC（Windows でも Linux でも）で、`hakoniwa-mujoco-drone` を[マニュアル 00](https://github.com/hako-community/hakoniwa-mujoco-drone/blob/main/docs/manual/00_setup.md) のとおりビルドする。`swarm_app` が別の場所にあれば、環境変数 `SWARM_APP` に書く
2. Linux で、[PX4 版 風況デモの手順書](https://github.com/hako-community/hakoniwa-simenv-4dst/blob/main/examples/wind_flight_demo/PX4_WIND_DEMO.md)の「2. 準備」を行い、最後の確認まで通す。PX4 を置いた場所は環境変数 `PX4_DIR`・`PX4_VENV` に書く（ssh から飛ばすときは、ssh で入ったときにも効く所に書く）
3. **Windows から飛ばすときだけ**: Linux に、パスワードなし（鍵）の ssh で入れるようにして、`ssh の名前:/リポジトリを並べたフォルダ` を 1 行書く

   ```powershell
   mkdir -Force ~\.config\hakoniwa
   "mylinux:/home/me/work_git" | Set-Content -Encoding ascii ~\.config\hakoniwa\px4_host
   ssh mylinux ls /home/me/work_git      # パスワードを聞かれず、リポジトリが並べば OK
   ```

## 2. 作る

1. Claude Code か Codex を開く（フォルダはどこでもよい）
2. 機体の情報を付けて頼む。最低限いるのは、大きさの分かる値 1 つ（軸距・全幅・プロペラ径のどれか）

   > この機体を作って。https://…（製品ページ） 軸距 450 mm、プロペラ 10 インチ、電池込み 1.6 kg。写真は `D:\…\photos`

3. 質問が来たら答える（ロータの数、全高がどこまでの高さか、など）
4. 送られてくる画像と寸法の表を見る。**「推定」の行が、確かめてほしい所**

渡すと効くもの、言い方の例は [機体の頼み方](how_to_ask.md)。

できるもの:

| | 公開する機体（既定） | 「公開しない」と言った機体 |
|---|---|---|
| Blender・GLB | `output/<id>_parametric/` | `input/aircraft/<id>/output/`（git に入らない） |
| 諸元表・並べた画像 | `input/aircraft/<id>/`（git に入らない） | 同じ |
| Godot のシーン | `hakoniwa-godot-drone/Scenes/<id>_viz.tscn` | 置き先を言ったときだけ |

- Blender で見る: `<id>.blend` を開く
- Godot で見る: `hakoniwa-godot-drone` を Godot で開き、`Scenes/<id>_viz.tscn` を開いて F6

## 3. 直す

同じ会話でも、別の日の新しい会話でもよい。

> my_quad の脚を 20 mm 長くして
> 胴体をもう少し平たく

諸元表を直して作り直す。**`.blend` を手で直しても、作り直すと消える**ので、残したい直しは言葉で頼む。

## 4. 飛ばす（PX4）

1. 頼む。作るのと一緒でも、作った後でもよい

   > この機体を作って、PX4 で飛ばして
   > my_quad を、風なしと風 5 倍で飛ばして

2. **飛ぶときの重さ（電池込み）**を渡す。電池の電圧・容量、モータの KV、1 発の最大推力も、分かれば渡す
3. 1 分ほどで結果が出る（Linux に PX4 を入れて最初の 1 回は数分）

結果は `input/aircraft/<id>/flight/FLIGHT.md`:

| 見る所 | 意味 |
|---|---|
| 使った値の「決め方」 | 「仮置き」「見積り」が多いほど、実機とは違う |
| 15 m で浮く 〜 横へ動いて止まる | 内蔵の飛行制御での確認。ここが NG なら PX4 では飛ばさない |
| PX4・風なし／風 3 倍 | 離陸 → 3 地点 → 着陸。経路のずれ 3 m 未満、着陸のずれ 2 m 未満で OK |
| していない確認 | 書いてあれば、その分は確かめていない |

- 飛ばせるのは 4・6・8 発だけ（8 発は、まだ飛ばした例がない）
- **見積りの値で飛ばした結果は、実機の飛行時間や耐風の根拠にならない**
- 出るのは数字と記録（`px4_run/<風の倍率>/flight.csv` など）。Godot の街の中を飛ぶ画面までは作らない

## 5. エージェントを使わずに、コマンドで

PowerShell では `aircraft_agent\af.cmd`、Bash では `bash aircraft_agent/af.sh`。下の `af` をこれに読み替える。

まず、付いている見本で通しを確かめる:

```
af build aircraft_agent/examples/demo_quad45.yaml
af fly aircraft_agent/examples/demo_quad45.yaml --no-px4     # 内蔵の飛行制御だけ
af fly aircraft_agent/examples/demo_quad45.yaml              # PX4 まで
```

自分の機体:

```
af new my_quad                  # input/aircraft/my_quad/aircraft.yaml ができる
                                # → 値を書く（書き方は aircraft_yaml.md）
af check my_quad                # 矛盾・不足を調べる
af build my_quad                # Blender で作り、検査する
af godot my_quad                # Godot に置く
af fly my_quad --wind 0,3,5     # 風なし・3 倍・5 倍で飛ばす
```

諸元表の書き方は [aircraft_yaml.md](aircraft_yaml.md)、コマンドの一覧は [README](../README.md)。

## 6. 最新にする

```
git switch main
git pull
af install                      # スキルが変わったときのため、毎回行ってよい
```

その後、Claude Code・Codex の会話を開き直す。**普段は main のままにする**（別のブランチに切り替えると、エージェントが使う道具も切り替わる）。

## 7. 困ったとき

まず `af doctor`。

| 症状 | すること |
|---|---|
| 「機体を作って」で始まらない | `af install` のあと、会話を開き直す |
| Linux で `claude` が見つからない・ログインを求められる | `~/.local/bin` が PATH にあるか見る。`claude auth login` |
| 似ていない | 写真を足す。どこが違うかを 1 つずつ言う |
| 飛ぶときの重さが分からない、で止まる | 電池込みの重さを伝える。分からなければ「仮の値でよい」と言う |
| PX4 の Linux で飛ばせない | `ssh -o BatchMode=yes <名前> true` が通るか見る。通らなければ鍵の設定 |
| 「PX4 が無い」 | `PX4_DIR` を見る（1 の ③） |
| 「px4 が動いています」 | PX4 は同時に 1 つだけ。ほかの飛行が終わってからやり直す |
| PX4 で「完走しなかった」 | `input/aircraft/<id>/flight/px4_run/<風の倍率>/` の `run.log`・`mission.log` を見る。先に、重さ・推力の値を疑う |
