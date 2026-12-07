import type { NextConfig } from "next";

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

export default nextConfig;
