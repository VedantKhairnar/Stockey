import { randomUUID } from "crypto";
import { NextResponse } from "next/server";
import { z } from "zod";
import { cookies } from "next/headers";
import { sessionCookie, verifySession } from "@/lib/auth";
import { getAccount, updateAccount } from "@/lib/account-store";
async function user() { return verifySession((await cookies()).get(sessionCookie.name)?.value); }
const ticker = z.string().trim().toUpperCase().regex(/^[A-Z.]{1,10}$/);
const action = z.discriminatedUnion("type", [
  z.object({ type: z.literal("watchlist"), ticker, enabled: z.boolean() }),
  z.object({ type: z.literal("holding"), ticker, shares: z.number().positive(), averageCost: z.number().positive() }),
  z.object({ type: z.literal("removeHolding"), id: z.string().uuid() }),
  z.object({ type: z.literal("paperTrade"), ticker, side: z.enum(["BUY", "SELL"]), shares: z.number().positive(), price: z.number().positive() }),
  z.object({ type: z.literal("alert"), ticker, kind: z.enum(["forecast", "volatility", "news"]) }),
  z.object({ type: z.literal("removeAlert"), id: z.string().uuid() }),
  z.object({ type: z.literal("prediction"), ticker, horizon: z.string(), expectedReturn: z.number(), confidence: z.number() })
]);
export async function GET() { const current = await user(); if (!current) return NextResponse.json({ error: "Sign in to access your workspace." }, { status: 401 }); return NextResponse.json(await getAccount(current.id)); }
export async function POST(request: Request) { const current = await user(); if (!current) return NextResponse.json({ error: "Sign in to save account data." }, { status: 401 }); try { const input = action.parse(await request.json()); const account = await updateAccount(current.id, data => {
  if (input.type === "watchlist") data.watchlist = input.enabled ? [...new Set([...data.watchlist, input.ticker])] : data.watchlist.filter(item => item !== input.ticker);
  if (input.type === "holding") data.holdings.push({ id: randomUUID(), ticker: input.ticker, shares: input.shares, averageCost: input.averageCost, createdAt: new Date().toISOString() });
  if (input.type === "removeHolding") data.holdings = data.holdings.filter(item => item.id !== input.id);
  if (input.type === "alert") data.alerts.push({ id: randomUUID(), ticker: input.ticker, kind: input.kind, enabled: true, createdAt: new Date().toISOString() });
  if (input.type === "removeAlert") data.alerts = data.alerts.filter(item => item.id !== input.id);
  if (input.type === "prediction") { data.savedPredictions.unshift({ ticker: input.ticker, horizon: input.horizon, expectedReturn: input.expectedReturn, confidence: input.confidence, createdAt: new Date().toISOString() }); data.savedPredictions = data.savedPredictions.slice(0, 100); }
  if (input.type === "paperTrade") { const cost = input.shares * input.price; if (input.side === "BUY") { if (data.paperCash < cost) throw new Error("Insufficient paper cash."); data.paperCash -= cost; } else data.paperCash += cost; data.paperTrades.unshift({ id: randomUUID(), ...input, createdAt: new Date().toISOString() }); }
 }); return NextResponse.json(account); } catch (error) { const message = error instanceof z.ZodError ? error.issues[0]?.message : error instanceof Error ? error.message : "Could not save change."; return NextResponse.json({ error: message }, { status: 400 }); } }
