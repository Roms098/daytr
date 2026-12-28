"""The desk's screen: one self-contained page (crypto/desk.html) and a text version for the terminal."""

import base64
import json
import os
import shutil
import sys

import cryptocore as cc
import desk as d
import indicators as ind
import auto
import live as lv
import timed

HERE = os.path.dirname(os.path.abspath(__file__))
esc = d.esc

CSS = """
:root{color-scheme:dark;--bg:#1d1a17;--card:#2b2722;--rule:#463f37;--ink:#f2ece4;--mute:#b8ad9f;--cmd:#ff9a6b;--up:#1fae93;--down:#ee6352;--e9:#d9772b;--e21:#4b93ee;--e55:#d45c9c;--trend:#f2ece4;--imb:#8cc8ff}
*{box-sizing:border-box}[hidden]{display:none!important}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.4 Plex,"Arial Narrow",sans-serif;font-variant-numeric:tabular-nums}
button,input{font:inherit;color:inherit}button{cursor:pointer}:focus-visible{outline:2px solid var(--cmd);outline-offset:1px}
.bar{position:sticky;top:0;z-index:3;background:var(--bg);border-bottom:1px solid var(--rule)}
.cmd{display:flex;align-items:center;gap:10px;padding:0 12px;border-bottom:1px solid var(--rule)}.cmd label{color:var(--cmd);font-weight:600;font-size:18px}
.cmd input{flex:1;min-width:0;height:46px;background:none;border:0;color:var(--cmd);font-size:18px;outline:0}.cmd input::placeholder{color:var(--mute)}.cmd:focus-within{box-shadow:inset 0 -2px var(--cmd)}
.mode{font-weight:600;color:var(--bg);background:var(--cmd);padding:2px 8px}.mode.live{background:var(--down)}
#said{padding:8px 12px;color:var(--cmd);border-bottom:1px solid var(--rule);white-space:pre-wrap;overflow-wrap:anywhere;max-height:55vh;overflow-y:auto}
.act{display:flex;gap:8px;margin:0 0 10px}.act button{flex:1;max-width:220px;min-height:48px;background:none;border:1px solid var(--rule);font-weight:600}.act .b{border-color:var(--up);color:var(--up)}.act .s{border-color:var(--down);color:var(--down)}
.coins{display:flex;overflow-x:auto}.coins button{background:none;border:0;border-right:1px solid var(--rule);border-bottom:3px solid transparent;padding:7px 16px;text-align:left;min-height:48px;white-space:nowrap}
.coins button[aria-pressed=true]{border-bottom-color:var(--cmd);background:var(--card)}.coins b{margin-right:8px}
.warn{margin:0;padding:8px 12px;background:var(--down);color:#1d1a17;font-weight:600}
main{display:grid;gap:1px;background:var(--rule);grid-template-columns:minmax(0,2.2fr) minmax(320px,1fr)}
main>section{background:var(--card);padding:12px;min-width:0}.wide{grid-column:1/-1}.half{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:var(--rule);grid-column:1/-1}.half>section{background:var(--card);padding:12px;min-width:0}
h2{font-size:17px;margin:0 0 6px;font-weight:600}h2 span{font-weight:400;font-size:14px;color:var(--mute);margin-left:8px}p{margin:0 0 8px}.mute,.empty{color:var(--mute)}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:5px 14px 5px 0;border-top:1px solid var(--rule);white-space:nowrap}thead th{border-top:0;color:var(--mute);font-weight:400;font-size:14px}td:last-child{white-space:normal;min-width:150px}
.sig{border-top:1px solid var(--rule);padding:8px 0}.sig b{display:inline-block;min-width:120px}.sig p{margin:2px 0 0;color:var(--mute)}.sig .buy{color:var(--up);font-weight:600}.sig .sell{color:var(--down);font-weight:600}
.acct{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:4px 16px;margin:0}.acct dt{color:var(--mute);font-size:14px}.acct dd{margin:0 0 6px;font-size:20px;font-weight:600}.acct .hit-limit{color:var(--down)}
svg{width:100%;height:auto;display:block}.chart svg{min-width:760px}svg text{fill:var(--mute);font-size:13px}.plot{position:relative}
.up{fill:var(--up);stroke:var(--up)}.down{fill:var(--down);stroke:var(--down)}.grid{stroke:var(--rule)}.l{fill:none;stroke-width:2}svg .tag{font-weight:600;stroke:none}svg .tag.up{fill:var(--up)}svg .tag.down{fill:var(--down)}.hit{fill:transparent}.hit:hover{fill:var(--mute);fill-opacity:.18}
.read{min-height:42px;margin:0;color:var(--mute)}.key{display:flex;flex-wrap:wrap;gap:2px 16px;color:var(--mute);font-size:14px;margin-bottom:4px}.key i{display:inline-block;width:18px;border-top:3px solid;margin-right:6px;vertical-align:middle}
svg.fp .fc{stroke:none}svg.fp .bk{fill:var(--card)}svg.fp .sigt{font-weight:700;font-size:15px}svg.fp .ft{fill:var(--ink);text-anchor:middle}svg.fp .im,.im{fill:var(--imb);color:var(--imb);font-weight:700}svg.fp tspan.im{text-decoration:underline}svg.fp .poc{fill:none;stroke:var(--ink);stroke-width:2}svg.fp .dup{fill:var(--up)}svg.fp .ddown{fill:var(--down)}
.foot{font-size:13px}.foot td,.foot th{padding:2px 7px;text-align:center;border:1px solid var(--rule);white-space:nowrap}.foot td:last-child{white-space:nowrap;min-width:0}.foot tbody th{position:sticky;left:0;background:var(--card)}.foot td.poc{outline:2px solid var(--cmd);outline-offset:-2px}.foot b.b{color:var(--up)}.foot b.s{color:var(--down)}
.base{stroke:var(--mute);stroke-dasharray:3 4}.line{fill:none;stroke:var(--cmd);stroke-width:2}.dot{fill:var(--cmd)}.cross{stroke:var(--mute)}#tip{position:absolute;top:0;background:var(--ink);color:var(--bg);padding:3px 8px;font-size:14px;pointer-events:none}
nav{display:none}
@media(max-height:480px){.bar{position:static}}
@media(max-width:820px){main,.half{grid-template-columns:minmax(0,1fr)}body{padding-bottom:calc(58px + env(safe-area-inset-bottom))}
.js [data-tab]{display:none}.js[data-show=chart] [data-tab=chart],.js[data-show=flow] [data-tab=flow],.js[data-show=trades] [data-tab=trades],.js[data-show=market] [data-tab=market]{display:block}
.js .half{display:contents}nav{display:grid;grid-template-columns:repeat(5,1fr);position:fixed;bottom:0;left:0;right:0;z-index:3;background:var(--bg);border-top:1px solid var(--rule);padding-bottom:env(safe-area-inset-bottom)}
nav button{background:none;border:0;border-top:3px solid transparent;min-height:56px;color:var(--mute)}nav button[aria-pressed=true]{color:var(--cmd);border-top-color:var(--cmd);font-weight:600}}
"""

