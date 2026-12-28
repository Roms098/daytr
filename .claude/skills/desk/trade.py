"""Place and manage practice trades by typing, on the page or in a shell.

    python3 trade.py          a prompt: buy btc, sell eth stop 2%, close btc, help

Every order goes through the pack's own steps (plan, replay, size, liquidation, risk check), is shown
as a ticket, and is placed only when the user then types yes. Real money is refused here.
"""

import json
import re
import threading
import time

import desk as d
import cryptocore as cc
import auto
import timed

TICKET_MS = 5 * 60 * 1000          # an unanswered ticket is thrown away after this
VERBS = {"buy": "long", "long": "long", "sell": "short", "short": "short"}
HELP = """auto                 which coins say long, short or wait now
auto btc             the same for BTC, with a ready ticket if it is time
buy btc              plan a trade that wins if BTC rises
sell eth             plan a trade that wins if ETH falls
buy btc stop 2% target 3R hold 4h risk 0.5
                     choose the stop, target, time limit, dollars to risk
yes / no             answer the ticket on screen
close btc            get out now
stop btc 48900       move a stop closer (never further away)
up btc               timed practice: BTC is higher in 5 minutes
down eth 1m 1        lower in 1 minute, for $1 of fake money
timed                your timed win rate against break-even
payout 92            the payout % you see in the app
positions            open trades and their result now
account              practice balance
The size is worked out from your risk limit, so you never type a quantity.
Left out: stop is 2x the usual 15-minute move, target 2R, hold 8h."""


class Refused(Exception):
    pass


def run(folder, script, *args):
    """Output of one pack tool, or Refused with its own reason."""
    code, out, err = d.tool(folder, script, *args)
    if code:
        lines = [x for x in (err or out).strip().splitlines() if x.strip()]
        raise Refused(re.sub(r"^(error|problem):\s*", "", lines[-1], flags=re.I) if lines else "%s failed." % script)
    return out


def number(word, what):
    try:
        x = float(word.replace(",", "").lstrip("$"))
    except ValueError:
        x = 0
    if not 0 < x < float("inf"):
        raise Refused("%s needs a number above zero, not \"%s\"." % (what, word))
    return x


def coin_name(word):
    if not re.fullmatch(r"[A-Za-z0-9]{1,20}", word):
        raise Refused("\"%s\" is not a coin code. Try: buy btc" % word)
    return cc.clean_coin(word)


def parse_order(words):
    """['buy','btc','stop','2%'] -> the arguments for exit.py, and the dollars to risk or None."""
    if len(words) < 2:
        raise Refused("Which coin? Try: %s btc" % words[0])
    side, coin, rest = VERBS[words[0]], coin_name(words[1]), words[2:]
    if len(rest) % 2 or any(k not in ("stop", "target", "hold", "risk") for k in rest[::2]):
        raise Refused("I read \"%s %s\" but not \"%s\". You can add: stop 2%%, target 3R, hold 4h, risk 0.5. "
                      "The size is worked out from your risk limit. Orders fill at the market price." % (words[0], words[1], " ".join(rest)))
    if len(set(rest[::2])) != len(rest) // 2:
        raise Refused("One of those was given twice.")
    opt = dict(zip(rest[::2], rest[1::2]))
    stop, target, hold, risk = opt.get("stop", "atr:2"), opt.get("target", "2r"), opt.get("hold", "8h"), opt.get("risk")
    if stop.endswith("%"):
        stop = "pct:%g" % number(stop[:-1], "stop")
    elif not re.fullmatch(r"atr:\d+(\.\d+)?", stop):
        stop = "%.12g" % number(stop, "stop")
    if re.fullmatch(r"\d+(\.\d+)?r", target):
        target = target.upper()
    else:
        target = "%.12g" % number(target, "target")
    if not re.fullmatch(r"[1-9]\d*(m|h|d)", hold):
        raise Refused("hold looks like 90m, 8h or 2d.")
    return (["plan", coin, "--side", side, "--manual", "--stop", stop, "--target", target, "--hold", hold],
            coin, side, None if risk is None else "%.12g" % number(risk, "risk"))


def practice_only():
    if not cc.load_config().get("paper", True):
        raise Refused("crypto/config.json is set to real money. This terminal places practice trades only.")


def book():
    return cc.read_json(cc.wpath("positions.json"), None) or {}


def open_trade(coin):
    for p in book().get("positions", []):
        if p["coin"] == coin:
            if not p.get("paper", True):
                raise Refused("%s is a real-money position. Manage it in your exchange's app." % coin)
            return p
    return None


def signals_line(coin, side):
    """What the saved indicators say about this side, or nothing when they are missing or old."""
    doc = cc.read_json(cc.wpath("indicators.json"), None) or {}
    if cc.now_ms() - doc.get("as_of", 0) > 3600000:
        return ""
    for c in doc.get("coins", []):
        if c["coin"] == coin:
            last = [r["last"]["side"] for r in c["indicators"] if r["last"]]
            agree = last.count("buy" if side == "long" else "sell")
            return "Indicators: %d of %d last pointed this way (none has a proven edge)." % (agree, len(last)) if last else ""
    return ""


