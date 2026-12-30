# voice-agent

動画に付ける**声の解説**を作り込む仕組み。動画を作る [video_agent](../video_agent/README.md) とは別に動き、ファイルを受け渡して組み合わせる。声は VOICEVOX で、全部この PC の中で作る。

## 頼み方

- 「この動画に声の解説を付けて」「ナレーションを作り込んで」
- 「2 つ目の場面の解説を短くして」「〇〇は△△と読んで」「声を男性にして」
- 「video-creator で動画を作って、できたら narration-creator で声を付けて」（Claude Code。裏で順に動く）

## 組み合わせ方

```mermaid
flowchart LR
    subgraph V["video_agent（make-video / video-creator）"]
        Y["video.yaml<br/>場面・字幕"] --> M["字幕だけの動画"]
    end
    M --> OK{"利用者の確認"}
    OK --> N
    subgraph A["voice_agent（make-narration / narration-creator）"]
        N["narration.yaml<br/>解説の文"] --> C["na check<br/>時刻・長さ・読み"]
        C -->|直す| N
        C --> B["na build"]
    end
    Y -.->|場面の長さ・字幕の時刻| C
    B --> O["解説つきの動画<br/>（元の動画は残る）"]
```

- 受け渡しは `video.yaml`（または、できあがった mp4）と `narration.yaml` だけ。動画の担当は声を知らず、声の担当は映像を変えない
- 絵の場面は声に合わせて延び、映像の場面は延びない。入りきらなければ、何字短くするかを知らせる
- `video_agent` の部品（書き出し・検査・VOICEVOX の起動）と `.venv` をそのまま使う。別に入れる物はない

## コマンド

| コマンド | すること |
|---|---|
| `na new <動画のフォルダ か mp4>` | 台本の雛形（場面ごとの長さと字数の目安つき） |
| `na check <フォルダ> [--kana]` | 声を作り、時刻・長さ・読みを調べる（動画は作らない） |
| `na build <フォルダ> [--draft]` | 解説つきの動画を作って検査する |
| `na voices [名前]` | 声の一覧（企業が使う前に確認の要る声に印）／その声の利用条件 |
| `na sample "文" -o <フォルダ>` | 同じ文をいくつかの声で作る（聴き比べ） |
| `na install [--remove]` | Claude Code と Codex に登録する・外す |

`na` は、PowerShell では `voice_agent\na.cmd`、Git Bash では `voice_agent/na.sh`。

## 入れ方

1. [video_agent](../video_agent/README.md) を入れる（Python・ffmpeg・`.venv`）
2. [VOICEVOX](https://voicevox.hiroshiba.jp/) を入れる（起動しておく必要はない）
3. `voice_agent\na.cmd install`

| 場所 | 中身 |
|---|---|
| `skill/SKILL.md`・`agents/narration-creator.md` | エージェントへの指示の正本。直したら `na install` |
| `docs/narration_yaml.md` | 台本の書き方 |
| `readings.yaml` | 読みの共通の辞書。**公開のリポジトリなので、社名・製品名は書かない** |
| `na/` | プログラム |
| `tests/run.py` | 試験（VOICEVOX が要る） |

## 声の利用条件

- 最後の画に「VOICEVOX:話者名」が自動で入る（クレジットは利用条件なので消さない）
- 会社で使うときは、`na voices` で「会社は要確認」の印がある声を避けるか、先に権利者へ確認する。印は VOICEVOX に入っている文から付けているので、最後は話者ごとの規約のページで確かめる
