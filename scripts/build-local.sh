#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
"${VOXAM_PYTHON_BOOTSTRAP:-python3.13}" -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.lock
.venv/bin/python -m pip install --no-deps ./backend
