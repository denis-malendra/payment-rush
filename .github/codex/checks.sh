#!/usr/bin/env bash
set -euo pipefail
bash "$(dirname "$0")/redis-ci.sh" python -m unittest discover -s tests -v
python -m payment_rush --headless-demo --seed 42
python -m payment_rush --headless-demo --mode career --stage 8 --seed 42
python -m payment_rush --headless-demo --mode sandbox --scenario scenarios/incident-drill.json
python -m payment_rush --headless-demo --ruleset operations --seed 42
python scripts/build_web.py
python dist/web/payment-rush.pyz --headless-demo --seed 42
python dist/web/payment-rush.pyz --headless-demo --ruleset operations --seed 42
node --check dist/web/app.js
node tests/browser_smoke.cjs
