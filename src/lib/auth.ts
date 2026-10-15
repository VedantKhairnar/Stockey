import { createHmac, randomBytes, randomUUID, scrypt as nodeScrypt, timingSafeEqual } from "crypto";
import { promises as fs } from "fs";
import path from "path";
import { promisify } from "util";

const scrypt = promisify(nodeScrypt);
const usersFile = path.join(process.cwd(), "data", "users.json");
const secret = process.env.AUTH_SECRET || "development-only-secret-change-before-deploying";
export type SafeUser = { id: string; email: string; name: string; createdAt: string };
type User = SafeUser & { passwordHash: string };

async function readUsers(): Promise<User[]> { try { return JSON.parse(await fs.readFile(usersFile, "utf8")) as User[]; } catch (error) { if ((error as NodeJS.ErrnoException).code === "ENOENT") return []; throw error; } }
async function writeUsers(users: User[]) { await fs.mkdir(path.dirname(usersFile), { recursive: true }); await fs.writeFile(usersFile, JSON.stringify(users, null, 2), { mode: 0o600 }); }
export async function hashPassword(password: string) { const salt = randomBytes(16).toString("hex"); const hash = (await scrypt(password, salt, 64)) as Buffer; return `${salt}:${hash.toString("hex")}`; }
export async function verifyPassword(password: string, saved: string) { const [salt, expected] = saved.split(":"); if (!salt || !expected) return false; const actual = (await scrypt(password, salt, 64)) as Buffer; const expectedBuffer = Buffer.from(expected, "hex"); return actual.length === expectedBuffer.length && timingSafeEqual(actual, expectedBuffer); }
export async function createUser(email: string, password: string, name: string): Promise<SafeUser> { const users = await readUsers(); if (users.some(user => user.email === email)) throw new Error("An account already exists for this email."); const user: User = { id: randomUUID(), email, name, passwordHash: await hashPassword(password), createdAt: new Date().toISOString() }; users.push(user); await writeUsers(users); return safeUser(user); }
export async function authenticate(email: string, password: string): Promise<SafeUser | null> { const user = (await readUsers()).find(candidate => candidate.email === email); return user && await verifyPassword(password, user.passwordHash) ? safeUser(user) : null; }
const safeUser = ({ id, email, name, createdAt }: User): SafeUser => ({ id, email, name, createdAt });
export function signSession(user: SafeUser) { const payload = Buffer.from(JSON.stringify({ id: user.id, email: user.email, name: user.name, exp: Date.now() + 1000 * 60 * 60 * 24 * 7 })).toString("base64url"); return `${payload}.${createHmac("sha256", secret).update(payload).digest("base64url")}`; }
export function verifySession(token?: string): SafeUser | null { if (!token) return null; const [payload, signature] = token.split("."); if (!payload || !signature) return null; const expected = createHmac("sha256", secret).update(payload).digest("base64url"); if (signature.length !== expected.length || !timingSafeEqual(Buffer.from(signature), Buffer.from(expected))) return null; try { const user = JSON.parse(Buffer.from(payload, "base64url").toString()) as SafeUser & { exp: number }; return user.exp > Date.now() ? { id: user.id, email: user.email, name: user.name, createdAt: "" } : null; } catch { return null; } }
export const sessionCookie = { name: "stockey_session", options: { httpOnly: true, sameSite: "lax" as const, secure: process.env.NODE_ENV === "production", path: "/", maxAge: 60 * 60 * 24 * 7 } };
