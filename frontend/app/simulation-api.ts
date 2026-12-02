import type { components } from "../../shared/api";

export type Api = components["schemas"];
const currency = new Intl.NumberFormat("en-PK", { maximumFractionDigits: 0 });
export const pkr = (value: number) => `PKR ${currency.format(value)}`;

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.message ?? body?.detail?.[0]?.msg ?? "The simulation could not complete this action.");
  }
  return response.json();
}

export function get<T>(path: string): Promise<T> {
  return request<T>(path);
}

export function post<T>(path: string, payload: object, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), signal,
  });
}
