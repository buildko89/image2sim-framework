from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
REPO = HOME.parent


class AfError(Exception):
    """利用者に直してもらう誤り。長い追跡は出さない。"""


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return str(path)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def forbidden_words() -> tuple[Path | None, list[str]]:
    """公開してはいけない語の一覧。リポジトリには入れず、手元のファイルを読む。"""
    places = [os.environ.get("AF_FORBIDDEN_WORDS"), REPO / "input/aircraft/forbidden_words.txt",
              REPO.parent / "devai_aircraft/QA/forbidden_words.txt"]
    for p in places:
        if p and Path(p).is_file():
            lines = Path(p).read_text(encoding="utf-8").splitlines()
            return Path(p), [w.strip() for w in lines if w.strip() and not w.startswith("#")]
    return None, []


def find_blender() -> str | None:
    saved = Path.home() / ".config/hakoniwa/blender_bin"
    places = [os.environ.get("BLENDER"), saved.read_text(encoding="utf-8").strip() if saved.is_file() else None,
              r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe", shutil.which("blender"),
              *sorted(map(str, Path("/usr/local/bin").glob("blender-5*/blender")), reverse=True)]
    return next((str(p) for p in places if p and Path(p).is_file()), None)


def find_godot() -> str | None:
    """Godot 4 の mono 版。Windows は、出力を受け取れる _console.exe を優先する。"""
    places = [os.environ.get("GODOT_BIN")]
    saved = Path.home() / ".config/hakoniwa/godot_bin"
    if saved.is_file():
        places.append(saved.read_text(encoding="utf-8").strip())
    places += sorted(map(str, Path("/usr/local/bin").glob("Godot_v4*mono*/Godot_v4*mono*.x86_64")), reverse=True)
    for name in ("godot", "godot4"):
        places.append(shutil.which(name))
    for p in places:
        if p and Path(p).is_file():
            console = Path(p).with_name(Path(p).stem + "_console.exe")
            return str(console if console.is_file() else p)
    return None


def _env() -> dict[str, str]:
    """Godot の mono 版は dotnet を使う。ログインしない端末（ssh など）で PATH に無いときは、標準の置き場所を足す。"""
    env = dict(os.environ)
    home = Path.home() / ".dotnet"
    if not shutil.which("dotnet") and (home / "dotnet").is_file():
        env["DOTNET_ROOT"] = str(home)
        env["PATH"] = f"{home}{os.pathsep}{env.get('PATH', '')}"
    return env


def run(cmd: list[str], cwd: Path | None = None, timeout: int = 300) -> tuple[int, str]:
    try:
        env = _env()
        exe = shutil.which(cmd[0], path=env.get("PATH")) or cmd[0]
        r = subprocess.run([exe, *cmd[1:]], cwd=cwd, timeout=timeout, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except FileNotFoundError:
        return 127, f"{cmd[0]} が見つからない"
    except subprocess.TimeoutExpired as e:
        return 124, (e.stdout or b"").decode("utf-8", "replace") + f"\n{timeout} 秒で終わらないので止めた"
    return r.returncode, r.stdout.decode("utf-8", "replace")
