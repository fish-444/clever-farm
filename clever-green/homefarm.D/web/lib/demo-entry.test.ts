import { describe, expect, it } from "vitest";
import { demoEntryOpen, prodBuildProblem } from "./demo-entry";

describe("demo entry flag", () => {
  it("works only in development", () => {
    expect(demoEntryOpen("development", "1")).toBe(true);
    expect(demoEntryOpen("development", undefined)).toBe(false);
    expect(demoEntryOpen("production", "1")).toBe(false);
    expect(demoEntryOpen("test", "1")).toBe(false);
    expect(demoEntryOpen(undefined, "1")).toBe(false);
  });
});

describe("production build guard", () => {
  it("stops a production build that carries the flag, with any value", () => {
    expect(prodBuildProblem({ VERCEL_ENV: "production", DEMO_OPEN_FIXTURE_ROUTES: "1" })).toMatch(/DEMO_OPEN_FIXTURE_ROUTES/);
    expect(prodBuildProblem({ VERCEL_ENV: "production", DEMO_OPEN_FIXTURE_ROUTES: "0" })).not.toBeNull();
    expect(prodBuildProblem({ CHECK_PROD_ENV: "1", DEMO_OPEN_FIXTURE_ROUTES: "" })).not.toBeNull();
  });
  it("lets production builds without the flag and preview or local builds through", () => {
    expect(prodBuildProblem({ VERCEL_ENV: "production" })).toBeNull();
    expect(prodBuildProblem({ VERCEL_ENV: "preview", DEMO_OPEN_FIXTURE_ROUTES: "1" })).toBeNull();
    expect(prodBuildProblem({ DEMO_OPEN_FIXTURE_ROUTES: "1" })).toBeNull();
  });
});
