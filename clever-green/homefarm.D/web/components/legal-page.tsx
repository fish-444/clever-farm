import Link from "next/link";
import type { ReactNode } from "react";

// Public pages (no login): privacy policy, terms, data notice. All three are drafts until the owner has reviewed them.
export const LEGAL_LINKS = [
  { href: "/data", label: "데이터 안내" },
  { href: "/privacy", label: "개인정보 처리방침" },
  { href: "/terms", label: "이용약관" },
] as const;

export function LegalLinks() {
  return (
    <nav aria-label="약관과 안내" className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
      {LEGAL_LINKS.map((l) => (
        <Link key={l.href} href={l.href} className="inline-flex min-h-11 items-center underline">
          {l.label}
        </Link>
      ))}
    </nav>
  );
}

export function LegalPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main
      className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-4 px-4 text-sm leading-relaxed [&_h2]:mt-4 [&_h2]:text-base [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc [&_table]:w-full [&_td]:border [&_td]:p-2 [&_td]:align-top [&_th]:border [&_th]:p-2 [&_th]:text-left"
      style={{
        paddingTop: "max(1.5rem, env(safe-area-inset-top))",
        paddingBottom: "max(1.5rem, env(safe-area-inset-bottom))",
      }}
    >
      <Link href="/" className="inline-flex min-h-11 items-center text-muted-foreground">
        ← 처음으로
      </Link>
      <p role="note" className="rounded-lg border border-amber-500 bg-amber-50 px-3 py-2 font-medium text-amber-900">
        초안 — 소유자 검토 필요. 아직 확정된 내용이 아닙니다.
      </p>
      <h1 className="text-2xl font-semibold">{title}</h1>
      {children}
      <LegalLinks />
    </main>
  );
}
