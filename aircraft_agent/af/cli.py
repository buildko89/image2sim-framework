from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from . import VERSION, flight, godot, models, plan, sheet, spec
from .util import HOME, REPO, AfError, find_blender, find_godot, forbidden_words, rel, run

HOW = {"fact": "資料", "calc": "計算", "guess": "推定"}
LABEL = {**spec.FACTS, "mount_mm": "モータ台の幅", "mount_height_mm": "モータ台の高さ", "height_mm": "全高"}


def locate(target: str) -> Path:
    """機体の id か、諸元表・そのフォルダの場所。"""
    p = Path(target)
    if p.is_dir():
        p = p / "aircraft.yaml"
    if p.suffix in (".yaml", ".yml"):
        return p
    return REPO / "input/aircraft" / target / "aircraft.yaml"


def load(target: str) -> tuple[spec.Checked, plan.Paths, Path]:
    f = locate(target)
    data = spec.load(f)
    c = spec.check(data)
    return c, plan.paths(data) if data.get("id") else None, f


def show(c: spec.Checked) -> bool:
    for title, items in (("✕ 直す", c.errors), ("？ 資料になければ利用者に聞く", c.questions), ("△ 注意", c.warnings)):
        for t in items:
            print(f"{title}: {t}")
    return c.ok


def need_ok(c: spec.Checked) -> None:
    if not show(c):
        raise AfError("諸元表を直してから進む")


def cmd_new(a) -> int:
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,40}", a.id):
        raise AfError("id は英小文字で始まる英小文字・数字・_ だけ（例 scout_quad45）。社名・型番は入れない")
    f = locate(a.id)
    if f.exists():
        raise AfError(f"もうある: {rel(f)}")
    for used in (REPO / f"config/{a.id}_model.yaml", REPO / f"output/{a.id}_parametric"):
        if used.exists():
            raise AfError(f"同じ id の機体がある: {rel(used)}")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text((HOME / "templates/aircraft.yaml").read_text(encoding="utf-8").replace("{{ID}}", a.id), encoding="utf-8", newline="\n")
    print(f"作った: {rel(f)}（写真・PDF も同じフォルダに置く。git には入らない）")
    return 0


def cmd_check(a) -> int:
    c, _, f = load(a.target)
    print(f"諸元表: {rel(f)}")
    ok = show(c)
    if c.dims:
        print(f"\n{'寸法':<26} {'値':>9}  決め方")
        for k, how in c.how.items():
            if k in c.dims:
                print(f"{LABEL.get(k, k)[:24]:<24} {c.dims[k]:>9g}  {HOW[how] if how != "fact" else spec.KIND_NAMES[c.spec["facts"][k]["kind"]] if k in c.spec["facts"] else "資料"}")
        if over := {**((c.spec.get("overrides") or {}).get("model") or {}), **({"parts": 1} if c.spec.get("parts") else {})}:
            print(f"△ この表は overrides・parts で変えた分を含まない: {'・'.join(over)}")
        print("ロータ: " + ", ".join(f"{r['id']}({r['x']:g}, {r['y']:g}) {r['dir']}{f' M{r["px4"]}' if r['px4'] else ''}" for r in c.rotors))
    print("\n" + ("OK。af plan へ進める" if ok else "まだ進めない"))
    return 0 if ok else 1


def cmd_plan(a) -> int:
    c, _, spec_file = load(a.target)
    need_ok(c)
    for f in plan.write(c, a.force, spec_file.parent):
        print(f"書いた: {rel(f)}")
    return 0


def _words_in_files(files: list[Path], words: list[str]) -> list[str]:
    hits = []
    for f in files:
        text = f.read_text(encoding="utf-8").lower()
        hits += [f"{rel(f)}: {w}" for w in words if w.lower() in text]
    return hits


