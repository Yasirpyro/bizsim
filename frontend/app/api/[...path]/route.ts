import type { NextRequest } from "next/server";

const supported = new Set(["ideas", "blueprints", "runs"]);
const maxRequestBytes = 64_000;

type Context = { params: Promise<{ path: string[] }> };

async function forward(request: NextRequest, { params }: Context) {
  const { path } = await params;
  if (!supported.has(path[0]) || path.includes("..") || path.includes(".")) {
    return Response.json({ message: "API route not found." }, { status: 404 });
  }
  const origin = process.env.BIZSIM_API_ORIGIN ?? (process.env.VERCEL ? "" : "http://127.0.0.1:8000");
  if (!origin) return Response.json({ message: "The release API is not configured." }, { status: 503 });

  const url = new URL("/" + path.map((segment) => encodeURIComponent(segment)).join("/"), origin);
  url.search = request.nextUrl.search;
  const headers = new Headers();
  for (const name of ["content-type", "last-event-id"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const token = process.env.BIZSIM_PROXY_TOKEN;
  if (token) headers.set("x-bizsim-proxy-key", token);
  const body = request.method === "GET" ? undefined : await request.arrayBuffer();
  if (body && body.byteLength > maxRequestBytes) {
    return Response.json({ message: "The request is too large." }, { status: 413 });
  }

  try {
    const result = await fetch(url, {
      method: request.method, headers, body, cache: "no-store", signal: request.signal,
      redirect: "error",
    });
    const responseHeaders = new Headers({ "cache-control": "no-store, no-transform" });
    const type = result.headers.get("content-type");
    if (type) responseHeaders.set("content-type", type);
    if (type?.includes("text/event-stream")) responseHeaders.set("x-accel-buffering", "no");
    return new Response(result.body, { status: result.status, headers: responseHeaders });
  } catch {
    return Response.json({ message: "The simulation server is unavailable." }, { status: 502 });
  }
}

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
