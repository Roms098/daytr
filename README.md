# daytr

A crypto day-trading desk for Claude Code. It starts with practice money.

| Say | What you get |
| --- | --- |
| `/desk` | Market, setups, open trades and the terminal page |
| `/desk terminal` | The same screen as text, inside Claude Code |
| `/desk day BTC` | A full plan with entry, stop, target and size, or "no trade" |
| `/desk chart BTC` | Four indicators, a footprint, and how each did in the past |
| `/desk` with a chart screenshot | A read of that chart, Pocket Option included |
| `/desk vibe buy dips when BTC is trending up` | Your idea as exact rules, tested on past prices |
| `/desk review` | Win rate, average result and worst drop |

The terminal page is `crypto/desk.html`: type `ETH`, `flow`, `trades` or `day BTC`
in its command line. Your settings are in `crypto/config.json`:
$100 practice account, $1 maximum loss per trade, $3 per day, no leverage.

The `crypto/` folder stays out of git because this repository is public. In a
cloud session it disappears with the session, so run the desk on your own
computer to keep a trading record.

**No setup here has a proven edge.** The skill pack's own test of 37,401 past
trades lost 0.17R per trade on average after costs (R is the amount risked).
Most day traders lose money.

## Indicators

| On the chart | What it does |
| --- | --- |
| E, EMA 9/21 cross | Signals a cross when over 60% of six checks agree |
| S, Sniper | Needs the cross plus 5 of 10 points |
| T, Adaptive trend | A trailing line, tight in a trend and wide in chop |
| F, Orderflow | Heavy one-sided buying or selling that breaks the last five candles |

E, S and T are our own versions of the ideas behind the TradingView scripts
Sniper Entry/Exit V.02, Precision Sniper and Self-Aware Trend System. Orderflow
uses the Binance method from `Roms098/ptesting`.

The `crypto-*` skills come from
[crypto-trader-skill](https://github.com/syedishaq7262-svg/crypto-trader-skill)
at commit `614fc55`, MIT licence (`.claude/skills/crypto-setup/LICENSE`).
Needs Python 3.8 or newer and nothing else.
The typeface is IBM Plex Sans Condensed (`desk/font/LICENSE`).

To run the terminal on an Android phone and place practice trades in it, see [TERMUX.md](TERMUX.md).
