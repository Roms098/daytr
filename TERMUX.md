# Crypto desk on Termux (Android)

Practice money only. No keys, no login, no bot token.

## Install

Get **Termux** from F-Droid (the Play Store build is outdated), then paste:

```sh
pkg install -y git
git clone -b claude/magical-albattani-p41xd4 https://github.com/Roms098/daytr.git
cd daytr
bash install-termux.sh
./start.sh
```

Your browser opens `http://127.0.0.1:8790`. If it does not, open that address in
Chrome yourself. The first scan takes about half a minute.

## Every day

```sh
cd ~/daytr && ./start.sh
```

- It rescans every 15 minutes and the page updates by itself. Type `scan` in the
  page's command line to rescan now.
- `./start.sh text` prints the screen inside Termux.
- Keep Termux open. Stop with Ctrl+C.
- For an app icon: Chrome menu, then Add to Home screen. Termux must be running.
- It uses port 8790, so it can run beside the `ptesting` desk (8787).

## Update

```sh
cd ~/daytr && git pull
```

Your settings and trades stay in `crypto/` on this phone and are never uploaded.
They are separate from the trades Claude records in a cloud session.

## If something is missing

The top of the page names the part that failed. Some countries and mobile
networks block Binance, which feeds the indicators and orderflow; setups come
from Hyperliquid. Planning and placing practice trades is still done by asking
Claude; the page never places orders.
