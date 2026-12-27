#!/usr/bin/env bash
# Set up the crypto desk on Termux (Android). Practice money; no keys, no login, no extra Python packages.
# Run from the project folder:  bash install-termux.sh
set -euo pipefail
cd "$(dirname "$0")"
if command -v pkg >/dev/null 2>&1; then
  pkg update -y || true
  pkg install -y python git
fi
command -v python3 >/dev/null || { echo "python3 missing: pkg install python" >&2; exit 1; }
python3 -c 'import sys, ssl; sys.exit(sys.version_info < (3, 8))' || { echo "Python 3.8 or newer is needed: pkg upgrade" >&2; exit 1; }
chmod +x start.sh
echo
echo "Installed. Start it with:  ./start.sh"
