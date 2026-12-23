"""試験（約 10 秒）: python -m で動かす →  vf.sh の代わりに  PYTHONPATH=. .venv/Scripts/python tests/run.py"""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image  # noqa: E402

from vf import draw, media, render, scenes, spec  # noqa: E402
from vf.util import VfError, probe  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
bad = 0


def ok(name, cond, note=""):
    global bad
    bad += not cond
    print(("OK   " if cond else "NG   ") + name, note)


def make(root, body, name="v"):
    p = root / name
    p.mkdir(exist_ok=True)
    (p / "video.yaml").write_text(body, encoding="utf-8")
    return p


def fails(f, word):
    try:
        f()
    except VfError as e:
        return word in str(e)
    return False


with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    f = draw.font(40)
    ls = draw.wrap("これは折り返しの試験です。行の頭に句読点や閉じ括弧（こういうもの）が来ないこと。", f, 400)
    ok("禁則: 行頭に句読点が来ない", all(x[0] not in draw.NO_HEAD for x in ls))
    ok("素材の時刻 → 場面の時刻", scenes.at_src([(0, 4, 1), (4, 12, 4)], 8) == 5.0 and scenes.length([(0, 4, 1), (4, 12, 4)]) == 6)
    ok("書き間違いを止める", fails(lambda: spec.load(make(t, "title: x\nscenes: [{type: points, itms: [a]}]")), "itms"))
    ok("禁止語", len(spec.forbidden(spec.load(make(t, "title: Acme\nforbid: [ACME]\nscenes: [{type: title, title: a}]")))) == 1)
    # 色・早送り・切り取り: 前半が赤、後半が青の映像を作って確かめる
    src = t / "src.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=0xC83232:s=1920x1080:r=30:d=4", "-f", "lavfi", "-i", "color=0x3250C8:s=1920x1080:r=30:d=4",
                    "-filter_complex", "[0][1]concat=n=2:v=1,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=colorspace=bt709", str(src)], check=True)
    Image.new("RGB", (1920, 1080), (200, 50, 50)).save(t / "red.png")
    p = make(t, f"title: x\nscenes:\n  - {{type: clip, id: c, src: '{src.as_posix()}', cuts: [{{from: 2, to: 4}}, {{from: 4, to: 8, speed: 2}}]}}\n"
                f"  - {{type: image, id: i, images: [{{src: '{(t / 'red.png').as_posix()}', fit: cover}}], sec: 2}}\n", "w")
    d = spec.load(p)
    r = render.build(d, log=lambda *_: None)
    near = lambda a, b: max(abs(x - y) for x, y in zip(a, b)) <= 6      # noqa: E731
    px = lambda s: render.frame(r["file"], s).getpixel((960, 540))      # noqa: E731
    ok("長さ（切り取り＋2 倍速＋静止画）", abs(probe(r["file"])["sec"] - 6) < .05, probe(r["file"])["sec"])
    ok("映像の色が変わらない", near(px(1), (200, 50, 50)) and near(px(3), (50, 80, 200)), f"{px(1)} {px(3)}")
    ok("画像の色が変わらない", near(px(5), (200, 50, 50)), px(5))
    ng, warn = media.check(d, r)
    ok("検査に NG がない", not ng, ng)
    r2 = []
    render.build(spec.load(p), log=r2.append)
    ok("変わらない場面は作り直さない", all("前のまま" in x for x in r2))
    d = spec.load(p)
    pl, _ = render.plan(d, p / "build", realtime=True)
    ok("実速度版は早送りしない", pl[0]["dur"] == 6.0, pl[0]["dur"])
    ok("範囲の誤りを止める", fails(lambda: scenes.cuts_of([{"from": 2, "to": 99}], probe(src), False), "合わない"))
    # カクつき: 動いている映像の 3 コマに 1 コマを前のコマで置き換える
    for name, vf in (("滑らか", "null"), ("カクつき", "select='mod(n,3)',setpts=N/20/TB,fps=30")):
        q = t / f"{len(name)}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3", "-vf", vf + ",format=yuv420p", "-crf", "12", str(q)], check=True)
        ju = media.motion(q)[1]
        ok(f"カクつきの見分け（{name}）", (ju > .05) == (name == "カクつき"), f"{ju:.0%}")
    a, b = t / "3.mp4", r["file"]
    j = render.join([a, b], t / "j.mp4")
    ok("つなぐ", abs(probe(j)["sec"] - 9) < .1, probe(j)["sec"])
print("全部 OK" if not bad else f"NG {bad} 件")
sys.exit(bool(bad))
