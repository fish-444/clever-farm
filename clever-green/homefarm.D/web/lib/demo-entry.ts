// Development-only demo entry (D63): with DEMO_OPEN_FIXTURE_ROUTES=1 the fixture screens open without a session,
// but only when NODE_ENV is "development". A production build always ignores the flag.
export const DEMO_PATHS = ["/greenhouses", "/records", "/demo"];

export function demoEntryOpen(nodeEnv: string | undefined, flag: string | undefined): boolean {
  return nodeEnv === "development" && flag === "1";
}

// Build guard (prompt 9): the production deployment must not even carry the flag, so a forgotten Vercel variable is
// caught at build time instead of being silently ignored. Returns the reason to stop the build, or null.
// "Production" = Vercel's Production environment (VERCEL_ENV), or any build with CHECK_PROD_ENV=1 (to try it locally).
export function prodBuildProblem(env: Record<string, string | undefined>): string | null {
  const prod = env.VERCEL_ENV === "production" || env.CHECK_PROD_ENV === "1";
  return prod && env.DEMO_OPEN_FIXTURE_ROUTES !== undefined
    ? "DEMO_OPEN_FIXTURE_ROUTES is set for the production build. Remove it from the production environment (it must be unset)."
    : null;
}
