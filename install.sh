#!/usr/bin/env bash
# NavCore GPS local development launcher
set -euo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PORT:-8080}"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.9+ is required to run server.py." >&2
  exit 1
fi
cd "$APP_DIR"
python3 validate.py
echo "NavCore: http://localhost:$PORT/navcore.html"
echo "Press Ctrl+C to stop."
PORT="$PORT" python3 server.py
