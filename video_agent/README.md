# video-agent

AI エージェントに「動画を作って」と頼むだけで、デモ動画・解説動画ができるようにする仕組み。
どのフォルダからでも使える。動画は全部この PC の中で作る。

## 頼み方

Claude Code か Codex を好きなフォルダで開いて、ふつうに頼む。

- 「この機体の紹介動画を 1 分で作って」
- 「out の mp4 3 本を使って、展示で流す解説動画にして。日英の字幕で」
- 「さっきの動画、2 つ目の字幕を短くして。実速度版も」
- 「video-creator に任せて、裏で作っておいて」（Claude Code だけ）

詳しい手順（足せること、直し方、受け取るもの、うまくいかないとき）は [docs/how_to_ask.md](docs/how_to_ask.md)。

決めておきたいことがあれば一言足す: 見る人、長さ、声の有無、出してはいけない名前。言わなければ既定（60〜90 秒、字幕だけ、日本語）で作る。

## 仕組み

```mermaid
flowchart LR
    U[依頼] --> S["make-video スキル<br/>手順・既定・守ること"]
    S --> M["素材<br/>vf scan / vf record"]
    M --> Y["台本 video.yaml"]
    Y --> B["vf build<br/>場面ごとに作ってつなぐ"]
    B --> C["検査と一覧の画"]
    C -->|直す| Y
    C --> O["out/*.mp4<br/>時刻の表・字幕ファイル"]
```

| 場所 | 中身 |
|---|---|
| `skill/SKILL.md` | エージェントへの指示の正本 |
| `agents/video-creator.md` | 裏で任せるときの担当（Claude Code） |
| `docs/how_to_ask.md` | 頼み方の手順 |
| `docs/video_yaml.md` | 台本の書き方 |
| `vf/` | 動画を作るプログラム（Python + ffmpeg） |
| `examples/` | 見本の台本 |
| `tests/run.py` | 試験 |

`vf install` が、指示を `~/.claude/skills/make-video`・`~/.claude/agents`・`~/.agents/skills/make-video`（Codex）へ写す。指示を直すときは `skill/SKILL.md` を直してから `vf install`。

## コマンド

| コマンド | すること |
|---|---|
| `vf new <フォルダ>` | 台本の雛形 |
| `vf scan <フォルダ>` | 素材を調べて一覧の画を作る。カクつきも調べる |
| `vf record godot / window / web` | 素材を録る |
| `vf check <フォルダ>` | 台本の検査と時間割 |
| `vf build <フォルダ>` | 動画を作って検査（`--draft` `--only` `--realtime` `--lang en`） |
| `vf join a.mp4 b.mp4 -o c.mp4` | できた動画をつなぐ |
| `vf voices` / `vf doctor` / `vf install [--remove]` | 声の一覧 / 動く環境か / 置く・外す |

`vf` は、PowerShell では `image2sim-framework\video_agent\vf.cmd`、Git Bash では `vf.sh`。

## 入れ方（どの PC でも、ほかの人でも）

置き場は [image2sim-framework](https://github.com/buildko89/image2sim-framework) の `video_agent/` だけ。clone した場所から使う。
要るもの: git、ffmpeg、[uv](https://docs.astral.sh/uv/)。声を使うなら VOICEVOX。

```powershell
git clone https://github.com/buildko89/image2sim-framework.git
cd image2sim-framework/video_agent
uv venv --python 3.14 .venv
uv pip install --python .venv pillow numpy pyyaml websockets
.\vf.cmd install     # このフォルダを指すスキルを、Claude Code と Codex に置く
.\vf.cmd doctor
```

Linux でも同じ（`./vf.sh`）。uv が無ければ `python3 -m venv .venv` と `.venv/bin/pip install pillow numpy pyyaml websockets` でよい。
Ubuntu 24.04（Python 3.12・ffmpeg 6.1・Noto CJK・Noto Color Emoji）で試験と見本の動画が通ることを確かめた（2026-12-23）。窓の録画だけは Windows 専用。

- **image2sim-framework は main にしておく。** 別のブランチに切り替えると、スキルが呼ぶ道具も切り替わる（無いか古いことがある）
- 直したら、ほかの変更と同じくブランチ・PR で main へ。指示（`skill/SKILL.md`）を直したら `vf install` をやり直す
- 置き場を変えたら（clone し直したら）、新しい場所で `vf install` をやり直す
- 見本の素材（`examples/*/raw`）と、できた動画（`out`・`build`）はリポジトリに入れていない

## 声について

解説の文を別に書いて作り込むときは、[voice_agent](../voice_agent/README.md) を続けて使う。ここの `narration:` は、字幕をそのまま読む簡単なもの。

VOICEVOX の声を使うと、最後の場面に「VOICEVOX:話者名」が自動で入る。会社の用途で使うときは、使う話者の利用規約を確かめること（話者によって事前の連絡が要る）。
