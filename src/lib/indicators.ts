// Technical indicator series. Every function is computed causally: the value at
// index i only ever reads closes/volumes at indices <= i, so features built from
// these series never leak future information into a prediction made "as of" day i.

const average = (xs: number[]) => xs.reduce((sum, x) => sum + x, 0) / xs.length;
const stdev = (xs: number[]) => { const m = average(xs); return Math.sqrt(average(xs.map(x => (x - m) ** 2))); };

export function sma(values: number[], period: number): (number | undefined)[] {
  return values.map((_, i) => (i + 1 < period ? undefined : average(values.slice(i + 1 - period, i + 1))));
}

export function ema(values: number[], period: number): (number | undefined)[] {
  const out: (number | undefined)[] = new Array(values.length).fill(undefined);
  if (values.length < period) return out;
  const k = 2 / (period + 1);
  out[period - 1] = average(values.slice(0, period));
  for (let i = period; i < values.length; i++) out[i] = values[i] * k + (out[i - 1] as number) * (1 - k);
  return out;
}

// Wilder's smoothing, the standard RSI definition.
export function rsi(closes: number[], period = 14): (number | undefined)[] {
  const out: (number | undefined)[] = new Array(closes.length).fill(undefined);
  if (closes.length <= period) return out;
  let gainSum = 0, lossSum = 0;
  for (let i = 1; i <= period; i++) { const diff = closes[i] - closes[i - 1]; if (diff >= 0) gainSum += diff; else lossSum -= diff; }
  let avgGain = gainSum / period, avgLoss = lossSum / period;
  out[period] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
  for (let i = period + 1; i < closes.length; i++) {
    const diff = closes[i] - closes[i - 1];
    avgGain = (avgGain * (period - 1) + Math.max(0, diff)) / period;
    avgLoss = (avgLoss * (period - 1) + Math.max(0, -diff)) / period;
    out[i] = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss);
  }
  return out;
}

export function macd(closes: number[], fast = 12, slow = 26, signalPeriod = 9) {
  const emaFast = ema(closes, fast), emaSlow = ema(closes, slow);
  const macdLine: (number | undefined)[] = closes.map((_, i) => {
    const f = emaFast[i], s = emaSlow[i];
    return f === undefined || s === undefined ? undefined : f - s;
  });
  const firstValid = macdLine.findIndex(v => v !== undefined);
  const signalLine: (number | undefined)[] = new Array(closes.length).fill(undefined);
  if (firstValid >= 0 && closes.length - firstValid >= signalPeriod) {
    const k = 2 / (signalPeriod + 1);
    const seedIdx = firstValid + signalPeriod - 1;
    signalLine[seedIdx] = average(macdLine.slice(firstValid, seedIdx + 1) as number[]);
    for (let i = seedIdx + 1; i < closes.length; i++) signalLine[i] = (macdLine[i] as number) * k + (signalLine[i - 1] as number) * (1 - k);
  }
  const histogram = closes.map((_, i) => (macdLine[i] === undefined || signalLine[i] === undefined ? undefined : (macdLine[i] as number) - (signalLine[i] as number)));
  return { macdLine, signalLine, histogram };
}

export function bollingerPercentB(closes: number[], period = 20, mult = 2): (number | undefined)[] {
  const mid = sma(closes, period);
  return closes.map((close, i) => {
    if (mid[i] === undefined) return undefined;
    const window = closes.slice(i + 1 - period, i + 1);
    const sd = stdev(window);
    const upper = (mid[i] as number) + mult * sd, lower = (mid[i] as number) - mult * sd;
    return upper === lower ? 0.5 : (close - lower) / (upper - lower);
  });
}

export function momentum(closes: number[], period: number): (number | undefined)[] {
  return closes.map((close, i) => (i < period ? undefined : close / closes[i - period] - 1));
}

// Realized volatility: stdev of daily returns over the trailing window.
export function volatility(closes: number[], period = 20): (number | undefined)[] {
  return closes.map((_, i) => {
    if (i < period) return undefined;
    const rets = closes.slice(i - period + 1, i + 1).map((c, j, arr) => (j === 0 ? undefined : c / arr[j - 1] - 1)).filter((v): v is number => v !== undefined);
    return stdev(rets);
  });
}

export function volumeChange(volumes: number[], period = 20): (number | undefined)[] {
  return volumes.map((vol, i) => {
    if (i < period) return undefined;
    const base = average(volumes.slice(i - period, i));
    return base === 0 ? 0 : vol / base - 1;
  });
}

export function drawdown(closes: number[], period = 20): (number | undefined)[] {
  return closes.map((close, i) => {
    if (i < period) return undefined;
    const peak = Math.max(...closes.slice(i - period + 1, i + 1));
    return close / peak - 1;
  });
}

// Signed R^2 of a linear fit over the window: magnitude = how cleanly the price is
// trending (vs. choppy), sign = trend direction. Distinct from momentum, which only
// measures net displacement and can't tell a clean trend from a round trip.
export function trendStrength(closes: number[], period = 20): (number | undefined)[] {
  return closes.map((_, i) => {
    if (i < period - 1) return undefined;
    const window = closes.slice(i - period + 1, i + 1);
    const xs = window.map((_, j) => j), xMean = average(xs), yMean = average(window);
    let num = 0, denX = 0, denY = 0;
    for (let j = 0; j < window.length; j++) { const dx = xs[j] - xMean, dy = window[j] - yMean; num += dx * dy; denX += dx * dx; denY += dy * dy; }
    if (denX === 0 || denY === 0) return 0;
    const slope = num / denX;
    const r2 = (num * num) / (denX * denY);
    return Math.sign(slope) * r2;
  });
}
