export async function api<T>(path: string, token: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (token) headers.set("Authorization", "Bearer " + token);
  if (options.body) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) throw new Error("Request failed (" + response.status + ")");
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export async function checkHealth(): Promise<{ status: string }> {
  return api("/healthz", "");
}
