"""How the orderflow calls (3 imbalances in a row, absorption) did on past one-second candles, after costs.

    python3 flowtest.py --days 7 BTC ETH SOL XRP      about 600 requests per coin per week

Same trade for every call: in at the next open, stop 2 ATR, target 2R, out after 96 candles. Compare with
"random", which enters at the same number of random candles. Prints one line per call and timeframe.
"""

import argparse
import random
from concurrent.futures import ThreadPoolExecutor

import indicators as ind
import cryptocore as cc


def main():
    p = argparse.ArgumentParser()
    p.add_argument("coins", nargs="+")
    p.add_argument("--days", type=int, default=7)
    a = p.parse_args()
    now = cc.now_ms() // 900000 * 900000
    spans = [(t, t + 999999) for t in range(now - a.days * 86400000, now, 1000000)]
    results, orig = {}, cc.net_r
    for coin in a.coins:
        cells = {"5m": {}, "15m": {}}
        with ThreadPoolExecutor(12) as pool:
            for part in pool.map(lambda s: ind.klines(coin + "USDT", "1s", s[0], min(s[1], now - 1)), spans):
                for r in part or []:
                    vol, usd, bvol, busd = float(r[5]), float(r[7]), float(r[9]), float(r[10])
                    if vol <= 0:
                        continue
                    for tf, c in cells.items():
                        x = c.setdefault(int(r[0]) // ind.TFS[tf] * ind.TFS[tf], [[float(r[1]), float(r[2]), float(r[3]), 0], []])
                        x[0][1], x[0][2], x[0][3] = max(x[0][1], float(r[2])), min(x[0][2], float(r[3])), float(r[4])
                        x[1].extend((0, side, u / v, u) for side, v, u in ((1, bvol, busd), (0, vol - bvol, usd - busd)) if v > 1e-9 and u > 0)
        for tf, c in cells.items():
            bars = ind.load(coin + "USDT", tf, now, pages=3)
            x, calls = ind.compute(bars), dict((t, ind.flow_calls(v[1], v[0])) for t, v in c.items())
            sig = dict((k, [calls.get(b[cc.T], {}).get(k, 0) for b in bars]) for k in ("stack", "absorb"))
            sig["breakout"] = [s if b[cc.T] in calls else 0 for b, s in zip(bars, x["signals"]["orderflow"])]
            rng, inside = random.Random(1), [i for i, b in enumerate(bars) if b[cc.T] in calls]
            sig["random"] = [0] * len(bars)
            for i in rng.sample(inside, min(len(inside), max(1, sum(map(abs, sig["stack"]))))):
                sig["random"][i] = rng.choice((1, -1))
            for k, one in sig.items():
                got = results.setdefault((tf, k), [])

                def keep(*args):
                    got.append(orig(*args))
                    return got[-1]
                cc.net_r = keep
                try:
                    ind.record(bars, x["atr"], one)
                finally:
                    cc.net_r = orig
    for (tf, k), rs in sorted(results.items()):
        if rs:
            avg, half = sum(rs) / len(rs), 1.645 * cc.stdev(rs) / len(rs) ** 0.5 if len(rs) > 1 else 0
            cc.out("%-4s %-9s %4d trades  %+.3fR  (90%% range %+.3f to %+.3f)  %.1f%% wins" % (tf, k, len(rs), avg, avg - half, avg + half, 100 * sum(x > 0 for x in rs) / len(rs)))


if __name__ == "__main__":
    main()
