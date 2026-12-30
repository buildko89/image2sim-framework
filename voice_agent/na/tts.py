"""VOICEVOX で 1 文を声にする。読み（かな）も返すので、聴かなくても読み間違いを調べられる。"""
import hashlib
import json
import re
import urllib.parse
from pathlib import Path

import yaml
from vf import voice
from vf.util import VfError

HOME = Path(__file__).resolve().parent.parent
KEYS = {"speaker", "speed", "pitch", "intonation"}


def readings(extra=None):
    d = yaml.safe_load((HOME / "readings.yaml").read_text(encoding="utf-8")) or {}
    d.update(extra or {})
    return {str(k): str(v) for k, v in d.items()}


def spoken(text, table):
    """表記を読みに置き換える。長い語を先に見る。英字の語は、別の英単語の一部なら置き換えない（AI と AIR）"""
    text = re.sub(r"\s*\n\s*", "、", str(text).strip())
    # 数字・日本語のまわりの空白は、声では間になって途切れるので詰める（英単語どうしの間だけ残す）
    tight = lambda x: re.sub(r"(?<![A-Za-z])[ 　]+|[ 　]+(?![A-Za-z])", "", x)          # noqa: E731
    keys = sorted((k for k in table if k), key=len, reverse=True)
    if not keys:
        return tight(text)
    one = [(r"(?<![A-Za-z])" if re.match(r"[A-Za-z]", k) else "") + re.escape(k) + (r"(?![A-Za-z])" if re.search(r"[A-Za-z]$", k) else "") for k in keys]
    return tight(re.sub("|".join(one), lambda m: table[m.group(0)], text))


def leftover(text):
    """読みが決まっていない英字の並び（1 文字ずつ読まれることが多い）"""
    return sorted(set(re.findall(r"[A-Za-z][A-Za-z0-9.\-]*", text)))


def _call(path, body=None):
    return json.loads(voice._get(path, b"" if body is None else body))


def synth(text, cfg, cache, kana=None):
    """(wav, 秒, 読み) を返す。同じ文・同じ声なら作り直さない。kana を渡すと、その読みとアクセントで話す"""
    cfg = {"speaker": voice.DEFAULT, **{k: v for k, v in cfg.items() if k in KEYS}}
    key = hashlib.sha1(json.dumps([text, kana, cfg], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    cache = Path(cache)
    wav, meta = cache / f"{key}.wav", cache / f"{key}.txt"
    if not (wav.exists() and meta.exists()):
        voice.start()
        sid = find(cfg["speaker"])[2]
        q = _call(f"/audio_query?speaker={sid}&text={urllib.parse.quote(text)}")
        if kana:
            try:
                q["accent_phrases"] = _call(f"/accent_phrases?speaker={sid}&is_kana=true&text={urllib.parse.quote(kana)}")
            except OSError as e:
                raise VfError(f"kana の書き方の誤り: {kana!r}（アクセントの後に ' 、区切りに / 。例 ラ'イダーデ/トメマ'_ス）: {e}")
        q["speedScale"], q["pitchScale"], q["intonationScale"] = (float(cfg.get(k, v)) for k, v in (("speed", 1), ("pitch", 0), ("intonation", 1)))
        q["outputSamplingRate"], q["outputStereo"] = 48000, False
        data = voice._get(f"/synthesis?speaker={sid}", json.dumps(q).encode(), timeout=300)
        cache.mkdir(parents=True, exist_ok=True)
        wav.write_bytes(data)
        meta.write_text(kana or q["kana"], encoding="utf-8")
    return wav, voice.seconds(wav), meta.read_text(encoding="utf-8")


def find(name):
    """(話者, スタイル, 番号, uuid)。名前に / が入る話者もいるので、名前全体の一致で探す"""
    name = str(name)
    al = voice.speakers()
    for n, st, i, u in al:
        if name == f"{n}/{st}":
            return n, st, i, u
    for n, st, i, u in al:                             # スタイルを書かなければ、その話者の先頭（ふつう）
        if name == n:
            return n, st, i, u
    raise VfError(f"話者 '{name}' がない。na voices で一覧を見る（書き方: 名前/スタイル）")


def policy(name):
    """話者の利用条件（VOICEVOX に入っている文）。{credit, company: 企業は事前確認が要るか, text}"""
    voice.start()
    who, _st, _i, uuid = find(name)
    text = _call_get(f"/speaker_info?speaker_uuid={uuid}")["policy"]
    m = re.search(r"「(VOICEVOX[:：][^」]+)」", text)
    return {"credit": m.group(1) if m else f"VOICEVOX:{who}", "company": "事前確認" in text or "事前に" in text, "text": text.strip()}


def _call_get(path):
    return json.loads(voice._get(path))
