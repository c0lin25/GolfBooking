#!/usr/bin/env bash
# One-time setup on macOS:  bash setup.sh
set -e
cd "$(dirname "$0")"
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else 1)'; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then echo "Python 3.9+ not found. Install it from https://www.python.org/downloads/ and re-run."; exit 1; fi
echo "Using $($PY --version)"
$PY -m venv .venv
source .venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q
python -m playwright install chromium
[ -f config.yaml ] || cp config.example.yaml config.yaml
chmod +x "Tee Time Sniper.command" 2>/dev/null || true
echo
echo "Done. Start the app with:  ./\"Tee Time Sniper.command\"   (or double-click it in Finder)"
