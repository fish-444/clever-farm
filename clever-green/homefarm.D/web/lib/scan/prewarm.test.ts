import { describe, expect, it, vi } from "vitest";
import { prewarm } from "./prewarm";

describe("analysis server pre-warm", () => {
  it("calls /health once, without a token, and turns ready when it answers ok", async () => {
    const get = vi.fn(async () => new Response(JSON.stringify({ ok: true })));
    const warm = prewarm("https://scan.example/", get as unknown as typeof fetch);
    expect(warm.ready).toBe(false);
    await vi.waitFor(() => expect(warm.ready).toBe(true));
    expect(get.mock.calls).toEqual([["https://scan.example/health"]]);
  });

  it("stays not ready when the server is down, says not ok, or no URL is set", async () => {
    const down = prewarm("https://scan.example", (async () => { throw new Error("down"); }) as unknown as typeof fetch);
    const notOk = prewarm("https://scan.example", (async () => new Response(JSON.stringify({ ok: false }))) as unknown as typeof fetch);
    const get = vi.fn();
    const none = prewarm("", get as unknown as typeof fetch);
    await new Promise((r) => setTimeout(r, 10));
    expect([down.ready, notOk.ready, none.ready]).toEqual([false, false, false]);
    expect(get).not.toHaveBeenCalled();
  });

  it("tells the caller once when the server answers ok, and never when it does not", async () => {
    const onReady = vi.fn();
    prewarm("https://scan.example", (async () => new Response(JSON.stringify({ ok: true }))) as unknown as typeof fetch, onReady);
    await vi.waitFor(() => expect(onReady).toHaveBeenCalledTimes(1));
    const never = vi.fn();
    prewarm("https://scan.example", (async () => new Response(JSON.stringify({ ok: false }))) as unknown as typeof fetch, never);
    await new Promise((r) => setTimeout(r, 10));
    expect(never).not.toHaveBeenCalled();
  });
});
