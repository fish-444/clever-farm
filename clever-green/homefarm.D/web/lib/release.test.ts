import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { releaseOf, visibleTabs } from "./release";

const TABS = [["rec", "기록"], ["plants", "식물"], ["ana", "분석"], ["scan", "스캔"]] as const;
const src = (p: string) => readFileSync(join(__dirname, "..", p), "utf8");

describe("release switch (D110)", () => {
  it("defaults to full; only the exact word turns the registration release on", () => {
    expect([releaseOf(undefined), releaseOf(""), releaseOf("Registration"), releaseOf("registration")]).toEqual(["full", "full", "full", "registration"]);
  });
  it("registration shows only 식물 and 스캔; full shows all four", () => {
    expect(visibleTabs(TABS, "registration").map(([k]) => k)).toEqual(["plants", "scan"]);
    expect(visibleTabs(TABS, "full")).toHaveLength(4);
  });
  it("hidden screens are not reachable: the place view uses the visible tabs, /records is notFound", () => {
    const view = src("components/scan/greenhouse-view.tsx");
    expect(view).toContain("const tabs = visibleTabs(TABS)");
    expect(view).toContain("tabs.some(([k]) => k === tab)"); // ?tab=rec / ?tab=ana fall back to 식물
    expect(view).toMatch(/!registrationOnly\(\) && picked/); // "이 식물 분석 / 기록 보기" links
    expect(src("app/records/page.tsx")).toContain("if (registrationOnly()) notFound();");
    expect(src("app/greenhouses/page.tsx")).toMatch(/!registrationOnly\(\) && \(\s*<Link href="\/records"/);
  });
});
