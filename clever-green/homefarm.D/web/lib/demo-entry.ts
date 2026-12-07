// Development-only demo entry (D63): with DEMO_OPEN_FIXTURE_ROUTES=1 the fixture screens open without a session,
// but only when NODE_ENV is "development". A production build always ignores the flag.
export const DEMO_PATHS = ["/greenhouses", "/records", "/demo"];

export function demoEntryOpen(nodeEnv: string | undefined, flag: string | undefined): boolean {
  return nodeEnv === "development" && flag === "1";
}
