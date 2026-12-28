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

## Trade (practice money)

Type in the page's command line, tap Buy or Sell on the Chart tab, or run
`./start.sh trade` to type inside Termux.

| Type | What happens |
|---|---|
| `auto` | 20 coins: long, short or wait, right now |
| `auto btc` | The same for BTC, with a ready ticket if it is time |
| `buy btc` | A ticket for a trade that wins if BTC rises |
| `sell eth` | A ticket for a trade that wins if ETH falls |
| `buy btc stop 2% target 3R hold 4h risk 0.5` | The same, with your own settings |
| `yes` or `no` | Places the ticket on screen, or drops it |
| `close btc` | Asks, then closes at the price now |
| `stop btc 48900` | Moves the stop closer |
| `positions`, `account`, `help` | What it says |

Every ticket already has a stop loss (SL) and take profit (TP). `auto` goes long or
short only when four signals have just agreed on 1-hour candles. In its own test
over about a year it showed no edge (-0.02R a trade, 35% wins), so use it to practise.

Each ticket is replayed 10,000 times on past prices and says if it loses on
average. The size comes from the limits in `crypto/config.json`, and a trade that
breaks them is blocked. Stops and targets are checked every minute while
`./start.sh` runs, and caught up from past candles when you start it again.

## Buy and sell signals

- **Live**: ▲ buy and ▼ sell on the moving chart, a list for the coin you picked, and the
  newest signal on all 20 coins.
- **Orderflow**: a live footprint with ▲ BUY and ▼ SELL on finished candles.

Each signal shows its past result after costs. Most lost money, so treat them as things
to look at, not orders. The first scan downloads the most; later ones only fetch new candles.

## Timed practice (fake money)

Up or down trades like Pocket Option's, on real market prices.

| Type | What happens |
|---|---|
| `up btc` | You win if BTC is higher in 5 minutes |
| `down eth 1m 1` | Lower in 1 minute, for $1 |
| `timed` | Your win rate next to the rate you need |
| `payout 92` | Sets the payout % you see in the app |

Type `yes` to start each one. It has its own $100, one trade at a time on each
coin, and at most $1 a trade. After 100 trades it says if you beat break-even or
if it could be luck. It cannot copy "OTC" charts: the platform makes those prices.

## Update

```sh
cd ~/daytr && git pull
```

Your settings and trades stay in `crypto/` on this phone and are never uploaded.
They are separate from the trades Claude records in a cloud session.

## If something is missing

The top of the page names the part that failed. Some countries and mobile
networks block Binance, which feeds the indicators and orderflow; setups and
practice trades use Hyperliquid when Binance is blocked.

## Run it next to ptesting

They are two separate servers with separate folders, ports and accounts. Open one
Termux session for each (swipe from the left edge, New session):

| | Start | Open |
|---|---|---|
| daytr | `cd ~/daytr && ./start.sh` | http://127.0.0.1:8790 |
| ptesting | `cd` to its folder, then `./start.sh` | http://127.0.0.1:8787 |

Ctrl+C in one stops only that one. Stopping ptesting leaves the phone's wake lock on,
so daytr keeps running.
