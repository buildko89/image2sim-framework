# 台本 video.yaml の書き方

知らない項目があると `vf check` が止まって教える。パスは台本のフォルダからの相対（絶対パスも可）。座標と範囲は 0〜1。

## 先頭

| 項目 | 意味 | 既定 |
|---|---|---|
| `title` / `name` | 動画の題名 / ファイル名 | — / フォルダ名 |
| `size` / `fps` | `[1920, 1080]`、縦は `[1080, 1920]` | 1920×1080 / 30 |
| `theme` | `dark` / `light` / `{base: dark, bg: "#101820", accent: "#ff8800"}` | dark |
| `accent` | 強調の色 | 青 |
| `lang` | `ja` / `en` / `[ja, en]`（2 段で両方） | ja |
| `logo` | 左下に出す画像 | なし |
| `note` | 右下の注記 | なし |
| `narration` | `{speaker: 四国めたん/ノーマル, speed: 1.0, dict: {MuJoCo: ムジョコ}}`。声は `vf voices`。`dict` は読み間違いの直し | なし（無音） |
| `bgm` | `{file: a.mp3, volume: 0.15}`。声の間は自動で下がる | なし |
| `loop` | `true` で最初と最後の暗転をなくす（繰り返し上映用） | false |
| `target_sec` | 目標の秒。1 割より大きく外れると注意が出る | なし |
| `forbid` / `forbid_files` | 入ってはいけない語 / その一覧（1 行 1 語） | なし |
| `defaults` | 全部の場面に入れる項目 | なし |
| `quality` | 画質（小さいほどきれい。18 で十分） | 18 |

文字はどこでも `文` か `{ja: 文, en: text}`。色は `accent` `good`（緑） `warn`（黄） `bad`（赤） `muted`（灰）か `"#rrggbb"`。

## 場面に共通

| 項目 | 意味 |
|---|---|
| `type` | `title` `points` `cards` `table` `compare` `flow` `image` `clip` `split` `custom` |
| `id` | 名前（`--only` で使う） |
| `title` / `sub` | 見出し / 副題 |
| `captions` | 下の字幕のリスト。順に出る |
| `sec` | 場面の秒。書かなければ、映像・字幕・声の長さから決まる（ふつうは書かない） |
| `tag` / `tag_color` | 右上の札 |
| `foot` | 下の小さい注（絵の場面だけ） |
| `bg` | 背景。`"#色"` / 画像 / `動画.mp4@3`（3 秒の画をぼかして敷く） |
| `reveal` | 項目の出し方。`captions`（字幕に合わせて 1 つずつ）/ `all`（最初から全部）/ 数字（間隔の秒） |
| `note` / `logo` | この場面だけ変える（`""` で消す） |
| `say` | 字幕なしで声だけ入れる |

### 字幕

```yaml
captions:
  - ふつうはこれだけ                 # 読める長さだけ出て、次へ進む
  - {text: 4 つのロータ, say: 四つのロータで飛びます}   # 声の文を別にする
  - {text: ここで離陸, at_src: 12.5}  # 素材の映像の 12.5 秒の所で出す（早送りしていても合う）
  - {text: 警告, t: 8, sec: 3, color: bad}   # 場面の 8 秒から 3 秒間
```

映像に合わせる字幕は `at_src` を使う。早送りを変えても、`--realtime` でも、ずれない。

## 絵の場面

```yaml
- {type: title, title: 題名, sub: 副題, date: 2026-12}

- type: points                       # 箇条書き（6 個くらいまで）
  title: 特徴
  items: [文だけでもよい, {head: 見出し, text: 説明, color: good}]
  image: {src: raw/a.png, label: 説明, crop: [0.2, 0, 0.8, 1]}    # 右に画像（なくてもよい）

- type: cards                        # カード。numbered: true で STEP 1, 2, … と矢印が付く
  title: 使いみち
  items: [{icon: "📷", title: 撮る, text: 説明, badge: 活用例, color: muted}]

- type: table                        # 1 行目が見出し
  title: 主な値
  rows: [[項目, 値], [重さ, 1.38 kg]]
  widths: [2, 3]
  marks: [[1, 1, good]]              # [行, 列, 色]

- type: compare                      # 左 → 右
  title: 前と後
  left: これまで
  right: {title: 導入した後, color: good}
  rows: [[人が登る, 空から見る]]

- type: flow                         # 流れ図。active の番号（1 から）を太枠にする
  title: 指令の流れ
  nodes: [{icon: "🎮", title: 操縦, text: 説明}, {title: 制御}]
  active: [2]

- type: image                        # 1〜6 枚。title なしで 1 枚、fit: cover なら全画面
  title: 写真
  images: [{src: a.jpg, label: 説明, blur: [[0.3, 0.7, 0.5, 0.8]], marks: [[0.1, 0.1, 0.3, 0.3]]}]
```

`blur` は見せたくない所を隠し、`marks` は見てほしい所を枠で囲む。

## 映像の場面

```yaml
- type: clip
  src: raw/flight.mp4
  cuts: [{from: 2, to: 8}, {from: 8, to: 40, speed: 8}]   # 使う所と速さ。「早送り ×8」の札は自動
  title: 離陸                        # 上の帯。steps を書くと手順の帯になる
  steps: [準備, 離陸, 飛行]
  step: 2                            # 今の手順（1 から）
  panel: [{head: 高度, text: 10 m まで上がる}]   # 映像を左に寄せて、右に説明
  labels: [{at: [0.4, 0.5], text: カメラ, t0: 1, t1: 4}]   # 引き出しの札（場面の秒）
  pips: [{src: raw/cam.mp4, from: 2, label: 機体のカメラ, w: 0.27}]   # 右上の小窓
  crop: [0.1, 0.1, 0.9, 0.9]
  fit: cover                         # cover = 画面いっぱい / contain = 全体を入れる
  blur: [[0.8, 0, 1, 0.1]]           # 映像の一部を隠す
  audio: true                        # 素材の音を使う（数字なら音量）

- type: split                        # 左右 2 画面（縦の動画では上下）
  title: 対策なしとあり
  left: {src: a.mp4, label: 対策なし, color: warn, result: 止まる, result_t: 6}
  right: {src: b.mp4, label: 対策あり, color: accent, result: 動き続ける, result_t: 6}
```

字幕が映像より長いと、最後のコマで止まる（1 秒を超えると注意が出る）。

## 型で足りないとき

```yaml
- {type: custom, title: 出荷数, script: chart.py, args: {csv: raw/a.csv}, sec: 8}
```

```python
# chart.py — c.pen() に描いて Img を返す。c.body = 使ってよい範囲、c.U = 大きさの単位、c.s["args"]、c.dur
from vf.scenes import Img

def layers(c):
    p = c.pen()
    x, y, w, h = c.body
    p.box(x, y, w, h)
    p.text(x + 40, y + 40, "1,249 個", 90, w - 80, "good")
    return [Img(p.im, t0=0.5)]          # t0〜t1 の間だけ出る。複数返せば順に重なる
```

グラフは画像（png）にして `image` で入れてもよい。動くものは動画に書き出して `clip` で入れる。
