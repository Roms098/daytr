---
name: desk
description: >-
  The crypto trading desk's front door. Use for every crypto trading request:
  "open the desk",
  "terminal", "start my trading day", "what should I trade", "day trade
  BTC", "find me a setup", "vibe trade this idea", "test my strategy", "is this
  a good entry", "how am I doing", "close the
  desk", "read this chart", "Pocket Option", "orderflow", "footprint", "EMA cross". Refreshes the market,
  updates practice trades, draws the terminal screen, and routes to the right
  crypto-* skill.
argument-hint: "[open | terminal | day COIN | chart COIN | vibe IDEA | review | close]"
---

# desk

Run from the project root:

```bash
python3 "${CLAUDE_SKILL_DIR}/desk.py" start   # refresh everything, draw crypto/desk.html
python3 "${CLAUDE_SKILL_DIR}/desk.py" dash    # redraw from saved data
python3 "${CLAUDE_SKILL_DIR}/desk.py" term    # the same screen as text
python3 "${CLAUDE_SKILL_DIR}/indicators.py" BTC --tf 15m   # four indicators, their record, a chart
```

Load each skill named below before doing its step. Prices, sizes and results
come from the tools, never from memory.

## Open

Run `start`. Report the mode, open trades, loss room left today, what is moving,
and the best setups with their past results. Give the user the dashboard file.
If a step failed, say which data is missing. Do not fill the gap with a guess.

## Terminal

"Terminal" means the desk's screen. Run `start` if the last scan is over an hour
old, then `term`, and put its output in a code block. Also give the user
`crypto/desk.html`, the full page with charts. Its command line jumps between
coins and screens; `day BTC` there only copies the text to send to Claude.

The page opens on the Live screen (`live.py`): profit, a moving 1m/5m chart with
entry, SL and TP, buy and sell marks, order book, market trades and a log. It moves only on the user's
device; in an artifact the Live screen shows the account and log from the scan.

The user can also trade in it themselves, on their own device (`./start.sh`, or
`./start.sh trade` for a prompt; see TERMUX.md). `trade.py` runs the same exit,
replay, size, liquidation and risk steps, shows a ticket, and places a practice
trade when they type yes. That prompt is for the user. Never run it, or post to
its server, to answer yes for them; in chat use the steps below. It refuses real
money.

On a phone, publish `crypto/desk.html` as a private artifact titled "Crypto
terminal" so it opens as a link. Look for that title in the user's artifacts and
update it instead of making a second one. Live prices cannot load inside an
artifact, so say when the scan was made. Never share it for the user.

`auto` in that prompt (or `auto.py`) answers "long or short?": one fixed rule on
1-hour candles gives long, short or wait, with SL and TP. Always say with it that
the rule showed no edge in its own test (`auto.py --test`), so it is for practice.
Other rules tried on 28 Dec 2026 did no better than random entries: agreement on
15m, agreement near EMA 21 on 15m and 1h, and RSI dips on 15m and 1h.

The same prompt has timed up/down practice with fake money, like Pocket Option:
`up btc`, `down eth 1m 1`, `timed`, `payout 92`. It settles on real market prices
(`timed.py`, `crypto/timed.json`). Report its win rate next to break-even, and
nothing about skill before 100 trades. It says nothing about "OTC" prices, which
the platform sets, and it is not a reason to deposit there.

## Indicators and orderflow

`indicators.py COIN... --tf 5m|15m|1h` reads the EMA 9/21 cross, the 10-point
sniper, the adaptive trend line and orderflow (buyers against sellers, with a
footprint). The Orderflow screen draws the footprint live on the user's device; its
▲ BUY and ▼ SELL come from three imbalances in a row, absorption and the orderflow
breakout. `flowtest.py` measured them on one week of 1-second candles: none clearly
beat random entries, and three in a row was the worst (-0.53R on 15m). Say so. Always give the past result next to a signal. The coin list is
`COINS` in `auto.py`; rerun `--test` and update `RECORD` after changing it. A signal is something
to check with the steps below, not a trade. Several agreeing is weak evidence:
three of the four are built from the same candles. The first three follow
published TradingView ideas but are our own versions; say so if the user compares
them with TradingView.

## Reading a chart screenshot (Pocket Option, TradingView)

There is no Pocket Option connection. Never ask for its login, session cookie or
SSID, and never use an unofficial API. The user sends a screenshot.

1. State what is legible: asset, timeframe, price, indicators. Ask for the asset
   or timeframe if it is cut off. Do not guess prices that are not readable.
2. Describe trend, support and resistance, and what would prove the read wrong.
3. For a normal crypto pair, run `indicators.py` and say where it disagrees with
   the screenshot. An "OTC" asset is priced by the platform itself, so nothing
   here can check it: say that.
4. Do not give up/down calls for fixed-time bets. Give the break-even instead:
   1 / (1 + payout), so an 80% payout needs 55.6% wins just to break even.

## Day trade a coin

1. `crypto-coin` and `crypto-news`: trend, levels, and news due soon.
2. `crypto-scanner` for that coin. With no setup and no plan from the user, the
   answer is "no trade".
3. `crypto-exit` sets entry, stop, target and time limit.
4. `crypto-timemachine` tests the plan. If it says the trade loses after costs,
   lead with that.
5. `crypto-budget`, `crypto-liquidation`, then `crypto-risk`. A block is final:
   never raise a limit to get a trade through.
6. `crypto-broker ticket`. Show it and stop. Place it only after the user types
   yes to that ticket.
7. Run `dash`.

## Vibe trade an idea

`crypto-idealab` turns the user's words into exact rules. Show the rules first,
since the wording often allows more than one reading, then test them after costs
against random entries. Say how many ideas have been tried: with enough tries
one looks good by luck. An idea that fails is not offered as a trade.

## Review and close

`crypto-broker sync`, `crypto-journal`, then `dash`. Report the average result
after costs and the worst drop along with the win rate. Under 30 closed trades,
say it is too early to judge.

## Real money

Practice is the default. Never set `"paper": false`, and never ask for or accept
keys in chat. If the user wants real orders, show their practice record and
point them to "Live" in `crypto-broker`; they make that change themselves.
