#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python main.py --preflight
python main.py --batch --target-emails 500 --pool-target 2500 --delay "${UNMASK_DELAY:-2.5}"
