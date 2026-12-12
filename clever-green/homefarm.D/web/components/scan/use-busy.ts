"use client";

import { useRef, useState } from "react";

export const SAVE_FAILED = "저장하지 못했어요 — 다시 시도";

/**
 * One save at a time for a button group: a second tap while saving does nothing, and a failure
 * is shown (`problem`) instead of vanishing. `run` resolves true when the work went through.
 */
export function useBusy(failLine: (e: unknown) => string = () => SAVE_FAILED) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const live = useRef(false); // state is one render late for a fast double tap
  async function run(work: () => Promise<unknown>): Promise<boolean> {
    if (live.current) return false;
    live.current = true;
    setBusy(true);
    setProblem(null);
    try {
      await work();
      return true;
    } catch (e) {
      setProblem(failLine(e));
      return false;
    } finally {
      live.current = false;
      setBusy(false);
    }
  }
  return { busy, problem, setProblem, run };
}
