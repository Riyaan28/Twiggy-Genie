/**
 * Typed HTTP client placeholder (extended with auth, errors, and SSE in Phases 2–7).
 */
export async function checkHealth(): Promise<{ status: string }> {
  const response = await fetch("/healthz");
  if (!response.ok) {
    throw new Error(`Health check failed with status ${response.status}`);
  }
  return (await response.json()) as { status: string };
}
