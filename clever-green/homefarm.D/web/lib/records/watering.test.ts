import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import table from "./watering-table.json";
import { DEFAULT_PROFILE, dueFor, PROVISIONAL_LABEL, pyRound, pyRound1, recommend, upcoming, type WaterPlant, type WaterProfile } from "./watering";

const profiles = table.profiles as Record<string, WaterProfile | null>;
const profileOf = (name: string) => profiles[name] ?? DEFAULT_PROFILE;

describe("watering.ts gives the same answers as the real watering.py (D49)", () => {
  it("the table was made from the watering.py that is on this PC", () => {
    const py = join(__dirname, "../../../../homefarm.C/alocasiafarm/alocasia-farm/watering.py");
    if (!existsSync(py)) return; // another checkout without homefarm.C: nothing to compare with
    const sha = createHash("sha256").update(readFileSync(py)).digest("hex");
    expect(sha, "watering.py changed: run scripts/make_watering_table.py again").toBe(table.sha256);
  });

  it(`recommend: all ${table.recommend.length} rows`, () => {
    expect(table.recommend.length).toBeGreaterThan(1000);
    for (const row of table.recommend) {
      const got = recommend(row.plant as WaterPlant, row.today, profileOf(row.profile));
      expect(got, JSON.stringify(row)).toEqual(row.expect);
    }
  });

  it("upcoming: due dates of a month, past ones left out", () => {
    for (const row of table.upcoming) {
      const next = row.plants.map((p) => recommend(p as WaterPlant, row.today).next_water);
      expect(upcoming(next, row.month, row.today), JSON.stringify([row.month, row.today])).toEqual(row.expect);
    }
  });
});

describe("rounding like Python", () => {
  it("a tie goes to the even neighbour", () => {
    expect([0.5, 1.5, 2.5, 3.5, 2.4, 2.6].map(pyRound)).toEqual([0, 2, 2, 4, 2, 3]);
    expect([0.25, 0.75, 2.25, 0.35, 3].map(pyRound1)).toEqual([0.2, 0.8, 2.2, 0.3, 3]); // 0.35 is stored just below 0.35
  });
});

describe("dueFor: which crops get a due date", () => {
  const crops = ["alocasia", "tomato", "lettuce"];
  const watered = { water_log: ["2026-12-01"], last_watered: "2026-12-01" };

  it("alocasia uses the profile and says it is provisional", () => {
    const r = dueFor({ crop: "alocasia", ...watered }, "2026-12-05", crops);
    expect(r.next_water).toBe("2026-12-09"); // December: 8 days
    expect(r.basis.startsWith(PROVISIONAL_LABEL)).toBe(true);
  });

  it("an unknown or missing crop counts as alocasia, as in the old app", () => {
    expect(dueFor({ crop: null, ...watered }, "2026-12-05", crops).next_water).toBe("2026-12-09");
    expect(dueFor({ crop: "cactus", ...watered }, "2026-12-05", crops).next_water).toBe("2026-12-09");
  });

  it("tomato and other crops without a profile: no due date until the owner enters an interval", () => {
    expect(dueFor({ crop: "tomato", ...watered }, "2026-12-05", crops).next_water).toBeNull();
    expect(dueFor({ crop: "lettuce", ...watered }, "2026-12-05", crops).next_water).toBeNull();
    const r = dueFor({ crop: "tomato", water_interval_days: 2.5, ...watered }, "2026-12-05", crops);
    expect(r).toMatchObject({ next_water: "2026-12-03", days_until: -2, overdue: true, basis: "직접 넣은 간격 2.5일" });
    expect(dueFor({ crop: "tomato", water_interval_days: 3, water_log: [] }, "2026-12-05", crops).next_water).toBeNull();
  });
});
