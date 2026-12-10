import { describe, expect, it } from "vitest";
import type { ScanRecord } from "./contract";
import { compareWithLast } from "./logic";

const rec = (at: string, items: { mark: string; leaves?: number | null }[]) =>
  ({
    applied_at: at,
    items: items.map((x, i) => ({ item_id: `i${i}`, mark: x.mark })),
    scan: { items: items.map((x, i) => ({ item_id: `i${i}`, leaf_count: x.leaves })) },
  }) as unknown as ScanRecord;

describe("compareWithLast (D104)", () => {
  it("is null for the first scan of a place", () => {
    expect(compareWithLast(rec("2026-12-09", [{ mark: "auto" }]), undefined)).toBeNull();
  });
  it("counts plants and leaves, leaving out excluded items", () => {
    const prev = rec("2026-12-02", [{ mark: "auto", leaves: 4 }, { mark: "confirmed", leaves: 3 }]);
    const now = rec("2026-12-09", [{ mark: "auto", leaves: 5 }, { mark: "auto", leaves: 4 }, { mark: "auto", leaves: 2 }, { mark: "excluded", leaves: 9 }]);
    expect(compareWithLast(now, prev)).toEqual({ prevAt: "2026-12-02", plantsDiff: 1, leavesDiff: 4 });
  });
  it("gives no leaf change when one scan has no leaf counts", () => {
    const prev = rec("2026-12-02", [{ mark: "auto" }]);
    expect(compareWithLast(rec("2026-12-09", [{ mark: "auto", leaves: 5 }]), prev)?.leavesDiff).toBeNull();
  });
});
