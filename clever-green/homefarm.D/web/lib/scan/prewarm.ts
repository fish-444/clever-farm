// Wakes the analysis server when the scan screen opens (Cloud Run scales to zero, D127): one GET /health per
// screen, not awaited. `ready` turns true once the server answered ok; the waiting screen says so if it has not.

export type Warm = { ready: boolean };

export function prewarm(
  url: string = process.env.NEXT_PUBLIC_ANALYSIS_URL ?? "",
  get: typeof fetch = fetch,
  onReady?: () => void, // called once when /health answers ok
): Warm {
  const warm: Warm = { ready: false };
  if (!url) return warm;
  get(`${url.replace(/\/$/, "")}/health`) // no token: /health is public and carries no user data
    .then((r) => (r.ok ? r.json() : null))
    .then((h: { ok?: boolean } | null) => {
      warm.ready = h?.ok === true;
      if (warm.ready) onReady?.();
    })
    .catch(() => {}); // a server that is down shows up when the scan itself fails
  return warm;
}
