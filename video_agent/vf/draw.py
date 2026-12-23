"""文字と図形。大きさは「短い辺 1080」を基準にした単位で書き、実際の画素へは U で直す。"""
import math
import re
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

from .util import VfError

THEMES = {
    "dark": dict(bg=(14, 20, 30), panel=(28, 38, 54), text=(240, 244, 248), muted=(160, 174, 190), line=(58, 74, 96),
                 head=(36, 50, 72), accent=(112, 160, 255), good=(88, 214, 141), warn=(245, 176, 65), bad=(255, 107, 107)),
    "light": dict(bg=(244, 247, 251), panel=(255, 255, 255), text=(18, 28, 44), muted=(88, 100, 118), line=(204, 213, 224),
                  head=(224, 233, 246), accent=(28, 98, 214), good=(22, 135, 78), warn=(176, 104, 0), bad=(200, 40, 40)),
}
FONTS = {
    True: ["C:/Windows/Fonts/YuGothB.ttc", "C:/Windows/Fonts/meiryob.ttc",
           "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf"],
    False: ["C:/Windows/Fonts/YuGothM.ttc", "C:/Windows/Fonts/meiryo.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf"],
}
EMOJI = ["C:/Windows/Fonts/seguiemj.ttf", "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"]
BITMAP_PX = 109  # Noto Color Emoji は絵の入った固定の大きさ。この大きさで描いてから縮める
NO_HEAD = "）)」』】、。，．・ー〜～！？!?：:;%％々ぁぃぅぇぉっゃゅょァィゥェォッャュョ"
NO_TAIL = "（(「『【"
_cache = {}


def font(px, bold=True, emoji=False):
    k = (int(px), bold, emoji)
    if k not in _cache:
        p = next((f for f in (EMOJI if emoji else FONTS[bold]) if Path(f).exists()), None)
        if not p:
            raise VfError("絵文字のフォントがない（icon を消す）" if emoji else "日本語フォントがない（Linux: apt install fonts-noto-cjk）")
        try:
            _cache[k] = ImageFont.truetype(p, int(px))
        except OSError:                                    # 大きさが固定の絵文字フォント
            _cache[k] = ImageFont.truetype(p, BITMAP_PX)
    return _cache[k]


def ja_en(v, lang=("ja",)):
    """文字列か {ja, en} → (主の文, 副の文)"""
    if v is None:
        return "", ""
    if not isinstance(v, dict):
        return str(v), ""
    ja, en = str(v.get("ja", "")), str(v.get("en", ""))
    if list(lang) == ["en"]:
        return en or ja, ""
    return (ja or en), (en if "en" in lang and ja else "")


_m = ImageDraw.Draw(Image.new("RGB", (8, 8)))


def width(s, f):
    return _m.textlength(s, font=f)


def _wrap(s, f, w):
    out = []
    for para in str(s).split("\n"):
        cur = ""
        for tok in re.findall(r"[A-Za-z0-9.\-_/%×+,°]+|.", para):
            if cur and width(cur + tok, f) > w and tok not in NO_HEAD:
                tail = ""
                while cur and cur[-1] in NO_TAIL:
                    tail, cur = cur[-1] + tail, cur[:-1]
                out.append(cur.rstrip())
                cur = tail + tok.lstrip()
            else:
                cur += tok
        out.append(cur)
    return out


def wrap(s, f, w):
    """幅で折り返す。英数字の並びは切らず、行頭・行末の禁則を守る。最後の行に 1〜2 文字だけ残さない。"""
    out = _wrap(s, f, w)
    if len(out) == 2 and "\n" not in str(s) and len(out[1]) <= 2 and w > f.size * 6:
        alt = _wrap(s, f, w * 0.75)
        return alt if len(alt) == 2 else out
    return out


def ink(rgb):
    """塗りの上に載せる文字の色"""
    return (12, 18, 28) if .299 * rgb[0] + .587 * rgb[1] + .114 * rgb[2] > 140 else (255, 255, 255)


