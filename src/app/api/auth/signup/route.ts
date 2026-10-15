import { NextResponse } from "next/server";
import { z } from "zod";
import { createUser, sessionCookie, signSession } from "@/lib/auth";
const schema = z.object({ name: z.string().trim().min(2, "Enter your name.").max(80), email: z.string().trim().email("Enter a valid email."), password: z.string().min(8, "Use at least 8 characters.").max(128) });
export async function POST(request: Request) { try { const input = schema.parse(await request.json()); const user = await createUser(input.email.toLowerCase(), input.password, input.name); const response = NextResponse.json({ user }, { status: 201 }); response.cookies.set(sessionCookie.name, signSession(user), sessionCookie.options); return response; } catch (error) { const message = error instanceof z.ZodError ? error.issues[0]?.message : error instanceof Error ? error.message : "Could not create account."; return NextResponse.json({ error: message }, { status: 400 }); } }
