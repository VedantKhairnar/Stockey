"""Decision support for one stock: your position, the evidence, price levels for a plan, the range it can
plausibly move in, how similar setups played out in its own history, and related news.

Nothing here predicts the price. The simulation is zero-drift (it says how far a stock can wander, not which
way); the history study overlaps in time and has small samples; the news tone is a crude keyword count.
Every number is shown with how it was produced so you can judge it.
"""
import math, random, re, time, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import analysis as A


# ------------------------------------------------------------------ data

def history(symbol):
    """5 years of daily bars (cached 1 h): closes, highs, lows, volumes."""
    def fetch():
        j = A.get_json("https://query2.finance.yahoo.com/v8/finance/chart/%s?range=5y&interval=1d" % A.ysym(symbol), timeout=20)
        r = j["chart"]["result"][0]; q = r["indicators"]["quote"][0]
        rows = [(t, h, l, c, v) for t, h, l, c, v in zip(r["timestamp"], q["high"], q["low"], q["close"], q["volume"])
                if c is not None and h is not None and l is not None]
        return {"t": [x[0] for x in rows], "h": [x[1] for x in rows], "l": [x[2] for x in rows],
                "c": [x[3] for x in rows], "v": [x[4] or 0 for x in rows]}
    return A.cached(("hist", symbol.upper()), 3600, fetch)


