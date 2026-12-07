"""Shared job runner for the dashboard server and the cron CLI (refresh.py).

Only the whitelisted, read-only data jobs below can run. Nothing here can place an
order: trader-broker is deliberately not wired in.
"""
import json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                      # project root; scripts write ./trader/ here
DATA = os.path.join(ROOT, "trader")
LOGS = os.path.join(HERE, "logs")
SKILLS = os.environ.get("TRADER_SKILLS_DIR", os.path.expanduser("~/.claude/skills"))


def _sec_args():
    ua = os.environ.get("SEC_USER_AGENT")
    if not ua:
        try:
            with open(os.path.join(DATA, "config.json"), encoding="utf-8") as fh:
                ua = json.load(fh).get("sec_user_agent")
        except (OSError, ValueError):
            ua = None
    return [] if ua else ["--no-sec"]            # SEC wants an identity; skip filings without one


def _s(skill, script, *args):
    return [sys.executable, os.path.join(SKILLS, skill, script), *args]


def _top_symbols(n=20):
    """Most-traded watchlist hits first (the scanner already sorts them that way)."""
    try:
        with open(os.path.join(DATA, "watchlist.json"), encoding="utf-8") as fh:
            return [h["symbol"] for h in json.load(fh).get("hits", []) if h.get("symbol")][:n]
    except (OSError, ValueError, AttributeError):
        return []


def _holdings():
    try:
        with open(os.path.join(DATA, "portfolio.json"), encoding="utf-8") as fh:
            return [p["ticker"].upper() for p in json.load(fh).get("positions", []) if p.get("ticker")]
    except (OSError, ValueError, AttributeError):
        return []


def _news_tickers():
    out = []
    for t in _holdings() + _top_symbols():           # your holdings first, then the top scan hits
        if t not in out:
            out.append(t)
    return out[:25] or ["SPY"]


def jobs():
    return {
        "universe": dict(label="Build universe", group="Scanner", timeout=300,
                         desc="Download Nasdaq Trader symbol lists (~5,900 stocks). Weekly is plenty.",
                         argv=_s("trader-scanner", "scan.py", "universe")),
        "daily": dict(label="Daily scan", group="Scanner", timeout=1200,
                      desc="Pre-market setups from daily closes: breakouts, flags, oversold. ~2.5 min.",
                      argv=_s("trader-scanner", "scan.py", "daily")),
        "orb": dict(label="Opening-range scan", group="Scanner", timeout=1500,
                    desc="Opening-range breakouts on 5-minute bars. Needs the market open past 9:50 ET.",
                    argv=_s("trader-scanner", "scan.py", "orb")),
        "news": dict(label="News check", group="Watchlist", timeout=600,
                     desc="Headlines, 8-Ks and moves for your holdings plus the top scan hits.",
                     argv=_s("trader-news", "news.py", "--tickers", *_news_tickers(),
                             "--hours", "24", "--all", "--json", *_sec_args()),
                     stdout_to="news_latest.json"),
        "entry": dict(label="Entry check", group="Watchlist", timeout=600,
                      desc="Waiting / triggered / expired for every watchlist hit.",
                      argv=_s("trader-entry", "entry.py", "watchlist", "--json"),
                      stdout_to="entry_watchlist.json"),
        "alerts": dict(label="Check alerts + prices", group="Trade", timeout=300,
                       desc="Check alert rules and refresh trader/prices.json.",
                       argv=_s("trader-alerts", "alerts.py", "check", "--json"),
                       stdout_to="alerts_latest.json"),
        "timemachine": dict(label="Time Machine", group="Trade", timeout=900,
                            desc="10,000 replays of trader/plan.json. Needs a plan from /trader-exit.",
                            argv=_s("trader-timemachine", "timemachine.py", "run", "--write")),
    }


