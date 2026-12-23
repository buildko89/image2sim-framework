"""場面の型 → 画の重なり（Img / Vid のリスト）。ここでは絵を作るだけで、動画にするのは render.py。"""
import importlib.util
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageFilter

from .draw import Pen, font, ink, ja_en, picture, width
from .spec import src
from .util import VfError, probe

WHITE, BAND = (255, 255, 255), (8, 14, 24)


@dataclass
class Img:
    im: Image.Image
    t0: float = 0.0
    t1: float | None = None          # None = 場面の終わりまで
    fade: float = 0.35
    rise: int = 0                    # 出るときに下から上がる量（画素）


@dataclass
class Vid:
    path: Path
    box: tuple                       # x, y, w, h（偶数）
    cuts: list                       # [(from, to, speed)]
    fit: str = "cover"               # cover = はみ出しを切る / contain = 全体を入れる
    crop: list | None = None         # 0〜1 の [x0, y0, x1, y1]
    blur: list = field(default_factory=list)


@dataclass
class Ctx:
    d: dict
    s: dict
    W: int
    H: int
    th: dict
    warn: list
    dur: float
    caps: list                       # render.py が時刻を決めた字幕
    realtime: bool = False

    @property
    def U(self):
        return min(self.W, self.H) / 1080

    def pen(self):
        return Pen(self.W, self.H, self.th, self.warn, f"場面 {self.s['id']}")

    def t(self, v):
        return ja_en(v, self.d["lang"])

    def both(self, v):
        return " / ".join(x for x in self.t(v) if x)

    def say(self, msg):
        self.warn.append(f"場面 {self.s['id']}: {msg}")

    @property
    def body(self):
        """見出しの下〜字幕の上の、使ってよい範囲 (x, y, w, h)"""
        U, m = self.U, int(70 * self.U)
        top = (190 if self.s.get("title") else 60) * U
        bottom = self.H - (215 if self.caps else 70) * U - (56 * U if self.s.get("foot") else 0)
        return m, int(top), self.W - 2 * m, int(bottom - top)

    def times(self, n, start=0.4, pace=0.5):
        """項目を順に出す時刻。reveal: captions = 字幕に合わせる / all = 最初から全部 / 数字 = 間隔（秒）"""
        r = self.s.get("reveal")
        if r == "all":
            return [0.0] * n
        if r == "captions":
            c = [x["t0"] for x in self.caps]
            return [c[min(i, len(c) - 1)] if c else 0.0 for i in range(n)]
        if isinstance(r, (int, float)):
            pace = r
        return [start + i * min(pace, max(0.05, self.dur * .5 / max(1, n))) for i in range(n)]


def as_item(v, *keys):
    """'文' でも {text: 文, ...} でも同じに扱う"""
    return v if isinstance(v, dict) and any(k in v for k in keys) else {keys[0]: v}


def only(c, v, allowed, where):
    bad = set(v) - set(allowed.split())
    if bad:
        raise VfError(f"場面 {c.s['id']}: {where} に知らない項目 {sorted(bad)}（使えるのは {allowed}）")
    return v


# ---------------------------------------------------------------- 映像の切り取り
def cuts_of(cuts, info, realtime, sid=""):
    out = []
    for c in cuts or [{}]:
        bad = set(c) - {"from", "to", "speed"}
        if bad:
            raise VfError(f"場面 {sid}: cuts に知らない項目 {sorted(bad)}（from / to / speed）")
        a, b = float(c.get("from", 0)), float(c.get("to") or info["sec"])
        if not 0 <= a < b or b > info["sec"] + 0.2:
            raise VfError(f"場面 {sid}: cuts の {a:g}〜{b:g} 秒が素材の長さ {info['sec']:.1f} 秒に合わない")
        out.append((a, min(b, info["sec"]), 1.0 if realtime else float(c.get("speed", 1))))
    return out


def length(cuts):
    return sum((b - a) / v for a, b, v in cuts)


def at_src(cuts, t):
    """素材の時刻 → 場面の時刻"""
    acc = 0.0
    for a, b, v in cuts:
        if t <= b:
            return acc + max(0.0, t - a) / v
        acc += (b - a) / v
    return acc


