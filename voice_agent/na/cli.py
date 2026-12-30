"""na — 声の解説の台本（narration.yaml）から、解説つきの動画を作るコマンド"""
import argparse
import csv
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from vf import media, render, spec, voice
from vf.draw import THEMES, Pen
from vf.util import VfError, clock, probe

from . import VERSION, mix, script, tts

HOME = Path(__file__).resolve().parent.parent
MARK = "<!-- voice-agent が作ったファイル。直すときは {home}/skill/SKILL.md を直して na install -->"
SKILLS = {"Claude Code": Path.home() / ".claude/skills/make-narration", "Codex": Path.home() / ".agents/skills/make-narration"}


def cmd_new(a):
    src = Path(a.video).resolve()
    src = src / "video.yaml" if src.is_dir() else src
    if not src.exists():
        raise VfError(f"動画がない: {src}")
    out = src.parent / (f"{src.stem}_narration.yaml" if src.suffix.lower() == ".mp4" else "narration.yaml")
    if out.exists():
        raise VfError(f"もうある: {out}")
    head = [f"# 声の解説の台本。書き方: {HOME.as_posix()}/docs/narration_yaml.md", f"video: {src.name}",
            f"voice: {{speaker: {voice.DEFAULT}, speed: 1.05}}", "dict: {}          # 読みの直し（表記: 読み）。共通の辞書は readings.yaml"]
    if src.suffix.lower() == ".mp4":
        body = ["lines:             # at = 動画の秒", f"  - {{at: 0.5, say: ここに解説を書く}}   # 全体 {probe(src)['sec']:.1f} 秒"]
    else:
        d = spec.load(src)
        pl, _ = render.plan(d, src.parent / "build", narrate=False)
        body = ["scenes:"]
        for p in pl:
            room = f"{p['dur']:.1f} 秒、{int(p['dur'] * 5.5 * .65)} 字くらい" + ("まで（映像。延ばせない）" if p["cuts"] else "（絵。声に合わせて延びる）")
            body.append(f"  {p['s']['id']}:            # {render.ja_en(p['s'].get('title'), ['ja'])[0]}｜{room}")
            body += [f"    # {i}: {c['t0']:.1f} 秒 {render.ja_en(c['text'], ['ja'])[0]}" for i, c in enumerate(p["caps"], 1)]
    out.write_text("\n".join(head + body) + "\n", encoding="utf-8", newline="\n")
    print(f"作った: {out}")


def prepare(a):
    n = script.load(a.path)
    n = script.speak(n)
    d, total, ng, warn = script.schedule(n)
    more, ratio = script.review(n, total)
    return n, d, total, ng + script.forbidden(n, d), warn + more, ratio


def tell(ng, warn):
    for x in ng:
        print("  NG   " + x)
    for x in warn:
        print("  注意 " + x)


def rows(n):
    return sorted((dict(x, _scene=k) for k, ls in n["_lines"].items() for x in ls), key=lambda x: x["_abs"])


def cmd_check(a):
    n, _d, total, ng, warn, ratio = prepare(a)
    for x in rows(n):
        print(f"  {clock(x['_abs']):>7}〜{clock(x['_abs'] + x['_sec'])}  {x['_scene']:<10} {x['say']}")
        if a.kana:
            print(f"{'':>20}読み: {x['_kana']}")
    print(f"  合計 {clock(total)}、{len(rows(n))} 文、声 {ratio:.0%}")
    tell(ng, warn)
    return 1 if ng else 0


