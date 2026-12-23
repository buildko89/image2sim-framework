"""ffmpeg の呼び出しと、素材の長さなどを調べる小さな関数。"""
import json
import os
import shutil
import subprocess
from pathlib import Path


class VfError(Exception):
    """利用者（エージェント）が直せる誤り。1 行で原因と直し方を書く。"""


def tool(name):
    p = shutil.which(name)
    if not p:
        raise VfError(f"{name} が見つからない。PATH に入れること（Windows: scoop install ffmpeg）")
    return p


def real_tool(name):
    """中継プログラム（scoop の shims など）の先にある本体。止める合図（q）を直接届けたいときに使う"""
    p = Path(tool(name))
    shim = p.with_suffix(".shim")
    if shim.exists():
        for line in shim.read_text(encoding="utf-8", errors="replace").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "path" and Path(v.strip().strip('"')).exists():
                return v.strip().strip('"')
    return str(p)


def run(cmd, cwd=None, what="ffmpeg"):
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise VfError(f"{what} が失敗した:\n{(r.stderr or r.stdout)[-2500:]}")
    return r


def ffmpeg(args, cwd=None, what="ffmpeg"):
    return run([tool("ffmpeg"), "-hide_banner", "-nostdin", "-y", *args], cwd, what)


_graph = []


def graph_file(path):
    """フィルタを書いたファイルを渡す引数。ffmpeg 7 からは -/filter_complex、6 以前（Ubuntu 24.04 の 6.1 など）は -filter_complex_script"""
    if not _graph:
        r = subprocess.run([tool("ffmpeg"), "-hide_banner", "-version"], capture_output=True, text=True, errors="replace")
        v = r.stdout.split()[2] if r.stdout.count(" ") > 2 else "7"
        major = int("".join(ch for ch in v.split(".")[0] if ch.isdigit()) or 7)  # git 版（N-xxxx）は新しい扱い
        _graph.append("-/filter_complex" if major >= 7 or v.startswith("N") else "-filter_complex_script")
    return [_graph[0], path]


def probe(path):
    r = run([tool("ffprobe"), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], what=f"ffprobe {path}")
    j = json.loads(r.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    out = {"sec": float(j["format"].get("duration") or 0.0), "audio": a is not None}
    if v:
        n, d = (v.get("avg_frame_rate") or "0/1").split("/")
        w, h = v["width"], v["height"]
        rot = next((abs(int(x.get("rotation", 0))) for x in v.get("side_data_list", []) if "rotation" in x), 0)
        if rot in (90, 270):
            w, h = h, w
        out.update(w=w, h=h, fps=float(n) / float(d) if float(d) else 0.0, codec=v["codec_name"],
                   pix_fmt=v.get("pix_fmt"), range=v.get("color_range"))
    return out


def stamp(path):
    s = os.stat(path)
    return f"{Path(path).resolve()}|{s.st_size}|{s.st_mtime_ns}"


def clock(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"
