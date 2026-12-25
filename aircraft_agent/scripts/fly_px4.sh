#!/usr/bin/env bash
# af fly が作った機体を、PX4 SITL で風況デモの経路に飛ばす（Linux）。
#   fly_px4.sh <af fly の出力フォルダ> <機体の id> <リポジトリを並べたフォルダ> <風の倍率を , で並べたもの。0 は風なし>
# 元のリポジトリは変えない。一時フォルダに写しを作り、そこで飛ばして消す。結果は <出力フォルダ>/px4_run/<倍率>/。
set -u
fail() { echo "✕ $*" >&2; exit 1; }
PKG="$(cd "${1:?}" && pwd)" || exit 1
ID=${2:?}
WS="$(cd "${3:?}" && pwd)" || exit 1
WINDS=${4:-0,3}
NAME=10094_none_af
for r in hakoniwa-mujoco-drone hakoniwa-simenv-4dst; do [ -d "$WS/$r" ] || fail "リポジトリが無い: $WS/$r"; done
export PX4_DIR=${PX4_DIR:-/data/buildman/drone/.cache/px4/PX4-Autopilot}
[ -d "$PX4_DIR" ] || fail "PX4 が無い: $PX4_DIR（PX4_DIR で指定。入れ方は hakoniwa-mujoco-drone の docs/manual/04_px4.md）"
for p in px4 hil_bridge_app swarm_app; do pgrep -x "$p" >/dev/null && fail "$p が動いています。終わってからやり直す"; done
TABLE="$PX4_DIR/ROMFS/px4fmu_common/init.d-posix/airframes"
T="$(mktemp -d /tmp/af_px4.XXXXXX)" || exit 1

# PX4 に足したエアフレームを元に戻し、一時フォルダを消す
cleanup() {
  [ -f "$T/CMakeLists.txt" ] && cp -p "$T/CMakeLists.txt" "$TABLE/CMakeLists.txt"
  rm -f "${TABLE:?}/$NAME" "${PX4_DIR:?}/build/px4_sitl_default/etc/init.d-posix/airframes/$NAME"
  rm -rf "/tmp/af_px4.${T#/tmp/af_px4.}"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
cp -p "$TABLE/CMakeLists.txt" "$T/CMakeLists.txt" || fail "PX4 のエアフレームの一覧が読めない"

mkdir "$T/ws"
for d in "$WS"/*; do
  case "$(basename "$d")" in hakoniwa-mujoco-drone|hakoniwa-simenv-4dst) ;; *) ln -s "$d" "$T/ws/" ;; esac
done
( cd "$WS" && tar c --exclude=.git --exclude='hakoniwa-simenv-4dst/examples/*/output/run' hakoniwa-mujoco-drone hakoniwa-simenv-4dst ) \
  | tar x -C "$T/ws" || fail "写しを作れない"
DRONE="$T/ws/hakoniwa-mujoco-drone"
DEMO="$T/ws/hakoniwa-simenv-4dst/examples/wind_flight_demo"
cp -r "$PKG/models/$ID" "$DRONE/models/" && cp "$PKG/px4/$NAME" "$DRONE/px4/" || fail "af fly の出力が足りない"
printf '{"vehicles": {"%s": {"label": "%s", "autostart": 10094, "airframe": "%s"}}}\n' "$ID" "$ID" "$NAME" > "$DEMO/config/px4_vehicles.json"
PY="$T/ws/devai_windpj/.venv/bin/python"

ng=0
for k in ${WINDS//,/ }; do
  OUT="$PKG/px4_run/$k"
  mkdir -p "$OUT"
  if [ "$k" = 0 ]; then W=0; S=1.0; C=(--calm); else W=1; S=$k; C=(--wind-scale "$k"); fi
  echo "== PX4: $ID 風 $k 倍"
  if WIND=$W WIND_SCALE=$S timeout -k 10 1200 bash "$DEMO/scripts/px4/run_px4_coupled_flight.bash" "$ID" "$OUT" > "$OUT/run.log" 2>&1 \
     && env -u PYTHONPATH "$PY" "$DEMO/scripts/px4/convert_px4_log.py" --bridge "$OUT/bridge.csv" --meta "$PKG/models/$ID/${ID}_meta.json" \
        --mission "$DEMO/config/flight_mission.json" --out "$OUT/flight.csv" --summary "$OUT/summary.json" "${C[@]}" >> "$OUT/run.log" 2>&1
  then
    grep '^\[mission\]' "$OUT/mission.log"
  else
    ng=1
    tail -15 "$OUT/run.log"
  fi
done
exit $ng
