import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { LEGAL_LINKS } from "../components/legal-page";

const src = (p: string) => readFileSync(join(__dirname, "..", p), "utf8");

describe("legal pages (prompt 9, drafts)", () => {
  it("each page exists, uses the draft frame and leaves owner facts open", () => {
    for (const { href } of LEGAL_LINKS) {
      const page = src(`app${href}/page.tsx`);
      expect(page).toContain("<LegalPage");
      expect(page).toContain("[소유자 입력");
    }
    expect(src("components/legal-page.tsx")).toContain("초안 — 소유자 검토 필요");
  });
  it("signed-out visitors can open them", () => {
    const publicPaths = src("proxy.ts").match(/const PUBLIC_PATHS = \[([^\]]*)\]/)?.[1] ?? "";
    for (const { href } of LEGAL_LINKS) expect(publicPaths).toContain(`"${href}"`);
  });
  it("the login screen and the account (settings) screen link to them", () => {
    expect(src("app/login/page.tsx")).toContain("<LegalLinks />");
    expect(src("app/account/page.tsx")).toContain("<LegalLinks />");
  });
});