class Pen:
    """1 枚の透明な絵。warn には、はみ出しなどの気付きを貯める。"""

    def __init__(self, W, H, th, warn, where=""):
        self.W, self.H, self.th, self.warn, self.where = W, H, th, warn, where
        self.U = min(W, H) / 1080
        self.im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def col(self, c, default="text"):
        c = c if c is not None else default
        if not isinstance(c, str):
            return tuple(c)
        if c in self.th:
            return self.th[c]
        try:
            return ImageColor.getrgb(c)[:3]
        except ValueError:
            raise VfError(f"{self.where}: 色 '{c}' が分からない（accent / good / warn / bad / muted か '#rrggbb'）")

    def fit(self, s, size, w, h=None, bold=True, low=0.62, gap=0.32):
        """箱に入るまで字を小さくする。下限でも入らなければ気付きに書く。"""
        px = size * self.U
        while True:
            f = font(px, bold)
            lines = wrap(s, f, w)
            hh = len(lines) * px * (1 + gap)
            if (h is None or hh <= h + px * gap) and all(width(x, f) <= w + 2 for x in lines):
                return lines, f, px
            if px <= size * self.U * low:
                self.warn.append(f"{self.where}: 文字が箱に入りきらない → {str(s)[:28]!r}（短くする）")
                return lines, f, px
            px *= 0.95

    def text(self, x, y, s, size, w, color="text", bold=True, h=None, align="l", gap=0.32):
        """(x, y) から書いて、次の y を返す"""
        if not s:
            return y
        lines, f, px = self.fit(s, size, w, h, bold, gap=gap)
        for ln in lines:
            dx = {"l": 0, "c": (w - width(ln, f)) / 2, "r": w - width(ln, f)}[align]
            self.d.text((x + dx, y), ln, font=f, fill=self.col(color))
            y += px * (1 + gap)
        return y

    def height(self, s, size, w, bold=True, gap=0.32):
        px = size * self.U
        return len(wrap(s, font(px, bold), w)) * px * (1 + gap) if s else 0

    def rect(self, x, y, w, h, fill, alpha=255):
        self.d.rectangle((x, y, x + w, y + h), fill=(*self.col(fill), alpha))

    def box(self, x, y, w, h, fill="panel", edge=None, r=16, line=3, alpha=255):
        c = None if fill is None else (*self.col(fill), alpha)
        self.d.rounded_rectangle((x, y, x + w, y + h), r * self.U, fill=c,
                                 outline=self.col(edge) if edge else None, width=max(1, round(line * self.U)))

    def emoji(self, cx, y, s, size):
        px = size * self.U
        f = font(px, emoji=True)
        if f.size == round(px):
            self.d.text((cx - width(s, f) / 2, y), s, font=f, embedded_color=True)
            return
        w, h = round(width(s, f)) + 8, round(f.size * 1.3)  # 大きく描いて縮め、貼る
        t = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(t).text((4, 0), s, font=f, embedded_color=True)
        k = px / f.size
        t = t.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
        self.im.alpha_composite(t, (round(cx - t.width / 2), round(y)))

    def arrow(self, x0, y0, x1, y1, color="muted", w=6):
        c, a, k = self.col(color), math.atan2(y1 - y0, x1 - x0), 20 * self.U
        bx, by = x1 - k * math.cos(a), y1 - k * math.sin(a)
        self.d.line([x0, y0, bx, by], fill=c, width=max(2, round(w * self.U)))
        self.d.polygon([(x1, y1), (bx - k * .62 * math.sin(a), by + k * .62 * math.cos(a)),
                        (bx + k * .62 * math.sin(a), by - k * .62 * math.cos(a))], fill=c)

    def pill(self, x, y, s, color="accent", size=28, anchor="l", pad=16):
        """塗りの札。anchor: l = x が左端 / c = 中央 / r = 右端。幅と高さを返す"""
        f = font(size * self.U)
        w, h = width(s, f) + 2 * pad * self.U, size * self.U * 1.6
        x = x - w if anchor == "r" else (x - w / 2 if anchor == "c" else x)
        c = self.col(color)
        self.d.rounded_rectangle((x, y, x + w, y + h), h * .25, fill=(*c, 240))
        self.d.text((x + pad * self.U, y + h * .14), s, font=f, fill=ink(c))
        return w, h


def picture(path, blur=(), crop=None, marks=(), th=None):
    """写真を読む。blur / marks は [x0, y0, x1, y1]（元の画に対する 0〜1）のリスト、crop は 1 つ。"""
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
    w, h = im.size

    def px(b):
        return int(b[0] * w), int(b[1] * h), int(b[2] * w), int(b[3] * h)
    for b in blur or ():
        part = im.crop(px(b))
        k = max(1, max(part.size) // 8)          # 粗く縮めてからぼかす（元の文字を読み取れないように）
        part = part.resize((max(1, part.width // k), max(1, part.height // k))).resize(part.size, Image.NEAREST)
        im.paste(part.filter(ImageFilter.GaussianBlur(k / 2)), px(b)[:2])
    for b in marks or ():
        ImageDraw.Draw(im).rectangle(px(b), outline=(th or THEMES["dark"])["good"], width=max(w // 200, 5))
    return im.crop(px(crop)) if crop else im
