"""試験（VOICEVOX が要る。約 1 分）:  bash na.sh と同じ環境で  python tests/run.py"""
import csv
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(HOME), str(HOME.parent / "video_agent")]
from vf import voice  # noqa: E402
from vf.util import VfError, probe  # noqa: E402

from na import cli, mix, script, tts  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
bad = 0


def ok(name, cond, note=""):
    global bad
    bad += not cond
    print(("OK   " if cond else "NG   ") + name, note)


def fails(f, word):
    try:
        f()
    except VfError as e:
        return word in str(e)
    return False


def run(*args):
    sys.argv = ["na", *map(str, args)]
    return cli.main()


def level(path, start, sec):
    """その区間の平均の大きさ（dB）"""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", str(start), "-t", str(sec), "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    return float(re.search(r"mean_volume: (-?[\d.]+) dB", r).group(1))


def ready(p):
    n = script.speak(script.load(p))
    return n, *script.schedule(n)


VIDEO = """title: 試験
name: demo
note: ※ 試験
forbid: [ひみつ]
scenes:
  - {id: a, type: title, title: はじめ, captions: [最初の字幕, 次の字幕]}
  - {id: b, type: clip, src: src.mp4, cuts: [{to: 4, speed: 2}, {from: 4, to: 10}], captions: [{text: 青くなる, at_src: 6}]}
  - {id: c, type: title, title: おわり}
"""