def rsi_series(c, n=14):
    out = [None] * len(c)
    if len(c) <= n:
        return out
    g = l = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]; g += max(d, 0); l += max(-d, 0)
    g /= n; l /= n
    out[n] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n; l = (l * (n - 1) + max(-d, 0)) / n
        out[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return out


def sma_series(c, n):
    out = [None] * len(c); s = 0.0
    for i, x in enumerate(c):
        s += x
        if i >= n: s -= c[i - n]
        if i >= n - 1: out[i] = s / n
    return out


def pct(v, q):
    v = sorted(v); k = (len(v) - 1) * q; f = int(k)
    return v[f] + (v[min(f + 1, len(v) - 1)] - v[f]) * (k - f)


# ------------------------------------------------------------------ what history says

def analog(c):
    """Days in this stock's own 5-year history that looked like today (same side of the 50-day average and same
    RSI bucket): what did the next 10 and 20 sessions do? Overlapping samples, so treat as a rough guide."""
    r, s50 = rsi_series(c), sma_series(c, 50)
    bucket = lambda x: 0 if x < 35 else 1 if x < 50 else 2 if x < 65 else 3
    names = ["RSI under 35", "RSI 35 to 50", "RSI 50 to 65", "RSI over 65"]
    i0 = len(c) - 1
    if r[i0] is None or s50[i0] is None:
        return None
    below = c[i0] < s50[i0]; b0 = bucket(r[i0])
    out = {"state": "%s the 50-day average, %s" % ("below" if below else "above", names[b0]), "horizons": []}
    for h in (10, 20):
        f = [c[i + h] / c[i] - 1 for i in range(60, len(c) - h)
             if r[i] is not None and s50[i] is not None and (c[i] < s50[i]) == below and bucket(r[i]) == b0]
        if len(f) >= 15:
            out["horizons"].append({"days": h, "n": len(f), "up_pct": round(100 * sum(1 for x in f if x > 0) / len(f)),
                                    "median": round(100 * pct(f, .5), 1), "p10": round(100 * pct(f, .1), 1),
                                    "p90": round(100 * pct(f, .9), 1)})
    return out if out["horizons"] else None


# ------------------------------------------------------------------ how far it can wander

def simulate(c, stop, target, cost, n=4000):
    """Bootstrap the last year's daily moves with the average removed (zero drift), 20 sessions ahead."""
    rets = [math.log(c[i] / c[i - 1]) for i in range(max(1, len(c) - 252), len(c))]
    mu = sum(rets) / len(rets); rets = [x - mu for x in rets]
    rng = random.Random(7); last = c[-1]
    H = (5, 10, 20); fin = {h: [] for h in H}; hit_s = {h: 0 for h in H}; hit_t = {h: 0 for h in H}
    for _ in range(n):
        p = last; s_day = t_day = None
        for d in range(1, 21):
            p *= math.exp(rng.choice(rets))
            if s_day is None and p <= stop: s_day = d
            if t_day is None and p >= target: t_day = d
            if d in fin: fin[d].append(p)
        for h in H:
            hit_s[h] += s_day is not None and s_day <= h
            hit_t[h] += t_day is not None and t_day <= h
    out = []
    for h in H:
        f = fin[h]
        out.append({"days": h, "p05": round(pct(f, .05), 2), "p50": round(pct(f, .5), 2), "p95": round(pct(f, .95), 2),
                    "touch_stop": round(100 * hit_s[h] / n), "touch_target": round(100 * hit_t[h] / n),
                    "above_cost": round(100 * sum(1 for x in f if x > cost) / n) if cost else None})
    return out


# ------------------------------------------------------------------ news

POS = "beat beats surge surges soar soars jump jumps rally rallies upgrade upgraded raises raised record growth wins win partnership contract bullish strong gain gains boost buy outperform".split()
NEG = "miss misses plunge plunges drop drops fall falls slump downgrade downgraded cut cuts lawsuit probe investigation bearish weak loss losses warning dilution offering short selloff sinks tumbles slides".split()
TAGS = [("earnings", r"earnings|quarter|q[1-4]|revenue|guidance|eps"), ("analyst", r"analyst|price target|upgrade|downgrade|rating|initiates"),
        ("deal", r"acqui|merger|partnership|contract|deal|agreement|order"), ("offering", r"offering|dilution|raises \$|share sale|convertible"),
        ("regulatory", r"\bsec\b|probe|lawsuit|investigation|fda|antitrust|sanction")]


def news(symbol, name):
    def fetch():
        url = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%s&region=US&lang=en-US" % urllib.parse.quote(A.ysym(symbol))
        req = urllib.request.Request(url, headers={"User-Agent": A.UA})
        with urllib.request.urlopen(req, timeout=12) as r:
            root = ET.fromstring(r.read())
        items = []
        key = [symbol.lower()] + ([w.lower() for w in re.findall(r"[A-Za-z]{4,}", name or "")[:1]])
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()
            low = title.lower(); words = re.findall(r"[a-z]+", low)
            pos = sum(w in POS for w in words); neg = sum(w in NEG for w in words)
            try: ts = parsedate_to_datetime(it.findtext("pubDate")).timestamp()
            except Exception: ts = None
            items.append({"title": title, "link": it.findtext("link"), "t": ts,
                          "tone": "positive" if pos > neg else "negative" if neg > pos else "neutral",
                          "tags": [t for t, rx in TAGS if re.search(rx, low)],
                          "related": any(k in low for k in key)})
        return items
    try:
        return A.cached(("news", symbol.upper()), 300, fetch)
    except Exception as e:
        return [{"title": "News unavailable (%s)" % str(e)[:50], "link": None, "t": None, "tone": "neutral", "tags": [], "related": False}]


# ------------------------------------------------------------------ evidence + plan

def evidence(m, spy, tone_net, pos):
    ev = []
    add = lambda name, lean, detail: ev.append({"name": name, "lean": lean, "detail": detail})
    if m["trend_up"]: add("Trend", "bullish", "above both its 20-day (%.2f) and 50-day (%.2f) averages" % (m["sma20"], m["sma50"]))
    elif m["downtrend"]: add("Trend", "bearish", "below both its 20-day (%.2f) and 50-day (%.2f) averages" % (m["sma20"], m["sma50"]))
    else: add("Trend", "neutral", "mixed: between its 20-day (%.2f) and 50-day (%.2f) averages" % (m["sma20"], m["sma50"]))
    r = m["rsi"]
    add("Momentum (RSI %.0f)" % r, "bearish" if 35 <= r < 45 else "neutral" if r < 35 or r < 65 else "bearish" if r >= 75 else "bullish",
        "oversold: sellers have been in control, and sharp rebounds are also common here" if r < 35 else
        "weak but not oversold" if r < 45 else "neutral" if r < 65 else "strong" if r < 75 else "overheated: gains this fast often pause")
    if spy and not spy.get("error"):
        d = m["ret20"] - spy["ret20"]
        add("Vs the market (20 days)", "bullish" if d > 3 else "bearish" if d < -3 else "neutral",
            "%+.1f%% vs S&P 500 %+.1f%% over 20 sessions" % (m["ret20"], spy["ret20"]))
        add("Market backdrop", "bullish" if spy["trend_up"] else "bearish" if spy["downtrend"] else "neutral",
            "S&P 500 (SPY) is %s" % ("in an uptrend" if spy["trend_up"] else "in a downtrend" if spy["downtrend"] else "mixed"))
    rv = m.get("relvol")
    if rv: add("Volume", "neutral" if rv < 1.5 else ("bullish" if m["day_pct"] > 0 else "bearish"),
               "%.1fx its normal pace%s" % (rv, (", on %s day" % ("an up" if m["day_pct"] > 0 else "a down")) if rv >= 1.5 else ""))
    add("Distance from 1-year high", "bearish" if m["off_high_pct"] < -30 else "neutral", "%.0f%% below its 1-year high of %.2f" % (m["off_high_pct"], m["high_1y"]))
    add("Recent news tone", "bullish" if tone_net > 0 else "bearish" if tone_net < 0 else "neutral",
        "keyword count on related headlines: %+d (crude; read the headlines)" % tone_net)
    return ev


def plan(m, pos, sim, an):
    """Concrete next steps with price levels. A rule restated with numbers, not a prediction."""
    P, stop, s20, hi20 = m["price"], m["stop"], m["sma20"], m["high20"]
    cost, sh = (pos or {}).get("avg_cost"), (pos or {}).get("shares")
    out = []
    usd = lambda v: ("-$%.2f" % abs(v)) if v < 0 else ("+$%.2f" % v)
    pnl = lambda px: usd((px - cost) * sh) if cost and sh else None
    if pos:
        if P >= stop:
            out.append({"if": "A daily close below %.2f (the stop line)" % stop, "then": "the exit rule fires",
                        "money": ("selling there would realise %s against your cost of %.2f" % (pnl(stop), cost)) if cost and sh else None})
        else:
            out.append({"if": "Right now: it already closed below the stop line %.2f" % stop,
                        "then": "the exit rule is on. A close back above %.2f (its 20-day average) would switch it off" % s20, "money": None})
        if m["downtrend"] or P < m["sma50"]:
            out.append({"if": "A close above %.2f (its 50-day average)" % m["sma50"], "then": "the larger downtrend would be over, which supports holding", "money": None})
            out.append({"if": "It slips below %.2f (its 20-day average)" % s20 if P >= s20 else "It stays below %.2f (its 20-day average)" % s20,
                        "then": "short-term weakness is back; the stop line becomes the next level to watch", "money": None})
        else:
            out.append({"if": "It stays above %.2f (its 20-day average)" % s20, "then": "the trend is intact, which supports holding", "money": None})
        if cost:
            out.append({"if": "It gets back to your cost of %.2f" % cost, "then": "you are at break-even, a natural point to reassess without a loss" if P < cost else "you are above break-even",
                        "money": "%+.1f%% from here" % ((cost / P - 1) * 100) if P < cost else None})
        tgt = hi20 if hi20 > P * 1.02 else P + 2 * m["atr"]
        out.append({"if": "It reaches %.2f (%s)" % (tgt, "its recent 20-day closing high" if tgt == hi20 else "2 ATRs above today"), "then": "a reasonable place to consider taking some profit",
                    "money": ("that would be %s on your shares" % pnl(tgt)) if cost and sh else None})
        out.append({"if": "10 trading days pass and it is still under its 50-day average (%.2f)" % m["sma50"], "then": "the rebound has not happened; reassess whether your reason to own it still holds", "money": None})
    else:
        out.append({"if": "A close above %.2f (20-day high) on at least 1.3x volume" % hi20, "then": "a breakout entry fires", "money": None})
        out.append({"if": "A pullback to about %.2f (20-day average) with RSI 40 to 60" % s20, "then": "a pullback entry fires", "money": None})
        out.append({"if": "A close below %.2f" % stop, "then": "the setup is invalid; do not enter", "money": None})
    return out


def scenarios(m, pos):
    P = m["price"]; cost, sh = (pos or {}).get("avg_cost"), (pos or {}).get("shares")
    levels = [("Stop line", m["stop"]), ("Today", P), ("20-day average", m["sma20"]), ("20-day high", m["high20"])]
    if cost: levels.append(("Your cost", cost))
    out = []
    for n, v in sorted(levels, key=lambda x: x[1]):
        out.append({"name": n, "price": round(v, 2), "move": round((v / P - 1) * 100, 1),
                    "pnl": round((v - cost) * sh, 2) if cost and sh else None})
    return out


def headline(m, pos, ev, an):
    bull = sum(e["lean"] == "bullish" for e in ev); bear = sum(e["lean"] == "bearish" for e in ev); neu = len(ev) - bull - bear
    if m["price"] < m["stop"] and m["rsi"] < 35:
        txt = "Weak and oversold. The trend broke, but this is where rebounds are also common. Nothing here says sell now or hold forever: it says decide on purpose, using the levels below."
    elif m["price"] < m["stop"] or m["downtrend"]:
        txt = "The trend has broken. The rules would exit on a close under the stop line. That is a risk rule being met, not a forecast of further falls."
    elif m["trend_up"] and m["rsi"] >= 75:
        txt = "Strong but stretched. Rules favour protecting gains over adding."
    elif m["trend_up"]:
        txt = "The trend is intact. The rules have no reason to act today."
    else:
        txt = "No clear trend. The rules are waiting for a break either way."
    return {"summary": txt, "bullish": bull, "bearish": bear, "neutral": neu}


def analyze(symbol):
    symbol = symbol.upper()
    m = A.metrics(symbol)
    if m.get("error"):
        raise ValueError(m["error"])
    pf = A._read("portfolio.json", {}).get("positions", [])
    pos = next((p for p in pf if str(p.get("ticker", "")).upper() == symbol), None)
    h = history(symbol); c = h["c"]
    nws = news(symbol, m.get("name"))
    rel = [n for n in nws if n["related"]] or nws[:0]
    cutoff = time.time() - 7 * 86400
    net = sum((n["tone"] == "positive") - (n["tone"] == "negative") for n in rel if n["t"] and n["t"] > cutoff)
    spy = A.metrics("SPY") if symbol != "SPY" else None
    target = m["high20"] if m["high20"] > m["price"] * 1.02 else m["price"] + 2 * m["atr"]
    cost = (pos or {}).get("avg_cost")
    sim = simulate(c, m["stop"], target, cost)
    an = analog(c)
    ev = evidence(m, spy, net, pos)
    position = None
    if pos:
        sh = float(pos.get("shares", 0))
        position = {"shares": sh, "avg_cost": cost, "value": round(m["price"] * sh, 2),
                    "pnl_usd": round((m["price"] - cost) * sh, 2) if cost else None,
                    "pnl_pct": round((m["price"] / cost - 1) * 100, 1) if cost else None,
                    "stop_loss_usd": round((m["stop"] - cost) * sh, 2) if cost else None}
        pos = dict(pos, shares=sh)
    return {"symbol": symbol, "name": m.get("name"), "price": m["price"], "day_pct": m["day_pct"], "position": position,
            "headline": headline(m, pos, ev, an), "evidence": ev, "plan": plan(m, pos, sim, an), "scenarios": scenarios(m, pos),
            "simulation": {"target": round(target, 2), "stop": m["stop"], "rows": sim,
                           "note": "4,000 paths from the last year's daily moves with the average removed. It shows how far it can wander, not which way."},
            "history": an, "news": {"related": rel[:8], "other": [n for n in nws if not n["related"]][:4], "net": net},
            "indicators": {k: m[k] for k in ("rsi", "atr", "sma20", "sma50", "stop", "high20", "high_1y", "off_high_pct", "relvol", "ret20")}}
