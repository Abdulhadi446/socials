#!/usr/bin/env bash
# Start the kinetic typography app.
#
# First run creates .venv and installs requirements.txt (uv if available,
# otherwise plain venv + pip). Later runs just launch app.py, which listens
# on 127.0.0.1:7860 by default (override with GRADIO_SERVER_PORT / _NAME).
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "warning: ffmpeg not found on PATH; rendering will fail until it is installed." >&2
fi

if [ ! -x .venv/bin/python ]; then
    echo "First run: creating .venv and installing requirements…"
    if command -v uv >/dev/null 2>&1; then
        uv venv --python 3.12 .venv
        uv pip install --python .venv/bin/python -r requirements.txt
    else
        python3 -m venv .venv
        .venv/bin/pip install -r requirements.txt
    fi
fi

exec .venv/bin/python app.py "$@"