def cmd_build(a):
    t = time.time()
    n, d, total, ng, warn, _ratio = prepare(a)
    if ng:
        tell(ng, warn)
        raise VfError("NG を直してから作る")
    credits, company = [], []
    for sp in dict.fromkeys(str(x.get("speaker") or (n.get("voice") or {}).get("speaker", voice.DEFAULT)) for x in rows(n)):
        p = tts.policy(sp)
        credits.append(p["credit"])
        if p["company"]:
            company.append(sp)
    credit = "　".join(dict.fromkeys(credits))
    build, out_dir = n["_dir"] / "build", n["_dir"] / "out"
    build.mkdir(exist_ok=True)
    out_dir.mkdir(exist_ok=True)
    stem = str(n.get("name") or ((d["name"] if d else n["_video"].stem) + "_voice")) + ("_draft" if a.draft else "")
    out, badge, base = out_dir / f"{stem}.mp4", None, n["_video"]
    if out.resolve() == n["_video"]:
        raise VfError("元の動画と同じ名前になる。name を変える")
    if d:
        last = d["scenes"][-1]                          # 声の出どころは必ず画面に出す
        old = last.get("note", d.get("note"))
        last["note"] = {k: f"{v}　{credit}" for k, v in old.items()} if isinstance(old, dict) else (f"{old}　{credit}" if old else credit)
        d["name"] = f"{stem}_picture".replace("_draft", "")
        r = render.build(d, a.draft, log=print if a.verbose else lambda *_: None)
        ng, w2 = media.check(d, r)
        warn, base, total = warn + w2, r["file"], r["total"]
    else:
        i = probe(base)
        pen = Pen(i["w"], i["h"], THEMES["dark"], warn)
        pen.pill(i["w"] - 16 * pen.U, i["h"] - 52 * pen.U, credit, "panel", 20, "r")
        png = build / "credit.png"
        pen.im.save(png)
        badge = (png, max(0, total - 5))
    rs = rows(n)
    wav = mix.track(rs, total, build / f"voice_{stem}.wav", float(n.get("volume", 1.0)))
    render.move(mix.mux(base, wav, out, badge), out)
    if d:                                              # 途中の動画は、自分で作った分だけ片付ける
        for f in out_dir.glob(f"{glob_safe(base.stem)}*"):
            f.unlink()
    write_side(rs, n, out)
    i, lu, (every, peak) = probe(out), mix.loudness(wav)[0], mix.loudness(out)    # 声だけの大きさと、元の音も入れた全体
    if abs(i["sec"] - total) > .25:
        ng.append(f"長さが合わない: {i['sec']:.2f} 秒（予定 {total:.2f} 秒）")
    if not -19 <= lu <= -13:
        ng.append(f"声の大きさが {lu} LUFS（目安 -16）")
    if every > -13:
        ng.append(f"元の音と合わせた大きさが {every} LUFS で、大きすぎる")
    if peak > -.5:
        ng.append(f"音が割れるおそれ: 最大 {peak} dB")
    if company:
        warn.append(f"会社で使うなら、先に確認が要る話者: {', '.join(company)}（na voices {company[0]} で条件を見る）")
    folder = build / "sheets" / stem                   # 1 文ごとに、話している途中の画を並べる
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("sheet_*.png"):
        old.unlink()
    ts = [(min(x["_abs"] + x["_sec"] * .6, total - .4), f"{clock(x['_abs'])} {x['say'][:19]}") for x in rs] + [(total - .4, "最後（クレジット）")]
    with ThreadPoolExecutor(4) as ex:
        cells = list(ex.map(lambda q: (render.frame(out, q[0]), q[1]), ts))
    sheets = [str(media.sheet(cells[k:k + 9], folder / f"sheet_{k // 9 + 1}.png")) for k in range(0, len(cells), 9)]
    print(f"動画: {out}\n  {clock(i['sec'])}  声 {lu} LUFS・最大 {peak} dB  {len(rs)} 文  クレジット {credit}  （{time.time() - t:.0f} 秒で作成）")
    tell(ng, list(dict.fromkeys(warn)))
    if not ng and not warn:
        print("  検査: 問題なし")
    print("一覧（必ず開いて見る）:")
    for s in sheets:
        print("  " + s)
    print(f"読みの表（必ず読む）: {out.with_name(out.stem + '_script.csv')}")
    return 1 if ng else 0


def glob_safe(s):
    return "".join(f"[{c}]" if c in "*?[" else c for c in s)


