import { promises as fs } from "fs";
import path from "path";

export type Holding = { id: string; ticker: string; shares: number; averageCost: number; createdAt: string };
export type PaperTrade = { id: string; ticker: string; side: "BUY" | "SELL"; shares: number; price: number; createdAt: string };
export type Alert = { id: string; ticker: string; kind: "forecast" | "volatility" | "news"; enabled: boolean; createdAt: string };
export type AccountData = { watchlist: string[]; holdings: Holding[]; paperCash: number; paperTrades: PaperTrade[]; alerts: Alert[]; savedPredictions: { ticker: string; horizon: string; expectedReturn: number; confidence: number; createdAt: string }[] };
const file = path.join(process.cwd(), "data", "accounts.json");
const blank = (): AccountData => ({ watchlist: ["AAPL", "NVDA", "MSFT"], holdings: [], paperCash: 10_000, paperTrades: [], alerts: [], savedPredictions: [] });
async function all(): Promise<Record<string, AccountData>> { try { return JSON.parse(await fs.readFile(file, "utf8")); } catch (error) { if ((error as NodeJS.ErrnoException).code === "ENOENT") return {}; throw error; } }
async function save(data: Record<string, AccountData>) { await fs.mkdir(path.dirname(file), { recursive: true }); await fs.writeFile(file, JSON.stringify(data, null, 2), { mode: 0o600 }); }
export async function getAccount(userId: string) { const data = await all(); return data[userId] ?? blank(); }
export async function updateAccount(userId: string, mutate: (account: AccountData) => void) { const data = await all(); const account = data[userId] ?? blank(); mutate(account); data[userId] = account; await save(data); return account; }
