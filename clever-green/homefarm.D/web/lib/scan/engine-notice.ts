// One-line notice about the analysis behind a scan, chosen from the answer's `engine` field (not a build flag).

export const STUB_NOTICE = "시험용 분석 — 스캔 결과는 예시예요 (기록은 저장됩니다)";
export const REAL_NOTICE = "알로카시아 전용 모델이에요 — 다른 식물은 못 찾을 수 있어요 · 잠정";

/** The test stub marks its answers with an `engine.stub` key (api/scan_stub.py); anything else is the real engine. */
export function engineNotice(engine: Record<string, string> | undefined): string | null {
  if (!engine) return null;
  return "stub" in engine ? STUB_NOTICE : REAL_NOTICE;
}
