import type { Candle, Forecast, StockSnapshot } from "./types";
import { bollingerPercentB, macd, momentum, rsi, sma, trendStrength, volatility, volumeChange } from "./indicators";
import { contributions, fitWithWalkForwardValidation, predict, TARGET_INDEPENDENT_SAMPLES } from "./regression";

const HORIZON_DAYS: Record<Forecast["horizon"], number> = { "1D": 1, "7D": 7, "30D": 30 };
// Longest lookback among the indicators below (SMA-50) plus headroom for MACD's signal seed.
const MIN_LOOKBACK = 50;

type FeatureName = "momentum10" | "smaGap20" | "smaGap50" | "rsiCentered" | "macdHistNorm" | "bollingerCentered" | "volatility20" | "volumeChange20" | "trendStrength20" | "newsSentiment";
const FEATURE_ORDER: FeatureName[] = ["momentum10", "smaGap20", "smaGap50", "rsiCentered", "macdHistNorm", "bollingerCentered", "volatility20", "volumeChange20", "trendStrength20", "newsSentiment"];

function newsSentimentScore(snapshot: StockSnapshot) {
  if (!snapshot.news.length) return 0;
  const weight = { Positive: 1, Neutral: 0, Negative: -1 } as const;
  const total = snapshot.news.reduce((sum, n) => sum + weight[n.sentiment] * n.relevance, 0);
  const relevance = snapshot.news.reduce((sum, n) => sum + n.relevance, 0);
  return relevance === 0 ? 0 : total / relevance;
}

function buildFeatureSeries(closes: number[], volumes: number[]) {
  return {
    momentum10: momentum(closes, 10),
    sma20: sma(closes, 20),
    sma50: sma(closes, 50),
    rsi14: rsi(closes, 14),
    macdHist: macd(closes).histogram,
    bbPercentB: bollingerPercentB(closes, 20),
    volatility20: volatility(closes, 20),
    volumeChange20: volumeChange(volumes, 20),
    trendStrength20: trendStrength(closes, 20),
  };
}

// Historical rows have no per-day archived news feed available from a free provider,
// so their news feature is a neutral 0 rather than a fabricated backfilled value —
// only the live "today" row carries the actual current sentiment reading.
function rowAt(series: ReturnType<typeof buildFeatureSeries>, closes: number[], i: number, newsSentiment: number): number[] | undefined {
  const { momentum10, sma20, sma50, rsi14, macdHist, bbPercentB, volatility20, volumeChange20, trendStrength20 } = series;
  const vals = [momentum10[i], sma20[i], sma50[i], rsi14[i], macdHist[i], bbPercentB[i], volatility20[i], volumeChange20[i], trendStrength20[i]];
  if (vals.some(v => v === undefined)) return undefined;
  const [m10, s20, s50, r14, mh, bb, vol20, volc20, ts20] = vals as number[];
  const close = closes[i];
  return [m10, close / s20 - 1, close / s50 - 1, (r14 - 50) / 50, mh / close, bb - 0.5, vol20, volc20, ts20, newsSentiment];
}

function describeDriver(name: FeatureName, snapshot: StockSnapshot, series: ReturnType<typeof buildFeatureSeries>, latestIndex: number): { label: string; detail: string } {
  const pct = (x: number) => `${x >= 0 ? "+" : ""}${(x * 100).toFixed(1)}%`;
  switch (name) {
    case "momentum10": return { label: "10-day momentum", detail: `Price has moved ${pct(series.momentum10[latestIndex] as number)} over the last 10 sessions.` };
    case "smaGap20": { const s20 = series.sma20[latestIndex] as number; return { label: "20-day trend", detail: `Price is ${snapshot.price >= s20 ? "above" : "below"} its 20-day average (${pct(snapshot.price / s20 - 1)}).` }; }
    case "smaGap50": { const s50 = series.sma50[latestIndex] as number; return { label: "50-day trend", detail: `Price is ${snapshot.price >= s50 ? "above" : "below"} its 50-day average (${pct(snapshot.price / s50 - 1)}).` }; }
    case "rsiCentered": { const r = series.rsi14[latestIndex] as number; return { label: "RSI momentum", detail: `RSI(14) is ${r.toFixed(0)}${r > 70 ? ", in overbought territory" : r < 30 ? ", in oversold territory" : ", in neutral territory"}.` }; }
    case "macdHistNorm": { const mh = series.macdHist[latestIndex] as number; return { label: "MACD histogram", detail: `MACD histogram is ${mh >= 0 ? "positive" : "negative"}, suggesting momentum is ${mh >= 0 ? "strengthening" : "weakening"}.` }; }
    case "bollingerCentered": { const bb = series.bbPercentB[latestIndex] as number; return { label: "Bollinger position", detail: `Price sits at %B ${bb.toFixed(2)} of its 20-day band (0 = lower band, 1 = upper band).` }; }
    case "volatility20": { const v = series.volatility20[latestIndex] as number; return { label: "Realized volatility", detail: `${(v * 100).toFixed(1)}% daily volatility over the trailing 20 sessions.` }; }
    case "volumeChange20": { const vc = series.volumeChange20[latestIndex] as number; return { label: "Volume trend", detail: `Volume is ${pct(vc)} versus its 20-day average.` }; }
    case "trendStrength20": { const ts = series.trendStrength20[latestIndex] as number; return { label: "Trend quality", detail: `Trend fit over 20 sessions is ${ts >= 0 ? "upward" : "downward"} with R² ${Math.abs(ts).toFixed(2)} (higher = cleaner trend, lower = choppier).` }; }
    case "newsSentiment": { const positive = snapshot.news.filter(n => n.sentiment === "Positive").length, negative = snapshot.news.filter(n => n.sentiment === "Negative").length; return { label: "News sentiment", detail: `${positive} positive and ${negative} negative relevant headlines in the current feed.` }; }
  }
}

