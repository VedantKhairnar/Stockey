# Prediction logic

Stockey predicts a **forward return**, not an absolute dollar price. The selected
horizon is 1, 7, or 30 trading days. The displayed expected return is the model
output rounded to two decimal percentage points; an implied future price would be
`latest price × (1 + expected return)`.

## Training target

For each usable historical trading day, the target is:

`close at horizon / close today − 1`

The model is refit for the requested symbol and horizon from that symbol's own
daily price and volume history. It uses up to the latest 760 daily candles and
needs at least 50 prior sessions to construct the longest feature.

## Inputs that affect the prediction

All inputs are calculated using only data available on the day being scored:

- 10-day price momentum
- Price distance from its 20-day simple moving average
- Price distance from its 50-day simple moving average
- 14-day RSI, centered around 50
- MACD histogram, normalized by price (12/26/9 settings)
- 20-day Bollinger %B, centered around 0.5 (two standard deviations)
- 20-day realized daily-return volatility
- Volume relative to its preceding 20-day average
- Signed 20-day trend fit (linear-regression R², signed by slope)

## Model and validation

The inputs are standardized on the training set, then fitted with ridge
regression. The regularization strength is selected from `0.5, 2, 8, 24, 64`
using mean absolute error on a later chronological validation slice. The final
live forecast uses the model trained only on the earlier slice, so its reported
validation describes those same coefficients.

Validation is chronological—never randomly shuffled. For 7- and 30-day
horizons, overlapping forward-return windows are reduced to non-overlapping
checks when reporting directional accuracy and mean absolute error.

## What is not an input to the value prediction

News sentiment is fetched for some live snapshots, but historical training rows
use a constant neutral value because archived per-day news is unavailable. A
constant standardized feature receives a zero ridge coefficient, so news does
not currently change the expected return. Account data, watchlists, holdings,
paper trades, and the confidence score also do not affect it.
