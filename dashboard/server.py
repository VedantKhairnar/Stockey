#!/usr/bin/env python3
"""Local dashboard for the day-trader skills. Standard library only.

  python3 dashboard/server.py [--port 8765]

Binds to 127.0.0.1 only. Reads trader/*.json, runs the whitelisted jobs in jobs.py.
There is no endpoint that can place an order.
"""
import argparse, json, os, sys, glob
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "ipv4"))
import ipv4_shim  # noqa: IPv4 + DNS retry for the Yahoo calls in this server
import jobs
import analysis
import decision

STATIC = os.path.join(jobs.HERE, "static")
PUBLIC = os.environ.get("DASH_PUBLIC") == "1"   # public deploy: read-only, no jobs, no edits
MAX_FILE = 8 * 1024 * 1024


def collect():
    files = {}
    for p in sorted(glob.glob(os.path.join(jobs.DATA, "*.json"))):
        name = os.path.basename(p)
        try:
            if os.path.getsize(p) > MAX_FILE:
                files[name] = {"mtime": os.path.getmtime(p), "error": "too large to show"}; continue
            with open(p, encoding="utf-8") as fh:
                files[name] = {"mtime": os.path.getmtime(p), "data": json.load(fh)}
        except (OSError, ValueError) as e:
            files[name] = {"error": str(e)}
    uni = os.path.join(jobs.DATA, "universe.txt")
    universe = None
    if os.path.exists(uni):
        with open(uni, encoding="utf-8") as fh:
            universe = {"count": sum(1 for _ in fh), "mtime": os.path.getmtime(uni)}
    return {"files": files, "universe": universe, "dataDir": jobs.DATA}


def series():
    """Time series built from the dated snapshots in trader/history/."""
    import re, time as _t
    def snaps(job, name):
        out = []
        for d in sorted(glob.glob(os.path.join(jobs.HIST, job, "*")))[-400:]:
            f = os.path.join(d, name)
            try:
                ts = _t.mktime(_t.strptime(os.path.basename(d), "%Y%m%d-%H%M%S"))
                with open(f, encoding="utf-8") as fh:
                    out.append((ts, json.load(fh)))
            except (OSError, ValueError):
                pass
        return out
    scans = []
    for job in ("daily", "orb"):
        for ts, w in snaps(job, "watchlist.json"):
            hits = w.get("hits") or []
            scans.append({"t": ts, "job": job, "n": len(hits), "scanned": w.get("scanned"),
                          "symbols": [h.get("symbol") for h in hits if isinstance(h, dict)]})
    scans.sort(key=lambda x: x["t"])
    prices = {}
    for ts, p in snaps("alerts", "prices.json"):
        for sym, v in (p.get("prices") or {}).items():
            if isinstance(v, (int, float)):
                prices.setdefault(sym, []).append([ts, v])
    return {"scans": scans, "prices": prices}


def holdings():
    """trader/portfolio.json plus a delayed Yahoo quote per position."""
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor
    try:
        with open(os.path.join(jobs.DATA, "portfolio.json"), encoding="utf-8") as fh:
            pf = json.load(fh)
    except (OSError, ValueError):
        return {"positions": [], "error": "no trader/portfolio.json"}

    def quote(t):
        try:
            url = "https://query2.finance.yahoo.com/v8/finance/chart/%s?range=1d&interval=5m" % t.replace(".", "-")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; day-trader-skill/2.0)"})
            with urllib.request.urlopen(req, timeout=12) as r:
                m = json.loads(r.read().decode())["chart"]["result"][0]["meta"]
            return m.get("regularMarketPrice"), m.get("chartPreviousClose")
        except Exception:
            return None, None
    pos = [p for p in pf.get("positions", []) if p.get("ticker")]
    with ThreadPoolExecutor(5) as ex:
        qs = list(ex.map(lambda p: quote(p["ticker"]), pos))
    rows = []
    for p, (px, pc) in zip(pos, qs):
        sh = float(p.get("shares", 0))
        rows.append({"symbol": p["ticker"].upper(), "shares": sh, "price": px, "prev_close": pc,
                     "value": round(px * sh, 2) if px else None,
                     "day_pct": round((px / pc - 1) * 100, 2) if px and pc else None,
                     "day_usd": round((px - pc) * sh, 2) if px and pc else None})
    return {"positions": rows, "cash": pf.get("cash"), "as_of": pf.get("as_of"), "source": pf.get("source")}


def bars(symbol):
    """Today's 5-minute bars for one symbol, straight from Yahoo (public, read-only)."""
    import re, urllib.request
    if not re.fullmatch(r"[A-Za-z]{1,5}([.-][A-Za-z])?", symbol or ""):
        raise ValueError("bad symbol")
    url = "https://query2.finance.yahoo.com/v8/finance/chart/%s?range=5d&interval=5m" % symbol.upper().replace(".", "-")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; day-trader-skill/2.0)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    res = j["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    rows = [[t, q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i]]
            for i, t in enumerate(res["timestamp"]) if q["close"][i] is not None]
    return {"symbol": symbol.upper(), "prev_close": res["meta"].get("chartPreviousClose"), "bars": rows}


