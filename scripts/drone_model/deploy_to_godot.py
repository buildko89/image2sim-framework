from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
from pathlib import Path


REPO = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = Path("output/origin_01_parametric")
DEFAULT_TARGET = Path(r"D:\work_godot\hakoniwa-godot-drone\Models\origin-01")

SYNC_FILES = [
    "origin-01.glb",
    "origin_01_body.glb",
    "origin_01_transporter.glb",
    "propeller_origin_01.glb",
    "origin_01_camera.glb",
    "origin_01_lidar.glb",
    "origin_01_lidar2.glb",
    "parts_param.json",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def default_godot_repo() -> Path:
    """hakoniwa-godot-drone の場所。環境変数 HAKONIWA_GODOT_DRONE、なければ image2sim-framework の隣。"""
    env = os.environ.get("HAKONIWA_GODOT_DRONE")
    return Path(env) if env else REPO.parent / "hakoniwa-godot-drone"


def glb_node_names(path: Path) -> tuple[str, list[str]]:
    """GLB のルートノード名と、全ノード名を返す。"""
    data = path.read_bytes()
    offset = 12
    while offset < len(data):
        length, kind = struct.unpack_from("<II", data, offset)
        if kind == 0x4E4F534A:
            doc = json.loads(data[offset + 8 : offset + 8 + length].decode("utf-8"))
            nodes = doc["nodes"]
            root = nodes[doc["scenes"][doc.get("scene", 0)]["nodes"][0]]["name"]
            return root, [n.get("name", "") for n in nodes]
        offset += 8 + length
    raise ValueError(f"JSON chunk がありません: {path}")


def collision_skip_import(glb: Path, res_path: str) -> str:
    """`collision_*` を import から外す `.glb.import`（mars_hex6・deltaquad と同じ設定）。

    uid や既定値は Godot が最初の import で書き足す。ここでは _subresources だけを決める。
    """
    root, names = glb_node_names(glb)
    entries = ",\n".join(
        f'"PATH:{root}/{name}": {{\n"import/skip_import": true\n}}'
        for name in sorted(n for n in names if n.startswith("collision_"))
    )
    return (
        "[remap]\n\nimporter=\"scene\"\nimporter_version=1\ntype=\"PackedScene\"\n\n"
        f"[deps]\n\nsource_file=\"{res_path}\"\n\n"
        "[params]\n\n"
        f"_subresources={{\n\"nodes\": {{\n{entries}\n}}\n}}\n"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "生成した GLB を hakoniwa-godot-drone へデプロイします。"
            "--model-id なしは従来どおり Origin-01 の一式、"
            "--model-id ありは Models/<ID>/ へ --files の GLB をコピーします。"
        )
    )
    parser.add_argument("--source", help="コピー元のフォルダ（複数のときは --files に output/ からのパスを書く）")
    parser.add_argument("--target", help="コピー先のフォルダ（既定: Origin-01 は従来の場所、--model-id は <godot-repo>/Models/<ID>）")
    parser.add_argument("--model-id", help="機体ID（例 logi_hex6）。Models/<ID>/ に置く")
    parser.add_argument("--files", nargs="+", help="--model-id と使う。コピーする GLB（--source からの相対パス）")
    parser.add_argument("--godot-repo", help="hakoniwa-godot-drone の場所（既定: 環境変数 HAKONIWA_GODOT_DRONE か隣のフォルダ）")
    parser.add_argument(
        "--write-import",
        action="store_true",
        help="`.glb.import` がまだ無ければ、collision_* を import から外す設定で作る",
    )
    parser.add_argument("--dry-run", action="store_true", help="コピーを行わず差分のみ確認します。")
    parser.add_argument("--backup", action="store_true", help="コピー先既存ファイルを.bakとしてバックアップします。")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.model_id:
        if not args.files:
            print("Error: --model-id には --files が必要です", file=sys.stderr)
            return 1
        godot_repo = Path(args.godot_repo) if args.godot_repo else default_godot_repo()
        source_dir = Path(args.source or REPO / "output").resolve()
        target_dir = Path(args.target or godot_repo / "Models" / args.model_id).resolve()
        if not (godot_repo / "project.godot").is_file() and not args.target:
            print(f"Error: Godot プロジェクトが見つかりません: {godot_repo}", file=sys.stderr)
            return 1
        if not args.dry_run:
            target_dir.mkdir(parents=True, exist_ok=True)
        sync_files = list(args.files)
        title = args.model_id
    else:
        godot_repo = None
        source_dir = Path(args.source or DEFAULT_SOURCE).resolve()
        target_dir = Path(args.target or DEFAULT_TARGET).resolve()
        sync_files = SYNC_FILES
        title = "Origin-01"

    if not source_dir.is_dir():
        print(f"Error: ソースディレクトリが存在しません: {source_dir}", file=sys.stderr)
        return 1
    if not target_dir.is_dir() and not (args.model_id and args.dry_run):
        print(f"Error: ターゲットディレクトリが存在しません: {target_dir}", file=sys.stderr)
        return 1

    print(f"=== {title} デプロイ ===")
    print(f"Source: {source_dir}")
    print(f"Target: {target_dir}")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'APPLY'}")
    print()

    updated_count = 0
    identical_count = 0
    missing_source = 0

    for fname in sync_files:
        src = source_dir / fname
        dst = target_dir / Path(fname).name

        if not src.is_file():
            print(f"  [MISSING] {fname} (ソースに存在しません)")
            missing_source += 1
            continue

        src_hash = sha256_file(src)
        dst_exists = dst.is_file()
        dst_hash = sha256_file(dst) if dst_exists else None

        if dst_exists and src_hash == dst_hash:
            print(f"  [IDENTICAL] {fname} ({src.stat().st_size:,} bytes)")
            identical_count += 1
            continue

        status = "NEW" if not dst_exists else "UPDATE"
        print(f"  [{status}] {fname}")
        print(f"           Source: {src.stat().st_size:,} bytes, hash={src_hash[:12]}")
        if dst_exists:
            print(f"           Target: {dst.stat().st_size:,} bytes, hash={dst_hash[:12]}")

        if not args.dry_run:
            if dst_exists and args.backup:
                bak = dst.with_suffix(dst.suffix + ".bak")
                shutil.copy2(dst, bak)
                print(f"           -> Backup: {bak.name}")
            shutil.copy2(src, dst)
            print(f"           -> Deployed to {dst}")
        updated_count += 1

    if args.write_import and godot_repo is not None:
        for fname in sync_files:
            src = source_dir / fname
            dst = target_dir / Path(fname).name
            if not src.is_file() or src.suffix != ".glb":
                continue
            imp = dst.with_name(dst.name + ".import")
            if imp.is_file():
                print(f"  [KEEP] {imp.name}（既にある。Godot が管理している設定は書き換えない）")
                continue
            res_path = "res://" + dst.relative_to(godot_repo.resolve()).as_posix()
            text = collision_skip_import(src, res_path)
            print(f"  [IMPORT] {imp.name}（collision_* {text.count('skip_import')} 個を import から外す）")
            if not args.dry_run:
                imp.write_bytes(text.encode("utf-8"))

    print()
    print(f"結果サマリ: 更新={updated_count}, 一致={identical_count}, 不足={missing_source}")
    if args.dry_run and updated_count > 0:
        print("※--dry-run のため実際のファイルコピーはスキップされました。反映するには --dry-run なしで実行してください。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
