#!/bin/bash
set -e
cd "$(dirname "$0")"

if [ ! -d "venv" ]; then
  echo "Creating virtual environment..."
  python3 -m venv venv
  venv/bin/pip install -q -r requirements.txt
fi

echo ""
echo "  Enrichment Engine"
echo "  http://localhost:5050"
echo ""
open http://localhost:5050 2>/dev/null || true
venv/bin/python app.py