def ticket_text(o, mc, signals=""):
    P = lambda x: d.price(x, o.get("tick"))
    out = ["PRACTICE TICKET",
           "%s %s %s at the market, about %s" % ("Buy" if o["side"] == "long" else "Sell short", cc.fmt_qty(o["qty"], o.get("step")), o["coin"], P(o["entry"])),
           "Uses about %s, %dx leverage" % (d.money(o["margin"]), o["leverage"]),
           "Stop loss (SL) %s: lose about %s" % (P(o["stop"]), d.money(o["loss_at_stop_usd"])),
           "Take profit (TP) %s: make about %s" % (P(o["target"]), d.money(o["gain_at_target_usd"])),
           "Closes by %s at the latest" % d.when(o["exit_by"])]
    if mc:
        out.append("Replayed 10,000 times: target first %.0f%%, stop first %.0f%%, neither %.0f%%. Average after costs %+.2fR%s" % (
            mc["target"] * 100, mc["stop"] * 100, mc["open"] * 100, mc["avg_r"], ", so this trade loses on average." if mc["avg_r"] < 0 else "."))
    else:
        out.append("Not replayed: too little price history.")
    out.append(signals)
    out.extend("! " + w for w in (o.get("risk") or {}).get("warnings") or [] if "not replayed" not in w)
    out.append("Type yes to place it, or no to cancel.")
    return "\n".join(x for x in out if x)