def write_side(rs, n, out):
    """解説の文・時刻・読みの表（人が直す・読み合わせる用）と、声の字幕"""
    with open(out.with_name(out.stem + "_script.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["始まり", "終わり", "場面", "文", "読み"])
        w.writerows([clock(x["_abs"]), clock(x["_abs"] + x["_sec"]), x["_scene"], x["say"], x["_kana"]] for x in rs)

    def ts(t):
        ms = round(t * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    out.with_suffix(".srt").write_text("\n".join(f"{i}\n{ts(x['_abs'])} --> {ts(x['_abs'] + x['_sec'])}\n{x['say']}\n" for i, x in enumerate(rs, 1)), encoding="utf-8")


def cmd_voices(a):
    names = list(dict.fromkeys(s[0] for s in (voice.start(), voice.speakers())[1]))
    if a.name:
        print(tts.policy(a.name)["text"])
        return
    print(f"既定: {voice.DEFAULT}。「会社は要確認」は、企業が使う前に権利者への確認が要る声")
    al = voice.speakers()
    for x in names:
        print(f"  {'会社は要確認' if tts.policy(x)['company'] else '　　　　　　'} {x}: " + " / ".join(s[1] for s in al if s[0] == x))


def cmd_sample(a):
    """同じ文を、いくつかの声で聴き比べる"""
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    text = tts.spoken(a.text, tts.readings())
    for sp in a.speaker or [voice.DEFAULT, "九州そら/ノーマル", "玄野武宏/ノーマル", "春日部つむぎ/ノーマル"]:
        wav, sec, _k = tts.synth(text, {"speaker": sp, "speed": a.speed}, out / "cache")
        f = out / f"{sp.replace('/', '_')}.wav"
        f.write_bytes(wav.read_bytes())
        print(f"  {sec:4.1f} 秒 {f}" + ("  ※会社は要確認" if tts.policy(sp)["company"] else ""))


def cmd_install(a):
    for src, targets in ((HOME / "skill/SKILL.md", [p / "SKILL.md" for p in SKILLS.values()]),
                         (HOME / "agents/narration-creator.md", [Path.home() / ".claude/agents/narration-creator.md"])):
        body = src.read_text(encoding="utf-8").replace("{{HOME}}", HOME.as_posix()).replace("{{VIDEO}}", (HOME.parent / "video_agent").as_posix())
        for t in targets:
            if t.exists() and "voice-agent が作ったファイル" not in t.read_text(encoding="utf-8"):
                raise VfError(f"同じ名前の別のファイルがある。上書きしない: {t}")
            if a.remove:
                t.unlink(missing_ok=True)
                print(f"  消した {t}")
                continue
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_text(body.rstrip() + "\n\n" + MARK.replace("{home}", HOME.as_posix()) + "\n", encoding="utf-8", newline="\n")
            print(f"  置いた {t}")


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="na", description=f"声の解説（narration.yaml）を動画に付ける  v{VERSION}")
    sp = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_, path=False):
        p = sp.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        if path:
            p.add_argument("path", nargs="?", default=".", help="narration.yaml か、そのフォルダ")
        return p
    add("new", cmd_new, "台本の雛形（場面ごとの長さと字数の目安つき）").add_argument("video", help="動画のフォルダ・video.yaml・mp4")
    add("check", cmd_check, "声を作って時間割と読みを調べる（動画は作らない）", True).add_argument("--kana", action="store_true", help="読みも出す")
    p = add("build", cmd_build, "解説つきの動画を作って検査する", True)
    p.add_argument("--draft", action="store_true", help="小さい画で速く作る")
    p.add_argument("--verbose", action="store_true")
    add("voices", cmd_voices, "声の一覧と、会社で使うときの条件").add_argument("name", nargs="?")
    p = add("sample", cmd_sample, "同じ文をいくつかの声で作る（聴き比べ）")
    p.add_argument("text")
    p.add_argument("--speaker", action="append")
    p.add_argument("--speed", type=float, default=1.05)
    p.add_argument("-o", "--out", required=True)
    add("install", cmd_install, "どのフォルダからでも使えるようにする").add_argument("--remove", action="store_true")
    a = ap.parse_args()
    try:
        return a.fn(a) or 0
    except VfError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    finally:
        voice.stop()
