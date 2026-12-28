export type User = { username: string; displayName: string; role: string };

const TOKEN_KEY = "shijie.token";

export function getToken(): string {
  return window.localStorage.getItem(TOKEN_KEY) || "";
}

export function setToken(token: string): void {
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  code: string;
  detail: unknown;

  constructor(status: number, detail: unknown) {
    super("API error " + String(status));
    this.status = status;
    this.detail = detail;
    this.code = "";
    if (detail && typeof detail === "object" && "code" in (detail as Record<string, unknown>)) {
      this.code = String((detail as Record<string, unknown>).code || "");
    }
  }
}

export async function api<T>(
  path: string,
  options: { method?: string; body?: unknown } = {}
): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const token = getToken();
  if (token) {
    headers["Authorization"] = "Bearer " + token;
  }
  const response = await fetch(path, {
    method: options.method || "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  let data: unknown = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    const detail = data && typeof data === "object" && "detail" in (data as Record<string, unknown>)
      ? (data as Record<string, unknown>).detail
      : data;
    throw new ApiError(response.status, detail);
  }
  return data as T;
}