class Terminal:
    """One user's prompt. Holds at most one question; yes only ever answers the one the user was shown."""

    def __init__(self):
        self.lock = threading.Lock()
        self.ask = None
        self.count = 0

    def handle(self, text, seen=None):
        """{"text", "ask": id of the open question or None, "changed": whether trades changed}."""
        with self.lock:
            changed = False
            try:
                out, changed = self.answer(text.strip().lower().split(), seen)
            except Refused as e:
                out = str(e)
            except (cc.CryptoError, ValueError) as e:
                out = str(e)
            if changed:
                d.screen(quiet=True)
            return {"text": out, "ask": self.ask["id"] if self.ask else None, "changed": changed}

    def question(self, **kw):
        self.count += 1
        self.ask = dict(kw, id="%d-%d" % (cc.now_ms(), self.count), at=time.monotonic())

    def answer(self, words, seen):
        ask, self.ask = self.ask, None          # any other command drops the open question
        if not words:
            self.ask = ask
            return "", False
        verb = words[0]
        if words == ["yes"]:
            if not ask:
                raise Refused("Nothing is waiting for a yes. Start with: buy btc")
            if seen != ask["id"]:
                raise Refused("That was not the latest ticket, so nothing was placed. Ask for it again.")
            if (time.monotonic() - ask["at"]) * 1000 > TICKET_MS:
                raise Refused("That ticket is over 5 minutes old, so nothing was placed. Ask for it again.")
            if ask["do"] == "timed":
                return timed.start(*ask["bet"]), True
            practice_only()
            if ask["do"] == "close":
                now = open_trade(ask["coin"])
                if not now or now["id"] != ask["position"]:
                    raise Refused("That %s trade is no longer open." % ask["coin"])
                return run("crypto-broker", "broker.py", "close", ask["coin"], "--yes", ask["coin"]).strip(), True
            out = run("crypto-broker", "broker.py", "place", "--yes", ask["fingerprint"])
            return out.strip().splitlines()[0] + "\nTo get out early: close %s" % ask["coin"].lower(), True
        if verb in ("no", "cancel"):
            return ("Cancelled. Nothing was placed." if ask else "Nothing to cancel."), False
        if verb in ("help", "?"):
            return HELP, False
        if verb in ("up", "down"):
            bet = timed.parse(words, float(cc.load_config()["max_loss_per_trade_usd"]))
            timed.settle()
            text = timed.ticket(*bet)
            self.question(do="timed", coin=bet[0], bet=bet)
            return text, False
        if verb == "timed" and len(words) == 1:
            return "\n".join(timed.settle() + [timed.report()]), True
        if verb == "payout":
            return timed.set_payout(words[1] if len(words) == 2 else ""), True
        if verb in ("positions", "account"):
            if verb == "positions":
                run("crypto-broker", "broker.py", "sync")
            return run("crypto-broker", "broker.py", verb).strip(), verb == "positions"
        if verb in VERBS:
            return self.order(words)
        if verb == "auto":
            return self.auto(words)
        if verb == "close":
            return self.close(words)
        if verb == "stop":
            if len(words) != 3:
                raise Refused("Try: stop btc 48900")
            practice_only()
            coin, new = coin_name(words[1]), "%.12g" % number(words[2], "stop")
            run("crypto-broker", "broker.py", "sync")
            if not open_trade(coin):
                raise Refused("No open trade on %s." % coin)
            return run("crypto-broker", "broker.py", "move-stop", coin, new).strip(), True
        raise Refused("I don't know \"%s\". Type help for the commands." % verb)

    def close(self, words):
        if len(words) != 2:
            raise Refused("Which coin? Try: close btc")
        practice_only()
        coin = coin_name(words[1])
        run("crypto-broker", "broker.py", "sync")          # the stop or target may already have closed it
        if not open_trade(coin):
            raise Refused("No open trade on %s." % coin)
        p = next(x for x in json.loads(run("crypto-broker", "broker.py", "positions", "--json"))["positions"] if x["coin"] == coin)
        self.question(do="close", coin=coin, position=p["id"])
        return "Close your %s %s now, at about %s? Result so far %s (%+.2fR), before the closing fee.\nType yes to close it, or no to keep it." % (
            coin, p["side"], d.price(p["mark"], p.get("tick")), d.money(p["unrealized_usd"], True), p["r_now"]), False

    def auto(self, words):
        """Long, short or wait. Only a coin whose signals have just agreed gets a ticket."""
        if len(words) > 2:
            raise Refused("Try: auto, or auto btc")
        now = cc.now_ms()
        if len(words) == 1:
            good, bad = auto.look(auto.COINS, now)
            if not good:
                raise Refused("The prices did not load, so there is no answer. %s" % bad[0])
            cc.write_json(cc.wpath("auto.json"), {"as_of": now, "coins": good})
            ready = [r["coin"].lower() for r in good if r["state"] in ("long", "short")]
            return "\n".join(["%s: %s (%s)" % (r["coin"], auto.word(r), auto.why(r)) for r in good]
                             + (["%d coins did not load." % len(bad)] if bad else [])
                             + ["For a ticket with SL and TP, type: auto %s" % ready[0] if ready else "Nothing to do now. Waiting is fine.", auto.record_line()]), True
        good, bad = auto.look([coin_name(words[1])], now)
        if bad:
            raise Refused(bad[0])
        r = good[0]
        if r["state"] not in ("long", "short"):
            return auto.explain(r), False
        plan = ["plan", r["coin"], "--side", r["state"], "--manual", "--stop", "pct:%.4g" % r["stop_pct"], "--target", "%gR" % auto.ind.TARGET_R, "--hold", auto.HOLD]
        return self.order(words, (plan, r["coin"], r["state"], None), "AUTO: %s. %s" % (auto.word(r), auto.record_line()))

    def order(self, words, parsed=None, note=""):
        plan, coin, side, risk = parsed or parse_order(words)
        practice_only()
        run("crypto-broker", "broker.py", "sync")
        held = open_trade(coin)
        if held:
            if held["side"] != side and len(words) == 2 and not parsed:
                return self.close(["close", coin])
            raise Refused("You already have a %s %s open. Close it first: close %s" % (coin, held["side"], coin.lower()))
        run("crypto-exit", "exit.py", *plan)
        code, out, _ = d.tool("crypto-timemachine", "timemachine.py", "run", "--json")
        mc = json.loads(out).get("mc") if code == 0 else None
        run("crypto-budget", "size.py", *(["--risk", risk] if risk else []))
        d.tool("crypto-liquidation", "liq.py", "check")          # its verdict is stamped on the order; the risk check reads it
        code, out, err = d.tool("crypto-risk", "check.py", "--json")
        try:
            verdict = json.loads(out)[0]
        except (ValueError, IndexError, KeyError):
            raise Refused((err or out).strip()[-300:] or "The risk check failed.")
        if verdict["verdict"] != "PASS":
            raise Refused("BLOCKED by your risk rules, nothing was placed:\n" + "\n".join("- " + r for r in verdict["reasons"]))
        code, out, err = d.tool("crypto-broker", "broker.py", "ticket", "--json")
        t = json.loads(out) if out.strip().startswith("{") else {}
        o = t.get("order") or {}
        if code or not t.get("ready") or not t.get("paper") or (o.get("coin"), o.get("side")) != (coin, side):
            raise Refused("No ticket: %s." % ("; ".join(t.get("why_not") or []) or (err or "the order changed while it was being checked").strip()[-200:]))
        self.question(do="place", coin=coin, fingerprint=t["fingerprint"])
        return ticket_text(o, mc, note or signals_line(coin, side)), False


def main():
    d.init_config()
    term, seen = Terminal(), None
    def tell(text):
        d.screen(quiet=True)
        print("\n%s\ndesk> " % text, end="", flush=True)
    threading.Thread(target=timed.watch, args=(tell,), daemon=True).start()
    print("Practice trading. Balance and limits are in crypto/config.json. Type help, or quit to leave.")
    while True:
        try:
            line = input("desk> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if line.lower() in ("quit", "exit", "q"):
            return
        if line.lower().split()[:1] and line.lower().split()[0] in VERBS:
            print("Checking the trade (a few seconds)...", flush=True)
        r = term.handle(line, seen)
        seen = r["ask"]
        print(r["text"])


if __name__ == "__main__":
    main()
