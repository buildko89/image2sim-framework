"""台本 → 動画。場面ごとに 1 本ずつ作って（変わらない場面は作り直さない）、最後につなぐ。"""
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageColor

from . import VERSION, scenes, voice
from .draw import THEMES, ja_en
from .scenes import Ctx, Img, Vid
from .spec import src
from .util import VfError, clock, ffmpeg, graph_file, probe, run, stamp, tool

SR = 48000
CODE = hashlib.sha1(b"".join((Path(__file__).parent / f).read_bytes() for f in ("render.py", "scenes.py", "draw.py"))).hexdigest()[:8]
BT709 = "out_color_matrix=bt709:out_range=tv"


def frame(path, t):
    """動画の t 秒の 1 コマ"""
    r = subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{max(0, t):.3f}", "-i", str(path), "-frames:v", "1",
                        "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True)
    if not r.stdout:
        raise VfError(f"{path} の {t:.1f} 秒のコマが取れない")
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def move(a, b):
    """できたファイルを本来の名前にする。書いた直後は別のプログラムが掴んでいることがあるので、少し待ってやり直す"""
    for k in range(12):
        try:
            a.replace(b)
            return
        except PermissionError:
            if k == 11:
                raise
            time.sleep(.25)


def read_sec(text, lang):
    """字幕を読むのに要る秒（日本語は 1 秒 7 字、英語は 1 秒 15 字。最短 2.5 秒）"""
    ja, en = ja_en(text, lang)
    n = len(re.sub(r"\s", "", ja))
    base = len(ja) / 15 if lang == ["en"] else n / 7
    return max(2.5, base + 1.2, (len(en) / 17 + 1) if en else 0)


# ---------------------------------------------------------------- 時間割
def plan(d, build_dir, realtime=False, narrate=True):
    """場面と字幕の時刻を決める。ナレーションがあれば先に声を作り、その長さに合わせる。"""
    cfg = d.get("narration")
    cfg = ({} if cfg is True else cfg) if narrate else None
    if cfg:
        bad = set(cfg) - {"speaker", "speed", "pitch", "intonation", "dict", "credit", "volume"}
        if bad:
            raise VfError(f"narration に知らない項目 {sorted(bad)}")
    warn, out, acc = [], [], 0.0
    for s in d["scenes"]:
        cuts, base = None, 0.0
        if s["type"] in ("clip", "split"):
            sides = [s] if s["type"] == "clip" else [s.get("left") or {}, s.get("right") or {}]
            for v in sides:
                if not v.get("src"):
                    raise VfError(f"場面 {s['id']}: src がない")
                q = scenes.cuts_of(v.get("cuts"), probe(src(d, v["src"])), realtime, s["id"])
                cuts = cuts or q
                base = max(base, scenes.length(q))
        caps = [dict(c) for c in s["captions"]]
        if s.get("say") and not caps:
            caps = [{"text": "", "say": s["say"]}]
        t = 0.3
        for c in caps:
            line = c.get("say", c["text"])
            if cfg is not None and line:
                say = ja_en(line, d["lang"])[0]
                c["wav"] = str(voice.synth(re.sub(r"\s*\n\s*", "、", say), {k: v for k, v in cfg.items() if k not in ("credit", "volume")}, build_dir / "voice"))
                c["wav_sec"] = voice.seconds(c["wav"])
            need = read_sec(c["text"], d["lang"]) if c["text"] else 0
            want = max(need if "sec" not in c else float(c["sec"]), c.get("wav_sec", 0) + .35)
            fixed = float(c["t"]) if "t" in c else (scenes.at_src(cuts, float(c["at_src"])) if "at_src" in c and cuts else None)
            if fixed is not None and fixed < t - .05 and caps.index(c) and "wav" in c:
                warn.append(f"場面 {s['id']}: 声が前の文と重なるので {t - fixed:.1f} 秒遅らせた → {str(c['text'])[:20]!r}")
                fixed = t
            c["t0"] = t if fixed is None else fixed
            c["t1"] = c["t0"] + want
            t = c["t1"] + .1
        for a, b in zip(caps, caps[1:]):               # 次の字幕が出る前に消す
            if a["t1"] > b["t0"]:
                if b["t0"] - a["t0"] < read_sec(a["text"], d["lang"]) * .7:
                    warn.append(f"場面 {s['id']}: 字幕が短すぎて読めない（{b['t0'] - a['t0']:.1f} 秒）→ {str(a['text'])[:20]!r}")
                a["t1"] = b["t0"]
        for c in caps:
            need = read_sec(c["text"], d["lang"]) if c["text"] else 0
            if c.get("sec") and "wav" not in c and c["t1"] - c["t0"] < need * .7:
                warn.append(f"場面 {s['id']}: 字幕が短すぎて読めない（{c['t1'] - c['t0']:.1f} 秒、目安 {need:.1f} 秒）→ {str(c['text'])[:20]!r}")
        end = max([c["t1"] for c in caps], default=0) + (.4 if caps else 0)
        n = len(s.get("items") or s.get("rows") or s.get("nodes") or s.get("images") or [])
        # 絵の場面は、書いてある物の数だけ読む時間を取る（字幕が短くても、表を読み切る前に消えないように）
        look = {"title": 4.0}.get(s["type"], 3.5 + n * 1.2)
        dur = float(s["sec"]) if "sec" in s else max(base, end) if base else max(end, look)
        if "sec" in s and end - .4 > dur + .05:
            warn.append(f"場面 {s['id']}: sec {dur:g} 秒では字幕が入りきらないので {end:.1f} 秒に延ばした")
            dur = end
        if base and dur > base + 1.0:
            warn.append(f"場面 {s['id']}: 映像 {base:.1f} 秒より字幕が長く、最後のコマで {dur - base:.1f} 秒止まる（映像を長く使うか、字幕を減らす）")
        if base and caps and end - .4 <= dur:
            for c in caps:
                c["t1"] = min(c["t1"], dur - .05)
        dur = round(dur * d["fps"]) / d["fps"]
        out.append(dict(s=s, caps=caps, t0=acc, dur=dur, cuts=cuts))
        acc += dur
    return out, warn


