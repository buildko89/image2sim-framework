"""見比べるための画像。render だけの sheet.png と、写真を並べた compare.png（写真を含むので input/ の下に置く）。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

VIEWS = {"iso": "斜め", "front": "前", "right": "右", "top": "上", "back": "後", "left": "左", "bottom": "下"}
FONTS = ("C:/Windows/Fonts/meiryo.ttc", "C:/Windows/Fonts/YuGothM.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")


def _font(size: int):
    for f in FONTS:
        if Path(f).is_file():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def _panel(img: Image.Image, label: str, size: int) -> Image.Image:
    img = ImageOps.exif_transpose(img).convert("RGB")
    img = ImageOps.contain(img, (size, size))
    out = Image.new("RGB", (size, size), (60, 60, 64))
    out.paste(img, ((size - img.width) // 2, (size - img.height) // 2))
    ImageDraw.Draw(out).text((10, 6), label, fill=(255, 225, 120), font=_font(22))
    return out


def _brighten(img: Image.Image) -> Image.Image:
    # 生成器の絵は暗いので、色合いを変えずに明るさを広げる（色の最終確認は godot.png で行う）
    return ImageOps.autocontrast(img.convert("RGB"), cutoff=0.2, preserve_tone=True)


def render_sheet(renders: Path, out: Path, extra: dict[str, Path] | None = None, size: int = 480) -> Path:
    panels = []
    for view, label in VIEWS.items():
        f = renders / f"{view}.png"
        if f.is_file():
            with Image.open(f) as im:
                panels.append(_panel(_brighten(im), label, size))
    for label, f in (extra or {}).items():
        if f.is_file():
            with Image.open(f) as im:
                panels.append(_panel(im, label, size))
    cols = 4
    rows = -(-len(panels) // cols)
    sheet = Image.new("RGB", (cols * size, rows * size), (30, 30, 32))
    for i, p in enumerate(panels):
        sheet.paste(p, (i % cols * size, i // cols * size))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def compare_sheet(renders: Path, photos: list[tuple[str, Path]], out: Path, size: int = 620) -> Path | None:
    rows = []
    for view, photo in photos:
        f = renders / f"{view}.png"
        if not (f.is_file() and photo.is_file()):
            continue
        with Image.open(photo) as a, Image.open(f) as b:
            row = Image.new("RGB", (2 * size, size))
            row.paste(_panel(a, f"資料（{VIEWS[view]}）", size), (0, 0))
            row.paste(_panel(_brighten(b), f"モデル（{VIEWS[view]}）", size), (size, 0))
            rows.append(row)
    if not rows:
        return None
    sheet = Image.new("RGB", (2 * size, size * len(rows)))
    for i, r in enumerate(rows):
        sheet.paste(r, (0, i * size))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out
