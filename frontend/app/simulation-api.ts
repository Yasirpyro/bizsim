import type { components } from "../../shared/api";

export type Api = components["schemas"];
const currency = new Intl.NumberFormat("en-PK", { maximumFractionDigits: 0 });
export const pkr = (value: number) => `PKR ${currency.format(value)}`;

export class RequestError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new RequestError(body?.message ?? body?.detail?.[0]?.msg ?? "The simulation could not complete this action.", response.status);
  }
  return response.json();
}

export function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { cache: "no-store", signal });
}

export function post<T>(path: string, payload: object, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), signal,
  });
}
