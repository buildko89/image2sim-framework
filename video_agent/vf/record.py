"""素材を録る。窓（Windows）・Web 画面（Chrome）・Godot（--write-movie）。"""
import base64
import ctypes
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from .util import VfError, ffmpeg, probe, real_tool

ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p"]


def windows():
    """見えている窓の [(hwnd, 題名)]"""
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        n = u.GetWindowTextLengthW(h)
        if n and u.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            found.append((h, b.value))
        return True
    u.EnumWindows(cb, 0)
    return found


def monitor_of(x, y):
    """画面上の点 → (DXGI のアダプタ番号, 出力番号, 左上の x, y, 幅, 高さ)。GPU が 2 つある PC では番号が分かれる"""
    import ctypes.wintypes as wt

    class Desc(ctypes.Structure):
        _fields_ = [("name", wt.WCHAR * 32), ("r", wt.RECT), ("on", wt.BOOL), ("rot", wt.UINT), ("mon", wt.HMONITOR)]
    P = ctypes.c_void_p

    def call(obj, i, *args):                           # COM の i 番目の関数を呼ぶ
        vt = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        f = ctypes.WINFUNCTYPE(ctypes.c_long, P, *[type(a) if isinstance(a, ctypes._SimpleCData) else P for a in args])(vt[i])
        return f(obj, *args)
    iid = (ctypes.c_ubyte * 16).from_buffer_copy(bytes.fromhex("78ae0a776ff2ba4da829253c83d1b387"))     # IDXGIFactory1
    fac = P()
    if ctypes.windll.dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(fac)) != 0:
        raise VfError("画面の情報（DXGI）が取れない")
    for a in range(8):
        ad = P()
        if call(fac, 12, wt.UINT(a), ctypes.byref(ad)) != 0:
            break
        for o in range(16):
            out = P()
            if call(ad, 7, wt.UINT(o), ctypes.byref(out)) != 0:
                break
            d = Desc()
            call(out, 7, ctypes.byref(d))
            call(out, 2)
            if d.r.left <= x < d.r.right and d.r.top <= y < d.r.bottom:
                return a, o, d.r.left, d.r.top, d.r.right - d.r.left, d.r.bottom - d.r.top
        call(ad, 2)
    raise VfError("窓がどの画面にもない")