JS = """
const HERE=location.protocol=='http:'&&location.hostname=='127.0.0.1'||location.hostname=='localhost';const R=document.documentElement,$=q=>[...document.querySelectorAll(q)],said=document.getElementById('said'),box=document.getElementById('c');R.classList.add('js');
const say=t=>{said.textContent=t;said.hidden=!t},right=()=>$('.new').forEach(x=>x.scrollLeft=x.scrollWidth);let coin=($('[data-pick]')[0]||{dataset:{}}).dataset.pick;
function tab(t){R.dataset.show=t;$('nav button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.go==t));right();if(innerWidth>820){const e=document.querySelector('[data-tab='+t+']');e&&e.scrollIntoView({block:'center'})}else scrollTo(0,0)}
function pick(c){coin=c;$('[data-coin]').forEach(e=>e.hidden=e.dataset.coin!=c);$('[data-pick]').forEach(b=>{b.setAttribute('aria-pressed',b.dataset.pick==c);if(b.dataset.pick==c)b.parentNode.scrollLeft=b.offsetLeft-b.parentNode.offsetLeft-40});right();if(typeof liveTick=='function'&&PH)setTimeout(liveTick,0)}
$('[data-pick]').forEach(b=>b.onclick=()=>pick(b.dataset.pick));$('nav button').forEach(b=>b.onclick=()=>tab(b.dataset.go));
$('.hit').forEach(h=>['pointerenter','click'].forEach(n=>h.addEventListener(n,()=>{h.closest('[data-coin]').querySelector('.read').textContent=h.dataset.t})));
document.getElementById('f').onsubmit=e=>{e.preventDefault();const t=box.value.trim(),u=t.toUpperCase(),w=u.split(/\\s+/);box.value='';if(!t)return;if(HERE&&/^(buy|sell|long|short|close|stop|yes|no|cancel|positions|account|help|up|down|timed|payout|auto)\\b/i.test(t))return order(t);if(ask)return say(said.textContent.split('\\n\\n')[0]+'\\n\\nAnswer yes or no first.');say('');
if($('[data-pick]').some(b=>b.dataset.pick==u)){pick(u);return tab(R.dataset.show=='live'?'live':'chart')}
const go={LIVE:'live',BOOK:'live',LOG:'live',CHART:'chart',FLOW:'flow',ORDERFLOW:'flow',TRADES:'trades',POSITIONS:'trades',MARKET:'market',NEWS:'market',SETUPS:'market'}[u];if(go)return tab(go);
if(['DAY','CHART','VIBE','REVIEW','OPEN','CLOSE','BUY','SELL','LONG','SHORT'].includes(w[0])){const x='/desk '+t.toLowerCase().replace(/^(day|chart) (.+)/,(m,a,b)=>a+' '+b.toUpperCase());const ask='Send this to Claude: '+x;
return navigator.clipboard?navigator.clipboard.writeText(x).then(()=>say(ask+' (copied)'),()=>say(ask)):say(ask)}
if(u=='SCAN'){if(!HERE)return say('Send this to Claude: /desk');return fetch('/scan',{method:'POST',headers:{'X-Desk':'1'}}).then(()=>say('Scanning. The page updates in about half a minute.'),()=>say('Termux has stopped. Run ./start.sh again.'))}
say('Not a command. Try a coin on screen, chart, flow, trades, market, scan, or day BTC.'+(HERE?' For trading, type help.':''))};
let ask=null,waiting=false;
async function order(t){if(waiting)return say('Still checking the last one.');waiting=true;say(/^(buy|sell|long|short|auto \\w)/i.test(t)?'Checking the trade: plan, 10,000 replays, size, risk rules...':'Working...');const seen=ask;ask=null;
try{const r=await fetch('/cmd',{method:'POST',headers:{'X-Desk':'1'},body:JSON.stringify({text:t,seen})});if(!r.ok)throw 0;const a=await r.json();ask=a.ask;say(a.text);if(a.changed)await fresh()}catch(e){say('No answer from Termux, so it is not known whether that went through. Run ./start.sh if it stopped, then type positions.')}
waiting=false;box.placeholder=ask?'yes or no':PH;if(ask)box.focus()}
const PH=box.placeholder;$('[data-act]').forEach(b=>{b.closest('.act').hidden=!HERE;b.onclick=()=>order(b.dataset.act+' '+coin)});
async function fresh(){const n=new DOMParser().parseFromString(await(await fetch('/')).text(),'text/html');if(n.documentElement.dataset.scan!=R.dataset.scan)return false;const a=$('section[data-tab=trades],section.fresh'),b=[...n.querySelectorAll('section[data-tab=trades],section.fresh')];a.forEach((e,i)=>e.innerHTML=b[i].innerHTML);eq();return true}
document.addEventListener('keydown',e=>{if(e.key=='/'&&document.activeElement!=box){e.preventDefault();box.focus()}});
const SIM=R.dataset.sim=='1',live=document.getElementById('live');
async function tick(){if(document.hidden)return;let ok=0;const stop=new AbortController(),late=setTimeout(()=>stop.abort(),6000);try{const r=await fetch('https://data-api.binance.vision/api/v3/ticker/price?symbols='+encodeURIComponent(JSON.stringify($('[data-pick]').map(b=>b.dataset.pick+'USDT'))),{signal:stop.signal}),all=await r.json();
$('[data-pick]').forEach(b=>{const p=+(all.find(x=>x.symbol==b.dataset.pick+'USDT')||{}).price;if(p>0){b.querySelector('span').textContent=p.toLocaleString('en-US',{minimumFractionDigits:p<100?3:1,maximumFractionDigits:p<.01?7:p<1?5:p<100?3:1});ok++}})}catch(e){}clearTimeout(late);
live.textContent=ok?'Coin prices are live. Everything else is from the scan.':'Prices are from the scan. Live prices cannot load here.';return ok}
if(!SIM&&$('[data-pick]').length)tick().then(ok=>ok&&setInterval(tick,5000));let was={};try{was=JSON.parse(sessionStorage.desk||'{}')}catch(e){}
if($('[data-pick]').some(b=>b.dataset.pick==was.coin))coin=was.coin;if(coin)pick(coin);if(innerWidth>820)R.dataset.show='live';else tab(was.tab||'live');right();scrollTo(0,was.y||0);
if(HERE){let stamp,news;setInterval(async()=>{try{const s=await(await fetch('/state')).json();if(news!=s.news_id&&!waiting&&!ask){if(news!=null||s.news_new)say(s.news);news=s.news_id}if(stamp&&s.stamp!=stamp&&!waiting){if(await fresh()){stamp=s.stamp;return}if(s.busy||box.value||ask)return;try{sessionStorage.desk=JSON.stringify({coin,tab:R.dataset.show,y:scrollY})}catch(e){}location.reload()}stamp=stamp||s.stamp}catch(e){}},3000)}
"""


