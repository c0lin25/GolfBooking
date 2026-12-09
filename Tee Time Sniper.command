#!/usr/bin/env bash
# Double-click in Finder to open the Tee Time Sniper control panel.
cd "$(dirname "$0")"
if [ ! -d .venv ]; then bash setup.sh || { read -p "Setup failed. Press Enter to close."; exit 1; }; fi
source .venv/bin/activate
exec streamlit run app.py --server.headless false