def window(title, sec, out, fps=30, wait=0):
    """題名に title を含む窓の中身を録る。録っている間だけ窓を最前面にする（重なった窓が写らないように）。"""
    if os.name != "nt":
        raise VfError("窓の録画は Windows だけ（Linux は ffmpeg -f x11grab か、Godot なら vf record godot を使う）")
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    end = time.time() + wait
    while True:
        hit = [w for w in windows() if title.lower() in w[1].lower()]
        if hit or time.time() > end:
            break
        time.sleep(.5)
    if len(hit) != 1:
        names = "\n  ".join(w[1] for w in (hit or windows()))
        raise VfError(f"題名に '{title}' を含む窓が {len(hit)} 個。1 つに決まる題名を書く。候補:\n  {names}")
    h = hit[0][0]
    if u.IsIconic(h):
        raise VfError("窓が最小化されている。元の大きさに戻してから録る")
    u.SetWindowPos(h, -1, 0, 0, 0, 0, 0x13)

    def where():
        rc, p0 = wt.RECT(), wt.POINT(0, 0)
        if not (u.IsWindow(h) and u.IsWindowVisible(h)) or u.IsIconic(h):
            return None
        u.GetClientRect(h, ctypes.byref(rc))
        u.ClientToScreen(h, ctypes.byref(p0))
        return p0.x, p0.y, rc.right // 2 * 2, rc.bottom // 2 * 2
    try:
        # ★ 出たばかりの窓は、大きさや位置が変わることがある。1 秒動かなくなってから録る（最長 15 秒待つ）
        last, still, t_end = where(), time.time(), time.time() + 15
        while time.time() < t_end:
            time.sleep(.2)
            now = where()
            if now != last:
                last, still = now, time.time()
            elif time.time() - still >= 1.0:
                break
        if last is None:
            raise VfError("窓が閉じた・最小化された")
        r, pt = wt.RECT(), wt.POINT(0, 0)
        u.GetClientRect(h, ctypes.byref(r))
        u.ClientToScreen(h, ctypes.byref(pt))
        w, hh = r.right // 2 * 2, r.bottom // 2 * 2
        ad, idx, mx, my, mw, mh = monitor_of(pt.x + w // 2, pt.y + hh // 2)
        ox, oy = pt.x - mx, pt.y - my
        if ox < 0 or oy < 0 or ox + w > mw or oy + hh > mh:
            raise VfError("窓が画面からはみ出している。1 つの画面に全部入れてから録る")
        # gdigrab は Vulkan / DirectX の窓が真っ黒になるので、Desktop Duplication（ddagrab）で録る
        # ★ 録っている間、窓を見張る。窓が閉じた・動いた・最小化されたら止め、その時刻より後を捨てる
        #   （ddagrab は画面のその場所を録るので、窓が消えると後ろにある別の窓＝利用者の画面が写る）
        # 途中で止めても壊れない mkv に録り、最後に mp4 にする（mp4 は止め方によっては読めなくなる）
        raw = Path(out).with_name(Path(out).stem + "_rec.mkv")
        args = [real_tool("ffmpeg"), "-hide_banner", "-y", "-v", "error", "-init_hw_device", f"d3d11va=dx:{ad}",
                "-filter_hw_device", "dx", "-f", "lavfi", "-i",
                f"ddagrab=output_idx={idx}:framerate={fps}:draw_mouse=0:offset_x={ox}:offset_y={oy}:video_size={w}x{hh}",
                "-vf", "hwdownload,format=bgra,scale=out_color_matrix=bt709:out_range=tv", "-t", str(sec), *ENC, str(raw)]
        pr = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        t0, gone, length = time.time(), None, float(sec)
        while pr.poll() is None:
            time.sleep(.1)
            if where() != (pt.x, pt.y, w, hh):
                gone = time.time() - t0
                try:                                       # q で止める（最後まで書いてから終わる）
                    pr.stdin.write(b"q"); pr.stdin.flush()
                    pr.wait(10)
                except (OSError, subprocess.TimeoutExpired):   # 止まらなければ子のプロセスごと止める
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pr.pid)], capture_output=True)
                    pr.wait(10)
                break
        err = pr.communicate()[1].decode("utf-8", "replace")
        if gone is None and pr.returncode != 0:
            raw.unlink(missing_ok=True)
            raise VfError(f"窓の録画 が失敗した:\n{err[-2500:]}")
        if gone is not None:
            keep = max(0.0, gone - 0.5)                    # 閉じる直前の画も、念のため捨てる
            if keep < 1.0:
                raw.unlink(missing_ok=True)
                raise VfError("録り始めてすぐに窓が閉じた・動いた。窓を出したままにして録り直す")
            length = keep
            print(f"注意: 窓が {gone:.1f} 秒で閉じた（動いた）ので、{keep:.1f} 秒までにした。足りなければ、窓を長く出して録り直す")
        try:
            ffmpeg(["-v", "error", "-i", raw, "-t", f"{length:.2f}", "-c", "copy", "-movflags", "+faststart", out], what="mp4 にする")
        finally:
            raw.unlink(missing_ok=True)
    except VfError as e:
        if "access denied" in str(e):
            raise VfError("PC の画面がロックされているか消えているので、窓は録れない。ロックを外してもらってからやり直す（godot と web はロック中でも録れる）")
        raise
    finally:
        u.SetWindowPos(h, -2, 0, 0, 0, 0, 0x13)
    from .render import frame
    if max(hi for _, hi in frame(out, length / 2).getextrema()) < 8:
        raise VfError(f"録れたが真っ黒: {out}（窓が隠れている・画面が消えている・コピー防止の画面）")
    return out


def chrome():
    c = ["C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
         "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"]
    p = next((x for x in c if Path(x).exists()), None)
    if not p:
        raise VfError("Chrome も Edge もない")
    return p


