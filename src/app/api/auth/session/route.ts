import { NextResponse } from "next/server";
import { cookies } from "next/headers";
import { sessionCookie, verifySession } from "@/lib/auth";
export async function GET() { const token = (await cookies()).get(sessionCookie.name)?.value; return NextResponse.json({ user: verifySession(token) }); }
