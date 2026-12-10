export const API_URL =
  import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8002";

const TOKEN_KEY = "berkenbusch-session";

export function getAuthToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function saveAuthToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearAuthToken() {
  localStorage.removeItem(TOKEN_KEY);
}

export function apiFetch(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  const token = getAuthToken();

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  return fetch(`${API_URL}${path}`, { ...init, headers });
}

export async function readApiError(response: Response, fallback: string) {
  const data: unknown = await response.json().catch(() => ({}));
  if (!data || typeof data !== "object" || !("detail" in data)) return fallback;

  const detail = data.detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object") return JSON.stringify(detail);
  return fallback;
}
