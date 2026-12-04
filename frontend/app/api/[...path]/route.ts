import type { NextRequest } from "next/server";

const supported = new Set(["ideas", "blueprints", "runs"]);
const maxRequestBytes = 64_000;
const sharedReportPath = /^shared\/reports\/[A-Za-z0-9_-]{32}(?:\/pdf)?$/;

type Context = { params: Promise<{ path: string[] }> };

function backendOrigin(value: string): URL | undefined {
  const configured = value.trim().replace(/^(['"])(.*)\1$/, "$2").trim();
  if (!configured) return undefined;
  const address = /^[a-z\d.-]+(?::\d+)?\/?$/i.test(configured)
    ? `https://${configured}` : configured;
  try {
    const url = new URL(address);
    if ((!["https:", "http:"].includes(url.protocol)) || (process.env.VERCEL && url.protocol !== "https:")
      || url.username || url.password || url.pathname !== "/" || url.search || url.hash) return undefined;
    return url;
  } catch {
    return undefined;
  }
}

async function forward(request: NextRequest, { params }: Context) {
  const { path } = await params;
  const sharedReport = request.method === "GET" && sharedReportPath.test(path.join("/"));
  if ((!supported.has(path[0]) && !sharedReport) || path.includes("..") || path.includes(".")) {
    return Response.json({ message: "API route not found." }, { status: 404 });
  }
  const configured = process.env.BIZSIM_API_ORIGIN ?? (process.env.VERCEL ? "" : "http://127.0.0.1:8000");
  const origin = backendOrigin(configured);
  if (!origin) {
    console.error("BIZSIM_API_ORIGIN must be a backend origin without a path.");
    return Response.json({ message: "The release API is not configured." }, { status: 503 });
  }

  const url = new URL("/" + path.map((segment) => encodeURIComponent(segment)).join("/"), origin);
  url.search = request.nextUrl.search;
  const headers = new Headers();
  for (const name of ["content-type", "last-event-id"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const token = process.env.BIZSIM_PROXY_TOKEN;
  if (token) headers.set("x-bizsim-proxy-key", token);
  try {
    const body = request.method === "GET" ? undefined : await request.arrayBuffer();
    if (body && body.byteLength > maxRequestBytes) {
      return Response.json({ message: "The request is too large." }, { status: 413 });
    }
    const result = await fetch(url, {
      method: request.method, headers, body, cache: "no-store", signal: request.signal,
      redirect: "error",
    });
    const responseHeaders = new Headers({ "cache-control": "no-store, no-transform" });
    const type = result.headers.get("content-type");
    if (type) responseHeaders.set("content-type", type);
    if (sharedReport) {
      for (const name of ["content-disposition", "content-security-policy", "referrer-policy", "x-content-type-options"]) {
        const value = result.headers.get(name);
        if (value) responseHeaders.set(name, value);
      }
    }
    if (type?.includes("text/event-stream")) responseHeaders.set("x-accel-buffering", "no");
    return new Response(result.body, { status: result.status, headers: responseHeaders });
  } catch {
    return Response.json({ message: "The simulation server is unavailable." }, { status: 502 });
  }
}

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
