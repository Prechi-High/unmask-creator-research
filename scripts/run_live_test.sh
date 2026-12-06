#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python main.py --preflight
python main.py --provider-health
python main.py --live-test --delay "${UNMASK_DELAY:-2.5}"
