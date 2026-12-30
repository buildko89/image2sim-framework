"""解説の台本（narration.yaml）の読み込みと、時間割。"""
from pathlib import Path

import yaml
from vf import render, scenes as vs, spec
from vf.spec import _unknown
from vf.util import VfError, probe

from . import tts

TOP = {"video", "name", "voice", "dict", "scenes", "lines", "forbid", "gap", "volume"}
VOICE = {"speaker", "speed", "pitch", "intonation"}
LINE = {"say", "at", "at_src", "cap", "pause", "until", "kana", "speed", "pitch", "intonation", "speaker"}
LEAD, TAIL, LATE = 0.4, 0.5, 0.4      # 場面の頭の間、終わりの間、指定の時刻から遅れてよい秒


def load(path):
    path = Path(path).resolve()
    path = path / "narration.yaml" if path.is_dir() else path
    if not path.exists():
        raise VfError(f"解説の台本がない: {path}（na new <動画のフォルダ か mp4> で雛形を作る）")
    try:
        n = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as e:
        raise VfError(f"{path.name} の書き方の誤り: {e}")
    if not isinstance(n, dict):
        raise VfError(f"{path.name}: 中身がない")
    err = _unknown(n, TOP, "先頭") + _unknown(n.get("voice") or {}, VOICE, "voice")
    video = path.parent / str(n.get("video", "video.yaml"))
    if not video.exists():
        err.append(f"video がない: {video}")
    n["_dir"], n["_path"], n["_video"] = path.parent, path, video.resolve()
    n["_mode"] = "script" if video.suffix.lower() in (".yaml", ".yml") else "file"
    want, other = ("scenes", "lines") if n["_mode"] == "script" else ("lines", "scenes")
    if n.get(other):
        err.append(f"video が {video.suffix} のときは {other} でなく {want} を使う")
    body = n.get(want) or ({} if want == "scenes" else [])
    groups = body if isinstance(body, dict) else {"": body}
    out = {}
    for sid, ls in groups.items():
        ls = ls if isinstance(ls, list) else [ls]
        out[str(sid)] = [dict(x) if isinstance(x, dict) else {"say": x} for x in ls if x]
        for i, x in enumerate(out[str(sid)], 1):
            w = f"{sid or 'lines'} の {i} 文目"
            err += _unknown(x, LINE, w)
            if not str(x.get("say") or "").strip():
                err.append(f"{w}: say がない")
            if len({"at", "at_src", "cap"} & set(x)) > 1:
                err.append(f"{w}: at / at_src / cap は 1 つだけ")
            if want == "lines" and ("at" not in x or {"at_src", "cap"} & set(x)):
                err.append(f"{w}: 動画ファイルに付けるときは at（動画の秒）を書く")
    if not any(out.values()):
        err.append(f"{want} に文がない")
    if err:
        raise VfError("解説の台本の誤り:\n  " + "\n  ".join(err))
    n["_lines"] = out
    return n


def forbidden(n, d=None):
    words = [str(w) for w in n.get("forbid") or []] + ([str(w) for w in d.get("forbid") or []] if d else [])
    for f in (d.get("forbid_files") or []) if d else []:
        words += [x.strip() for x in spec.src(d, f).read_text(encoding="utf-8-sig").splitlines() if x.strip() and not x.startswith("#")]
    says = [str(x["say"]) for ls in n["_lines"].values() for x in ls]
    return sorted({f"禁止語 '{w}' → {s[:40]!r}" for s in says for w in words if w.lower() in s.lower()})


def speak(n):
    """全部の文を声にして、秒と読みを入れる"""
    table = tts.readings(n.get("dict"))
    base = {"speed": 1.05, **(n.get("voice") or {})}
    for ls in n["_lines"].values():
        for x in ls:
            x["_text"] = tts.spoken(x["say"], table)
            x["_wav"], x["_sec"], x["_kana"] = tts.synth(x["_text"], {**base, **{k: x[k] for k in VOICE if k in x}}, n["_dir"] / "build" / "narration", x.get("kana"))
    return n


