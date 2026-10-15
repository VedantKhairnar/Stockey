import { NextResponse } from "next/server";
import { z } from "zod";
import { authenticate, sessionCookie, signSession } from "@/lib/auth";
const schema = z.object({ email: z.string().trim().email(), password: z.string().min(1) });
export async function POST(request: Request) { try { const input = schema.parse(await request.json()); const user = await authenticate(input.email.toLowerCase(), input.password); if (!user) return NextResponse.json({ error: "Email or password is incorrect." }, { status: 401 }); const response = NextResponse.json({ user }); response.cookies.set(sessionCookie.name, signSession(user), sessionCookie.options); return response; } catch { return NextResponse.json({ error: "Enter a valid email and password." }, { status: 400 }); } }
