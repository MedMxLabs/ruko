#!/usr/bin/env bash
# One-command local run:  ./run.sh   (then open http://localhost:8000 on your phone/laptop)
set -euo pipefail
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || { echo "Please install ffmpeg first (sudo apt install ffmpeg / brew install ffmpeg / winget install ffmpeg)"; exit 1; }
PY=${PYTHON:-python3}
if [ ! -d .venv ]; then
  "$PY" -m venv .venv
  . .venv/bin/activate
  pip install --upgrade pip
  pip install torch --index-url https://download.pytorch.org/whl/cpu
  pip install -r requirements.txt
else
  . .venv/bin/activate
fi
[ -f .env ] && set -a && . ./.env && set +a
echo "Ruko -> http://localhost:${PORT:-8000}   (family dashboard: /family). First start downloads models (~850 MB)."
exec uvicorn ruko.main:app --app-dir backend --host 0.0.0.0 --port "${PORT:-8000}"
