"""Analysis engine for the dashboard: indicators, rule-based flags, the three boards, market overview.

Everything here is a mechanical rule on free, delayed Yahoo data. A flag is "a rule fired", not advice.
All thresholds live in RULES so they are visible (the UI prints them) and easy to change.
"""
import datetime, json, os, re, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

import jobs

UA = "Mozilla/5.0 (compatible; day-trader-skill/2.0)"
RULES = {
    "trail_atr": 2.5,        # trailing stop = highest close of the last 20 sessions minus this many ATRs
    "stretched_atr": 3.0,    # price this many ATRs above its 20-day average counts as stretched
    "oversold_rsi": 35,      # below its stop but RSI under this: flagged "review" instead of "exit"
    "rsi_hot": 75,           # RSI at or above this: overbought
    "pullback_rsi": (40, 60),  # pullback buy zone needs RSI in this band, in an uptrend, near the 20-day average
    "breakout_relvol": 1.3,  # breakout needs pace-adjusted volume at least this multiple of normal
    "loss_review_pct": -10,  # holdings: flag for review when this far under your average cost
}

# Large, liquid names used for the market overview and as a suggestion pool (sector map is hand-kept).
SECTORS = {
    "Technology": "AAPL MSFT NVDA AVGO ORCL ADBE CRM AMD INTC CSCO QCOM TXN MU AMAT PLTR NOW IBM",
    "Communication": "GOOGL META NFLX DIS CMCSA T VZ TMUS",
    "Consumer Disc.": "AMZN TSLA HD MCD NKE SBUX LOW BKNG TJX F GM UBER",
    "Consumer Staples": "WMT COST PG KO PEP PM MDLZ",
    "Health Care": "LLY UNH JNJ ABBV MRK PFE TMO ABT AMGN ISRG",
    "Financials": "JPM BAC WFC GS MS C BLK SCHW AXP V MA BRK-B",
    "Energy": "XOM CVX COP SLB OXY",
    "Industrials": "GE CAT RTX HON UNP BA LMT DE GEV UPS",
    "Materials": "LIN FCX NEM SHW",
    "Utilities": "NEE DUK SO CEG VST",
    "Real Estate": "PLD AMT EQIX O",
}
SECTOR_OF = {s: sec for sec, syms in SECTORS.items() for s in syms.split()}
INDEXES = {"SPY": "S&P 500", "QQQ": "Nasdaq 100", "IWM": "Russell 2000", "DIA": "Dow", "^VIX": "VIX"}
SECTOR_ETFS = {"XLK": "Technology", "XLC": "Communication", "XLY": "Consumer Disc.", "XLP": "Consumer Staples",
               "XLV": "Health Care", "XLF": "Financials", "XLE": "Energy", "XLI": "Industrials",
               "XLB": "Materials", "XLU": "Utilities", "XLRE": "Real Estate"}

_cache, _lock = {}, threading.Lock()


def cached(key, ttl, fn):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < hit[2]:
            return hit[1]
    val = fn()
    failed = isinstance(val, dict) and "error" in val and "symbol" in val
    with _lock:
        _cache[key] = (time.time(), val, 15 if failed else ttl)   # a failure is only remembered for 15 s
    return val


def get_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def ysym(s):
    return s.upper().replace(".", "-")


def valid_symbol(s):
    return bool(re.fullmatch(r"\^?[A-Za-z]{1,5}([.-][A-Za-z])?", s or ""))


# ------------------------------------------------------------------ indicators

def sma(v, n):
    return sum(v[-n:]) / n if len(v) >= n else None


def rsi(c, n=14):
    if len(c) <= n:
        return None
    g = l = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]
        g += max(d, 0); l += max(-d, 0)
    g /= n; l /= n
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)


