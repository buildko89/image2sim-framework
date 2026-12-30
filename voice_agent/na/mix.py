"""声を 1 本にまとめ、動画に重ねる。映像は作り直さず、そのまま写す。"""
import re
import subprocess
import wave

import numpy as np
from vf.util import VfError, ffmpeg, probe, tool

SR = 48000
TARGET = -16.0       # LUFS


def loudness(path):
    """(全体の大きさ LUFS, 最大 dBTP)"""
    r = subprocess.run([tool("ffmpeg"), "-hide_banner", "-nostdin", "-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    i, p = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", r), re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", r)
    if not i or not p or "inf" in i[-1] + p[-1]:
        raise VfError(f"音の大きさを測れない（無音？）: {path}")
    return float(i[-1]), float(p[-1])


def track(rows, total, out, volume=1.0):
    """声だけの 1 本（wav）。全体を同じ量だけ上げ下げして、大きさをそろえる（場所によって音量が揺れない）"""
    out.parent.mkdir(parents=True, exist_ok=True)
    # ffmpeg の adelay＋apad で並べると、別の文の声が冒頭に漏れることがある（8.0.1 で確認）。自分で並べる
    line = np.zeros(round(total * SR), np.float32)
    for x in rows:
        with wave.open(str(x["_wav"])) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (SR, 1, 2):
                raise VfError(f"声の形式が違う: {x['_wav']}")
            v = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
        k = round(x["_abs"] * SR)
        v = v[:max(0, len(line) - k)]
        line[k:k + len(v)] += v
    raw = out.with_suffix(".raw.wav")
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(line, -1, 1) * 32767).astype("<i2").tobytes())
    gain = TARGET - loudness(raw)[0]
    ffmpeg(["-v", "error", "-i", raw, "-af", f"volume={gain:.2f}dB,volume={volume},alimiter=limit=0.8:level=false:attack=2:release=60", "-ac", 2, "-c:a", "pcm_s16le", out], what="声の大きさをそろえる")
    return out


def mux(video, voice, out, badge=None):
    """動画＋声。元の音があれば、声の間だけ下げて残す。badge = (png, 出す時刻) なら重ねて書き出し直す"""
    i = probe(video)
    a = "[1:a]anull[out]"
    if i["audio"]:
        a = (f"[1:a]asplit=2[v][k];[0:a]aresample={SR},aformat=channel_layouts=stereo[o];"
             "[o][k]sidechaincompress=threshold=0.02:ratio=8:attack=60:release=500[d];[v][d]amix=inputs=2:normalize=0:duration=longest,alimiter=limit=0.8:level=false[out]")
    args = ["-v", "error", "-i", video, "-i", voice]
    vid = ["-map", "0:v:0", "-c:v", "copy"]
    if badge:
        args += ["-i", badge[0]]
        a += f";[0:v][2:v]overlay=0:0:enable='gte(t,{badge[1]:.2f})',format=yuv420p[vid]"
        vid = ["-map", "[vid]", "-c:v", "libx264", "-preset", "medium", "-crf", 18]
    part = out.with_name(f".{out.stem}.part.mp4")
    ffmpeg([*args, "-filter_complex", a, *vid, "-map", "[out]", "-c:a", "aac", "-b:a", "192k", "-t", f"{i['sec']:.3f}", "-movflags", "+faststart", part], what="声を動画に重ねる")
    return part