def cmd_build(a) -> int:
    c, p, spec_file = load(a.target)
    need_ok(c)
    files = plan.write(c, folder=spec_file.parent)                       # 諸元表と設定がずれたまま作らない
    blender = find_blender()
    if not blender:
        raise AfError("Blender 5.2 が見つからない（環境変数 BLENDER に実行ファイルを書く）")
    code, log = run([sys.executable, str(REPO / "scripts/drone_model/run_build.py"), "--config", str(p.model), "--blender", blender,
                     "--overwrite", "--skip-contact-sheet"], cwd=REPO)
    qa_file = p.out / "qa_report.json"
    if code or not p.glb.is_file():
        failed = []
        if qa_file.is_file():
            qa = json.loads(qa_file.read_text(encoding="utf-8"))
            failed = [f"{k}: {json.dumps(v, ensure_ascii=False)[:300]}" for k, v in qa["checks"].items() if not v["pass"]]
        raise AfError("Blender での生成に失敗（または生成器の自己検査が NG）:\n" + ("\n".join(failed) or log[-3000:]))
    word_file, words = forbidden_words()
    cmd = [sys.executable, str(REPO / "scripts/drone_model/check_acceptance.py"), "--spec", rel(p.acceptance)]
    if word_file:
        cmd += ["--forbidden-words-file", str(word_file)]
    code, log = run(cmd, cwd=REPO)
    report_file = p.out / "acceptance_report.json"
    if not report_file.is_file() or "status:" not in log:
        raise AfError(f"受け入れ検査が動かない:\n{log[-3000:]}")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    print(f"Blender: {rel(p.out / (p.id + '.blend'))}\nGLB:     {rel(p.glb)}\n")
    ok = report["status"] == "PASS"
    for k, v in report["checks"].items():
        print(f"  {'OK' if v['pass'] else 'NG'}  {k}" + ("" if v["pass"] else f"  基準 {json.dumps(v['expected'], ensure_ascii=False)} / 実測 {json.dumps(v['actual'], ensure_ascii=False)}"))
    if hits := _words_in_files(files, words):
        ok = False
        print("  NG  公開する設定に禁止語:\n      " + "\n      ".join(hits))
    if not word_file:
        print("  △  禁止語の一覧がないので、社名・型番の検査はしていない（環境変数 AF_FORBIDDEN_WORDS）")
    s = sheet.render_sheet(p.out / "renders", p.private / "sheet.png")
    print(f"\n見る画像: {rel(s)}")
    photos = [(v["view"], (p.private / v["ref"])) for v in (c.spec.get("sources") or {}).values()
              if v["type"] == "photo" and v.get("view") in sheet.VIEWS]
    if photos and (cs := sheet.compare_sheet(p.out / "renders", photos, p.private / "compare.png")):
        print(f"写真と比べる画像: {rel(cs)}")
    elif photos:
        print("△ 写真が見つからない: " + ", ".join(str(f) for _, f in photos))
    print("\n検査: " + ("全部 OK（次は画像を開いて見る）" if ok else "NG あり"))
    return 0 if ok else 1


def cmd_godot(a) -> int:
    c, p, _ = load(a.target)
    need_ok(c)
    project = Path(a.project).resolve() if a.project else godot.default_project()
    if not p.publish and not a.project:
        raise AfError("publish: false の機体は、公開しているリポジトリに置かない。--project で置き先を書く")
    r = godot.deploy(c, p, project, shot=not a.no_shot)
    errors = r.pop("errors")
    for k, v in r.items():
        print(f"  {k}: {v}")
    for e in errors:
        print(f"  ! {e}")
    print("\nGodot: " + ("NG" if errors else "OK"))
    return 1 if errors else 0