def _place(ls, gap, where, limit, fixed_of, ng, warn, tail=TAIL):
    """1 つの場面の中で、文を順に置く。終わりの時刻を返す"""
    t = LEAD
    for i, x in enumerate(ls):
        first = t + (float(x.get("pause", 0 if i == 0 else gap)))
        want = fixed_of(x)
        x["_t"] = max(first if i or want is None else 0, want if want is not None else first)
        late = x["_t"] - want if want is not None else 0
        if late > LATE:
            (ng if late > 1.5 else warn).append(f"{where}: {i + 1} 文目が、合わせたい所より {late:.1f} 秒遅れる（前の文を {over(late, x)} 字ほど短くする） → {str(x['say'])[:18]!r}")
        t = x["_t"] + x["_sec"]
        if x.get("until") is not None and t > float(x["until"]) + .05:
            ng.append(f"{where}: {i + 1} 文目が until を {t - float(x['until']):.1f} 秒過ぎる（{over(t - float(x['until']), x)} 字ほど短くする）")
    if limit is not None and t + min(tail, .2) > limit:
        ng.append(f"{where}: 声が {t + .2 - limit:.1f} 秒入りきらない（全体で {over(t + .2 - limit, ls[-1])} 字ほど短くするか、映像を長く使う）")
    return t


def over(sec, x):
    return max(1, round(sec * len(x["_text"]) / max(x["_sec"], .1)))


def schedule(n):
    """文の時刻を決める。(d, 動画の長さ, NG, 注意)。video.yaml の絵の場面は声に合わせて延ばし、映像の場面は延ばさない。"""
    gap, ng, warn = float(n.get("gap", .35)), [], []
    if n["_mode"] == "file":
        total = probe(n["_video"])["sec"]
        ls = n["_lines"][""]
        _place(ls, gap, "動画", total, lambda x: float(x["at"]), ng, warn)
        for x in ls:
            x["_abs"] = x["_t"]
        return None, total, ng, warn
    d = spec.load(n["_video"])
    if d.pop("narration", None):
        warn.append("video.yaml の narration は使わない（声は解説の台本から作る）")
    ids = [s["id"] for s in d["scenes"]]
    lost = [k for k in n["_lines"] if k not in ids]
    if lost:
        raise VfError(f"動画にない場面: {lost}（あるのは {', '.join(ids)}）")
    build = n["_dir"] / "build"
    pl, _ = render.plan(d, build, narrate=False)
    for p in pl:
        s, ls = p["s"], n["_lines"].get(p["s"]["id"])
        if not ls:
            continue
        w, caps = f"場面 {s['id']}", p["caps"]
        still = not p["cuts"]

        def fixed(x):
            if "at" in x:
                return float(x["at"])
            if "at_src" in x:
                if still:
                    raise VfError(f"{w}: at_src は映像の場面だけ")
                return vs.at_src(p["cuts"], float(x["at_src"]))
            if "cap" in x:
                if not 1 <= int(x["cap"]) <= len(caps):
                    raise VfError(f"{w}: 字幕 {x['cap']} はない（{len(caps)} 個）")
                return None if still else caps[int(x["cap"]) - 1]["t0"]
            return None
        end = _place(ls, gap, w, None if still else p["dur"], fixed, ng, warn)
        if still:
            for x in ls:                               # 絵の場面は、字幕を声に合わせる
                if "cap" in x:
                    c = s["captions"][int(x["cap"]) - 1]
                    c["t"], c["sec"] = round(max(.1, x["_t"] - .1), 2), max(float(c.get("sec", 0)), x["_sec"] + .4)
            s["sec"] = round(max(p["dur"], end + TAIL), 2)
    pl, more = render.plan(d, build, narrate=False)    # 延ばした後の時間割
    for p in pl:
        for x in n["_lines"].get(p["s"]["id"]) or []:
            x["_abs"] = p["t0"] + x["_t"]
    warn += [m for m in more if m not in warn]
    n["_plan"] = pl
    return d, sum(p["dur"] for p in pl), ng, warn


def review(n, total):
    """聴く前に分かる気付き"""
    warn, rows = [], [x for ls in n["_lines"].values() for x in ls]
    for x in rows:
        left = tts.leftover(x["_text"])
        if left and not x.get("kana"):
            warn.append(f"読みが決まっていない英字 {left} → dict に書く（いまの読み: {x['_kana'][:40]}）")
        if len(str(x["say"])) > 60:
            warn.append(f"1 文が長い（{len(str(x['say']))} 字。40 字くらいまで）→ {str(x['say'])[:20]!r}")
    order = sorted(rows, key=lambda x: x["_abs"])
    marks = [(0, 0)] + [(x["_abs"], x["_abs"] + x["_sec"]) for x in order] + [(total, total)]
    for a, b in zip(marks, marks[1:]):
        if b[0] - a[1] > 12:
            warn.append(f"{a[1]:.0f}〜{b[0]:.0f} 秒は {b[0] - a[1]:.0f} 秒声がない（見せる間ならそのままでよい）")
    ratio = sum(x["_sec"] for x in rows) / total
    if ratio > .8:
        warn.append(f"声が動画の {ratio:.0%} を占める。見る間がない（65% くらいまで）")
    return list(dict.fromkeys(warn)), ratio
