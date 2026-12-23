"""ナレーション（VOICEVOX）。エンジンが動いていなければ自分で起動し、終わったら自分で起動した分だけ止める。"""
import hashlib
import json
import os
import subprocess
import time
import urllib.parse
import urllib.request
import wave
from pathlib import Path

from .util import VfError

URL = os.environ.get("VOICEVOX_URL", "http://127.0.0.1:50021")
DEFAULT = "四国めたん/ノーマル"
_proc = None


def _get(path, data=None, timeout=120):
    req = urllib.request.Request(URL + path, data=data, method="GET" if data is None else "POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def alive():
    try:
        _get("/version", timeout=2)
        return True
    except OSError:
        return False


def engine_path():
    c = [os.environ.get("VOICEVOX_ENGINE", ""),
         str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/VOICEVOX/vv-engine/run.exe"),
         str(Path.home() / ".voicevox/VOICEVOX/vv-engine/run")]
    return next((p for p in c if p and Path(p).exists()), None)


def start():
    global _proc
    if alive():
        return
    exe = engine_path()
    if not exe:
        raise VfError("VOICEVOX がない。入れるか、台本の narration を消して字幕だけにする")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    _proc = subprocess.Popen([exe], cwd=str(Path(exe).parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=flags)
    for _ in range(90):
        if alive():
            return
        if _proc.poll() is not None:
            break
        time.sleep(1)
    stop()
    raise VfError("VOICEVOX のエンジンが起動しない（VOICEVOX を手で起動してからやり直す）")


def stop():
    global _proc
    if _proc and _proc.poll() is None:
        if os.name == "nt":      # 子プロセスごと（自分が起動した PID だけ）
            subprocess.run(["taskkill", "/PID", str(_proc.pid), "/T", "/F"], capture_output=True)
        else:
            _proc.terminate()
    _proc = None


def speakers():
    return [(s["name"], st["name"], st["id"], s["speaker_uuid"]) for s in json.loads(_get("/speakers"))
            for st in s["styles"] if st.get("type", "talk") == "talk"]


def speaker_id(name):
    if isinstance(name, int):
        return name
    who, _, style = str(name).partition("/")
    all_ = speakers()
    for n, st, i, _u in all_:
        if n == who and st == (style or "ノーマル"):
            return i
    raise VfError(f"話者 '{name}' がない。vf voices で一覧を見る（書き方: 名前/スタイル）")


def seconds(path):
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def synth(text, cfg, cache):
    """1 文を wav にする（同じ文・同じ声なら作り直さない）。cfg: speaker / speed / pitch / intonation / dict"""
    for k, v in (cfg.get("dict") or {}).items():         # 読み間違いの直し（表記 → 読み）
        text = text.replace(k, v)
    key = hashlib.sha1(json.dumps([text, cfg], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    out = Path(cache) / f"{key}.wav"
    if out.exists():
        return out
    start()
    sid = speaker_id(cfg.get("speaker", DEFAULT))
    q = json.loads(_get(f"/audio_query?speaker={sid}&text={urllib.parse.quote(text)}", b""))
    q["speedScale"] = float(cfg.get("speed", 1.0))
    q["pitchScale"] = float(cfg.get("pitch", 0.0))
    q["intonationScale"] = float(cfg.get("intonation", 1.0))
    q["outputSamplingRate"], q["outputStereo"] = 48000, False
    data = _get(f"/synthesis?speaker={sid}", json.dumps(q).encode(), timeout=300)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return out


def credit(cfg):
    return "VOICEVOX:" + str(cfg.get("speaker", DEFAULT)).split("/")[0]
