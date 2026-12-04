#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

VENV_PY=".venv/bin/python"
MARKER=".venv/.deps_ok"

if [ ! -x "$VENV_PY" ]; then
    echo "[Mesa Adventure] First-time setup: checking for Python 3.10+..."
    if ! command -v python3 >/dev/null 2>&1; then
        echo "Python 3.10 or newer is required. Install it from https://www.python.org/downloads/"
        exit 1
    fi
    if ! python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"; then
        echo "Python 3.10 or newer is required (found $(python3 --version))."
        exit 1
    fi
    echo "[Mesa Adventure] Creating isolated Python environment (.venv)..."
    python3 -m venv .venv
fi

if [ ! -f "$MARKER" ]; then
    if ! "$VENV_PY" -c "import ursina, numpy" >/dev/null 2>&1; then
        echo "[Mesa Adventure] Installing pinned dependencies (Ursina + NumPy)... This only happens once."
        if [ -f "requirements.lock" ]; then
            "$VENV_PY" -m pip install --disable-pip-version-check -r requirements.lock
            "$VENV_PY" -m pip install --disable-pip-version-check --no-deps -e .
        else
            "$VENV_PY" -m pip install --disable-pip-version-check -e .
        fi
    fi
    echo "ok" > "$MARKER"
fi

exec "$VENV_PY" main.py "$@"
