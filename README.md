> ## 🚀 Stockey now continues as **DayTrader**
> The actively developed version lives on the **[`day-trader` branch →](https://github.com/VedantKhairnar/Stockey/tree/day-trader)** (also mirrored at [VedantKhairnar/DayTrader](https://github.com/VedantKhairnar/DayTrader)). Start there for the latest UI.
>
> **Live demo (sample data): https://daytrader-870078277303.us-central1.run.app**

# DayTrader — the latest from this project

A dashboard for stock holders and day traders: holdings with net P&L, a watchlist, algorithm suggestions, a market heatmap, and a per-stock decision panel with evidence, an if/then plan and news. Plain Python, no install, no API keys.

<p align="center"><a href="https://github.com/VedantKhairnar/Stockey/tree/day-trader"><img src="https://raw.githubusercontent.com/VedantKhairnar/Stockey/day-trader/docs/screenshots/board.png" alt="DayTrader My Board" /></a></p>

### Market overview
![Market](https://raw.githubusercontent.com/VedantKhairnar/Stockey/day-trader/docs/screenshots/market.png)

### Watchlist and algorithm suggestions
![Watchlist](https://raw.githubusercontent.com/VedantKhairnar/Stockey/day-trader/docs/screenshots/board-cards.png)

### Per-stock decision panel
![Decision panel](https://raw.githubusercontent.com/VedantKhairnar/Stockey/day-trader/docs/screenshots/decision.png)

### Portfolio P&L
![Holdings](https://raw.githubusercontent.com/VedantKhairnar/Stockey/day-trader/docs/screenshots/holdings.png)

**[Read the full DayTrader README →](https://github.com/VedantKhairnar/Stockey/tree/day-trader#readme)**

---

## About the original Stockey

Stockey is still a standalone project and does not depend on DayTrader or any cloud service. Its original README follows unchanged.

---

# Stockey

<div align="center">
  <img src="https://img.shields.io/badge/Stock%20Research-Explainable%20AI-0ea5e9?style=for-the-badge" alt="Explainable stock research" />
  <img src="https://img.shields.io/badge/Forecasting-Transparent%20Signals-22c55e?style=for-the-badge" alt="Transparent signals" />
  <img src="https://img.shields.io/badge/Mode-Demo%20%2B%20Live-8b5cf6?style=for-the-badge" alt="Demo and live mode" />
</div>

<h3 align="center">Research the signal behind the story.</h3>

<p align="center">
  Stockey is a modern market intelligence platform for people who want more than a headline, a hot tip, or a vague bullish bias. It turns raw market data, model forecasts, and clear reasoning into one decision-ready research workspace.
</p>

<p align="center">
  <a href="#run-locally"><img src="https://img.shields.io/badge/Get%20Started-Run%20Locally-111827?style=for-the-badge" alt="Run locally" /></a>
  <a href="#why-stockey"><img src="https://img.shields.io/badge/See%20Why-Product%20Overview-1f2937?style=for-the-badge" alt="See why" /></a>
</p>

<hr />

## Why Stockey

The market is flooded with tools that either:

- show a chart and call it analysis
- produce a black-box signal with no explanation
- look polished but hide the actual reasoning

Stockey was built to do the opposite.

It turns price action, technical structure, and model output into a clear signal that people can actually evaluate.

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>📈 Forecasting with evidence</h3>
      <p>Each model forecast is trained on the stock’s own behavior and technical drivers, including trend, momentum, volatility, volume, RSI, MACD, EMA, and SMA.</p>
    </td>
    <td width="33%" valign="top">
      <h3>🧠 Explain everything</h3>
      <p>Instead of handing you a score, Stockey shows the drivers behind it—what is pushing the prediction up or down and why the setup matters.</p>
    </td>
    <td width="33%" valign="top">
      <h3>✅ Confidence you can trust</h3>
      <p>Confidence is grounded in actual out-of-sample validation, not vague branding. If the signal is weak, it says so.</p>
    </td>
  </tr>
</table>

<hr />

## The product experience

Stockey feels like a research desk, not a toy dashboard.

### Built for serious research workflows

- multi-horizon stock forecasting
- model confidence and expected return analysis
- driver-level explanation for each signal
- watchlist and portfolio tracking
- paper trading and scenario modeling
- saved predictions and opportunity scanning
- account-scoped private workspace

### Designed to answer real questions

- Is this setup backed by actual price behavior?
- How strong is the model signal?
- What is driving it?
- Is the evidence strong enough to act on?

<hr />

## Why it matters

<div align="center">
  <table>
    <tr>
      <td align="center"><strong>Transparent</strong><br />No fake certainty.</td>
      <td align="center"><strong>Actionable</strong><br />Context before conviction.</td>
      <td align="center"><strong>Operational</strong><br />Built for repeatable research.</td>
      <td align="center"><strong>Honest</strong><br />Real data or a clear provider error.</td>
    </tr>
  </table>
</div>

<hr />

## How it works

```text
1. Search or analyze a ticker
2. Pull live or delayed-real market context
3. Run the model forecast
4. Explain the signal drivers
5. Compare the evidence and decide
```

The core principle is simple:

> Understand the signal before trusting the signal.

<hr />

## Stack

- Next.js
- React
- TypeScript
- Alpha Vantage with fallback support
- Local workspace persistence and auth flow

<hr />

## Run locally

```bash
npm install
npm run dev
```

Then open: http://localhost:3000

To enable live market data, copy `.env.example` to `.env.local` and add your `ALPHA_VANTAGE_API_KEY`.

Without an Alpha Vantage key, Stockey uses real Yahoo Finance chart data and then attempts Stooq delayed daily-price data. If neither provider can return data, the app displays an error rather than generating synthetic prices, volume, or news.

<hr />

## Status

Stockey is a research-first stock intelligence app built for exploration, testing, and decision support.

> All forecasts are model estimates based on currently available data and are not investment advice or guaranteed outcomes.

<hr />

<p align="center">
  <strong>Built to help you understand what matters before you act.</strong>
</p>