def web(url, sec, out, size=(1920, 1080), wait=2.0, dark=False, js=None):
    """Web 画面を、普段の Chrome とは別の空のプロフィールで開いて録る。sec=0 なら静止画（png）"""
    from websockets.sync.client import connect
    if "://" not in url:
        url = Path(url).resolve().as_uri()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="vf_web_", ignore_cleanup_errors=True) as tmp:
        proc = subprocess.Popen([chrome(), "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={tmp}/profile", "--no-first-run",
                                 "--hide-scrollbars", f"--window-size={size[0]},{size[1]}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(75):
                try:
                    tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=1))
                    ws_url = next(t["webSocketDebuggerUrl"] for t in tabs if t["type"] == "page")
                    break
                except (OSError, StopIteration):
                    time.sleep(.2)
            else:
                raise VfError("Chrome が起動しない")
            with connect(ws_url, max_size=None) as ws:
                n = 0

                def call(m, **p):
                    nonlocal n
                    n += 1
                    ws.send(json.dumps({"id": n, "method": m, "params": p}))
                    while True:
                        j = json.loads(ws.recv(timeout=30))
                        if j.get("id") == n:
                            if "error" in j:
                                raise VfError(f"Chrome: {j['error'].get('message')}")
                            return j["result"]
                call("Emulation.setDeviceMetricsOverride", width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)
                if dark:
                    call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])
                r = call("Page.navigate", url=url)
                if r.get("errorText"):
                    raise VfError(f"{url} を開けない: {r['errorText']}")
                time.sleep(wait)
                if js:
                    call("Runtime.evaluate", expression=js, awaitPromise=True)
                if sec <= 0:
                    Path(out).write_bytes(base64.b64decode(call("Page.captureScreenshot", format="png")["data"]))
                    return out
                t0, shots = time.time(), []
                while time.time() - t0 < sec:
                    t = time.time() - t0
                    p = Path(tmp) / f"{len(shots):06d}.jpg"
                    p.write_bytes(base64.b64decode(call("Page.captureScreenshot", format="jpeg", quality=92)["data"]))
                    shots.append((p, t))
                    time.sleep(max(0, 1 / 30 - (time.time() - t0 - t)))
            lst = Path(tmp) / "l.txt"
            ends = [t for _, t in shots[1:]] + [sec]
            lst.write_text("".join(f"file '{p.as_posix()}'\nduration {max(.001, e - t):.4f}\n" for (p, t), e in zip(shots, ends)), encoding="utf-8")
            ffmpeg(["-v", "error", "-f", "concat", "-safe", 0, "-i", lst, "-vf", "fps=30,scale=out_color_matrix=bt709:out_range=tv", *ENC, out], what="Web 画面の録画")
            print(f"  実際に撮れたのは 1 秒あたり {len(shots) / sec:.0f} コマ")
        finally:
            proc.terminate()
            proc.wait(10)
    return out


def godot_bin():
    """GODOT_BIN → なければ D:/ と C:/ の直下の mono 版 → PATH"""
    if os.environ.get("GODOT_BIN"):
        return os.environ["GODOT_BIN"]
    hit = sorted(str(p) for r in ("D:/", "C:/") if Path(r).exists() for p in Path(r).glob("Godot*mono*/Godot*mono*console.exe"))
    return hit[-1] if hit else shutil.which("godot")


def godot(project, sec, out, scene=None, size=(1920, 1080), fps=30, exe=None, extra=()):
    """Godot を 1 コマずつ書き出す（重くてもカクつかない）。Godot の中だけで動く場面に使う。"""
    exe = exe or godot_bin()
    if not exe:
        raise VfError("Godot の場所を --exe か環境変数 GODOT_BIN で渡す（C# のプロジェクトは mono 版の *_console.exe）")
    project = Path(project).resolve()
    if not (project / "project.godot").exists():
        raise VfError(f"project.godot がない: {project}")
    with tempfile.TemporaryDirectory(prefix="vf_godot_") as tmp:
        avi = Path(tmp) / "m.avi"
        cmd = [exe, "--path", str(project), *([scene] if scene else []), "--resolution", f"{size[0]}x{size[1]}", "--write-movie", str(avi),
               "--fixed-fps", str(fps), "--quit-after", str(int(sec * fps)), *extra]
        # --write-movie は --resolution を見ず、プロジェクトの設定の大きさで書き出す。録る間だけ override.cfg で大きさを渡す
        # （プロジェクトのファイルは変えない。すでに override.cfg があれば触らない）
        ov = project / "override.cfg"
        mine = not ov.exists()
        if mine:
            ov.write_text(f"[display]\nwindow/size/viewport_width={size[0]}\nwindow/size/viewport_height={size[1]}\n", encoding="utf-8")
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60 + sec * 40)
        except subprocess.TimeoutExpired:
            raise VfError("Godot が終わらない（場面が箱庭などの外部を待っている？ その場合は vf record window で録る）")
        finally:
            if mine:
                ov.unlink(missing_ok=True)
        if not avi.exists() or avi.stat().st_size < 10000:
            raise VfError("Godot が動画を書き出さなかった:\n" + (r.stdout + r.stderr)[-1500:])
        bad = [x for x in (r.stdout + r.stderr).splitlines() if "ERROR" in x]
        if bad:
            print(f"  Godot のエラー {len(bad)} 件（最初の 1 件）: {bad[0][:200]}")
        q = probe(avi)
        if (q["w"], q["h"]) != tuple(size):
            print(f"  注意: 書き出しは {q['w']}×{q['h']}（指定 {size[0]}×{size[1]}。プロジェクトに override.cfg があるか、stretch の設定による）")
        run_args = ["-v", "error", "-i", avi, "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2:out_color_matrix=bt709:out_range=tv", *ENC, "-an", out]
        ffmpeg(run_args, what="Godot の動画の変換")
    return out

