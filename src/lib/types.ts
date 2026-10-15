export type Candle = { date: string; close: number; volume: number };
export type NewsItem = { title: string; source: string; url: string; publishedAt: string; sentiment: "Positive" | "Neutral" | "Negative"; relevance: number };
export type StockSnapshot = { symbol: string; name: string; price: number; change: number; changePercent: number; currency: string; candles: Candle[]; news: NewsItem[]; source: "live" | "delayed"; updatedAt: string };
export type Forecast = {
  horizon: "1D" | "7D" | "30D";
  direction: "Bullish" | "Neutral" | "Bearish";
  expectedReturn: number;
  confidence: number;
  drivers: { label: string; score: number; detail: string }[];
  risks: string[];
  modelVersion: string;
  validation: { sampleSize: number; directionalAccuracy: number; mae: number };
};
