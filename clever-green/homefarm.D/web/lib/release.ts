// Release switch (D110): NEXT_PUBLIC_RELEASE = registration | full (default full).
// "registration" = the early app that only registers plants into places: the 기록 and 분석 tabs, 전체 기록 and every
// link to them are not rendered and not reachable by URL. Code and data stay.
export type Release = "registration" | "full";

export function releaseOf(value: string | undefined = process.env.NEXT_PUBLIC_RELEASE): Release {
  return value === "registration" ? "registration" : "full";
}

export const registrationOnly = (value?: string) => releaseOf(value) === "registration";

/** Tabs of a place that the release shows. Hidden tab keys in a URL fall back to the default tab. */
export const HIDDEN_TABS_IN_REGISTRATION = ["rec", "ana"];

export function visibleTabs<T extends readonly [string, string]>(tabs: readonly T[], release: Release = releaseOf()): T[] {
  return tabs.filter(([k]) => release === "full" || !HIDDEN_TABS_IN_REGISTRATION.includes(k));
}
