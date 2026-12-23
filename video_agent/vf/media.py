"""素材を調べる・できた動画を検査する。エージェントが目で見るための一覧の画（シート）も作る。"""
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .draw import font
from .render import frame
from .spec import forbidden
from .util import VfError, clock, probe, tool

VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
STILL = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
SKIP = {"node_modules", ".git", ".godot", ".venv", "venv", "third_party", "__pycache__", "site-packages", "build", "library"}


def sheet(cells, out, cols=3, cw=640):
    """[(画像, 見出し)] を 1 枚に並べる"""
    ch = max(round(cw * im.height / im.width) for im, _ in cells)
    ch = min(ch, cw * 9 // 16 * 2)
    rows = -(-len(cells) // cols)
    s = Image.new("RGB", (cols * (cw + 8), rows * (ch + 40)), (52, 56, 64))
    d = ImageDraw.Draw(s)
    for i, (im, name) in enumerate(cells):
        im = im.convert("RGB")
        im.thumbnail((cw, ch), Image.LANCZOS)
        x, y = (i % cols) * (cw + 8) + 4, (i // cols) * (ch + 40)
        d.text((x + 4, y + 6), name, font=font(20), fill=(255, 226, 130))
        s.paste(im, (x + (cw - im.width) // 2, y + 36))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    s.save(out)
    return out


def motion(path, limit=60):
    """動きのなめらかさ。(止まっている割合, 動いている間に同じコマが混じる割合)"""
    r = subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-t", str(limit), "-i", str(path), "-vf", "scale=192:108,format=gray",
                        "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True)
    a = np.frombuffer(r.stdout, np.uint8)
    n = len(a) // (192 * 108)
    if n < 10:
        return 0.0, 0.0
    a = a[:n * 192 * 108].reshape(n, -1).astype(np.int16)
    df = np.array([np.abs(a[i + 1] - a[i]).mean() for i in range(n - 1)])
    near = np.array([np.median(df[max(0, i - 7):i + 8]) for i in range(len(df))])
    moving = near > 0.25
    still = df < 0.02
    stutter = (still & moving) | (df < near * 0.08) & moving
    return float(still.mean()), float(stutter.sum() / max(1, moving.sum()))


def scan(target, out, limit=40):
    """フォルダ（またはファイル）の映像と画像を調べ、一覧の画を作る"""
    t = Path(target)
    if not t.exists():
        raise VfError(f"ない: {t}")
    if t.is_file():
        files = [t]
    else:
        files = []
        stack = [(t, 0)]
        while stack:
            q, depth = stack.pop()
            try:
                for e in q.iterdir():
                    if e.is_dir():
                        if depth < 6 and e.name.lower() not in SKIP and not e.name.startswith("."):
                            stack.append((e, depth + 1))
                    elif e.suffix.lower() in VIDEO | STILL:
                        files.append(e)
            except OSError:
                pass
    vids = sorted((f for f in files if f.suffix.lower() in VIDEO), key=lambda f: -f.stat().st_mtime)
    pics = sorted((f for f in files if f.suffix.lower() in STILL and f.stat().st_size > 20000), key=lambda f: -f.stat().st_mtime)
    if not vids and not pics:
        return {"videos": [], "images": [], "sheets": []}, "映像も画像もない"

    def look(f):
        try:
            i = probe(f)
            st, ju = motion(f, 30)
            n = 6 if t.is_file() or len(vids) <= 6 else 3
            if t.is_file():
                n = min(18, max(6, int(i["sec"] / 5)))
            ts = [i["sec"] * (k + .5) / n for k in range(n)]
            return f, i, st, ju, [(frame(f, x), f"{f.name[:34]}  {clock(x)}") for x in ts]
        except (VfError, KeyError) as e:
            return f, None, 0, 0, str(e)[:120]
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(look, vids[:limit]))
    lines, cells, info = [], [], []
    for f, i, st, ju, pic in got:
        if i is None:
            lines.append(f"  × {f}  読めない: {pic}")
            continue
        flag = ("  ★カクつき " + f"{ju:.0%}") if ju > .05 else ""
        lines.append(f"  {i['w']}x{i['h']} {i['fps']:.4g}fps {clock(i['sec'])} 音{'あり' if i['audio'] else 'なし'} 静止{st:.0%}{flag}  {f}")
        info.append(dict(path=str(f), **i, still=round(st, 3), stutter=round(ju, 3)))
        cells += pic
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    sheets = [str(sheet(cells[k:k + 18], out / f"videos_{k // 18 + 1}.png")) for k in range(0, len(cells), 18)]
    pcs = []
    for f in pics[:limit]:
        try:
            im = Image.open(f)
            size = im.size
            im.thumbnail((640, 640))
            pcs.append((im.convert("RGB"), f"{f.name[:34]} {size[0]}x{size[1]}"))
            lines.append(f"  画像 {size[0]}x{size[1]}  {f}")
        except OSError:
            pass
    sheets += [str(sheet(pcs[k:k + 18], out / f"images_{k // 18 + 1}.png")) for k in range(0, len(pcs), 18)]
    more = max(0, len(vids) - limit) + max(0, len(pics) - limit)
    if more:
        lines.append(f"  （ほか {more} 件は新しい順の上限 {limit} で省略。フォルダを絞るか --limit を増やす）")
    return {"videos": info, "images": [str(p) for p in pics[:limit]], "sheets": sheets}, "\n".join(lines)


def _detect(path, vf, af=None):
    cmd = [tool("ffmpeg"), "-hide_banner", "-nostdin", "-i", str(path), "-vf", vf, *(["-af", af] if af else ["-an"]), "-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stderr


def check(d, r):
    """できた動画の検査。(NG, 注意) を返す。NG は直すまで渡さない。"""
    f, pl, ng, warn = r["file"], r["plan"], [], list(r["warn"])
    ng += forbidden(d)
    i = probe(f)
    if abs(i["sec"] - r["total"]) > .25:
        ng.append(f"長さが合わない: {i['sec']:.2f} 秒（予定 {r['total']:.2f} 秒）")
    if [i["w"], i["h"]] != list(r["size"]):
        ng.append(f"大きさが違う: {i['w']}×{i['h']}")
    if i["pix_fmt"] != "yuv420p":
        ng.append(f"画素の形式が {i['pix_fmt']}（会場の再生機で映らないことがある）")
    if d.get("target_sec") and abs(r["total"] - d["target_sec"]) > max(3, d["target_sec"] * .1):
        warn.append(f"目標 {d['target_sec']} 秒に対して {r['total']:.0f} 秒")
    log = _detect(f, "blackdetect=d=1.0:pic_th=0.995:pix_th=0.03", "ebur128" if i["audio"] else None)
    if re.search(r"Error|corrupt|Invalid", log):
        ng.append("最後まで正しく再生できない（デコードの誤り）")
    for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log):
        ng.append(f"真っ黒な所がある: {clock(float(a))}〜{clock(float(b))}")
    if i["audio"]:
        m = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
        if m and not -20 <= float(m[-1]) <= -12:
            warn.append(f"音の大きさが {m[-1]} LUFS（目安 -16）")
    for p in pl:
        s = p["s"]
        for side in ([s] if s["type"] == "clip" else [s["left"], s["right"]] if s["type"] == "split" else []):
            from .spec import src
            q = src(d, side["src"])
            _, ju = motion(q, 60)
            if ju > .05:
                warn.append(f"場面 {s['id']}: 素材 {q.name} がカクつく（動いている間の {ju:.0%} のコマが止まっている）→ 録り直しを考える")
    return ng, list(dict.fromkeys(warn))


def result_sheets(r, out):
    """字幕ごと（なければ場面ごと）の 1 コマを並べた一覧。エージェントが見て確かめる。"""
    ts = []
    for p in r["plan"]:
        caps = [c for c in p["caps"]]
        picks = [min(c["t1"] - .25, c["t0"] + max(.8, (c["t1"] - c["t0"]) * .7)) for c in caps] or [p["dur"] * .8]
        if len(picks) > 4 and p["s"]["type"] in ("clip", "split"):
            picks = picks[::2] + picks[-1:]
        if p["dur"] - .5 - picks[-1] > 1.5:
            picks.append(p["dur"] - .5)
        ts += [(p["t0"] + min(x, p["dur"] - .35), p["s"]["id"]) for x in dict.fromkeys(picks)]
    with ThreadPoolExecutor(4) as ex:
        cells = list(ex.map(lambda q: (frame(r["file"], q[0]), f"{q[1]}  {clock(q[0])}"), ts))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("sheet_*.png"):
        old.unlink()
    return [str(sheet(cells[k:k + 9], out / f"sheet_{k // 9 + 1}.png")) for k in range(0, len(cells), 9)]


def report(d, r, ng, warn, sheets):
    f = r["file"]
    i = probe(f)
    rep = dict(file=str(f), sec=round(i["sec"], 2), size=[i["w"], i["h"]], fps=i["fps"], audio=i["audio"],
               mb=round(f.stat().st_size / 1e6, 1), ng=ng, warn=warn, sheets=sheets)
    f.with_name(f.stem + "_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep
