"""Timed up/down practice with fake money, on real market prices.

Win: the stake times the payout. Lose: the whole stake. Same price: the stake comes back.
Everything is in crypto/timed.json, apart from the practice account and its journal.

Prices: the last Binance spot trade at or before the end. Where Binance is blocked, Hyperliquid's middle
price at the start and its one-minute candle at the end, so those trades end on a whole minute.
"""

import contextlib
import math
import os
import re
import time

import desk as d
import cryptocore as cc
import indicators as ind

START, PAYOUT, MINUTES, ENOUGH = 100.0, 0.92, 5, 100
HL = "https://api.hyperliquid.xyz/info"


@contextlib.contextmanager
def held():
    os.makedirs(cc.workdir(), exist_ok=True)
    with open(cc.wpath("timed.lock"), "w") as lock:
        if d.fcntl:
            d.fcntl.flock(lock, d.fcntl.LOCK_EX)
        yield


def load():
    doc = cc.read_json(cc.wpath("timed.json"), None) or {}
    return {"payout": doc.get("payout", PAYOUT), "bets": doc.get("bets", [])}


def save(doc):
    cc.write_json(cc.wpath("timed.json"), doc)


# ---------------------------------------------------------------- prices

down_until = 0          # after Binance fails to answer, do not wait for it again for ten minutes


def binance(path, **params):
    err = None
    for host in ind.HOSTS:
        try:
            return cc.HTTP.request("GET", host + "/api/v3/" + path, params=params, timeout=6, retries=0)
        except cc.CryptoError as e:
            err = e
    raise err


def hyperliquid(**body):
    return cc.HTTP.request("POST", HL, body=body)


def price_now(coin):
    """(source, price, the exchange's own time). Raises CryptoError when neither has the coin."""
    global down_until
    if time.monotonic() >= down_until:
        try:
            at = int(binance("time")["serverTime"])
            try:
                return "binance", float(binance("ticker/price", symbol=coin + "USDT")["price"]), at
            except cc.CryptoError:
                pass          # Binance answers but does not list this coin
        except cc.CryptoError:
            down_until = time.monotonic() + 600
    r = hyperliquid(type="l2Book", coin=coin) or {}
    bids, asks = (r.get("levels") or [[], []])[:2]
    if not bids or not asks:
        raise cc.CryptoError("No price for %s on Binance or Hyperliquid." % coin)
    return "hyperliquid", (float(bids[0]["px"]) + float(asks[0]["px"])) / 2, int(r["time"])


def price_at(source, coin, end):
    """The price at `end`; None when it is not known yet; 0 when nothing traded around then."""
    if source == "binance":
        if int(binance("time")["serverTime"]) < end + 1000:
            return None
        for back in (1000, 10000, 60000):
            rows = binance("aggTrades", symbol=coin + "USDT", startTime=end - back, endTime=end, limit=1000)
            if rows:
                return float(rows[-1]["p"])
        return 0
    now = int((hyperliquid(type="l2Book", coin=coin) or {}).get("time") or 0)
    if now < end + 2000:
        return None
    rows = hyperliquid(type="candleSnapshot", req={"coin": coin, "interval": "1m", "startTime": end - 300000, "endTime": end}) or []
    for r in rows:
        if r["t"] == end:
            return float(r["o"])
    if now < end + 65000:
        return None
    return float(rows[-1]["c"]) if rows else 0


# ---------------------------------------------------------------- trades

def parse(words, cap):
    """['up','btc','5m','1'] -> (coin, side, minutes, stake)"""
    if len(words) < 2 or not re.fullmatch(r"[a-z0-9]{1,20}", words[1]):
        raise ValueError("Which coin? Try: %s btc" % words[0])
    minutes, stake = None, None
    for w in words[2:]:
        m = re.fullmatch(r"(\d{1,3})(m|h)", w)
        if m and minutes is None:
            minutes = int(m.group(1)) * (60 if m.group(2) == "h" else 1)
        elif re.fullmatch(r"\$?\d+(\.\d{1,2})?", w) and stake is None:
            stake = float(w.lstrip("$"))
        else:
            raise ValueError("I don't understand \"%s\". Try: %s %s 5m 1 (the time, then dollars)." % (w, words[0], words[1]))
    minutes, stake = MINUTES if minutes is None else minutes, min(1.0, cap) if stake is None else stake
    if not 1 <= minutes <= 240:
        raise ValueError("The time must be from 1m to 4h.")
    if not 0 < stake <= cap:
        raise ValueError("The amount must be above zero and at most %s, your limit per trade." % d.money(cap))
    return cc.clean_coin(words[1]), words[0], minutes, stake


def check(doc, coin, stake):
    if any(b["coin"] == coin and not b.get("result") for b in doc["bets"]):
        raise ValueError("You already have a timed trade on %s. Wait for it to end." % coin)
    if stats(doc)["free"] < stake:
        raise ValueError("Your timed practice balance is too low for that.")


def ticket(coin, side, minutes, stake):
    doc = load()
    check(doc, coin, stake)
    source, price, _ = price_now(coin)
    return "\n".join([
        "TIMED PRACTICE TICKET (fake money)",
        "%s is %s after %s, for %s" % (coin, "HIGHER" if side == "up" else "LOWER", span(minutes), d.money(stake)),
        "Price now about %s. Your start price is taken when you type yes." % d.price(price),
        "Right: +%s. Wrong: -%s. Same price: money back." % (d.money(stake * doc["payout"]), d.money(stake)),
        "You must win over %.0f of 100 to make money at a %g%% payout." % (100 / (1 + doc["payout"]), doc["payout"] * 100)]
        + (["Binance has no price here, so this uses Hyperliquid, and the end is rounded up to a whole minute."] if source != "binance" else [])
        + ["Type yes to start it, or no to cancel."])


def span(minutes):
    return "%d minute%s" % (minutes, "" if minutes == 1 else "s")


def start(coin, side, minutes, stake):
    source, price, at = price_now(coin)
    end = at + minutes * 60000
    if source != "binance":
        end = -(-end // 60000) * 60000
    with held():
        doc = load()
        check(doc, coin, stake)
        doc["bets"].append({"id": "t%d-%s" % (at, coin), "coin": coin, "side": side, "stake": stake, "payout": doc["payout"],
                            "minutes": minutes, "source": source, "entry": price, "at": at, "end": end})
        save(doc)
    return "Started: %s %s from %s. Ends at %s." % (coin, side.upper(), d.price(price), clock(end))


def clock(ms):
    return time.strftime("%H:%M:%S UTC", time.gmtime(ms / 1000))


def settle():
    """Finish every trade whose time is up. Returns one line for each."""
    lines = []
    for b in [b for b in load()["bets"] if not b.get("result") and cc.now_ms() >= b["end"]]:
        try:
            price = price_at(b["source"], b["coin"], b["end"])
        except cc.CryptoError:
            continue          # no connection: try again later, the end price does not change
        if price is None:
            continue
        move = (price - b["entry"]) * (1 if b["side"] == "up" else -1) if price else 0
        result = "win" if move > 0 else "loss" if move < 0 else "tie" if price else "void"
        with held():
            doc = load()
            mine = next((x for x in doc["bets"] if x["id"] == b["id"] and not x.get("result")), None)
            if not mine:
                continue          # another window finished it
            mine.update(exit=price, result=result, pnl=round(b["stake"] * {"win": b["payout"], "loss": -1}.get(result, 0), 4))
            save(doc)
        lines.append("%s %s %s: %s to %s, %s." % (
            b["coin"], b["side"].upper(), {"win": "WON", "loss": "LOST", "tie": "TIED"}.get(result, "CANCELLED"), d.price(b["entry"]),
            d.price(price) if price else "no price", d.money(mine["pnl"], True) if result in ("win", "loss") else "money back"))
    return lines


def set_payout(word):
    try:
        p = float(word.rstrip("%"))
    except ValueError:
        p = 0
    if not 10 <= p <= 300:
        raise ValueError("Try: payout 92")
    with held():
        doc = load()
        doc["payout"] = p / 100
        save(doc)
    return "Payout is now %g%% for new timed trades. You must win over %.1f of 100 to make money." % (p, 100 / (1 + p / 100))


# ---------------------------------------------------------------- results

def stats(doc):
    done = [b for b in doc["bets"] if b.get("result") in ("win", "loss")]
    n, wins = len(done), sum(b["result"] == "win" for b in done)
    pnl = sum(b.get("pnl", 0) for b in doc["bets"])
    need = sum(1 / (1 + b["payout"]) for b in done) / n if n else 1 / (1 + doc["payout"])
    lo = hi = None
    if n:          # Wilson 95% range for the true win rate
        z, r = 1.96, wins / n
        mid, half = (r + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(r * (1 - r) / n + z * z / (4 * n * n)) / (1 + z * z / n)
        lo, hi = mid - half, mid + half
    if n < ENOUGH:
        verdict = "Too early to judge: %d of %d trades." % (n, ENOUGH)
    elif lo > need:
        verdict = "Better than break-even, by more than luck usually explains."
    elif hi < need:
        verdict = "Losing: below break-even by more than luck usually explains."
    else:
        verdict = "Cannot be told from luck. Your true win rate could be %.0f%% to %.0f%%." % (lo * 100, hi * 100)
    return {"n": n, "wins": wins, "rate": wins / n if n else None, "need": need, "pnl": pnl, "balance": START + pnl, "verdict": verdict,
            "free": START + pnl - sum(b["stake"] for b in doc["bets"] if not b.get("result"))}


def figures(doc):
    s = stats(doc)
    return [("Balance", d.money(s["balance"])), ("Win rate", "n/a" if s["rate"] is None else "%.1f%% of %d" % (s["rate"] * 100, s["n"])),
            ("Needed to break even", "%.1f%%" % (s["need"] * 100)), ("Result", d.money(s["pnl"], True))]


def rows(doc, count=15):
    out = []
    for b in reversed(doc["bets"][-count:]):
        out.append([b["coin"], b["side"], span(b["minutes"]).replace(" minutes", "m").replace(" minute", "m"), d.price(b["entry"]),
                    d.price(b["exit"]) if b.get("exit") else "", b.get("result") or "ends " + clock(b["end"]),
                    d.money(b["pnl"], True) if b.get("result") else d.money(b["stake"]) + " in"])
    return out


HEADS = ["Coin", "Side", "Time", "Start", "End", "Result", "Money"]


def report():
    doc = load()
    out = ["Timed practice (fake money, %g%% payout)" % (doc["payout"] * 100)] + ["%s: %s" % x for x in figures(doc)] + [stats(doc)["verdict"]]
    return "\n".join(out + ["  ".join(x for x in r if x) for r in rows(doc, 5)] + ([] if doc["bets"] else ["Start with: up btc"]))


def watch(tell):
    """Run forever: settle trades within about two seconds of their end and pass the results to tell()."""
    while True:
        time.sleep(2)
        try:
            lines = settle()
            if lines:
                tell("\n".join(lines))
        except Exception as e:          # a dropped connection must not end the loop
            print("Timed trades not updated: %s" % e, flush=True)