# ---------------------------------------------------------------- 共通の部品
def backdrop(c):
    """背景。bg: '#色' / 画像 / 動画@秒（ぼかして暗く、または明るくする）"""
    im = Image.new("RGB", (c.W, c.H), c.th["bg"])
    bg = c.s.get("bg")
    if not bg:
        return im
    if str(bg).startswith("#"):
        return Image.new("RGB", (c.W, c.H), c.pen().col(bg))
    from . import render
    p, _, t = bg.rpartition("@") if "@" in bg else (bg, "", "")
    path = src(c.d, p)
    pic = (render.frame(path, float(t)) if t else picture(path)).convert("RGB")
    k = max(c.W / pic.width, c.H / pic.height)
    pic = pic.resize((round(pic.width * k), round(pic.height * k)), Image.LANCZOS)
    x, y = (pic.width - c.W) // 2, (pic.height - c.H) // 2
    pic = pic.crop((x, y, x + c.W, y + c.H)).filter(ImageFilter.GaussianBlur(9 * c.U))
    return Image.blend(pic, im, 0.72)


def header(c):
    """見出し・副題・右上の札"""
    if not c.s.get("title"):
        return []
    p, U = c.pen(), c.U
    p.rect(0, 0, c.W, 8 * U, "accent")
    ja, en = c.t(c.s["title"])
    sub, sub_en = c.t(c.s.get("sub"))
    w = c.W - 140 * U
    if c.s.get("tag"):
        w -= p.pill(c.W - 60 * U, 50 * U, c.t(c.s["tag"])[0], c.s.get("tag_color", "accent"), 32, "r")[0] + 30 * U
    p.text(70 * U, 44 * U, ja, 54, w, h=62 * U)
    p.text(72 * U, 118 * U, " / ".join(x for x in (sub or en, sub_en) if x), 30, w, "muted", False, h=40 * U)
    return [Img(p.im, fade=0)]


def foot(c):
    if not c.s.get("foot"):
        return []
    p = c.pen()
    x, y, w, h = c.body
    p.text(x, y + h + 14 * c.U, c.both(c.s["foot"]), 26, w, "muted", False, h=40 * c.U)
    return [Img(p.im, t0=0.3)]


# ---------------------------------------------------------------- 絵の場面
def title(c):
    p, U = c.pen(), c.U
    x, w = 120 * U, c.W - 240 * U
    ja, en = c.t(c.s.get("title"))
    lines, _, px = p.fit(ja, 84, w)
    y = c.H * .40 - len(lines) * px * .6
    p.rect(x, y - 34 * U, 130 * U, 10 * U, "accent")
    y = p.text(x, y, ja, 84, w)
    y = p.text(x, y + 4 * U, en, 44, w, "muted", False)
    out = [Img(p.im, t0=0.1, fade=.5, rise=int(16 * U))]
    p = c.pen()
    sub, sub_en = c.t(c.s.get("sub"))
    y = p.text(x, y + 26 * U, sub, 38, w, "text", False, gap=.5)
    y = p.text(x, y, sub_en, 28, w, "muted", False)
    p.text(x, y + 20 * U, c.t(c.s.get("date"))[0], 28, w, "muted", False)
    p.text(x, c.H - 130 * U, c.both(c.s.get("foot")), 26, w, "muted", False)
    return out + [Img(p.im, t0=.5, fade=.5)]


