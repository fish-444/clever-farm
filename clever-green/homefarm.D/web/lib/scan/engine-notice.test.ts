import { describe, expect, it } from "vitest";
import { engineNotice, REAL_NOTICE, STUB_NOTICE } from "./engine-notice";

describe("engineNotice", () => {
  it("picks the text from the answer's engine field", () => {
    expect(engineNotice({ stub: "시험용 가짜 응답" })).toBe(STUB_NOTICE);
    expect(engineNotice({ canopy: "canopy_detector_v14 v1 (c63633c8)", limits: "알로카시아만" })).toBe(REAL_NOTICE);
    expect(engineNotice(undefined)).toBeNull();
  });
});