def cmd_fly(a) -> int:
    c, p, _ = load(a.target)
    need_ok(c)
    host = None if a.no_px4 else a.host or flight.px4_host()
    out, v, info = flight.prepare(c, p)
    lines = [f"# {p.id} の飛行の確認", "", "| 使った値 | | 決め方 |", "|---|---|---|"]
    lines += [f"| {spec.FLIGHT[k]} | {'―' if x is None else f'{x:.4g}'} | {how} |" for k, (x, how) in v.items()]
    ix, iy, iz = info["inertia_body_kgm2"][:3]
    lines += [f"| 慣性 Ixx / Iyy / Izz [kg·m²] | {ix:.3g} / {iy:.3g} / {iz:.3g} | 計算（部品の重さの割り振りは見積り） |", "",
              "「見積り」「仮置き」の値で飛ばした結果は、実機の性能（飛行時間・耐風など）の根拠にしない。", ""]
    results, skipped = [], []
    if app := flight.find_swarm_app():
        results += flight.fly_builtin(app, out, p.id)
    else:
        skipped.append("内蔵の飛行制御: swarm_app がない（hakoniwa-mujoco-drone をビルドするか、環境変数 SWARM_APP）")
    if a.no_px4:
        skipped.append("PX4: --no-px4")
    elif host or sys.platform == "linux":
        if all(ok for _, ok, _ in results):
            results += flight.fly_px4(out, p.id, a.wind, host)
        else:
            skipped.append("PX4: 内蔵の飛行制御で飛べていないので、飛ばしていない")
    else:
        skipped.append("PX4: Linux が要る（--host か ~/.config/hakoniwa/px4_host に「ssh の名前:/リポジトリを並べたフォルダ」）")
    lines += ["| 確認 | | 結果 |", "|---|---|---|", *(f"| {t} | {'OK' if ok else 'NG'} | {text.strip()} |" for t, ok, text in results), ""]
    lines += [f"- していない確認 … {s}" for s in skipped]
    (out / "FLIGHT.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))
    ok = bool(results) and all(ok for _, ok, _ in results)
    print(f"\n記録: {rel(out / 'FLIGHT.md')}\n飛行: " + ("NG あり" if results and not ok else "飛ばしていない" if not results else "OK" + ("（一部の確認だけ）" if skipped else "")))
    return 0 if ok else 1


MARK = "<!-- aircraft-agent が作ったファイル。直すときは {home}/skill/SKILL.md を直して af install -->"


def installed() -> dict[Path, list[Path]]:
    home = Path.home()
    return {HOME / "skill/SKILL.md": [home / ".claude/skills/make-aircraft/SKILL.md", home / ".agents/skills/make-aircraft/SKILL.md"],
            HOME / "agents/aircraft-creator.md": [home / ".claude/agents/aircraft-creator.md"]}


def cmd_install(a) -> int:
    """どのフォルダからでも使えるように、利用者のスキル・エージェントとして置く。"""
    for src, targets in installed().items():
        body = src.read_text(encoding="utf-8").replace("{{HOME}}", HOME.as_posix()).rstrip() + "\n\n" + MARK.replace("{home}", HOME.as_posix()) + "\n"
        for t in targets:
            if t.exists() and "aircraft-agent が作ったファイル" not in t.read_text(encoding="utf-8"):
                raise AfError(f"同じ名前の別のファイルがある。上書きしない: {t}")
            if a.remove:
                if t.exists():
                    t.unlink()
                    print(f"  消した {t}")
                continue
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_text(body, encoding="utf-8", newline="\n")
            print(f"  置いた {t}")
    return 0


def cmd_status(_a) -> int:
    new = models.text()
    same = models.MODELS.is_file() and models.MODELS.read_text(encoding="utf-8") == new
    if not same:
        models.MODELS.write_text(new, encoding="utf-8", newline="\n")
    print(f"機体の一覧: {rel(models.MODELS)}（{'変わりなし' if same else '書き直した'}）")
    private = sorted(p.parent.name for p in (REPO / "input/aircraft").glob("*/aircraft.yaml"))
    print("諸元表がある機体（手元だけ）: " + (", ".join(private) or "なし"))
    found = models.copies()
    for _, place, ok in found:
        print(f"  {'最新' if ok else '古い（または別の版）'}  {place}")
    if not found:
        print("  Godot 側の写しはない")
    return 0


def cmd_doctor(_a) -> int:
    word_file, words = forbidden_words()
    rows: list[tuple[str, Any, str, bool]] = [
        ("Blender", find_blender(), "環境変数 BLENDER に実行ファイルを書く", True),
        ("Godot 4（mono）", find_godot(), "環境変数 GODOT_BIN に実行ファイルを書く（af godot で使う）", False),
        ("置き先 hakoniwa-godot-drone", (d := godot.default_project()).is_dir() and d, "image2sim-framework の隣に置く（af godot で使う）", False),
        ("飛行の道具 hakoniwa-mujoco-drone", (d := flight.workspace() / "hakoniwa-mujoco-drone").is_dir() and d, "image2sim-framework の隣に置く（af fly で使う）", False),
        ("内蔵の飛行制御 swarm_app", flight.find_swarm_app(), "hakoniwa-mujoco-drone をビルドする（af fly で使う）", False),
        ("PX4 の Linux", flight.px4_host() or (sys.platform == "linux" and "この PC"), "~/.config/hakoniwa/px4_host に「ssh の名前:/リポジトリを並べたフォルダ」（af fly で使う）", False),
        ("禁止語の一覧", word_file and f"{word_file}（{len(words)} 語）", "なくても動くが、社名・型番の検査はしない", False),
    ]
    rows += [(f"登録 {t.parent.name if t.name == 'SKILL.md' else t.stem}（{'Codex' if '.agents' in t.parts else 'Claude Code'}）", t.is_file() and t,
              "af install で置く", False) for ts in installed().values() for t in ts]
    ok = True
    for name, found, hint, must in rows:
        ok &= bool(found) or not must
        print(f"  {'OK  ' if found else ('NG  ' if must else 'なし')} {name}  {found or hint}")
    return 0 if ok else 1


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="af", description=f"諸元表（aircraft.yaml）から機体の Blender ファイルと Godot 用アセットを作る  v{VERSION}")
    sp = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_, target=True):
        p = sp.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        if target:
            p.add_argument("target", help="機体の id か、諸元表の場所")
        return p
    add("new", cmd_new, "諸元表のひな型を作る", target=False).add_argument("id")
    add("check", cmd_check, "諸元表の矛盾・不足を調べ、決まった寸法を出す")
    add("plan", cmd_plan, "生成用の設定と受け入れ基準を作る").add_argument("--force", action="store_true", help="手で直されたファイルも上書きする")
    add("build", cmd_build, "Blender で作り、検査し、見る画像を作る")
    p = add("godot", cmd_godot, "Godot に置き、確認用シーンを作り、自己テストをする")
    p.add_argument("--project", help="Godot のプロジェクト（既定: 隣の hakoniwa-godot-drone）")
    p.add_argument("--no-shot", action="store_true", help="画面の写しを撮らない")
    p = add("fly", cmd_fly, "飛行用のデータを作り、内蔵の飛行制御と PX4 で飛ばして確かめる")
    p.add_argument("--wind", default="0,3", help="PX4 で飛ばすときの風の倍率（0 は風なし。既定 0,3）")
    p.add_argument("--host", help="PX4 の Linux「ssh の名前:/リポジトリを並べたフォルダ」（既定: ~/.config/hakoniwa/px4_host。なければこの PC）")
    p.add_argument("--no-px4", action="store_true", help="内蔵の飛行制御だけ")
    add("status", cmd_status, "機体の一覧（MODELS.md）を作り直し、Godot 側の写しが古くないかを調べる", target=False)
    add("install", cmd_install, "Claude Code と Codex に登録する（どのフォルダからでも使えるようになる）", target=False).add_argument(
        "--remove", action="store_true", help="登録を外す")
    add("doctor", cmd_doctor, "必要なソフトを確かめる", target=False)
    a = ap.parse_args()
    try:
        return a.fn(a)
    except AfError as e:
        print(f"✕ {e}", file=sys.stderr)
        return 2