# ---------------------------------------------------------------- 1 場面
def _video_chain(i, v, fps, dur, tag, bg):
    """入力 i の映像を、切り取り・倍速・大きさ合わせして [tag] に出す"""
    x, y, w, h = v.box
    pre = []
    for b in v.blur:                                   # 見せたくない所（0〜1 の範囲）を粗くする
        pre.append(b)
    chain, n = [], len(v.cuts)
    base = f"[{i}:v]"
    if n > 1:
        chain.append(base + f"split={n}" + "".join(f"[{tag}s{k}]" for k in range(n)))
    lead = min(c[0] for c in v.cuts)
    for k, (a, b, sp) in enumerate(v.cuts):
        inp = f"[{tag}s{k}]" if n > 1 else base
        chain.append(f"{inp}trim={a - lead:.4f}:{b - lead:.4f},setpts=(PTS-STARTPTS)/{sp:g},fps={fps}[{tag}c{k}]")
    cur = f"{tag}c0"
    if n > 1:
        chain.append("".join(f"[{tag}c{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0[{tag}j]")
        cur = f"{tag}j"
    for k, (x0, y0, x1, y1) in enumerate(pre):
        chain.append(f"[{cur}]split[{tag}a{k}][{tag}b{k}];[{tag}b{k}]crop=iw*{x1 - x0:.4f}:ih*{y1 - y0:.4f}:iw*{x0:.4f}:ih*{y0:.4f},"
                     f"pixelize=w=32:h=32[{tag}p{k}];[{tag}a{k}][{tag}p{k}]overlay=W*{x0:.4f}:H*{y0:.4f}[{tag}q{k}]")
        cur = f"{tag}q{k}"
    f = []
    if v.crop:
        x0, y0, x1, y1 = v.crop
        f.append(f"crop=iw*{x1 - x0:.4f}:ih*{y1 - y0:.4f}:iw*{x0:.4f}:ih*{y0:.4f}")
    if v.fit == "contain":
        f += [f"scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos:{BT709}", "setsar=1", f"pad={w}:{h}:-1:-1:color=0x{bg}"]
    else:
        f += [f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos:{BT709}", f"crop={w}:{h}", "setsar=1"]
    f += ["format=yuv444p", f"tpad=stop_mode=clone:stop_duration={dur:.3f}", f"trim=0:{dur:.4f}", "setpts=PTS-STARTPTS"]
    chain.append(f"[{cur}]" + ",".join(f) + f"[{tag}]")
    return chain


def scene_file(d, p, ctx, tmp, draft, first, last):
    """1 場面を mp4 にする。中身が同じなら前に作った物を使う。"""
    fps, dur, W, H = d["fps"], p["dur"], ctx.W, ctx.H
    layers = [Img(scenes.backdrop(ctx).convert("RGBA"), fade=0)] + scenes.build(ctx)
    key = hashlib.sha1(f"{VERSION}{CODE}{W}x{H}{fps}{dur}{draft}{first}{last}{d.get('quality')}{ctx.th['bg']}".encode())
    for q in layers:
        if isinstance(q, Img):
            key.update(q.im.tobytes())
            key.update(f"{q.t0:.3f}{q.t1}{q.fade}{q.rise}".encode())
        else:
            key.update(f"{stamp(q.path)}{q.box}{q.cuts}{q.fit}{q.crop}{q.blur}".encode())
    k = key.hexdigest()[:16]
    out = tmp / f"{re.sub(r'[^0-9A-Za-z_-]', '_', p['s']['id'])}_{k}.mp4"
    if out.exists():
        return out, False
    work = tmp / f"{k}_{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    inputs, g, cur = [], [], None
    n = 0
    bg = "%02x%02x%02x" % tuple(ctx.th["bg"])
    for q in layers:
        if isinstance(q, Vid):
            lead, tail = min(c[0] for c in q.cuts), max(c[1] for c in q.cuts)
            inputs += ["-ss", f"{lead:.4f}", "-t", f"{tail - lead + .2:.4f}", "-i", str(q.path)]
            g += _video_chain(n, q, fps, dur, f"v{n}", bg)
            g.append(f"[{cur}][v{n}]overlay={q.box[0]}:{q.box[1]}:format=yuv444[o{n}]")
        else:
            bb = q.im.getbbox()
            if not bb:
                continue
            x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
            q.im.crop((x0, y0, bb[2], bb[3])).save(work / f"{n}.png", compress_level=1)
            inputs += ["-i", f"{n}.png"]
            t1 = dur if q.t1 is None else min(q.t1, dur)
            f = f"[{n}:v]format=rgba,scale={BT709},format=yuva444p,loop=loop=-1:size=1:start=0,fps={fps},trim=0:{dur:.4f},setpts=N/({fps}*TB)"
            if q.fade > 0:
                f += f",fade=t=in:st={q.t0:.3f}:d={q.fade}:alpha=1"
                if q.t1 is not None and t1 < dur - .01:
                    f += f",fade=t=out:st={max(q.t0, t1 - q.fade):.3f}:d={q.fade}:alpha=1"
            g.append(f + f"[i{n}]")
            if cur is None:
                g.append(f"[i{n}]format=yuv444p[o{n}]")
            else:
                yy = f"'{y0}+{q.rise}*pow(1-clip((t-{q.t0:.3f})/{max(q.fade, .01)},0,1),2)'" if q.rise else str(y0)
                en = f":enable='between(t,{q.t0:.3f},{t1:.3f})'" if q.t0 > 0 or q.t1 is not None else ""
                g.append(f"[{cur}][i{n}]overlay={x0}:{yy}:format=yuv444{en}[o{n}]")
        cur = f"o{n}"
        n += 1
    edge = []
    if not (d.get("loop") and first):
        edge.append(f"fade=t=in:st=0:d=0.3:color=0x{bg}")
    if not (d.get("loop") and last):
        edge.append(f"fade=t=out:st={dur - .3:.3f}:d=0.3:color=0x{bg}")
    if draft:
        edge.append("scale=iw/2:ih/2")
    g.append(f"[{cur}]" + ",".join(edge + ["format=yuv420p", "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"]) + "[out]")
    (work / "graph.txt").write_text(";\n".join(g), encoding="utf-8")
    part = out.with_suffix(f".{os.getpid()}.part.mp4")
    ffmpeg(["-v", "error", *inputs, *graph_file("graph.txt"), "-map", "[out]", "-an", "-t", f"{dur:.4f}", "-r", fps,
            "-c:v", "libx264", "-preset", "ultrafast" if draft else "medium", "-crf", 26 if draft else d.get("quality", 18),
            "-profile:v", "high", "-video_track_timescale", 15360, part], cwd=work, what=f"場面 {p['s']['id']} の書き出し")
    move(part, out)
    shutil.rmtree(work, ignore_errors=True)            # ウイルス対策などが掴んでいて消せなくても続ける
    return out, True


# ---------------------------------------------------------------- 音
def audio(d, pl, tmp, total, name):
    """声・映像の音・BGM を 1 本にする。音がなければ None"""
    voices, clips = [], []
    for p in pl:
        voices += [(c["wav"], p["t0"] + c["t0"] + .05) for c in p["caps"] if c.get("wav")]
        if p["s"].get("audio") and p["s"]["type"] == "clip":
            path, t = src(d, p["s"]["src"]), p["t0"]
            if not probe(path)["audio"]:
                raise VfError(f"場面 {p['s']['id']}: audio を使うと書いてあるが、素材に音がない")
            v = p["s"]["audio"] if not isinstance(p["s"]["audio"], bool) else 1.0
            for a, b, sp in p["cuts"]:
                clips.append((path, a, b, sp, t, float(v)))
                t += (b - a) / sp
    bgm = d.get("bgm")
    if not (voices or clips or bgm):
        return None
    inputs, g, mix, n = [], [], [], 0
    for w, t in voices:
        inputs += ["-i", w]
        g.append(f"[{n}:a]aresample={SR},adelay={int(t * 1000)}:all=1[a{n}]")            # ここで apad を足すと、声が冒頭に漏れることがある（ffmpeg 8.0.1）
        mix.append(f"[a{n}]")
        n += 1
    vol = float((d.get("narration") or {}).get("volume", 1.0)) if isinstance(d.get("narration"), dict) else 1.0
    if voices:
        g.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=longest,volume={vol},apad,atrim=0:{total:.3f},asplit=2[voice][key]")
    extra = []
    for path, a, b, sp, t, v in clips:
        inputs += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(path)]
        g.append(f"[{n}:a]aresample={SR},aformat=channel_layouts=mono,atempo={sp:g},volume={v},adelay={int(t * 1000)}:all=1[a{n}]")
        extra.append(f"[a{n}]")
        n += 1
    if bgm:
        bgm = bgm if isinstance(bgm, dict) else {"file": bgm}
        inputs += ["-stream_loop", "-1", "-i", str(src(d, bgm["file"]))]
        g.append(f"[{n}:a]aresample={SR},aformat=channel_layouts=mono,volume={bgm.get('volume', .15)},atrim=0:{total:.3f},"
                 f"afade=t=in:d=1,afade=t=out:st={max(0, total - 2):.3f}:d=2[bgm]")
        if voices:                                     # 声の間は BGM を下げる
            g.append("[bgm][key]sidechaincompress=threshold=0.02:ratio=6:attack=80:release=600[duck]")
        extra.append("[duck]" if voices else "[bgm]")
    if voices and not bgm:
        g.append("[key]anullsink")
    allin = (["[voice]"] if voices else []) + extra
    g.append("".join(allin) + f"amix=inputs={len(allin)}:normalize=0:duration=longest,apad,atrim=0:{total:.3f},loudnorm=I=-16:TP=-1.5:LRA=11,aresample={SR},atrim=0:{total:.3f}[out]")
    (tmp / f"audio_{name}.txt").write_text(";\n".join(g), encoding="utf-8")
    out = tmp / f"audio_{name}.m4a"
    ffmpeg(["-v", "error", *inputs, *graph_file(tmp / f"audio_{name}.txt"), "-map", "[out]", "-ac", 2, "-c:a", "aac", "-b:a", "192k", out], what="音の書き出し")
    return out


# ---------------------------------------------------------------- 全体
def theme(d):
    t = d.get("theme", "dark")
    th = dict(THEMES[t] if isinstance(t, str) and t in THEMES else THEMES["dark"])
    if isinstance(t, dict):
        th = dict(THEMES[t.get("base", "dark")])
        th.update({k: ImageColor.getrgb(v)[:3] for k, v in t.items() if k != "base"})
    elif t not in THEMES:
        raise VfError(f"theme は dark / light か、色の指定（base と bg / panel / text / accent …）。今: {t}")
    if d.get("accent"):
        th["accent"] = ImageColor.getrgb(d["accent"])[:3]
    return th


def build(d, draft=False, realtime=False, only=None, log=print):
    """動画を作り、{file, plan, warn, ...} を返す"""
    root = d["_dir"]
    tmp, out_dir = root / "build", root / "out"
    tmp.mkdir(exist_ok=True)
    out_dir.mkdir(exist_ok=True)
    if d.get("narration") and (d["narration"] is True or d["narration"].get("credit", True)):
        for s in reversed(d["scenes"]):                # 声の出どころは必ず画面に出す（最後の場面）
            cr = voice.credit({} if d["narration"] is True else d["narration"])
            old = s.get("note", d.get("note"))
            if not old or cr not in json.dumps(old, ensure_ascii=False):
                s["note"] = {k: (v + "　" if v else "") + cr for k, v in old.items()} if isinstance(old, dict) else (f"{old}　{cr}" if old else cr)
            break
    pl, warn = plan(d, tmp, realtime)
    if only:
        pl = [p for p in pl if p["s"]["id"] in only]
        if not pl:
            raise VfError(f"--only の場面がない: {only}")
        acc = 0.0
        for p in pl:
            p["t0"], acc = acc, acc + p["dur"]
    th, (W, H) = theme(d), d["size"]
    total = sum(p["dur"] for p in pl)

    def one(i):
        p, w = pl[i], []
        c = Ctx(d, p["s"], W, H, th, w, p["dur"], p["caps"], realtime)
        f, new = scene_file(d, p, c, tmp, draft, i == 0, i == len(pl) - 1)
        log(f"  {p['s']['id']:<10} {p['s']['type']:<8} {p['dur']:5.1f} 秒  {'作成' if new else '前のまま'}")
        return f, w
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(one, range(len(pl))))
    for _, w in res:
        warn += w
    name = d["name"] + ("_realtime" if realtime else "") + ("_en" if d["lang"] == ["en"] else "") + ("_part" if only else "") + ("_draft" if draft else "")
    out = out_dir / f"{name}.mp4"
    snd = audio(d, pl, tmp, total, name)
    lst = tmp / f"list_{name}.txt"
    lst.write_text("".join(f"file '{f.name}'\n" for f, _ in res), encoding="utf-8")
    part = out_dir / f".{name}.part.mp4"
    ffmpeg(["-v", "error", "-f", "concat", "-safe", 0, "-i", lst, *(["-i", snd] if snd else []), "-map", "0:v", *(["-map", "1:a", "-c:a", "copy"] if snd else []),
            "-c:v", "copy", "-movflags", "+faststart", "-metadata", f"title={ja_en(d.get('title', d['name']))[0]}", part], cwd=tmp, what="つなぎ合わせ")
    try:
        move(part, out)
    except PermissionError:
        raise VfError(f"{out.name} を開いているプログラムがある。閉じてからやり直す（新しい動画は {part.name} にできている）")
    if not only:
        sidecars(d, pl, out)
    return dict(file=out, plan=pl, warn=list(dict.fromkeys(warn)), total=total, size=[W // 2, H // 2] if draft else [W, H], audio=bool(snd))


def sidecars(d, pl, out):
    """時刻の表（説明する人の手元用）と字幕ファイル"""
    if out.stem.endswith("_draft"):
        return
    rows = []
    for p in pl:
        name = ja_en(p["s"].get("title"), d["lang"])[0].replace("\n", " ")
        for c in p["caps"] or [{"t0": 0, "t1": p["dur"], "text": ""}]:
            rows.append((p["s"]["id"], name, p["t0"] + c["t0"], p["t0"] + c["t1"], *ja_en(c["text"], d["lang"])))
    with open(out.with_name(out.stem + "_timecode.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["場面", "見出し", "始まり", "終わり", "字幕", "英語"])
        w.writerows([a, b, clock(t0), clock(t1), x.replace("\n", " "), y] for a, b, t0, t1, x, y in rows)

    def ts(t):
        return f"{int(t // 3600):02}:{int(t % 3600 // 60):02}:{int(t % 60):02},{int(t * 1000 % 1000):03}"
    subs = [r for r in rows if r[4]]
    if subs:
        out.with_suffix(".srt").write_text("\n".join(f"{i}\n{ts(r[2])} --> {ts(r[3])}\n{r[4]}" + (f"\n{r[5]}" if r[5] else "") + "\n"
                                                    for i, r in enumerate(subs, 1)), encoding="utf-8")


def join(files, out, size=(1920, 1080), fps=30):
    """できあがった動画をつなぐ（色の範囲・大きさ・音の有無を揃える）"""
    infos = [probe(f) for f in files]
    snd = any(i["audio"] for i in infos)
    args, g = [], []
    for i, (f, q) in enumerate(zip(files, infos)):
        args += ["-i", str(f)]
        g.append(f"[{i}:v]scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease:in_range={'pc' if q['range'] == 'pc' else 'auto'}:{BT709},"
                 f"pad={size[0]}:{size[1]}:-1:-1,setsar=1,fps={fps},format=yuv420p[v{i}]")
        if snd:
            g.append(f"[{i}:a]aresample={SR},aformat=channel_layouts=stereo,apad,atrim=0:{q['sec']:.3f}[a{i}]" if q["audio"]
                     else f"anullsrc=r={SR}:cl=stereo,atrim=0:{q['sec']:.3f}[a{i}]")
    g.append("".join(f"[v{i}]" + (f"[a{i}]" if snd else "") for i in range(len(files))) + f"concat=n={len(files)}:v=1:a={int(snd)}[v]" + ("[a]" if snd else ""))
    ffmpeg(["-v", "error", *args, "-filter_complex", ";".join(g), "-map", "[v]", *(["-map", "[a]", "-c:a", "aac", "-b:a", "192k"] if snd else []),
            "-c:v", "libx264", "-preset", "medium", "-crf", 18, "-movflags", "+faststart", out], what="連結")
    return out
