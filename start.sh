#!/usr/bin/env bash
# Crypto desk launcher (Termux or any Linux box). Only this device can open the page.
#   ./start.sh        the page at http://127.0.0.1:8790, rescanned every 15 minutes
#   ./start.sh text   scan once and print the screen here
#   ./start.sh trade  trade by typing, here in Termux
#   Options: PORT=8791 ./start.sh    EVERY=30 ./start.sh
set -euo pipefail
cd "$(dirname "$0")"
DESK=.claude/skills/desk
case "${1:-}" in
  text) python3 $DESK/desk.py start >/dev/null || echo "Part of the scan failed; see the notes below."
        exec python3 $DESK/desk.py term ;;
  trade) exec python3 $DESK/trade.py ;;
  "") ;;
  *) echo "Use ./start.sh, ./start.sh trade or ./start.sh text" >&2; exit 2 ;;
esac
if command -v termux-wake-lock >/dev/null 2>&1; then
  termux-wake-lock || true
  trap 'pgrep -f "app.main:app" >/dev/null || termux-wake-unlock || true' EXIT          # ptesting may still need the phone awake
fi
python3 $DESK/serve.py --port "${PORT:-8790}" --every "${EVERY:-15}" --open