export function makeForecast(snapshot: StockSnapshot, horizon: Forecast["horizon"] = "7D"): Forecast {
  const closes = snapshot.candles.map((c: Candle) => c.close);
  const volumes = snapshot.candles.map((c: Candle) => c.volume);
  const horizonDays = HORIZON_DAYS[horizon];
  const series = buildFeatureSeries(closes, volumes);
  const latestIndex = closes.length - 1;
  const liveNewsSentiment = newsSentimentScore(snapshot);

  const X: number[][] = [], y: number[] = [];
  for (let i = MIN_LOOKBACK; i <= latestIndex - horizonDays; i++) {
    const row = rowAt(series, closes, i, 0);
    if (!row) continue;
    X.push(row);
    y.push(closes[i + horizonDays] / closes[i] - 1);
  }

  const todayRow = rowAt(series, closes, latestIndex, liveNewsSentiment);
  const modelVersion = `ridge-walkforward-v1/${horizon}`;

  if (X.length < 20 || !todayRow) {
    return {
      horizon, direction: "Neutral", expectedReturn: 0, confidence: 30,
      drivers: [{ label: "Limited history", score: 0, detail: `Only ${X.length} labeled historical windows are available for this horizon — too few to fit a reliable model.` }],
      risks: ["This estimate can change when market conditions or news change.", "Insufficient price history for this symbol to validate a forecast; treat this as low-confidence."],
      modelVersion, validation: { sampleSize: X.length, directionalAccuracy: 0.5, mae: 0 },
    };
  }

  const { model, validation } = fitWithWalkForwardValidation(X, y, horizonDays);
  const expectedReturnRaw = predict(model, todayRow);
  const expectedReturn = Number((expectedReturnRaw * 100).toFixed(2));
  const contribs = contributions(model, todayRow);

  const drivers = FEATURE_ORDER
    .map((name, idx) => ({ name, contribution: contribs[idx] }))
    .sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution))
    .slice(0, 5)
    .map(({ name, contribution }) => {
      const { label, detail } = describeDriver(name, snapshot, series, latestIndex);
      return { label, detail, score: Number((contribution * 100).toFixed(2)) };
    });

  // validation.sampleSize now counts non-overlapping windows only (see regression.ts),
  // so a handful of them genuinely is most of what's knowable — full confidence scaling
  // kicks in at TARGET_INDEPENDENT_SAMPLES rather than the much larger raw window count.
  const sampleFactor = Math.min(1, validation.sampleSize / TARGET_INDEPENDENT_SAMPLES);
  const rawConfidence = 50 + (validation.directionalAccuracy - 0.5) * 100;
  const confidence = Math.round(Math.max(30, Math.min(88, 50 + (rawConfidence - 50) * sampleFactor)));

  const direction: Forecast["direction"] = expectedReturn > 0.3 ? "Bullish" : expectedReturn < -0.3 ? "Bearish" : "Neutral";

  const risks = [
    "This estimate can change when market conditions or news change.",
    "Past patterns and technical signals do not guarantee future returns.",
  ];
  if (validation.sampleSize < TARGET_INDEPENDENT_SAMPLES) risks.push(`Only ${validation.sampleSize} non-overlapping historical ${horizon} window${validation.sampleSize === 1 ? "" : "s"} could be checked for this symbol, so the accuracy estimate below is not very statistically stable yet.`);
  if (validation.directionalAccuracy < 0.55) risks.push(`Across those independent windows, this model's direction call was correct only ${Math.round(validation.directionalAccuracy * 100)}% of the time — close to a coin flip for this horizon.`);
  const vol = series.volatility20[latestIndex];
  if (vol !== undefined && vol > 0.025) risks.push(`Realized volatility is elevated (${(vol * 100).toFixed(1)}% daily), which widens the likely range of outcomes.`);

  return { horizon, direction, expectedReturn, confidence, drivers, risks, modelVersion, validation: { sampleSize: validation.sampleSize, directionalAccuracy: Number(validation.directionalAccuracy.toFixed(2)), mae: Number((validation.mae * 100).toFixed(2)) } };
}
