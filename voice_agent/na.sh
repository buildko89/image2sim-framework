#!/usr/bin/env bash
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && { pwd -W 2>/dev/null || pwd; })"
sep=":"; case "$here" in [A-Za-z]:*) sep=";";; esac
export PYTHONUTF8=1 PYTHONPATH="$here$sep$here/../video_agent"
py="$here/../video_agent/.venv/Scripts/python.exe"; [ -x "$py" ] || py="$here/../video_agent/.venv/bin/python"
exec "$py" -m na "$@"