HIST = os.path.join(DATA, "history")
# which output files each job archives after a run
ARCHIVE = {"daily": ["watchlist.json"], "orb": ["watchlist.json"], "news": ["news_latest.json"],
           "entry": ["entry_watchlist.json"], "alerts": ["prices.json", "alerts_latest.json"],
           "timemachine": ["timemachine.json"]}


def archive(job_id):
    """Copy a finished job's outputs to trader/history/<job>/<YYYYmmdd-HHMMSS>/ so the series survives the next run."""
    names = ARCHIVE.get(job_id)
    if not names:
        return
    import shutil
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for n in names:
        src = os.path.join(DATA, n)
        if os.path.exists(src) and time.time() - os.path.getmtime(src) < 3600:   # only fresh output
            d = os.path.join(HIST, job_id, stamp)
            os.makedirs(d, exist_ok=True)
            shutil.copy2(src, os.path.join(d, n))


def _status_path(job_id):
    return os.path.join(LOGS, job_id + ".status.json")


def status(job_id):
    try:
        with open(_status_path(job_id), encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        return {"id": job_id, "state": "never"}
    if st.get("state") == "running":
        try:
            os.kill(st["pid"], 0)
        except (OSError, KeyError):
            st["state"] = "failed"; st["note"] = "runner died"
    return st


def _write_status(job_id, st):
    os.makedirs(LOGS, exist_ok=True)
    tmp = _status_path(job_id) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh)
    os.replace(tmp, _status_path(job_id))


def tail_log(job_id, n=200):
    try:
        with open(os.path.join(LOGS, job_id + ".log"), encoding="utf-8", errors="replace") as fh:
            return "".join(fh.readlines()[-n:])
    except OSError:
        return ""


def run(job_id, wait=True):
    """Run one whitelisted job. Returns the status dict (state running if wait=False)."""
    spec = jobs().get(job_id)
    if spec is None:
        raise KeyError("unknown job: %s" % job_id)
    if status(job_id).get("state") == "running":
        return dict(status(job_id), note="already running")
    os.makedirs(LOGS, exist_ok=True); os.makedirs(DATA, exist_ok=True)
    log = open(os.path.join(LOGS, job_id + ".log"), "w", encoding="utf-8")
    out_path = os.path.join(DATA, spec["stdout_to"]) if spec.get("stdout_to") else None
    sink = open(out_path + ".tmp", "w", encoding="utf-8") if out_path else log
    env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "ipv4") + os.pathsep + os.environ.get("PYTHONPATH", ""),
               PYTHONUNBUFFERED="1")
    proc = subprocess.Popen(spec["argv"], cwd=ROOT, env=env, stdout=sink, stderr=log, stdin=subprocess.DEVNULL)
    st = {"id": job_id, "state": "running", "pid": proc.pid, "started": time.time(), "finished": None, "rc": None}
    _write_status(job_id, st)

    def finish():
        try:
            rc = proc.wait(timeout=spec["timeout"])
        except subprocess.TimeoutExpired:
            proc.kill(); rc = -9; log.write("\n[killed: timeout]\n")
        if out_path:
            sink.close()
            try:
                with open(out_path + ".tmp", encoding="utf-8") as fh:
                    text = fh.read()
                json.loads(text)                         # only publish valid JSON
                os.replace(out_path + ".tmp", out_path)
            except (OSError, ValueError):
                log.write("\n[no JSON output]\n")
                try:
                    os.remove(out_path + ".tmp")
                except OSError:
                    pass
        log.close()
        if rc in (0, 1):
            try:
                archive(job_id)
            except OSError as e:
                log.write("\n[archive failed: %s]\n" % e) if not log.closed else None
        # exit 1 from the scanner means "found nothing / market closed": a plain result, not a crash
        st2 = dict(st, state="ok" if rc == 0 else ("empty" if rc == 1 else "failed"),
                   rc=rc, finished=time.time())
        _write_status(job_id, st2)
        return st2

    if wait:
        return finish()
    import threading
    threading.Thread(target=finish, daemon=True).start()
    return st