def fonts():
    out = ""
    for weight in ("400", "600"):
        with open(os.path.join(HERE, "font", weight + ".woff2"), "rb") as fh:
            out += "@font-face{font-family:Plex;font-weight:%s;src:url(data:font/woff2;base64,%s) format('woff2')}" % (
                weight, base64.b64encode(fh.read()).decode())
    return out


def age(doc, now):
    if not doc:
        return "not scanned yet"
    return "scanned " + d.when(doc["as_of"]) + (" (OLD, refresh before using)" if now - doc["as_of"] > 3600000 else "")


def signed_r(v):
    return "n/a" if v is None else "%+.2fR" % v


def account(s):
    return [("Balance", d.money(s["balance"])), ("Today", d.money(s["today"], True)),
            ("Loss room today", d.money(s["loss_left"]) if s["loss_left"] > 0 else "STOP: daily limit reached"),
            ("Win rate", "n/a" if s["win_rate"] is None else "%.0f%% of %d" % (s["win_rate"] * 100, len(s["trades"]))),
            ("Average trade", signed_r(s["avg_r"])), ("Worst drop", d.money(s["drawdown"]))]


def warnings(s, notes, simulated):
    out = (["SIMULATED MARKET: every price on this page is made up."] if simulated else []) + list(notes)
    if s["live_closes"]:
        out.append("%d real-money trades are left out of these practice results." % s["live_closes"])
    return out


