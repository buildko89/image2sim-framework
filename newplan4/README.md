# newplan4: 2 機体の作成記録（logi_hex6・shell_quad35）

物流向けの 6 発ヘキサ `logi_hex6`（機体A）と、白い一体シェルの空撮クアッド `shell_quad35`（機体B）を、
寸法の推定 → Blender モデル → Godot 表示 → MuJoCo と箱庭での飛行 → PX4 SITL での飛行まで作った記録。

| ファイル | 中身 |
|---|---|
| [機体作成プラン.md](機体作成プラン.md) | 計画書。寸法表・構成・図・QA の基準・確認事項 |
| [進捗管理.md](進捗管理.md) | タスクの進み具合、確認事項（Q）・決めごと（D）・課題（I）、作業記録 |
| [採寸/A-P0_写真採寸記録.md](採寸/A-P0_写真採寸記録.md) | 機体A の写真からの採寸 |
| [QA/A-P4_QA記録.md](QA/A-P4_QA記録.md) | 機体A の受け入れ確認 |
| `QA/*.png` | 作ったモデルのレンダーと、Godot・箱庭での表示 |

## 公開にあたって変えたこと

- 社名・地名・製品名・型番・登録記号・メーカーのサイトへのリンクは、一般的な言い方に置き換えた
- 実機の写真・動画、寸法資料（pptx）、機体B の元のプラン（参考にした市販機の仕様の調査）は入れていない。
  文中に名前が出てくるものは、リポジトリの外にある
- 数値（寸法・重量・推進系）の多くは推定か仮置きで、どれがそうかは計画書の「区分」の列に書いてある

関連するリポジトリ: [hakoniwa-godot-drone](https://github.com/hako-community/hakoniwa-godot-drone)（表示）、
[hakoniwa-mujoco-drone](https://github.com/hako-community/hakoniwa-mujoco-drone)（物理・PX4）。
