#!/usr/bin/env python3
"""Cron-friendly refresh. Runs read-only data jobs in order; never places orders.

  python3 dashboard/refresh.py premarket      # daily scan + news
  python3 dashboard/refresh.py intraday       # orb scan + entry + news + alerts
  python3 dashboard/refresh.py weekly         # rebuild the universe
  python3 dashboard/refresh.py job orb news   # any jobs by id

Intraday/premarket skip themselves on weekends. The scripts say plainly when the
market is closed or a holiday, so a stray run is harmless.

Example crontab (times are your machine's clock; adjust if you're not on Eastern):
  35 8  * * 1-5  cd /path/to/DayTrader && python3 dashboard/refresh.py premarket
  20 10 * * 1-5  cd /path/to/DayTrader && python3 dashboard/refresh.py intraday
  */15 10-15 * * 1-5  cd /path/to/DayTrader && python3 dashboard/refresh.py intraday
  0 7 * * 0      cd /path/to/DayTrader && python3 dashboard/refresh.py weekly
"""
import datetime, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jobs

PLANS = {"premarket": ["daily", "news"], "intraday": ["orb", "entry", "news", "alerts"], "weekly": ["universe"]}


def main(argv):
    if not argv:
        print(__doc__); return 2
    names = argv[1:] if argv[0] == "job" else PLANS.get(argv[0])
    if not names:
        print("unknown plan %r; use premarket, intraday, weekly or job <ids>" % argv[0]); return 2
    if argv[0] in ("premarket", "intraday") and datetime.date.today().weekday() >= 5:
        print("weekend, skipping"); return 0
    bad = 0
    for j in names:
        st = jobs.run(j)
        print("%-12s %s (rc=%s)" % (j, st["state"], st.get("rc")))
        bad += st["state"] == "failed"
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
