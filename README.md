# DayTrader

A dashboard for stock holders and day traders: what you own, what you are watching, what the rules say to do next, and why. Plain Python (standard library only) with a single-file HTML/JS front end. No install, no API keys.

**Live demo (sample data): https://daytrader-870078277303.us-central1.run.app**

![My Board](docs/screenshots/board.png)

## What it does

- **My Board** — three boards in one view: **Holdings** (shares, average cost, net P&L in dollars and percent, today's move, a trailing-stop line), **My Watchlist** (entry triggers and invalidation levels), and **Suggested by the algorithm** (strong uptrends and pullbacks you are not tracking yet).
- **Market** — index strip, market breadth, sector table, a "race" chart of every large cap, and a sector heatmap. Your own stocks are outlined.
- **Per-stock decision panel** — click any ticker for the evidence tally, an if/then plan in real prices and dollars, price charts, the stock's own history after similar setups, a volatility simulation, and related news with tone.
- **Global time range** — 1D, 1W, 1M, 3M, 6M, 1Y, 5Y; every chart updates together and is cached locally.
- **Live prices** — optional polling, including pre-market and after-hours quotes.
- **Fetch all data** — one button, or pick which jobs to run (scans, news, entry checks, alerts, Time Machine). Each run is saved as a dated snapshot.
- **Legend** — every flag and term explained in plain words.

### Market overview
![Market overview](docs/screenshots/market.png)
![Sector heatmap](docs/screenshots/heatmap.png)

### Watchlist and algorithm suggestions
![Watchlist and suggestions](docs/screenshots/board-cards.png)

### Per-stock decision panel
![Decision panel](docs/screenshots/decision.png)
![Evidence, history and news](docs/screenshots/decision-evidence.png)

### Portfolio P&L and Legend
![Holdings](docs/screenshots/holdings.png)
![Legend](docs/screenshots/legend.png)

## How to read the flags

Flags are **mechanical rules on past prices, not predictions**: a trailing stop (20-day high minus 2.5 x ATR), RSI, 20/50-day averages, pace-adjusted relative volume, 20-day closing-high breakouts, and a loss review at -10% from cost. The simulation has zero drift by construction, so it shows how far a stock can wander, not which way. Nothing here is investment advice.

## Run it locally

    python3 dashboard/server.py            # http://127.0.0.1:8765

Put your own positions in `trader/portfolio.json` (or use **Edit shares / cost** in the app):

    {"positions": [{"ticker": "IONQ", "shares": 12, "avg_cost": 32.0}]}

The scan, news, entry and alert jobs use the [day-trader-skill](https://github.com/jakeschincariol/day-trader-skill) scripts; point `TRADER_SKILLS_DIR` at the folder that holds them. Without them the board, market, charts and decision panel still work.

Runs on localhost only, has no order endpoint, and never places a trade. `dashboard/refresh.py` runs the same jobs from cron (see `dashboard/README.md`).

## Deploy

The included `Dockerfile` runs a **read-only public mode** (`DASH_PUBLIC=1`): no job runner, no edits, sample holdings from `demo/`. Deploy with:

    gcloud run deploy daytrader --source . --region us-central1 --allow-unauthenticated

## Data

Free, delayed Yahoo Finance data (unofficial endpoints, no overnight or weekend prints), so figures will differ slightly from your broker.

## Layout

| Path | Purpose |
|---|---|
| `dashboard/server.py` | HTTP server and API |
| `dashboard/analysis.py` | Rules, boards, market, quotes, series cache |
| `dashboard/decision.py` | Per-stock evidence, plan, simulation, news |
| `dashboard/jobs.py`, `refresh.py` | Job runner and cron entry point |
| `dashboard/static/index.html` | The whole front end |
| `demo/` | Sample data for the public demo |