def position_rows(positions):
    return [["PRACTICE" if p.get("paper", True) else "REAL", p["coin"], p["side"], d.price(p["entry"], p.get("tick")),
             d.price(p["mark"], p.get("tick")) if p.get("mark") else "no price",
             "n/a" if p.get("unrealized_usd") is None else "%s (%+.2fR)" % (d.money(p["unrealized_usd"], True), p["r_now"]),
             d.price(p["stop"], p.get("tick")), d.price(p["target"], p.get("tick")), d.when(p["exit_by"])] for p in positions]


def setup_rows(scout):
    return [[c["coin"], c["side"], c["setup"]] + [d.price(c["plan"][k], c["plan"].get("tick")) for k in ("entry", "stop", "target")]
            + [signed_r((c.get("backtest") or {}).get("avg_r"))] for c in (scout or {}).get("candidates", [])]


def mover_rows(pulse):
    p = pulse or {}
    return [[m["coin"], d.price(m["price"], m.get("tick")), "%+.1f%%" % (m["change"] * 100), (m.get("headline") or {}).get("title", "")]
            for m in p.get("up", []) + p.get("down", [])]


def mood(pulse):
    m = (pulse or {}).get("mood") or {}
    out = ""
    if m.get("btc"):
        out += "BTC %+.1f%% in 24h, " % (m["btc"]["change"] * 100)
    if m.get("of"):
        out += "%d of %d coins up. " % (m["up"], m["of"])
    if m.get("fng") is not None:
        out += "Fear & Greed %s, %s." % (m["fng"], m["fng_label"].lower())
    return out


