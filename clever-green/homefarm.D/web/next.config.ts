import type { NextConfig } from "next";
import { PHASE_PRODUCTION_BUILD } from "next/constants";
import { prodBuildProblem } from "./lib/demo-entry";

// Cache Components / Partial Prefetching (create-next-app defaults) are left off:
// every screen is per-user and reads the session cookie, so there is nothing to prerender.
const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default function config(phase: string): NextConfig {
  const problem = phase === PHASE_PRODUCTION_BUILD ? prodBuildProblem(process.env) : null;
  if (problem) throw new Error(problem);
  return nextConfig;
}