def points(c):
    x, y, w, h = c.body
    U, out = c.U, []
    if c.s.get("image"):
        iw = int(w * .46)
        out += _pic(c, as_item(c.s["image"], "src"), (x + w - iw, y, iw, h), 0.2)
        w -= iw + int(40 * U)
    items = [only(c, as_item(i, "text", "head"), "text head color", "items") for i in c.s["items"]]
    tw, k, p = w - 50 * U, 1.3, c.pen()

    def tall(i):
        ja, en = c.t(i.get("text"))
        hd = bool(i.get("head"))
        return (p.height(c.t(i.get("head"))[0], 40 * k, tw) + p.height(ja, (30 if hd else 38) * k, tw, not hd)
                + p.height(en, 24 * k, tw, False))
    while True:                      # 全部が入る字の大きさ（揃えるため、まとめて縮める）
        hs = [tall(i) for i in items]
        gap = min(44 * U, (h - sum(hs)) / len(items))
        if gap >= (34 if k > 1 else 14) * U or k < .6:
            break
        k *= .94
    if gap < 0:
        c.say("項目が多すぎて入らない（6 個くらいまで）")
    y += max(0, h - sum(hs) - gap * len(items)) * (.3 if c.H > c.W else .12)
    for i, hh, t in zip(items, hs, c.times(len(items))):
        p, hd = c.pen(), bool(i.get("head"))
        p.box(x, y + 6 * U, 10 * U, max(hh - 14 * U, 24 * U), i.get("color", "accent"), r=5)
        yy = p.text(x + 40 * U, y, c.t(i.get("head"))[0], 40 * k, tw)
        ja, en = c.t(i.get("text"))
        yy = p.text(x + 40 * U, yy, ja, (30 if hd else 38) * k, tw, "text", not hd)
        p.text(x + 40 * U, yy, en, 24 * k, tw, "muted", False)
        out.append(Img(p.im, t0=t, rise=int(14 * U)))
        y += hh + gap
    return out


