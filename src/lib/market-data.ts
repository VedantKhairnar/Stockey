import { z } from "zod";
import { promises as fs } from "fs";
import path from "path";
import type { Candle, NewsItem, StockSnapshot } from "./types";

export interface MarketDataProvider { getSnapshot(symbol: string): Promise<StockSnapshot> }
const quoteSchema = z.object({ "Global Quote": z.object({ "05. price": z.string(), "09. change": z.string(), "10. change percent": z.string() }).optional() });

class AlphaVantageProvider implements MarketDataProvider {
  async getSnapshot(symbol: string): Promise<StockSnapshot> {
    const key = process.env.ALPHA_VANTAGE_API_KEY; if (!key) throw new Error("Alpha Vantage is not configured.");
    const [quoteResponse, dailyResponse, newsResponse] = await Promise.all([
      fetch(`https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol=${symbol}&apikey=${key}`, { next: { revalidate: 60 } }),
      fetch(`https://www.alphavantage.co/query?function=TIME_SERIES_DAILY&symbol=${symbol}&outputsize=full&apikey=${key}`, { next: { revalidate: 3600 } }),
      fetch(`https://www.alphavantage.co/query?function=NEWS_SENTIMENT&tickers=${symbol}&limit=6&apikey=${key}`, { next: { revalidate: 900 } })
    ]);
    const quote = quoteSchema.parse(await quoteResponse.json())["Global Quote"];
    const daily = (await dailyResponse.json())["Time Series (Daily)"] as Record<string, Record<string, string>> | undefined;
    const feed = (await newsResponse.json()).feed as Array<Record<string, string>> | undefined;
    if (!quote || !daily) throw new Error("Alpha Vantage returned no quote history.");
    const candles: Candle[] = Object.entries(daily).map(([date, value]) => ({ date, close: Number(value["4. close"]), volume: Number(value["5. volume"]) })).reverse().filter(candle => Number.isFinite(candle.close)).slice(-760);
    const news: NewsItem[] = (feed ?? []).map(item => ({ title: item.title, source: item.source, url: item.url, publishedAt: item.time_published, sentiment: item.overall_sentiment_label?.includes("Bearish") ? "Negative" : item.overall_sentiment_label?.includes("Bullish") ? "Positive" : "Neutral", relevance: .8 }));
    return { symbol, name: symbol, price: Number(quote["05. price"]), change: Number(quote["09. change"]), changePercent: Number.parseFloat(quote["10. change percent"]), currency: "USD", candles, news, source: "live", updatedAt: new Date().toISOString() };
  }
}

type YahooChart = { chart?: { result?: Array<{ meta?: { regularMarketPrice?: number; chartPreviousClose?: number; currency?: string; longName?: string; shortName?: string }; timestamp?: number[]; indicators?: { quote?: Array<{ close?: Array<number | null>; volume?: Array<number | null> }> } }> } };
class YahooFinanceProvider implements MarketDataProvider {
  async getSnapshot(symbol: string): Promise<StockSnapshot> {
    const response = await fetch(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(symbol)}?range=2y&interval=1d`, { headers: { "User-Agent": "Mozilla/5.0" }, next: { revalidate: 900 } });
    if (!response.ok) throw new Error(`Yahoo Finance chart request failed (${response.status}).`);
    const chart = (await response.json()) as YahooChart; const result = chart.chart?.result?.[0]; const meta = result?.meta, timestamps = result?.timestamp, quote = result?.indicators?.quote?.[0];
    if (!meta || !timestamps || !quote?.close) throw new Error("Yahoo Finance returned no chart history.");
    const candles: Candle[] = timestamps.map((timestamp, index) => ({ date: new Date(timestamp * 1000).toISOString().slice(0, 10), close: quote.close?.[index], volume: quote.volume?.[index] })).filter((candle): candle is Candle => typeof candle.close === "number" && Number.isFinite(candle.close) && typeof candle.volume === "number").slice(-760);
    if (candles.length < 30) throw new Error("Yahoo Finance returned insufficient price history.");
    const price = meta.regularMarketPrice ?? candles.at(-1)!.close, previous = meta.chartPreviousClose ?? candles.at(-2)!.close;
    return { symbol, name: meta.longName ?? meta.shortName ?? symbol, price, change: Number((price - previous).toFixed(2)), changePercent: Number(((price / previous - 1) * 100).toFixed(2)), currency: meta.currency ?? "USD", candles, news: [], source: "delayed", updatedAt: new Date().toISOString() };
  }
}

class StooqProvider implements MarketDataProvider {
  async getSnapshot(input: string): Promise<StockSnapshot> {
    const symbol = input.toUpperCase(); const response = await fetch(`https://stooq.com/q/d/l/?s=${encodeURIComponent(symbol.toLowerCase())}.us&i=d`, { next: { revalidate: 3600 } });
    if (!response.ok) throw new Error("Delayed market-data provider is unavailable.");
    const rows = (await response.text()).trim().split("\n");
    const candles: Candle[] = rows.slice(1).map(row => { const [date, , , , close, volume] = row.trim().split(","); return { date, close: Number(close), volume: Number(volume) }; }).filter(candle => candle.date && Number.isFinite(candle.close) && candle.close > 0).slice(-760);
    if (candles.length < 30) throw new Error(`No real daily price history is available for ${symbol}.`);
    const latest = candles.at(-1)!, previous = candles.at(-2)!;
    return { symbol, name: symbol, price: latest.close, change: Number((latest.close - previous.close).toFixed(2)), changePercent: Number((((latest.close - previous.close) / previous.close) * 100).toFixed(2)), currency: "USD", candles, news: [], source: "delayed", updatedAt: `${latest.date} close` };
  }
}

const cacheFile = path.join(process.cwd(), "data", "market-cache.json");
type CacheEntry = { expiresAt: number; snapshot: StockSnapshot };
const memoryCache = new Map<string, CacheEntry>();
async function readCache(): Promise<Record<string, CacheEntry>> { try { return JSON.parse(await fs.readFile(cacheFile, "utf8")); } catch (error) { if ((error as NodeJS.ErrnoException).code === "ENOENT") return {}; throw error; } }
async function writeCache(symbol: string, entry: CacheEntry) { const all = await readCache(); all[symbol] = entry; await fs.mkdir(path.dirname(cacheFile), { recursive: true }); await fs.writeFile(cacheFile, JSON.stringify(all, null, 2), { mode: 0o600 }); }
export async function getMarketSnapshot(symbol: string): Promise<StockSnapshot> {
  const key = symbol.toUpperCase(); const cached = memoryCache.get(key); if (cached && cached.expiresAt > Date.now()) return cached.snapshot;
  const disk = (await readCache())[key]; if (disk && disk.expiresAt > Date.now()) { memoryCache.set(key, disk); return disk.snapshot; }
  let lastError: unknown; for (const provider of [new AlphaVantageProvider(), new YahooFinanceProvider(), new StooqProvider()]) { try { const snapshot = await provider.getSnapshot(key); const entry = { snapshot, expiresAt: Date.now() + 15 * 60_000 }; memoryCache.set(key, entry); writeCache(key, entry).catch(() => undefined); return snapshot; } catch (error) { lastError = error; } }
  throw lastError instanceof Error ? lastError : new Error("No real market-data provider is available.");
}
