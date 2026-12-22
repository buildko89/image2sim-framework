"""vf — 台本（video.yaml）から動画を作るコマンド"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import VERSION, media, record, render, spec, voice
from .util import VfError, clock

HOME = Path(__file__).resolve().parent.parent
TEMPLATE = """\
# 台本。書き方の全部: {home}/docs/video_yaml.md
title: {name}
name: {name}                 # できる動画のファイル名
theme: dark                  # dark（展示・技術） / light（営業・一般）
target_sec: 60
# note: ※ シミュレーションによるイメージです      # 右下の注記（シミュレーションの映像を使うとき）
# narration: {{speaker: 四国めたん/ノーマル}}      # 声を入れるとき（VOICEVOX。クレジットは自動で入る）
# forbid_files: [禁止語.txt]                      # 1 行 1 語。入っていたら渡せない
scenes:
  - type: title
    title: {name}
    sub: 何を、誰に伝える動画か
  - type: points
    title: ポイント
    items: [1 つ目, 2 つ目, 3 つ目]
    captions: [字幕はここに書く]
"""


def size(s):
    w, h = s.lower().split("x")
    return int(w), int(h)


def cmd_new(a):
    p = Path(a.dir)
    y = p / "video.yaml"
    if y.exists():
        raise VfError(f"もうある: {y}")
    (p / "raw").mkdir(parents=True, exist_ok=True)
    y.write_text(TEMPLATE.format(name=a.title or p.resolve().name, home=HOME.as_posix()), encoding="utf-8")
    (p / ".gitignore").write_text("build/\nraw/\nout/\n", encoding="utf-8")
    print(f"作った: {y}\n録った素材は {p / 'raw'} へ")


def cmd_build(a):
    d = spec.load(a.path)
    if a.lang:
        d["lang"] = a.lang.split("+")
    bad = spec.forbidden(d)
    if bad:
        raise VfError("\n".join(bad))
    t = time.time()
    r = render.build(d, a.draft, a.realtime, a.only.split(",") if a.only else None)
    ng, warn = media.check(d, r)
    sheets = media.result_sheets(r, d["_dir"] / "build" / "sheets" / r["file"].stem)
    rep = media.report(d, r, ng, warn, sheets)
    print(f"\n動画: {rep['file']}\n  {clock(rep['sec'])}  {rep['size'][0]}×{rep['size'][1]}  音{'あり' if rep['audio'] else 'なし'}  {rep['mb']} MB  （{time.time() - t:.0f} 秒で作成）")
    for x in ng:
        print("  NG   " + x)
    for x in warn:
        print("  注意 " + x)
    if not ng and not warn:
        print("  検査: 問題なし")
    print("確認用の一覧（必ず開いて目で見る）:")
    for s in sheets:
        print("  " + s)
    return 1 if ng else 0


def cmd_check(a):
    d = spec.load(a.path)
    pl, warn = render.plan(d, d["_dir"] / "build", narrate=False)
    for p in pl:
        print(f"  {clock(p['t0']):>7}  {p['s']['id']:<10} {p['s']['type']:<8} {p['dur']:5.1f} 秒  字幕 {len(p['caps'])}")
    print(f"  合計 {clock(sum(p['dur'] for p in pl))}" + ("（声の長さは作るときに決まる）" if d.get("narration") else ""))
    bad = spec.forbidden(d)
    for x in bad:
        print("  NG   " + x)
    for x in warn:
        print("  注意 " + x)
    return 1 if bad else 0


def cmd_scan(a):
    out = Path(a.out or Path(os.environ.get("TEMP", "/tmp")) / "vf_scan" / Path(a.path).resolve().name)
    info, text = media.scan(a.path, out, a.limit)
    print(text)
    for s in info["sheets"]:
        print("一覧: " + s)


def cmd_frame(a):
    render.frame(a.video, a.t).save(a.out)
    print(a.out)


def cmd_voices(a):
    try:
        voice.start()
        print(f"既定: {voice.DEFAULT}")
        for n in dict.fromkeys(s[0] for s in voice.speakers()):
            print(f"  {n}: " + " / ".join(s[1] for s in voice.speakers() if s[0] == n))
    finally:
        voice.stop()
    print("使うと画面に「VOICEVOX:話者名」が自動で入る。会社の用途で使うときは、その話者の利用規約を確かめる")


def cmd_record(a):
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.kind == "window":
        record.window(a.target, a.sec, out, a.fps, a.wait)
    elif a.kind == "web":
        record.web(a.target, a.sec, out, size(a.size), a.wait or 2, a.dark, a.js)
    else:
        record.godot(a.target, a.sec, out, a.scene, size(a.size), a.fps, a.exe, a.extra)
    print(f"録った: {out}")
    if out.suffix.lower() in media.VIDEO:
        cmd_scan(argparse.Namespace(path=str(out), out=None, limit=1))


def cmd_join(a):
    print(render.join([Path(f) for f in a.files], Path(a.out), size(a.size)))


def cmd_doctor(a):
    ok = True

    def line(name, good, note="", must=True):
        nonlocal ok
        ok &= good or not must
        print(f"  {'OK  ' if good else ('NG  ' if must else 'なし')} {name}  {note}")
    line("Python", sys.version_info >= (3, 11), sys.version.split()[0])
    for t in ("ffmpeg", "ffprobe"):
        p = shutil.which(t)
        line(t, bool(p), subprocess.run([p, "-version"], capture_output=True, text=True).stdout.split(" Copyright")[0] if p else "scoop install ffmpeg")
    try:
        from .draw import font
        font(20), font(20, False)
        line("日本語フォント", True)
    except VfError as e:
        line("日本語フォント", False, str(e))
    line("VOICEVOX", bool(voice.engine_path() or voice.alive()), "声を入れるときだけ使う", False)
    try:
        line("Chrome / Edge", True, record.chrome(), False)
    except VfError:
        line("Chrome / Edge", False, "Web 画面を録るときだけ使う", False)
    line("Godot", bool(record.godot_bin()), record.godot_bin() or "環境変数 GODOT_BIN か --exe で渡す", False)
    for n, p in SKILLS.items():
        line(f"スキル（{n}）", (p / "SKILL.md").exists(), str(p), False)
    return 0 if ok else 1


SKILLS = {"Claude Code": Path.home() / ".claude/skills/make-video", "Codex": Path.home() / ".agents/skills/make-video"}
MARK = "<!-- video-agent が作ったファイル。直すときは {home}/skill/SKILL.md を直して vf install -->"


def cmd_install(a):
    """どのフォルダからでも使えるように、利用者のスキルとして置く"""
    for src, targets in ((HOME / "skill/SKILL.md", [p / "SKILL.md" for p in SKILLS.values()]),
                         (HOME / "agents/video-creator.md", [Path.home() / ".claude/agents/video-creator.md"])):
        body = src.read_text(encoding="utf-8").replace("{{HOME}}", HOME.as_posix())
        for t in targets:
            if t.exists() and "video-agent が作ったファイル" not in t.read_text(encoding="utf-8"):
                raise VfError(f"同じ名前の別のファイルがある。上書きしない: {t}")
            if a.remove:
                if t.exists():
                    t.unlink()
                    print(f"  消した {t}")
                continue
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_text(body.rstrip() + "\n\n" + MARK.replace("{home}", HOME.as_posix()) + "\n", encoding="utf-8", newline="\n")
            print(f"  置いた {t}")


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="vf", description=f"台本（video.yaml）から動画を作る  v{VERSION}")
    sp = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        p = sp.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        return p
    p = add("new", cmd_new, "台本の雛形を作る")
    p.add_argument("dir")
    p.add_argument("--title")
    p = add("scan", cmd_scan, "素材（映像・画像）を調べて一覧の画を作る")
    p.add_argument("path")
    p.add_argument("--out")
    p.add_argument("--limit", type=int, default=40)
    p = add("check", cmd_check, "台本だけを検査して、時間割を出す（数秒）")
    p.add_argument("path", nargs="?", default=".")
    p = add("build", cmd_build, "動画を作って検査する")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("--draft", action="store_true", help="半分の大きさで速く作る（確認用）")
    p.add_argument("--only", help="この id の場面だけ（, で区切る）")
    p.add_argument("--realtime", action="store_true", help="早送りをやめた実速度版を別のファイルで作る")
    p.add_argument("--lang", help="ja / en / ja+en")
    p = add("frame", cmd_frame, "動画の 1 コマを画像にする")
    p.add_argument("video")
    p.add_argument("t", type=float)
    p.add_argument("out")
    p = add("record", cmd_record, "素材を録る")
    p.add_argument("kind", choices=["window", "web", "godot"])
    p.add_argument("target", help="窓の題名の一部 / URL か html / Godot のプロジェクト")
    p.add_argument("out")
    p.add_argument("--sec", type=float, default=10)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--size", default="1920x1080")
    p.add_argument("--wait", type=float, default=0, help="窓が出るまで / ページが落ち着くまで待つ秒")
    p.add_argument("--dark", action="store_true")
    p.add_argument("--js", help="録る前にページで動かす JavaScript")
    p.add_argument("--scene", help="Godot の場面（res://…）")
    p.add_argument("--exe")
    p.epilog = "godot の場面へ渡す引数は、最後に -- を書いてその後ろに並べる（例: … --sec 6 -- --top-view）"
    p = add("join", cmd_join, "できた動画をつなぐ（上映用の通し）")
    p.add_argument("files", nargs="+")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--size", default="1920x1080")
    add("voices", cmd_voices, "声の一覧")
    add("doctor", cmd_doctor, "この PC で使えるか調べる")
    p = add("install", cmd_install, "どのフォルダからでも使えるようにする")
    p.add_argument("--remove", action="store_true")
    argv, extra = sys.argv[1:], []
    if "--" in argv:
        k = argv.index("--")
        argv, extra = argv[:k], argv[k:]
    a = ap.parse_args(argv)
    a.extra = extra
    try:
        return a.fn(a) or 0
    except VfError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    finally:
        voice.stop()
