# Day Trader Console

A local dashboard over the day-trader skills. Standard library Python, no install.

    python3 dashboard/server.py            # http://127.0.0.1:8765

- Reads `trader/*.json` (scanner hits, news, entries, plan, Time Machine, prices, alerts).
- **Jobs** tab runs the read-only scripts (universe, daily/orb scan, news, entry, alerts, Time Machine) and shows logs.
- Localhost only. Only whitelisted jobs in `jobs.py` can run. There is no order endpoint; trader-broker is not wired in.

## Cron

`refresh.py` runs the same jobs from the command line (the dashboard shows their status too):

    python3 dashboard/refresh.py premarket   # daily scan + news
    python3 dashboard/refresh.py intraday    # orb + entry + news + alerts
    python3 dashboard/refresh.py weekly      # rebuild the universe

    # crontab -e   (times use your machine's clock; these assume US Eastern)
    35 8  * * 1-5      cd /Users/vedantkhairnar/Documents/Work/DayTrader && python3 dashboard/refresh.py premarket
    */15 10-15 * * 1-5 cd /Users/vedantkhairnar/Documents/Work/DayTrader && python3 dashboard/refresh.py intraday
    0 7 * * 0          cd /Users/vedantkhairnar/Documents/Work/DayTrader && python3 dashboard/refresh.py weekly

Set `SEC_USER_AGENT="Your Name you@example.com"` (or `sec_user_agent` in `trader/config.json`) to include SEC filings in the news job; without it the job runs headlines-only.
