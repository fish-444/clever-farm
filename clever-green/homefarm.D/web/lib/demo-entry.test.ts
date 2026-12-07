import { describe, expect, it } from "vitest";
import { demoEntryOpen } from "./demo-entry";

describe("demo entry flag", () => {
  it("works only in development", () => {
    expect(demoEntryOpen("development", "1")).toBe(true);
    expect(demoEntryOpen("development", undefined)).toBe(false);
    expect(demoEntryOpen("production", "1")).toBe(false);
    expect(demoEntryOpen("test", "1")).toBe(false);
    expect(demoEntryOpen(undefined, "1")).toBe(false);
  });
});
