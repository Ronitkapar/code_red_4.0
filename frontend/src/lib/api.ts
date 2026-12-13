// Thin REST helpers. Every piece of demo data the UI shows comes from the backend.

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, "");
export const WS_BASE = API_BASE.replace(/^http/, "ws");

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

async function parse<T>(res: Response): Promise<T> {
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!res.ok) {
    const b = (body ?? {}) as { error?: string; message?: string; detail?: unknown };
    const detail = typeof b.detail === "string" ? b.detail : b.detail ? JSON.stringify(b.detail) : undefined;
    throw new ApiError(res.status, b.error ?? `HTTP_${res.status}`, b.message ?? detail ?? res.statusText);
  }
  return body as T;
}

export async function getJSON<T>(path: string, params?: Record<string, string | number | undefined>): Promise<T> {
  const url = new URL(API_BASE + path);
  for (const [k, v] of Object.entries(params ?? {})) if (v !== undefined) url.searchParams.set(k, String(v));
  try {
    return await parse<T>(await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(12000) }));
  } catch (e) {
    throw asApiError(e);
  }
}

export async function postJSON<T>(path: string, body?: unknown): Promise<T> {
  try {
    const res = await fetch(API_BASE + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return await parse<T>(res);
  } catch (e) {
    throw asApiError(e);
  }
}

function asApiError(e: unknown): ApiError {
  if (e instanceof ApiError) return e;
  return new ApiError(0, "BACKEND_UNREACHABLE", `Can't reach the backend at ${API_BASE}. Is uvicorn running?`);
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) return `${e.code}: ${e.message}`;
  return e instanceof Error ? e.message : String(e);
}