def atr(h, l, c, n=14):
    if len(c) <= n:
        return None
    tr = [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    a = sum(tr[:n]) / n
    for t in tr[n:]:
        a = (a * (n - 1) + t) / n
    return a


def session_fraction(last_ts):
    """How much of today's regular session has elapsed, if the last daily bar is today's."""
    try:
        from zoneinfo import ZoneInfo
        now = datetime.datetime.now(ZoneInfo("America/New_York"))
        bar = datetime.datetime.fromtimestamp(last_ts, ZoneInfo("America/New_York"))
    except Exception:
        return 1.0
    if bar.date() != now.date() or now.weekday() >= 5:
        return 1.0
    mins = now.hour * 60 + now.minute - 570
    return 1.0 if mins >= 390 else max(0.08, mins / 390) if mins > 0 else 1.0


def metrics(symbol):
    """Daily-bar metrics for one symbol (cached 5 min). Returns dict or {'symbol', 'error'}."""
    def fetch():
        try:
            for attempt in range(3):                      # transient network errors: retry before giving up
                try:
                    j = get_json("https://query2.finance.yahoo.com/v8/finance/chart/%s?range=1y&interval=1d" % ysym(symbol))
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    time.sleep(0.7 * (attempt + 1))
            r = j["chart"]["result"][0]
            q = r["indicators"]["quote"][0]
            rows = [(t, o, h, l, c, v) for t, o, h, l, c, v in zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"], q["volume"])
                    if c is not None and h is not None and l is not None]
            if len(rows) < 60:
                return {"symbol": symbol.upper(), "error": "not enough history"}
            ts = [x[0] for x in rows]; h = [x[2] for x in rows]; l = [x[3] for x in rows]; c = [x[4] for x in rows]
            v = [x[5] or 0 for x in rows]
            a = atr(h, l, c); s20 = sma(c, 20); s50 = sma(c, 50)
            frac = session_fraction(ts[-1])
            avg_v = sum(v[-21:-1]) / 20 if sum(v[-21:-1]) else None
            relvol = round(v[-1] / (avg_v * frac), 2) if avg_v else None
            hi20 = max(c[-21:-1])
            stop = max(c[-20:]) - RULES["trail_atr"] * a
            return {"symbol": symbol.upper(), "name": r["meta"].get("longName") or r["meta"].get("shortName"),
                    "price": c[-1], "prev_close": c[-2], "day_pct": round((c[-1] / c[-2] - 1) * 100, 2),
                    "sma20": round(s20, 2), "sma50": round(s50, 2), "rsi": round(rsi(c), 1), "atr": round(a, 2),
                    "relvol": relvol, "high20": round(hi20, 2), "stop": round(stop, 2),
                    "high_1y": round(max(h), 2), "off_high_pct": round((c[-1] / max(h) - 1) * 100, 1),
                    "ret20": round((c[-1] / c[-21] - 1) * 100, 1),
                    "trend_up": bool(c[-1] > s20 > s50), "downtrend": bool(c[-1] < s50 and s20 < s50),
                    "ext_atr": round((c[-1] - s20) / a, 1), "breakout": bool(c[-1] > hi20),
                    "spark": [round(x, 2) for x in c[-60:]], "asof": ts[-1]}
        except Exception as e:
            return {"symbol": symbol.upper(), "error": str(e)[:80]}
    return cached(("m", symbol.upper()), 300, fetch)


def many(symbols):
    with ThreadPoolExecutor(8) as ex:
        return list(ex.map(metrics, symbols))


# ------------------------------------------------------------------ flags

def _f(text, tone):  # tone: buy / sell / hold / watch
    return {"label": text, "tone": tone}


def flag_holding(m, pos):
    why, cost = [], pos.get("avg_cost")
    pnl_pct = (m["price"] / cost - 1) * 100 if cost else None
    if m["price"] < m["stop"] and m["rsi"] < RULES["oversold_rsi"]:
        sig = _f("Review: weak, oversold", "warn")
        why.append("below its trailing stop %.2f but RSI %.0f is oversold: exits here often sell the low, bounces are common" % (m["stop"], m["rsi"]))
    elif m["price"] < m["stop"]:
        sig = _f("Consider exit", "sell"); why.append("closed below its trailing stop %.2f" % m["stop"])
    elif m["downtrend"]:
        sig = _f("Consider exit", "sell"); why.append("downtrend: under both the 20- and 50-day averages")
    elif m["rsi"] >= RULES["rsi_hot"] or m["ext_atr"] >= RULES["stretched_atr"]:
        sig = _f("Consider trimming", "sell"); why.append("stretched: RSI %.0f, %.1f ATR above its 20-day average" % (m["rsi"], m["ext_atr"]))
    elif m["trend_up"] and abs(m["ext_atr"]) <= 1 and RULES["pullback_rsi"][0] <= m["rsi"] <= RULES["pullback_rsi"][1]:
        sig = _f("Add zone", "buy"); why.append("pullback to the 20-day average inside an uptrend")
    else:
        sig = _f("Hold", "hold")
        why.append("uptrend intact" if m["trend_up"] else "no clear trend")
    if pnl_pct is not None and pnl_pct <= RULES["loss_review_pct"] and sig["tone"] != "sell":
        sig = _f("Review", "sell"); why.append("%.1f%% under your cost" % pnl_pct)
    if m["relvol"] and m["relvol"] >= 2:
        why.append("volume %.1fx normal" % m["relvol"])
    return sig, why


def flag_watch(m, item):
    why = []
    tb, ts = item.get("target_buy"), item.get("target_sell")
    if ts and m["price"] >= ts:
        return _f("At your sell price", "sell"), ["price %.2f reached your sell target %.2f" % (m["price"], ts)]
    if tb and m["price"] <= tb:
        return _f("At your buy price", "buy"), ["price %.2f at or under your buy target %.2f" % (m["price"], tb)]
    if m["breakout"] and m["trend_up"] and (m["relvol"] or 0) >= RULES["breakout_relvol"]:
        sig = _f("Breakout", "buy"); why.append("new 20-day closing high on %.1fx volume" % m["relvol"])
    elif m["trend_up"] and abs(m["ext_atr"]) <= 1 and RULES["pullback_rsi"][0] <= m["rsi"] <= RULES["pullback_rsi"][1]:
        sig = _f("Pullback buy zone", "buy"); why.append("uptrend, back at its 20-day average, RSI %.0f" % m["rsi"])
    elif m["downtrend"] or m["price"] < m["stop"]:
        sig = _f("Weak", "warn" if m["rsi"] < RULES["oversold_rsi"] else "sell")
        why.append("under its 50-day average and falling" if m["downtrend"] else "under its trailing stop")
    elif m["rsi"] >= RULES["rsi_hot"] or m["ext_atr"] >= RULES["stretched_atr"]:
        sig = _f("Stretched", "watch"); why.append("extended: wait for a pullback (RSI %.0f)" % m["rsi"])
    else:
        sig = _f("Watching", "hold"); why.append("no rule firing")
    if tb: why.append("buy target %.2f" % tb)
    if ts: why.append("sell target %.2f" % ts)
    return sig, why


def next_step(m, kind):
    """One line: the price that changes the picture, restated from the rules."""
    if kind == "hold":
        if m["price"] < m["stop"]:
            return "Exit rule is on. A close back above %.2f (20-day average) would cancel it." % m["sma20"]
        if m["downtrend"]:
            return "Exit trigger: a close under %.2f. Reclaiming %.2f (50-day average) ends the downtrend." % (m["stop"], m["sma50"])
        if m["rsi"] >= RULES["rsi_hot"] or m["ext_atr"] >= RULES["stretched_atr"]:
            return "Stretched. The stop line %.2f protects gains; a pullback toward %.2f is the add zone." % (m["stop"], m["sma20"])
        return "Hold while above %.2f. Exit trigger: a close under it." % m["stop"]
    if m["breakout"] and m["trend_up"]:
        return "Breakout fired. Invalid under %.2f." % m["stop"]
    return "Entry: close above %.2f on volume, or a pullback near %.2f. Invalid under %.2f." % (m["high20"], m["sma20"], m["stop"])


def score(m):
    """Suggestion score: trend, breakout, volume, healthy RSI, not stretched. Higher is better."""
    if m.get("error") or m["downtrend"] or m["price"] < m["stop"]:
        return -1
    s = 0.0
    s += 2.0 if m["trend_up"] else 0
    s += 2.0 if m["breakout"] else 0
    s += min(m["relvol"] or 0, 3) * 0.7
    s += 1.0 if 50 <= m["rsi"] <= 70 else 0
    s += 0.5 if m["ret20"] > 0 else 0
    s -= 2.0 if (m["ext_atr"] >= RULES["stretched_atr"] or m["rsi"] >= RULES["rsi_hot"]) else 0
    return round(s, 2)


# ------------------------------------------------------------------ files

def _read(name, default):
    try:
        with open(os.path.join(jobs.DATA, name), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write(name, doc):
    os.makedirs(jobs.DATA, exist_ok=True)
    p = os.path.join(jobs.DATA, name)
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
    os.replace(p + ".tmp", p)


def _num(x):
    if x in (None, ""):
        return None
    x = float(x)
    if x < 0 or x != x:
        raise ValueError("number must be positive")
    return x


def set_position(b):
    t = (b.get("ticker") or "").upper()
    if not valid_symbol(t):
        raise ValueError("bad ticker")
    pf = _read("portfolio.json", {"positions": []})
    pos = pf.setdefault("positions", [])
    cur = next((p for p in pos if str(p.get("ticker", "")).upper() == t), None)
    if b.get("remove"):
        pf["positions"] = [p for p in pos if p is not cur]
    else:
        if cur is None:
            cur = {"ticker": t, "shares": 0}; pos.append(cur)
        if "shares" in b: cur["shares"] = _num(b["shares"]) or 0
        if "avg_cost" in b:
            v = _num(b["avg_cost"])
            if v is None: cur.pop("avg_cost", None)
            else: cur["avg_cost"] = v
    pf["as_of"] = datetime.date.today().isoformat()
    _write("portfolio.json", pf)
    _cache.clear()


def set_watch(b):
    t = (b.get("ticker") or "").upper()
    if not valid_symbol(t):
        raise ValueError("bad ticker")
    doc = _read("mylist.json", {"symbols": []})
    items = doc.setdefault("symbols", [])
    cur = next((i for i in items if i.get("ticker") == t), None)
    if b.get("remove"):
        doc["symbols"] = [i for i in items if i is not cur]
    else:
        if cur is None:
            cur = {"ticker": t}; items.append(cur)
        for k in ("target_buy", "target_sell"):
            if k in b:
                v = _num(b[k])
                if v is None: cur.pop(k, None)
                else: cur[k] = v
        if "note" in b: cur["note"] = str(b["note"])[:200]
    _write("mylist.json", doc)


# ------------------------------------------------------------------ ranges + local series cache

RANGES = {  # label: (yahoo range, interval, seconds before the on-disk copy is refetched)
    "1D": ("1d", "5m", 60), "1W": ("5d", "15m", 300), "1M": ("1mo", "60m", 900),
    "3M": ("3mo", "1d", 10800), "6M": ("6mo", "1d", 21600), "1Y": ("1y", "1d", 21600), "5Y": ("5y", "1wk", 86400),
}
_disk_lock = threading.Lock()


def _rng(r):
    return r if r in RANGES else "1D"


def _cache_path(rng):
    return os.path.join(jobs.DATA, "cache", "series_%s.json" % rng)


def series_many(symbols, rng="1D", force=False):
    """{SYM: {t:[...], c:[...], base, live, f}} for a range, bulk-fetched (20 per request) and kept on disk in
    trader/cache/series_<range>.json. Only missing or stale symbols are refetched; a failed fetch falls back to
    the stale copy. base = the price the % change is measured from (previous close for 1D, else the first close)."""
    rng = _rng(rng)
    rg, iv, ttl = RANGES[rng]
    syms = [x for x in dict.fromkeys(s.upper() for s in symbols) if valid_symbol(x)]
    with _disk_lock:
        try:
            with open(_cache_path(rng), encoding="utf-8") as fh:
                disk = json.load(fh)
        except (OSError, ValueError):
            disk = {}
    now = time.time()
    need = [x for x in syms if force or x not in disk or now - disk[x].get("f", 0) > ttl]
    if need:
        batches = [need[i:i + 20] for i in range(0, len(need), 20)]

        def one(b):
            try:
                return get_json("https://query2.finance.yahoo.com/v8/finance/spark?symbols=%s&range=%s&interval=%s"
                                % (",".join(ysym(x) for x in b), rg, iv), timeout=20)
            except Exception:
                return {}
        got = {}
        with ThreadPoolExecutor(4) as ex:
            for res in ex.map(one, batches):
                got.update(res)
        for x in need:
            d = got.get(ysym(x))
            if not d or not d.get("close"):
                continue
            pts = [(t, c) for t, c in zip(d["timestamp"], d["close"]) if c is not None]
            if len(pts) < 2:
                continue
            base = d.get("chartPreviousClose") if rng == "1D" and d.get("chartPreviousClose") else pts[0][1]
            disk[x] = {"t": [p[0] for p in pts], "c": [round(p[1], 4) for p in pts], "base": base,
                       "live": d.get("fulldayPrice"), "f": now}
        with _disk_lock:
            os.makedirs(os.path.dirname(_cache_path(rng)), exist_ok=True)
            tmp = _cache_path(rng) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(disk, fh)
            os.replace(tmp, _cache_path(rng))
    out = {}
    for x in syms:
        d = disk.get(x)
        if not d:
            continue
        t, c = list(d["t"]), list(d["c"])
        if rng == "1D" and d.get("live") is not None:     # Yahoo's 5-minute series can lag; the live price is current
            ts = int(time.time())
            if ts > t[-1]:
                t.append(ts); c.append(d["live"])
            else:
                c[-1] = d["live"]
        out[x] = {"t": t, "c": c, "base": d["base"], "pct": round((c[-1] / d["base"] - 1) * 100, 3)}
    return out


# ------------------------------------------------------------------ boards

def boards(rng="1D"):
    pf = _read("portfolio.json", {"positions": []})
    positions = [p for p in pf.get("positions", []) if p.get("ticker")]
    mylist = _read("mylist.json", {"symbols": []}).get("symbols", [])
    held = {p["ticker"].upper() for p in positions}
    listed = {i["ticker"].upper() for i in mylist}

    wl = _read("watchlist.json", {})
    pool = []
    for h in sorted((wl.get("hits") or []), key=lambda h: 0):   # scanner already sorts most traded first
        if h.get("symbol"):
            pool.append(h["symbol"].upper())
    pool = pool[:50] + [s for s in SECTOR_OF if s not in pool[:50]]
    pool = [s for s in dict.fromkeys(pool) if s not in held and s not in listed and valid_symbol(s)][:110]

    allsyms = list(dict.fromkeys([p["ticker"].upper() for p in positions] + [i["ticker"].upper() for i in mylist] + pool))
    M = {m["symbol"]: m for m in many(allsyms)}

    hold = []
    for p in positions:
        t = p["ticker"].upper(); m = M.get(t)
        if not m or m.get("error"):
            hold.append({"symbol": t, "error": (m or {}).get("error", "no data"), "shares": p.get("shares")}); continue
        sig, why = flag_holding(m, p)
        sh, cost = float(p.get("shares", 0)), p.get("avg_cost")
        hold.append({**m, "shares": sh, "avg_cost": cost, "value": round(m["price"] * sh, 2),
                     "cost_basis": round(cost * sh, 2) if cost else None,
                     "pnl_usd": round((m["price"] - cost) * sh, 2) if cost else None,
                     "pnl_pct": round((m["price"] / cost - 1) * 100, 1) if cost else None,
                     "day_usd": round((m["price"] - m["prev_close"]) * sh, 2), "signal": sig, "why": why,
                     "next": next_step(m, "hold")})
    watch = []
    for i in mylist:
        t = i["ticker"].upper(); m = M.get(t)
        if not m or m.get("error"):
            watch.append({"symbol": t, "error": (m or {}).get("error", "no data"), "note": i.get("note")}); continue
        sig, why = flag_watch(m, i)
        watch.append({**m, "target_buy": i.get("target_buy"), "target_sell": i.get("target_sell"), "note": i.get("note"),
                      "signal": sig, "why": why, "next": next_step(m, "watch")})
    cand = sorted([(score(M[s]), s) for s in pool if s in M and not M[s].get("error")], reverse=True)
    sugg = []
    for sc, s in cand[:8]:
        if sc < 3:
            break
        m = M[s]; sig, why = flag_watch(m, {})
        why = [w for w in why if w != "no rule firing"]
        if sig["tone"] == "hold":
            sig = _f("Strong uptrend, no entry trigger", "watch")
        if m["trend_up"]: why.append("above its 20- and 50-day averages")
        if m["relvol"] and m["relvol"] >= 1.3: why.append("volume %.1fx normal" % m["relvol"])
        sugg.append({**m, "score": sc, "signal": sig, "why": why, "sector": SECTOR_OF.get(s), "next": next_step(m, "sugg")})
    rng = _rng(rng)
    sm = series_many(allsyms, rng)
    for card in hold + watch + sugg:
        x = sm.get(card.get("symbol"))
        if x:
            step = max(1, len(x["c"]) // 90)                      # keep sparklines light
            card["spark"] = [round(v, 2) for v in x["c"][::step]] + ([round(x["c"][-1], 2)] if len(x["c"]) % step else [])
            card["range_pct"] = round(x["pct"], 2)
    return {"asof": time.time(), "range": rng, "holdings": hold, "watching": watch, "suggested": sugg, "rules": RULES,
            "scanned": len(pool)}


# ------------------------------------------------------------------ market overview

def market(rng="1D", fresh=False):
    rng = _rng(rng)

    def fetch():
        extra = [p["ticker"].upper() for p in _read("portfolio.json", {}).get("positions", []) if p.get("ticker")]
        extra += [i["ticker"].upper() for i in _read("mylist.json", {}).get("symbols", [])]
        stocks_syms = list(dict.fromkeys(list(SECTOR_OF) + extra))
        sm = series_many(list(INDEXES) + list(SECTOR_ETFS) + stocks_syms, rng, force=fresh)

        def pack(sym):
            x = sm.get(sym)
            if not x:
                return None
            step = max(1, len(x["c"]) // 120)
            pts = [[t, round((c / x["base"] - 1) * 100, 3)] for t, c in zip(x["t"][::step], x["c"][::step])]
            if (len(x["t"]) - 1) % step:
                pts.append([x["t"][-1], round((x["c"][-1] / x["base"] - 1) * 100, 3)])
            return {"pct": x["pct"], "series": pts, "price": x["c"][-1]}
        idx = [{"symbol": s, "name": n, **x} for s, n in INDEXES.items() if (x := pack(s))]
        sec = [{"name": n, "etf": s, **x} for s, n in SECTOR_ETFS.items() if (x := pack(s))]
        st = [{"symbol": s, "sector": SECTOR_OF.get(s, "Your list"), **x} for s in stocks_syms if (x := pack(s))]
        up = sum(1 for s in st if s["pct"] > 0); dn = sum(1 for s in st if s["pct"] < 0)
        return {"asof": time.time(), "range": rng, "indexes": idx, "sectors": sec, "stocks": st,
                "breadth": {"up": up, "down": dn, "flat": len(st) - up - dn}}
    return cached(("market", rng), 1 if fresh else 60, fetch)

def refresh(kind):
    """Drop cached data so the next call refetches from Yahoo."""
    with _lock:
        for k in [k for k in _cache if (kind == "market" and isinstance(k, tuple) and k[0] == "market")
                  or (kind == "board" and not (isinstance(k, tuple) and k[0] == "market"))]:
            _cache.pop(k, None)


def session_now():
    """US equity session by the New York clock: pre (4:00-9:30), regular, post (16:00-20:00) or closed.
    Holidays are not modelled; a stale last-trade time tells you when nothing is trading."""
    try:
        from zoneinfo import ZoneInfo
        n = datetime.datetime.now(ZoneInfo("America/New_York"))
    except Exception:
        return "regular"
    m = n.hour * 60 + n.minute
    if n.weekday() >= 5:
        return "closed"
    return "pre" if 240 <= m < 570 else "regular" if 570 <= m < 960 else "post" if 960 <= m < 1200 else "closed"


def _ext_quote(sym, sess):
    """Latest trade including pre-market and after-hours, from the single-symbol chart endpoint (the bulk
    spark endpoint rejects includePrePost)."""
    j = get_json("https://query2.finance.yahoo.com/v8/finance/chart/%s?range=1d&interval=1m&includePrePost=true" % ysym(sym), timeout=10)
    r = j["chart"]["result"][0]; m = r["meta"]
    pts = [(t, c) for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c is not None]
    if not pts:
        return None
    reg = m.get("regularMarketPrice")
    return {"price": pts[-1][1], "t": pts[-1][0], "prev_close": m.get("chartPreviousClose") or m.get("previousClose"),
            "reg_close": reg, "session": sess,
            "ext_pct": round((pts[-1][1] / reg - 1) * 100, 2) if reg else None}


def quotes(symbols):
    """Latest price for many symbols. Regular session: ONE batched call per 20 symbols. Pre-market, after-hours
    or closed: one chart call per symbol (parallel) so extended-hours trades show up. Cached ~0.8 s so several
    open tabs share one upstream request. -> {SYM: {price, prev_close, t, session, reg_close?, ext_pct?}}"""
    syms = [x for x in dict.fromkeys(s.upper() for s in symbols) if valid_symbol(x)][:40]
    if not syms:
        return {}
    sess = session_now()

    def fetch():
        out = {}
        if sess == "regular":
            for i in range(0, len(syms), 20):
                b = syms[i:i + 20]
                d = get_json("https://query2.finance.yahoo.com/v8/finance/spark?symbols=%s&range=1d&interval=5m"
                             % ",".join(ysym(x) for x in b), timeout=8)
                for x in b:
                    v = d.get(ysym(x))
                    if v and v.get("fulldayPrice") is not None:
                        out[x] = {"price": v["fulldayPrice"], "prev_close": v.get("chartPreviousClose") or v.get("previousClose"),
                                  "t": (v.get("timestamp") or [None])[-1], "session": "regular"}
            return out
        def one(x):
            try:
                return x, _ext_quote(x, sess)
            except Exception:
                return x, None
        with ThreadPoolExecutor(6) as ex:
            for x, q in ex.map(one, syms):
                if q:
                    out[x] = q
        return out
    return cached(("q", sess, tuple(syms)), 0.8, fetch)


def my_symbols():
    pf = _read("portfolio.json", {}).get("positions", [])
    wl = _read("mylist.json", {}).get("symbols", [])
    return [p["ticker"].upper() for p in pf if p.get("ticker")] + [i["ticker"].upper() for i in wl if i.get("ticker")]