def cards(c):
    x, y, w, h = c.body
    items, U, num = c.s["items"], c.U, c.s.get("numbered")
    n = len(items)
    cols = c.s.get("columns") or (min(n, 2) if c.H > c.W else (n if n <= 4 else (n + 1) // 2))
    rows, g = -(-n // cols), (44 if num else 28) * U
    items = [only(c, as_item(i, "title"), "title text icon badge color", "items") for i in items]
    cw, room, pad = (w - g * (cols - 1)) / cols, (h - g * (rows - 1)) / rows, 24 * U
    k = 1.15 if n <= 4 and c.W > c.H else 1.0
    icon = any(i.get("icon") for i in items) and room > 300 * U
    badge = any(i.get("badge") for i in items)

    def draw(p, i, it, cx, cy, ch):
        """1 枚を描いて、中身の下端を返す（ch は使ってよい高さ）"""
        col, iw, yy = it.get("color", "accent"), cw - 2 * pad, cy + 28 * U
        if num:
            p.box(cx, cy, cw, 66 * U, col, r=20)
            p.text(cx, cy + 12 * U, f"STEP {i + 1}", 32, cw, ink(p.col(col)), align="c")
            yy = cy + 92 * U
        low = cy + ch - 24 * U - (60 * U if badge else 0)
        if icon:
            if it.get("icon"):
                p.emoji(cx + cw / 2, yy, it["icon"], 84)
            yy += 122 * U
        ja, en = c.t(it["title"])
        yy = p.text(cx + pad, yy, ja, 38 * k, iw, align="c", h=130 * U)
        yy = p.text(cx + pad, yy, en, 24 * k, iw, "muted", False, align="c", h=64 * U)
        ja, en = c.t(it.get("text"))
        if ja:
            al = "c" if width(ja, font(28 * k * U, False)) <= iw else "l"
            yy = p.text(cx + pad, yy + 16 * U, ja, 28 * k, iw, "text", False, h=max(30 * U, low - yy - 16 * U), align=al)
            yy = p.text(cx + pad, yy, en, 21 * k, iw, "muted", False, h=max(20 * U, low - yy), align=al)
        return yy
    mute = Pen(c.W, c.H, c.th, [], "")
    ch = min(room, max(draw(mute, i, it, 0, 0, room) for i, it in enumerate(items)) + (28 + (64 if badge else 0)) * U)
    ch = max(ch, min(room, 220 * U))
    y += (h - ch * rows - g * (rows - 1)) * .42
    out = []
    for i, (it, t) in enumerate(zip(items, c.times(n))):
        p, col = c.pen(), it.get("color", "accent")
        cx, cy = x + (i % cols) * (cw + g), y + (i // cols) * (ch + g)
        p.box(cx, cy, cw, ch, "panel", col, 20)
        draw(p, i, it, cx, cy, ch)
        if num and (i + 1) % cols and i + 1 < n:
            p.arrow(cx + cw + 4 * U, cy + ch / 2, cx + cw + g - 4 * U, cy + ch / 2)
        if it.get("badge"):
            p.pill(cx + cw / 2, cy + ch - 66 * U, c.t(it["badge"])[0], col, 25, "c")
        out.append(Img(p.im, t0=t, rise=int(20 * U)))
    return out


def table(c):
    x, y, w, h = c.body
    U = c.U
    rows = [[" ".join(q for q in c.t(v) if q) for v in r] for r in c.s["rows"]]
    n = max(len(r) for r in rows)
    ws = c.s.get("widths") or [1] * n
    if len(ws) != n:
        raise VfError(f"場面 {c.s['id']}: widths は列の数（{n}）だけ書く")
    ws = [w * v / sum(ws) for v in ws]
    marks = {(m[0], m[1]): m[2] for m in c.s.get("marks") or []}      # [行, 列, 色]。行 0 は見出し
    k, p = 1.35, c.pen()
    while True:
        hs = [max(p.height(v, 30 * k, ws[i] - 32 * U, True) for i, v in enumerate(row)) + 28 * U * k for row in rows]
        if sum(hs) <= h or k < .6:
            break
        k *= .95
    if sum(hs) > h:
        c.say("表が大きすぎて入らない（行を減らすか、2 場面に分ける）")
    out = []
    for r, (row, hh, t) in enumerate(zip(rows, hs, [0.0] + c.times(len(rows) - 1))):
        p, cx = c.pen(), x
        if r == 0:
            p.box(x, y, w, hh, "head", r=8)
        for i, v in enumerate(row):
            p.text(cx + 16 * U, y + 13 * U * k, v, 30 * k, ws[i] - 32 * U, marks.get((r, i)) or ("accent" if r == 0 else "text"),
                   r == 0 or (r, i) in marks)
            cx += ws[i]
        p.rect(x, y + hh, w, 1, "line")
        out.append(Img(p.im, t0=t))
        y += hh
    return out


def compare(c):
    x, y, w, h = c.body
    U, rows, g = c.U, c.s["rows"], 90 * c.U
    cw = (w - g) / 2
    L = {"color": "muted", **as_item(c.s.get("left") or "これまで", "title")}
    R = {"color": "good", **as_item(c.s.get("right") or "これから", "title")}
    p = c.pen()
    for v, xx in ((L, x), (R, x + cw + g)):
        p.box(xx, y, cw, 72 * U, v["color"])
        p.text(xx + 10 * U, y + 14 * U, c.both(v["title"]), 36, cw - 20 * U, ink(p.col(v["color"])), align="c", h=48 * U)
    out = [Img(p.im)]
    y += 88 * U
    rh = min(130 * U, (h - 88 * U) / len(rows) - 14 * U)
    for (l, r), t in zip(rows, c.times(len(rows), .5, .8)):
        p = c.pen()
        for v, xx, e in ((l, x, None), (r, x + cw + g, R["color"])):
            p.box(xx, y, cw, rh, "panel", e)
            ja, en = c.t(v)
            hh = p.height(ja, 34, cw - 48 * U) + p.height(en, 22, cw - 48 * U, False)
            yy = p.text(xx + 24 * U, y + max(8 * U, (rh - hh) / 2), ja, 34, cw - 48 * U, h=rh - (40 if en else 12) * U)
            p.text(xx + 24 * U, yy, en, 22, cw - 48 * U, "muted", False, h=30 * U)
        p.arrow(x + cw + 14 * U, y + rh / 2, x + cw + g - 14 * U, y + rh / 2, "warn", 8)
        out.append(Img(p.im, t0=t, rise=int(12 * U)))
        y += rh + 14 * U
    return out


def flow(c):
    x, y, w, h = c.body
    U, nodes, active = c.U, [only(c, as_item(i, "title"), "title text icon color", "nodes") for i in c.s["nodes"]], c.s.get("active") or []
    n = len(nodes)
    vert = c.s.get("vertical", c.H > c.W)
    icon = any(i.get("icon") for i in nodes) and not vert
    k = 1.15 if n <= 4 else 1.0
    g = (56 if vert else 74 if n <= 5 else 44) * U
    bw, room = (w, (h - g * (n - 1)) / n) if vert else ((w - g * (n - 1)) / n, h)

    def draw(p, it, bx, by, bh):
        yy, iw = by + 26 * U, bw - 36 * U
        if icon:
            if it.get("icon"):
                p.emoji(bx + bw / 2, yy, it["icon"], 80)
            yy += 116 * U
        ja, en = c.t(it["title"])
        yy = p.text(bx + 18 * U, yy, ja, 36 * k, iw, align="c", h=110 * U)
        yy = p.text(bx + 18 * U, yy, en, 22 * k, iw, "muted", False, align="c", h=50 * U)
        ja = c.t(it.get("text"))[0]
        al = "c" if width(ja, font(27 * k * U, False)) <= iw else "l"
        return p.text(bx + 18 * U, yy + 10 * U, ja, 27 * k, iw, "muted", False, h=max(28 * U, by + bh - yy - 26 * U), align=al)
    mute = Pen(c.W, c.H, c.th, [], "")
    bh = max(min(room, 170 * U), min(room, max(draw(mute, it, 0, 0, room) for it in nodes) + 28 * U))
    y += (h - (bh * n + g * (n - 1) if vert else bh)) * .42
    out = []
    for i, (it, t) in enumerate(zip(nodes, c.times(n, .3, .7))):
        p = c.pen()
        bx, by = (x, y + i * (bh + g)) if vert else (x + i * (bw + g), y)
        if i and vert:
            p.arrow(x + w / 2, by - g + 8 * U, x + w / 2, by - 8 * U)
        elif i:
            p.arrow(bx - g + 8 * U, by + bh / 2, bx - 8 * U, by + bh / 2)
        p.box(bx, by, bw, bh, "panel", it.get("color", "accent"), 18, 7 if i + 1 in active else 3)
        draw(p, it, bx, by, bh)
        out.append(Img(p.im, t0=t))
    return out


def _pic(c, spec, box, t0):
    only(c, spec, "src crop blur marks label fit", "画像")
    x, y, w, h = [int(v) for v in box]
    p, cover = c.pen(), spec.get("fit") == "cover"
    label = c.t(spec.get("label"))[0]
    h -= int(48 * c.U) if label else 0
    im = picture(src(c.d, spec["src"]), spec.get("blur"), spec.get("crop"), spec.get("marks"), c.th)
    k = (max if cover else min)(w / im.width, h / im.height)
    if k > 1.6:
        c.say(f"{Path(spec['src']).name} は小さい画像（{im.width}×{im.height}）を {k:.1f} 倍に拡大している")
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    if cover:
        dx, dy = (im.width - w) // 2, (im.height - h) // 2
        im = im.crop((dx, dy, dx + w, dy + h))
    px, py = x + (w - im.width) // 2, y + (h - im.height) // 2
    p.im.paste(im, (px, py), im)
    p.text(x, py + im.height + 10 * c.U, label, 26, w, "muted", False, align="c", h=36 * c.U)
    return [Img(p.im, t0=t0)]


def image(c):
    x, y, w, h = c.body
    ims = [as_item(i, "src") for i in (c.s["images"] if isinstance(c.s["images"], list) else [c.s["images"]])]
    n = len(ims)
    if n == 1 and not c.s.get("title") and ims[0].get("fit") == "cover":
        return _pic(c, ims[0], (0, 0, c.W, c.H), 0)
    cols = 1 if n == 1 else (2 if n in (2, 4) else 3)
    rows, g, out = -(-n // cols), 30 * c.U, []
    cw, ch = (w - g * (cols - 1)) / cols, (h - g * (rows - 1)) / rows
    for i, (im, t) in enumerate(zip(ims, c.times(n, .1, .5))):
        out += _pic(c, im, (x + (i % cols) * (cw + g), y + (i // cols) * (ch + g), cw, ch), t)
    return out


# ---------------------------------------------------------------- 映像の場面
def _badges(c, cuts, right, top):
    """早送り・スローの札（見る人が実際の速さと取り違えないように、自動で付ける）"""
    out, acc, en = [], 0.0, c.d["lang"] == ["en"]
    for a, b, v in cuts:
        t = (b - a) / v
        if abs(v - 1) > .01 and c.s.get("badge", True):
            p = c.pen()
            name = ("FAST" if en else "早送り") if v > 1 else ("SLOW" if en else "スロー")
            p.pill(right, top, f"{name} ×{v:g}", "warn", 28, "r")
            out.append(Img(p.im, t0=acc, t1=acc + t, fade=.15))
        acc += t
    return out


def _zoom(c, info, box, crop, fit, name):
    cw = info["w"] * ((crop[2] - crop[0]) if crop else 1)
    ch = info["h"] * ((crop[3] - crop[1]) if crop else 1)
    k = (max if fit == "cover" else min)(box[2] / cw, box[3] / ch)
    if k > 1.6:
        c.say(f"{name} {info['w']}×{info['h']} を {k:.1f} 倍に拡大していて粗く見える（大きい画で録り直す）")
    lost = 1 - (box[2] * box[3]) / (cw * ch * k * k)
    if fit == "cover" and lost > .2:
        c.say(f"{name} の {lost:.0%} が画面の外に切れる（fit: contain か crop を使う）")


def clip(c):
    """映像。title = 上の帯、steps = 上の手順の帯、panel = 右の説明の欄、labels = 引き出しの札、pips = 小窓"""
    U, s, path = c.U, c.s, src(c.d, c.s["src"])
    info = probe(path)
    cuts = cuts_of(s.get("cuts"), info, c.realtime, s["id"])
    out, top = [], 0
    if s.get("steps"):
        p, n = c.pen(), len(s["steps"])
        p.rect(0, 0, c.W, 64 * U, BAND, 235)
        cw = (c.W - 40 * U) / n
        for i, st in enumerate(s["steps"], 1):
            on, bx = i == s.get("step"), 20 * U + (i - 1) * cw
            p.box(bx + 4 * U, 9 * U, cw - 8 * U, 46 * U, "accent" if on else (30, 40, 56), r=8)
            p.text(bx + 10 * U, 17 * U, c.t(st)[0], 24, cw - 20 * U, ink(p.col("accent")) if on else (170, 182, 198), align="c", h=30 * U)
        out.append(Img(p.im, fade=0))
        top = int(64 * U)
    elif s.get("title"):
        p = c.pen()
        p.rect(0, 0, c.W, 84 * U, BAND, 225)
        p.rect(0, 80 * U, c.W, 4 * U, "accent")
        w = c.W - 72 * U
        if s.get("tag"):
            w -= p.pill(c.W - 30 * U, 14 * U, c.t(s["tag"])[0], s.get("tag_color", "accent"), 30, "r")[0] + 20 * U
        ja, en = c.t(s["title"])
        sub = c.t(s.get("sub"))[0] or en
        p.text(36 * U, 18 * U, ja, 38, w * (.58 if sub else 1), WHITE, h=48 * U)
        p.text(36 * U + w * .6, 28 * U, sub, 25, w * .4, (190, 204, 222), False, align="r", h=34 * U)
        out.append(Img(p.im, fade=0))
        top = int(84 * U)
    box, fit = (0, 0, c.W, c.H), s.get("fit", "cover")
    if s.get("panel"):
        fit = s.get("fit", "contain")
        pw = int(c.W * .30)
        vw = (c.W - pw) // 2 * 2
        room = c.H - top - int((200 if c.caps else 40) * U)
        vh = min(int(vw * info["h"] / info["w"]), room) // 2 * 2
        box = (0, top + (room - vh) // 2, vw, vh)
        items = [only(c, as_item(i, "text", "head"), "text head color", "panel") for i in (s["panel"] if isinstance(s["panel"], list) else [s["panel"]])]
        y = top + 30 * U
        for it, t in zip(items, c.times(len(items), .3, .6)):
            p, y0 = c.pen(), y
            y = p.text(vw + 50 * U, y, c.t(it.get("head"))[0], 34, pw - 80 * U, it.get("color", "accent"))
            y = p.text(vw + 50 * U, y, c.t(it.get("text"))[0], 28, pw - 80 * U, "text", False)
            p.box(vw + 26 * U, y0 + 4 * U, 7 * U, y - y0 - 10 * U, it.get("color", "accent"), r=3)
            y += 26 * U
            out.append(Img(p.im, t0=t))
        if y > c.H - (200 if c.caps else 30) * U:
            c.say("panel の文が長く、下にはみ出す")
    out.insert(0, Vid(path, box, cuts, fit, s.get("crop"), s.get("blur") or []))
    _zoom(c, info, box, s.get("crop"), fit, path.name)
    for lb in s.get("labels") or []:                    # at は画面の 0〜1、t0 / t1 は場面の秒
        only(c, lb, "at text color t0 t1", "labels")
        p, lx, ly, col = c.pen(), lb["at"][0] * c.W, lb["at"][1] * c.H, lb.get("color", "accent")
        hh = p.pill(lx, ly - 80 * U, c.t(lb["text"])[0], col, 28, "c")[1]
        p.rect(lx - 2 * U, ly - 80 * U + hh, 4 * U, 80 * U - hh, col)
        p.box(lx - 7 * U, ly - 7 * U, 14 * U, 14 * U, col, r=7)
        out.append(Img(p.im, t0=lb.get("t0", .3), t1=lb.get("t1")))
    y = top + int(24 * U)
    for pip in s.get("pips") or []:                     # w は画面の幅に対する割合、from は小窓の素材の開始秒
        only(c, pip, "src from label w", "pips")
        q = src(c.d, pip["src"])
        pi = probe(q)
        pw = int(c.W * pip.get("w", .27)) // 2 * 2
        ph = int(pw * pi["h"] / pi["w"]) // 2 * 2
        px, a = c.W - pw - int(24 * U), float(pip.get("from", 0))
        out.append(Vid(q, (px, y, pw, ph), [(a, min(pi["sec"], a + c.dur), 1.0)]))
        p = c.pen()
        p.box(px - 3, y - 3, pw + 6, ph + 6, None, "accent", 4, 4)
        if pip.get("label"):
            p.rect(px, y + ph, pw, 40 * U, BAND, 235)
            p.text(px + 10 * U, y + ph + 6 * U, c.t(pip["label"])[0], 23, pw - 20 * U, WHITE, h=30 * U)
        out.append(Img(p.im, fade=0))
        y += ph + int(62 * U)
    left = c.W * (1 - max([q.get("w", .27) for q in s["pips"]])) - 24 * U if s.get("pips") else box[0] + box[2]
    return out + _badges(c, cuts, left - 24 * U, max(top, box[1]) + 20 * U)


def split(c):
    """左右 2 画面（縦の動画では上下）。result は結末の札、result_t はそれを出す秒"""
    U, s, port, bar = c.U, c.s, c.H > c.W, int(64 * c.U)
    top, low = int((180 if s.get("title") else 0) * U), int((190 if c.caps else 0) * U)
    out = header(c)
    for i, side in enumerate((s.get("left"), s.get("right"))):
        if not side:
            raise VfError(f"場面 {s['id']}: left と right が要る")
        only(c, side, "src cuts label color crop fit result result_t", "left / right")
        path = src(c.d, side["src"])
        info = probe(path)
        cuts = cuts_of(side.get("cuts"), info, c.realtime, s["id"])
        if port:
            h = (c.H - top - low) // 2
            x, y, w = 0, top + i * h, c.W
        else:
            w = c.W // 2 - int(3 * U)
            x, y, h = i * (c.W - w), top, c.H - top - low
        w, h = w // 2 * 2, (h - bar) // 2 * 2
        out.insert(i, Vid(path, (x, y + bar, w, h), cuts, side.get("fit", "cover"), side.get("crop")))
        _zoom(c, info, (x, y, w, h), side.get("crop"), side.get("fit", "cover"), path.name)
        p, col = c.pen(), side.get("color", ("warn", "accent")[i])
        p.rect(x, y, w, bar, col)
        p.text(x + 20 * U, y + 11 * U, c.both(side.get("label")), 34, w - 40 * U, ink(p.col(col)), h=44 * U)
        out.append(Img(p.im, fade=0))
        if side.get("result"):
            p = c.pen()
            p.pill(x + w / 2, y + bar + h - 90 * U, c.t(side["result"])[0], col, 36, "c", 24)
            out.append(Img(p.im, t0=float(side.get("result_t", c.dur * .5))))
        out += _badges(c, cuts, x + w - 20 * U, y + bar + 16 * U)
    return out


def custom(c):
    """型で足りない画。script に layers(c) を書き、Img / Vid のリストを返す。"""
    p = src(c.d, c.s["script"])
    sp = importlib.util.spec_from_file_location("vf_custom_" + p.stem, p)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return header(c) + m.layers(c)


KINDS = {"title": title, "points": points, "cards": cards, "table": table, "compare": compare, "flow": flow,
         "image": image, "clip": clip, "split": split, "custom": custom}


def build(c):
    kind = c.s["type"]
    out = KINDS[kind](c)
    if kind not in ("title", "clip", "split", "custom"):
        out = header(c) + out + foot(c)
    return out + corner(c) + [caption(c, x) for x in c.caps if x["text"]]


def caption(c, cap):
    """下の字幕の帯。日英なら 2 段。"""
    p, U = c.pen(), c.U
    ja, en = c.t(cap["text"])
    w = c.W - (220 if c.W > c.H else 100) * U
    lines, f, px = p.fit(ja, 46, w, h=126 * U, low=.7)
    sub, sf, spx = p.fit(en, 28, w, h=40 * U, bold=False) if en else ([], None, 0)
    if len(lines) > 2:
        c.say(f"字幕が 3 行になる → {ja[:24]!r}（分ける）")
    bw = max([width(q, f) for q in lines] + [width(q, sf) for q in sub]) + 80 * U
    bh = len(lines) * px * 1.3 + len(sub) * spx * 1.35 + 28 * U
    y = c.H - 48 * U - bh
    p.box((c.W - bw) / 2, y, bw, bh, BAND, alpha=222)
    y += 12 * U
    for q in lines:
        p.d.text(((c.W - width(q, f)) / 2, y), q, font=f, fill=p.col(cap.get("color"), WHITE))
        y += px * 1.3
    for q in sub:
        p.d.text(((c.W - width(q, sf)) / 2, y), q, font=sf, fill=(196, 212, 232))
        y += spx * 1.35
    return Img(p.im, t0=cap["t0"], t1=cap["t1"], fade=.2)


def corner(c):
    """ロゴ（左下）と注記（右下）"""
    p, U = c.pen(), c.U
    logo, note = c.s.get("logo", c.d.get("logo")), c.s.get("note", c.d.get("note"))
    if logo:
        im = Image.open(src(c.d, logo)).convert("RGBA")
        k = min(64 * U / im.height, 220 * U / im.width)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
        p.im.paste(im, (int(24 * U), int(c.H - im.height - 20 * U)), im)
    if note:
        lines, f, _ = p.fit(c.both(note), 22, c.W * .8, h=28 * U, bold=False)
        dark = c.th["bg"][0] < 128 or (c.s["type"] == "clip" and not c.s.get("panel"))
        p.d.text((c.W - 22 * U, c.H - 12 * U), lines[0], font=f, anchor="rs", fill=(232, 238, 245) if dark else (70, 82, 98),
                 stroke_width=max(1, round(1.2 * U)) if c.s["type"] == "clip" else 0, stroke_fill=(0, 0, 0, 170) if dark else (255, 255, 255, 170))
    return [Img(p.im, fade=0)] if logo or note else []
