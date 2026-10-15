import { NextResponse } from "next/server";
import { getMarketSnapshot } from "@/lib/market-data";
import { makeForecast } from "@/lib/prediction";
export async function GET(_: Request, { params }: { params: Promise<{ symbol: string }> }) {
  const { symbol } = await params;
  if (!/^[A-Za-z.]{1,10}$/.test(symbol)) return NextResponse.json({ error: "Enter a valid ticker symbol." }, { status: 400 });
  try { const snapshot = await getMarketSnapshot(symbol.toUpperCase()); return NextResponse.json({ snapshot, forecasts: ["1D", "7D", "30D"].map(h => makeForecast(snapshot, h as "1D" | "7D" | "30D")) }); } catch (error) { return NextResponse.json({ error: error instanceof Error ? error.message : "No real market data is currently available." }, { status: 502 }); }
}