class H(BaseHTTPRequestHandler):
    server_version = "trader-dash"

    def log_message(self, *a):
        pass

    def _host_ok(self):                    # blocks DNS-rebinding: only localhost names
        if PUBLIC:
            return True
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        return host in ("127.0.0.1", "localhost", "::1")

    def _send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, '{"error":"bad host"}')
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            with open(os.path.join(STATIC, "index.html"), "rb") as fh:
                return self._send(200, fh.read(), "text/html")
        if u.path == "/api/data":
            return self._send(200, json.dumps(collect()))
        if u.path == "/api/jobs":
            out = []
            for k, v in jobs.jobs().items():
                out.append({"id": k, **{x: v[x] for x in ("label", "group", "desc")}, "status": jobs.status(k)})
            return self._send(200, json.dumps(out))
        if u.path == "/api/board":
            q = parse_qs(u.query)
            if "fresh" in q:
                analysis.refresh("board")
            try:
                return self._send(200, json.dumps(analysis.boards(q.get("range", ["1D"])[0])))
            except Exception as e:
                return self._send(502, json.dumps({"error": str(e)}))
        if u.path == "/api/range":
            q = parse_qs(u.query)
            try:
                syms = [x for x in q.get("symbols", [""])[0].split(",") if x][:40]
                return self._send(200, json.dumps(analysis.series_many(syms, q.get("range", ["1D"])[0], force="fresh" in q)))
            except Exception as e:
                return self._send(502, json.dumps({"error": str(e)[:120]}))
        if u.path == "/api/analyze":
            sym = parse_qs(u.query).get("symbol", [""])[0]
            if not analysis.valid_symbol(sym):
                return self._send(400, '{"error":"bad symbol"}')
            try:
                return self._send(200, json.dumps(decision.analyze(sym)))
            except Exception as e:
                return self._send(502, json.dumps({"error": str(e)[:160]}))
        if u.path == "/api/quotes":
            try:
                raw = parse_qs(u.query).get("symbols", [""])[0]
                syms = [x for x in raw.split(",") if x] or analysis.my_symbols()
                return self._send(200, json.dumps({"quotes": analysis.quotes(syms), "now": __import__("time").time(), "session": analysis.session_now()}))
            except Exception as e:
                return self._send(502, json.dumps({"error": str(e)[:120]}))
        if u.path == "/api/market":
            q = parse_qs(u.query)
            try:
                return self._send(200, json.dumps(analysis.market(q.get("range", ["1D"])[0], fresh="fresh" in q)))
            except Exception as e:
                return self._send(502, json.dumps({"error": str(e)}))
        if u.path == "/api/holdings":
            return self._send(200, json.dumps(holdings()))
        if u.path == "/api/series":
            return self._send(200, json.dumps(series()))
        if u.path == "/api/bars":
            try:
                return self._send(200, json.dumps(bars(parse_qs(u.query).get("symbol", [""])[0])))
            except ValueError as e:
                return self._send(400, json.dumps({"error": str(e)}))
            except Exception as e:
                return self._send(502, json.dumps({"error": "Yahoo: %s" % e}))
        if u.path == "/api/log":
            j = parse_qs(u.query).get("job", [""])[0]
            if j not in jobs.jobs():
                return self._send(404, '{"error":"unknown job"}')
            return self._send(200, jobs.tail_log(j), "text/plain")
        self._send(404, '{"error":"not found"}')

    def do_POST(self):
        if PUBLIC:
            return self._send(403, '{"error":"read-only public demo"}')
        if not self._host_ok() or self.headers.get("X-Dash") != "1":
            return self._send(403, '{"error":"forbidden"}')
        path = urlparse(self.path).path
        if path in ("/api/position", "/api/watch"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 4096)) or b"{}")
                (analysis.set_position if path == "/api/position" else analysis.set_watch)(body)
                return self._send(200, '{"ok":true}')
            except (ValueError, TypeError, OSError) as e:
                return self._send(400, json.dumps({"error": str(e)}))
        if path != "/api/run":
            return self._send(404, '{"error":"not found"}')
        try:
            n = int(self.headers.get("Content-Length") or 0)
            j = json.loads(self.rfile.read(min(n, 4096)) or b"{}").get("job")
            st = jobs.run(j, wait=False)
        except KeyError:
            return self._send(404, '{"error":"unknown job"}')
        except (ValueError, OSError) as e:
            return self._send(400, json.dumps({"error": str(e)}))
        self._send(200, json.dumps(st))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    host = "0.0.0.0" if PUBLIC else "127.0.0.1"
    srv = ThreadingHTTPServer((host, int(os.environ.get("PORT", a.port))), H)
    print("Dashboard on http://127.0.0.1:%d   (data: %s)" % (a.port, jobs.DATA))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
