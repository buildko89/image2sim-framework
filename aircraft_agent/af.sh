#!/usr/bin/env bash
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && { pwd -W 2>/dev/null || pwd; })"
export PYTHONUTF8=1 PYTHONPATH="$here"
py="$here/../.venv/Scripts/python.exe"; [ -x "$py" ] || py="$here/../.venv/bin/python"
exec "$py" -m af "$@"