def signal_html(r):
    last = r["last"]
    side = last["side"] if last else ""
    return '<div class="sig"><b>%s</b> <span class="%s">%s</span><p>%s</p><p>Past: %s</p></div>' % (
        esc(r["name"]), side, esc(ind.last_words(last)), esc(r["now"]), esc(ind.record_words(r["record"])))


def render(s, cfg, positions, pulse, scout, now, notes, simulated=False, ind_doc=None, timed_doc=None, auto_doc=None, calls=None):
    live = not cfg.get("paper", True)
    coins = (ind_doc or {}).get("coins", [])
    per = lambda f: "".join('<div data-coin="%s">%s</div>' % (esc(c["coin"]), f(c)) for c in coins)
    none = '<p class="empty">No chart yet. Send Claude /desk to scan the market.</p>'
    chart = per(lambda c: '<h2>%s, %s candles<span>%s</span></h2><div class="key"><span><i style="color:var(--e9)"></i>EMA 9</span><span><i style="color:var(--e21)"></i>EMA 21</span>'
                '<span><i style="color:var(--e55)"></i>EMA 55</span><span><i style="border-top-style:dashed"></i>Adaptive trend</span><span>▲ buy, ▼ sell: E EMA, S Sniper, T Trend, F Orderflow</span></div>'
                '<div class="scroll new chart">%s</div><p class="read">Tap a candle for its numbers.</p>' % (
                    esc(c["coin"]), esc(c["tf"]), esc(age(ind_doc, now)), c.get("chart_html", none))) or none
    signals = per(lambda c: '<h2>%s signals<span>past results are after costs</span></h2>%s<p class="mute">Check a signal before trading it: send Claude /desk day %s</p>' % (
        esc(c["coin"]), "".join(signal_html(r) for r in c["indicators"]), esc(c["coin"]))) or none
    flow = per(lambda c: '<h2>%s orderflow<span>dollars sold × bought at each price</span></h2><p class="tf" hidden><button type="button" data-ftf="5m" aria-pressed="false">5m</button><button type="button" data-ftf="15m" aria-pressed="true">15m</button></p><p class="mute">From the scan%s.</p><div class="fbox">%s</div><p class="mute">Green: more bought. Red: more sold. Stronger colour: more traded. Boxed: busiest price. <b class="im">Blue</b>: at least 3 times the other side one price away. ▲ BUY and ▼ SELL appear only on finished candles and never change. Strong: 3 blue prices in a row, judged on that candle alone. Absorbed: one side led but price went the other way. Breakout: one side led on busy volume and price left its last 5 candles. Past result: average per trade after costs in one week on BTC, ETH, SOL and XRP, 1R is the amount risked. That is a short test, and no signal here clearly beat random entries. Δ bought minus sold, Σ total.</p>' % (
        esc(c["coin"]), "" if c["symbol"] in ind.FINE else ", rough because it uses 1-minute candles", c.get("foot_html", none))) or none
    bets = timed_doc or {"payout": timed.PAYOUT, "bets": []}
    trades = d.table(["Mode", "Coin", "Side", "Entry", "Now", "Result", "SL", "TP", "Out by"], position_rows(positions),
                     "No open trades. In Termux, type buy btc. Or send Claude /desk day BTC.")
    closed = [[d.when(e["at"]), e["coin"], e["side"], d.money(e["pnl_usd"], True), signed_r(e["r"]), e["reason"]] for e in reversed(s["trades"][-15:])]
    acct = "".join('<div><dt>%s</dt><dd%s>%s</dd></div>' % (esc(k), ' class="hit-limit"' if v.startswith("STOP") else "", esc(v)) for k, v in account(s))
    picks = "".join('<button type="button" data-pick="%s" aria-pressed="false"><b>%s</b><span>%s</span></button>' % (
        esc(c["coin"]), esc(c["coin"]), esc(d.price(c["price"]))) for c in coins)
    return """<!doctype html><html lang="en" data-sim="%d" data-scan="%d"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>Crypto terminal</title><meta name="claude:search" content="Crypto trading terminal for practice money. Shows candles with four indicators, orderflow by price, open and closed practice trades, setups, movers and news, with coin tabs and a command line on a warm dark screen."><meta name="theme-color" content="#1d1a17"><style>%s%s</style></head><body>
<div class="bar"><form class="cmd" id="f"><label for="c">Go</label><input id="c" autocomplete="off" autocapitalize="off" enterkeyhint="go" spellcheck="false" placeholder="buy btc, ETH, trades, help"><span class="mode%s">%s</span></form>
<div id="said" role="status" hidden></div>%s<div class="coins">%s</div></div>
<main>%s<section data-tab="chart"><div class="act" hidden><button type="button" class="b" data-act="buy">Buy, price up</button><button type="button" class="s" data-act="sell">Sell, price down</button></div><div class="act" hidden><button type="button" data-act="auto">Auto</button><button type="button" data-act="up">Up, 5 min</button><button type="button" data-act="down">Down, 5 min</button></div>%s<p class="mute" id="live">Prices are from the scan.</p></section>
<section data-tab="chart">%s</section>
<section data-tab="chart" class="wide"><h2>Long, short or wait<span>%s</span></h2><p class="mute">%s</p>%s</section>
<section data-tab="flow" class="wide">%s</section>
<section data-tab="trades" class="wide"><h2>Practice account<span>updated %s</span></h2><dl class="acct">%s</dl></section>
<section data-tab="trades" class="wide"><h2>Open trades</h2>%s</section>
<section data-tab="trades" class="wide"><h2>Timed practice<span>fake money, %g%% payout</span></h2><dl class="acct">%s</dl><p class="mute">%s</p>%s</section>
<section data-tab="trades" class="wide"><h2>Closed trades</h2>%s</section>
<div class="half"><section data-tab="market"><h2>Setups<span>%s</span></h2><p class="mute">%s None of these has a proven edge.</p>%s</section>
<section data-tab="market"><h2>Movers and news<span>%s</span></h2><p class="mute">%s</p>%s</section></div></main>
<nav aria-label="Screens">%s</nav><script>%s%s</script></body></html>""" % (
        simulated, sum((x or {}).get("as_of", 0) for x in (ind_doc, pulse, scout)), fonts(), CSS + lv.CSS, " live" if live else "", "REAL MONEY" if live else "PRACTICE",
        "".join('<p class="warn">%s</p>' % esc(w) for w in warnings(s, notes, simulated)), picks, lv.html(s, positions, lv.events(cc.read_ledger(), bets["bets"], calls or []), trades, ind_doc, now), chart, signals,
        esc(age(auto_doc, now)), esc(auto.record_line()), d.table(["Coin", "Now", "SL", "TP", "Why"], auto.rows(auto_doc) if auto_doc else [], "Not checked yet. In Termux, type auto."), flow, d.when(now), acct,
        trades,
        bets["payout"] * 100, "".join("<div><dt>%s</dt><dd>%s</dd></div>" % (esc(k), esc(v)) for k, v in timed.figures(bets)), esc(timed.stats(bets)["verdict"]),
        d.table(timed.HEADS, timed.rows(bets), "No timed trades yet. In Termux, type up btc."),
        d.table(["Closed", "Coin", "Side", "Result", "R", "Why"], closed, "No closed trades yet."),
        esc(age(scout, now)), esc((scout or {}).get("regime_read") or ""),
        d.table(["Coin", "Side", "Setup", "Entry", "Stop", "Target", "Past result"], setup_rows(scout), "No setups right now. Not trading is fine."),
        esc(age(pulse, now)), esc(mood(pulse)), d.table(["Coin", "Price", "24h", "Headline"], mover_rows(pulse), "No market scan yet."),
        "".join('<button type="button" data-go="%s" aria-pressed="false">%s</button>' % (k, v) for k, v in (
            ("live", "Live"), ("chart", "Chart"), ("flow", "Orderflow"), ("trades", "Trades"), ("market", "Market"))), d.JS, JS + lv.JS)


