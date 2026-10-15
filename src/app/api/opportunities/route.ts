import { NextResponse } from "next/server";
import { getMarketSnapshot } from "@/lib/market-data";
import { makeForecast } from "@/lib/prediction";
export async function GET() { const symbols = ["AAPL", "NVDA", "MSFT", "AMZN", "TSLA"]; const items = await Promise.all(symbols.map(async ticker => { const snapshot = await getMarketSnapshot(ticker); const forecast = makeForecast(snapshot, "7D"); return { ticker, name: snapshot.name, price: snapshot.price, forecast, reason: forecast.drivers.filter(driver => driver.score > 0).slice(0, 2).map(driver => driver.label) }; })); return NextResponse.json(items.sort((a, b) => b.forecast.expectedReturn - a.forecast.expectedReturn)); }