def main():
    table = tts.readings({"RezX": "レズエックス"})
    ok("読みの置き換え", tts.spoken("AI と LiDAR と AIR と RezX", table) == "エーアイとライダーとAIRとレズエックス")
    ok("空白で声が途切れない", tts.spoken("この AI は 12 メートル、Hello World", table) == "このエーアイは12メートル、Hello World")
    ok("読みの決まっていない英字", tts.leftover("エーアイ と AIR") == ["AIR"])
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=10", "-f", "lavfi", "-i", "sine=f=300:d=10",
                        "-pix_fmt", "yuv420p", "-shortest", str(t / "src.mp4")], check=True)
        (t / "video.yaml").write_text(VIDEO, encoding="utf-8")

        def put(body, name="narration.yaml"):
            (t / name).write_text(body, encoding="utf-8")
            return t / name
        ok("書き間違いを止める", fails(lambda: script.load(put("scenes: {a: [{sai: x}]}")), "sai"))
        ok("形の取り違えを止める", fails(lambda: script.load(put("video: src.mp4\nscenes: {a: [x]}")), "lines"))
        ok("動画にない場面を止める", fails(lambda: ready(put("scenes: {zz: [こんにちは]}")), "zz"))
        ok("ない話者を止める", fails(lambda: ready(put("voice: {speaker: いない人}\nscenes: {a: [こんにちは]}")), "いない人"))
        _n, _d, _t, ng, _w = ready(put("scenes: {b: [%s]}" % ("とても長い文なので、映像の中には入りきりません。" * 4)))
        ok("映像に入りきらない声は NG", any("入りきらない" in x for x in ng), ng)
        n, d, total, ng, _w = ready(put("scenes:\n  a: [これは絵の場面なので、声に合わせて場面のほうが長くなります。二つ目の文も続きます。, {say: 次の字幕に合わせます, cap: 2}]\n"
                                        "  b: [{say: 青です, at_src: 6}]\n  c: [{say: おわりです}]"))
        a, b = n["_plan"][0], n["_plan"][1]
        ok("絵の場面は声に合わせて延びる", a["dur"] >= n["_lines"]["a"][-1]["_t"] + n["_lines"]["a"][-1]["_sec"] + .4 and not ng, a["dur"])
        ok("字幕が声に合う", abs(a["caps"][1]["t0"] - n["_lines"]["a"][1]["_t"]) < .2)
        ok("映像の場面は延びない", b["dur"] == 8.0, b["dur"])
        ok("素材の時刻に合う（2 倍速の後の 6 秒 = 場面の 4 秒）", abs(n["_lines"]["b"][0]["_t"] - 4) < .01, n["_lines"]["b"][0]["_t"])
        ok("禁止語", script.forbidden(script.load(put("scenes: {a: [ひみつの話です]}")), d) != [])
        put("scenes:\n  a: [はじめの説明です。]\n  b: [{say: ここで青くなります。, at_src: 6}]\n  c: [おわりです。]")
        ok("video.yaml から作る", run("build", t, "--draft") == 0)
        out = t / "out/demo_voice_draft.mp4"
        ok("音がある・途中の動画が残らない", probe(out)["audio"] and not list((t / "out").glob("*picture*")), [f.name for f in (t / "out").iterdir()])
        rows = list(csv.reader(open(t / "out/demo_voice_draft_script.csv", encoding="utf-8-sig")))
        ok("読みの表", len(rows) == 4 and "オワリ" in rows[3][4].replace("'", ""), rows[3])
        put("video: src.mp4\nname: src\nlines: [{at: 1, say: 元の音がある動画です。}, {at: 5, say: 二つ目です。, until: 8}]", "f.yaml")
        ok("mp4 に付ける", run("build", t / "f.yaml") == 0)
        r = probe(t / "out/src.mp4")
        ok("長さと大きさは元のまま", abs(r["sec"] - 10) < .1 and (r["w"], r["h"]) == (1280, 720), r)
        lu, (every, peak) = mix.loudness(t / "build/voice_src.wav")[0], mix.loudness(t / "out/src.mp4")
        ok("音の大きさ（声だけ・全体・最大）", -17.5 <= lu <= -14.5 and every < -13 and peak < -.5, (lu, every, peak))
        talk, rest = level(t / "out/src.mp4", 1.3, 1.2), level(t / "out/src.mp4", 8.6, 1.2)
        ok("元の音は、声のない所に残る", rest > -40 and talk > rest, (talk, rest))
        put("video: src.mp4\nlines: [{at: 1, say: とても長い文を短い時間に入れようとしています。, until: 2}]", "g.yaml")
        ok("until を過ぎたら作らない", run("build", t / "g.yaml") == 2)
    with tempfile.TemporaryDirectory() as t:            # 別の文の声が、違う所に漏れない（冒頭に最後の文が重なったことがある）
        import wave

        import numpy as np
        t, rs = Path(t), []
        for k in range(40):
            v = (8000 * np.sin(2 * np.pi * (300 + 10 * k) * np.arange(24000) / 48000)).astype("<i2")
            with wave.open(str(t / f"{k}.wav"), "wb") as w:
                w.setparams((1, 2, 48000, 0, "NONE", ""))
                w.writeframes(v.tobytes())
            rs.append({"_wav": t / f"{k}.wav", "_abs": 2.0 + k})
        with wave.open(str(mix.track(rs, 45, t / "all.wav"))) as w:
            y = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2)[:, 0] / 32768
        gap = max([abs(y[:int(1.95 * 48000)]).max()] + [abs(y[int((2.6 + k) * 48000):int((2.95 + k) * 48000)]).max() for k in range(40)])
        tone = [round(np.abs(np.fft.rfft(y[int((2 + k) * 48000):][:24000])).argmax() * 2) for k in range(40)]
        ok("声が別の所に漏れない・順番どおり", gap < .001 and tone == [300 + 10 * k for k in range(40)], gap)
    ok("会社で要確認の声を見分ける", tts.policy("No.7")["company"] and not tts.policy("四国めたん")["company"])
    ok("名前に / が入る話者", tts.policy("小夜/SAYO")["credit"] == "VOICEVOX:小夜/SAYO")


voice.start()
keep, voice.stop = voice.stop, lambda: None          # 途中の na のたびにエンジンを止めない
try:
    main()
finally:
    keep()
print("全部 OK" if not bad else f"NG {bad} 件")
sys.exit(bool(bad))