# ---------------------------------------------------------------- text screen

def text(s, cfg, positions, pulse, scout, now, notes, simulated=False, ind_doc=None, timed_doc=None, auto_doc=None, calls=None, color=False):
    """The same screen for a shell. At most `width` characters across."""
    width = max(40, min(shutil.get_terminal_size((78, 24)).columns, 100))
    paint = lambda code, x: "\033[%sm%s\033[0m" % (code, x) if color else x
    clean = lambda x: "".join(ch for ch in str(x) if ch.isprintable())        # a headline cannot send control codes
    cut = lambda x: clean(x) if len(clean(x)) <= width else clean(x)[:width - 3] + "..."
    out = []
    head = lambda t, more="": out.append("\n" + paint("1;33", t) + ("  " + clean(more)[:width - len(t) - 2] if more else ""))

    def rows(heads, body, empty):
        if not body:
            out.append(empty)
            return
        size = [max(len(clean(r[i])) for r in [heads] + body) for i in range(len(heads))]
        for r in [heads] + body:
            out.append(cut("  ".join(clean(x).ljust(w) for x, w in zip(r, size)).rstrip()))

    out.append(paint("1;33", "CRYPTO TERMINAL") + "  %s  %s" % ("PRACTICE" if cfg.get("paper", True) else "REAL MONEY", d.when(now)))
    out.append("=" * width)
    out.extend(paint("1;31", "! " + cut(w)) for w in warnings(s, notes, simulated))
    acct = ["%s %s" % x for x in account(s)]
    per = 3 if width >= 70 else 2
    out.extend(cut("   ".join(acct[i:i + per])) for i in range(0, len(acct), per))
    head("SIGNALS", age(ind_doc, now))
    for c in (ind_doc or {}).get("coins", [])[:3]:
        out.append(paint("1", "%s %s" % (c["coin"], d.price(c["price"]))) + "  %s candles" % c["tf"])
        for r in c["indicators"]:
            side = r["last"]["side"] if r["last"] else ""
            words = ind.last_words(r["last"]).replace(" candles ago", " ago").replace(" candle ago", " ago")
            words = words if width >= 64 else words.replace("on the last candle", "now")
            past = "past %s, %d trades" if width >= 64 else "%s of %d"
            out.append("  %-15s %s %s" % (r["name"], paint("32" if side == "buy" else "31" if side else "0", words.ljust(24 if width >= 64 else 12)),
                                          past % (signed_r(r["record"]["avg_r"]), r["record"]["n"])))
    if not (ind_doc or {}).get("coins"):
        out.append("No readings yet.")
    more = [r for r in ind.newest(ind_doc or {}) if r[0] not in [c["coin"] for c in (ind_doc or {}).get("coins", [])[:3]]]
    if more:
        head("NEWEST SIGNAL, OTHER COINS")
        rows(["Coin", "Signal", "Ago", "From"], [[c, side.upper(), str(last["bars_ago"]), ", ".join(n.split()[0] for n in names)] for c, side, names, last, _ in more], "")
    if auto_doc:
        head("LONG, SHORT OR WAIT", age(auto_doc, now))
        ready = [r for r in auto_doc["coins"] if r["state"] in ("long", "short")]
        out.extend(cut("%s %s  SL %s  TP %s" % (r["coin"], auto.word(r), d.price(r["stop"]), d.price(r["target"]))) for r in ready)
        out.append("Wait on %s." % ("the other %d coins" % (len(auto_doc["coins"]) - len(ready)) if ready else "all %d coins" % len(auto_doc["coins"])))
        out.append(cut("Rule's past: %+.2fR a trade, %d trades." % (auto.RECORD["avg_r"], auto.RECORD["n"])))
    head("OPEN TRADES")
    rows(["Coin", "Side", "Entry", "Now", "Result", "Stop", "Target"], [r[1:8] for r in position_rows(positions)], "None.")
    if (timed_doc or {}).get("bets"):
        head("TIMED PRACTICE")
        figures = ["%s %s" % x for x in timed.figures(timed_doc)]
        out.extend(cut("   ".join(figures[i:i + 2])) for i in (0, 2))
        out.append(cut(timed.stats(timed_doc)["verdict"]))
    head("SETUPS", age(scout, now))
    rows(["Coin", "Side", "Setup", "Entry", "Stop", "Target", "Past"], setup_rows(scout), "None. Not trading is fine.")
    head("MARKET", mood(pulse))
    rows(["Coin", "Price", "24h", "Headline"], mover_rows(pulse), "No scan yet.")
    out.append("\nPast results are after costs.\nNo setup or signal has a proven edge.")
    return "\n".join(out)


def show(*args, **kw):
    cc.out(text(*args, color=sys.stdout.isatty() and not os.environ.get("NO_COLOR"), **kw))
