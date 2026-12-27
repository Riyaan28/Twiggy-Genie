export function handleSessionExpiry(status: number, token: string) {
  if (status === 401 && token) {
    sessionStorage.removeItem("twiggy-token");
    sessionStorage.removeItem("genie-thread");
    window.dispatchEvent(new Event("twiggy-signout"));
  }
}

export async function api<T>(path: string, token: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (token) headers.set("Authorization", "Bearer " + token);
  if (options.body) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    handleSessionExpiry(response.status, token);
    let detail = "";
    try {
      const body = await response.json() as { detail?: unknown; error?: { message?: string; code?: string } };
      detail = body.error?.message || (body.error?.code ? `${body.error.code}` : "") || (Array.isArray(body.detail) ? body.detail.map(item => typeof item === "object" && item && "msg" in item ? String(item.msg) : String(item)).join("; ") : body.detail ? String(body.detail) : "");
    } catch { /* non-JSON response */ }
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export async function checkHealth(): Promise<{ status: string }> {
  return api("/healthz", "");
}
