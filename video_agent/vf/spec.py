"""台本（video.yaml）の読み込みと検査。書き間違いはここで止める（黙って無視しない）。"""
import difflib
from pathlib import Path

import yaml

from .util import VfError

TOP = {"title", "name", "size", "fps", "theme", "accent", "lang", "logo", "note", "narration", "bgm", "loop",
       "target_sec", "forbid", "forbid_files", "defaults", "scenes", "quality"}
COMMON = {"id", "type", "title", "sub", "sec", "captions", "note", "logo", "tag", "tag_color", "bg", "say", "reveal"}
TYPES = {
    "title": {"date", "foot"},
    "points": {"items", "image", "foot"},
    "cards": {"items", "numbered", "columns", "foot"},
    "table": {"rows", "widths", "marks", "foot"},
    "compare": {"left", "right", "rows", "foot"},
    "flow": {"nodes", "active", "foot", "vertical"},
    "image": {"images", "foot"},
    "clip": {"src", "cuts", "crop", "fit", "audio", "badge", "steps", "step", "panel", "labels", "pips", "blur"},
    "split": {"left", "right", "badge"},
    "custom": {"script", "args"},
}
CAPTION = {"text", "say", "t", "at_src", "sec", "color"}


def _unknown(keys, allowed, where):
    out = []
    for k in keys:
        if k not in allowed:
            near = difflib.get_close_matches(str(k), allowed, 1)
            out.append(f"{where}: 知らない項目 '{k}'" + (f"（'{near[0]}' のこと？）" if near else ""))
    return out


def load(path):
    path = Path(path).resolve()
    if path.is_dir():
        path = path / "video.yaml"
    if not path.exists():
        raise VfError(f"台本がない: {path}（vf new <フォルダ> で雛形を作れる）")
    try:
        d = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as e:
        raise VfError(f"{path.name} の書き方の誤り: {e}")
    if not isinstance(d, dict) or not d.get("scenes"):
        raise VfError(f"{path.name}: scenes がない")
    err = _unknown(d, TOP, "先頭")
    size = d.setdefault("size", [1920, 1080])
    if size[0] % 2 or size[1] % 2:
        err.append("size は偶数にする")
    d.setdefault("fps", 30)
    d.setdefault("name", path.parent.name)
    lang = d.get("lang", "ja")
    d["lang"] = [lang] if isinstance(lang, str) else list(lang)
    if any(x not in ("ja", "en") for x in d["lang"]):
        err.append("lang は ja / en / [ja, en]")
    seen = set()
    for i, s in enumerate(d["scenes"], 1):
        for k, v in (d.get("defaults") or {}).items():
            if k in COMMON | TYPES.get(s.get("type"), set()):
                s.setdefault(k, v)
        s["id"] = str(s.get("id") or f"s{i:02d}")
        w = f"場面 {s['id']}"
        if s["id"] in seen:
            err.append(f"{w}: id が重なっている")
        seen.add(s["id"])
        if s.get("type") not in TYPES:
            err.append(f"{w}: type は {' / '.join(TYPES)} のどれか（今: {s.get('type')}）")
            continue
        err += _unknown(s, COMMON | TYPES[s["type"]], w)
        need = {"points": "items", "cards": "items", "table": "rows", "compare": "rows", "flow": "nodes",
                "image": "images", "clip": "src", "custom": "script"}.get(s["type"])
        if need and not s.get(need):
            err.append(f"{w}: {need} が要る")
        caps = s.get("captions") or []
        s["captions"] = [c if isinstance(c, dict) and not (set(c) <= {"ja", "en"}) else {"text": c}
                         for c in (caps if isinstance(caps, list) else [caps])]
        for c in s["captions"]:
            err += _unknown(c, CAPTION, f"{w} の字幕")
            if "text" not in c:
                err.append(f"{w}: 字幕に text がない")
    d["_dir"], d["_path"] = path.parent, path
    if err:
        raise VfError("台本の誤り:\n  " + "\n  ".join(err))
    return d


def src(d, p):
    """台本のフォルダからの相対パス → 実在するパス"""
    q = Path(p)
    q = q if q.is_absolute() else d["_dir"] / q
    if not q.exists():
        raise VfError(f"素材がない: {q}")
    return q.resolve()


def strings(v):
    """入れ子の中の文字列を全部出す（禁止語の検査用）"""
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for k, x in v.items():
            if not str(k).startswith("_"):
                yield from strings(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from strings(x)


def forbidden(d):
    words = [str(w) for w in d.get("forbid") or []]
    for f in d.get("forbid_files") or []:
        words += [x.strip() for x in src(d, f).read_text(encoding="utf-8-sig").splitlines()
                  if x.strip() and not x.startswith("#")]
    text = {k: v for k, v in d.items() if k not in ("forbid", "forbid_files", "_dir", "_path")}
    hits = []
    for s in strings(text):
        hits += [f"禁止語 '{w}' → {s[:50]!r}" for w in words if w.lower() in s.lower()]
    return sorted(set(hits))
