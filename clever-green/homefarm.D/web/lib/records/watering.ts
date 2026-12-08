// Next watering date, computed in the browser (decision D49) so it shows with the analysis server off.
// A port of homefarm.C alocasia-farm/watering.py (profile_interval, own_intervals, soil_of, plan_interval,
// recommend, upcoming) plus the tomato rule of homefarm_ext.adjust_water. watering.test.ts compares every
// result with a table made by the real Python file (scripts/make_watering_table.py).
//
//   interval = profile value of the month + soil adjustment (-1 / 0 / +1), kept inside 1..30 days
//   due date = last watering + interval
//
// The numbers live in water-profile.json. The month values are provisional ("잠정 프로필").
import config from "./water-profile.json";
import { addDays, daysBetween, isDate, monthOf } from "./dates";

export interface WaterProfile {
  source?: string;
  provisional?: boolean;
  base_interval_days?: unknown;
  by_month?: Record<string, unknown> | null;
}

export interface WaterPlant {
  /** Crop id; null or unknown counts as alocasia, as in the old app. */
  crop?: string | null;
  /** '건조' | '일반' | '과습' (how fast the soil dries); anything else counts as '일반'. */
  soil?: string | null;
  /** Owner-entered interval. Crops without a profile (tomato ...) get a due date only from this. */
  water_interval_days?: number | null;
  water_log: unknown[];
  last_watered?: string | null;
}

export interface Recommendation {
  interval_days: number | null;
  basis: string;
  soil: string;
  own_interval_days: number | null;
  next_water: string | null;
  days_until: number | null;
  overdue: boolean;
}

export const PROVISIONAL_LABEL = "잠정 프로필";
export const DEFAULT_PROFILE: WaterProfile = config.default_profile;
const SOIL_ADJUST: Record<string, number> = config.soil_adjust;
const SOIL_LABEL: Record<string, string> = config.soil_label;
const { fallback_days: FALLBACK_DAYS, min_interval: MIN_INTERVAL, max_interval: MAX_INTERVAL } = config;

/** Python round(): a tie goes to the even neighbour (2.5 -> 2), unlike Math.round (3). */
export function pyRound(x: number): number {
  const f = Math.floor(x);
  const d = x - f;
  if (d < 0.5) return f;
  if (d > 0.5) return f + 1;
  return f % 2 === 0 ? f : f + 1;
}

/** Python round(x, 1) for x >= 0. A tie exists only for values like 0.25 and 0.75; it goes to the even digit. */
export function pyRound1(x: number): number {
  if (Number.isInteger(x * 4) && !Number.isInteger(x * 2)) {
    const digit = Math.floor(x * 10);
    return (digit % 2 === 0 ? digit : digit + 1) / 10;
  }
  return Number(x.toFixed(1));
}

// Python float(): numbers and numeric strings. Booleans are left out on purpose (never in a profile).
function toFloat(v: unknown): number | null {
  if (typeof v === "number") return Number.isNaN(v) ? null : v;
  if (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v))) return Number(v);
  return null;
}

/** Interval (days) the profile gives for the month of `when`. */
export function profileInterval(when: string, profile: WaterProfile = DEFAULT_PROFILE): number {
  const { month } = monthOf(when);
  const byMonth = profile.by_month ?? {};
  for (const key of [String(month), String(month).padStart(2, "0")]) {
    const v = toFloat(byMonth[key]);
    if (v !== null && v > 0) return v;
  }
  const base = toFloat(profile.base_interval_days);
  if (base !== null && base > 0) return base;
  return FALLBACK_DAYS;
}

/** Gaps between consecutive watering days. Same-day repeats and gaps over 30 days are left out. */
export function ownIntervals(log: unknown[]): number[] {
  const days = [...new Set((log ?? []).filter((x): x is string => typeof x === "string"))].sort().filter(isDate);
  const gaps: number[] = [];
  for (let i = 1; i < days.length; i++) gaps.push(daysBetween(days[i - 1], days[i]));
  return gaps.filter((g) => g >= MIN_INTERVAL && g <= MAX_INTERVAL);
}

export function soilOf(plant: { soil?: string | null }): string {
  const v = plant.soil;
  return typeof v === "string" && v in SOIL_ADJUST ? v : config.soil_default;
}

export function planInterval(
  plant: { soil?: string | null },
  when: string,
  profile: WaterProfile = DEFAULT_PROFILE,
): { interval: number; basis: string } {
  const prof = profileInterval(when, profile);
  const soil = soilOf(plant);
  const adj = SOIL_ADJUST[soil];
  const interval = Math.max(MIN_INTERVAL, Math.min(MAX_INTERVAL, prof + adj));
  let basis = `${profile.source || "기본값"} ${pyRound(prof)}일`;
  if (adj) basis += ` ${adj > 0 ? "+" : ""}${adj}일 (흙 ${soil}·${SOIL_LABEL[soil]})`;
  return { interval, basis };
}

function median(xs: number[]): number {
  const s = [...xs].sort((a, b) => a - b);
  const mid = s.length >> 1;
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

/** watering.recommend: the due date counts only from the last watering. No watering yet -> no due date. */
export function recommend(plant: WaterPlant, today: string, profile: WaterProfile = DEFAULT_PROFILE): Recommendation {
  const { interval, basis } = planInterval(plant, today, profile);
  const gaps = ownIntervals(plant.water_log);
  const out: Recommendation = {
    interval_days: pyRound1(interval),
    basis,
    soil: soilOf(plant),
    own_interval_days: gaps.length ? pyRound1(median(gaps)) : null,
    next_water: null,
    days_until: null,
    overdue: false,
  };
  const last = plant.last_watered;
  if (!last || !isDate(last)) return out;
  const next = addDays(last, pyRound(interval));
  out.next_water = next;
  out.days_until = daysBetween(today, next);
  out.overdue = next < today;
  return out;
}

/**
 * recommend() as the screens use it: crops with a profile (alocasia; unknown crops count as alocasia like the
 * old app) get the profile and the "잠정 프로필" prefix. A crop without a profile (tomato and the other crops
 * the owner registers) gets a due date only from an owner-entered interval: no interval is made up for it.
 */
export function dueFor(plant: WaterPlant, today: string, knownCrops: string[], profile: WaterProfile = DEFAULT_PROFILE): Recommendation {
  const crop = typeof plant.crop === "string" && knownCrops.includes(plant.crop) ? plant.crop : "alocasia";
  const rec = recommend(plant, today, profile);
  if (config.profile_crops.includes(crop)) {
    if (profile.provisional && !rec.basis.includes(PROVISIONAL_LABEL)) rec.basis = `${PROVISIONAL_LABEL} · ${rec.basis}`;
    return rec;
  }
  const interval = plant.water_interval_days;
  const out: Recommendation = {
    ...rec,
    interval_days: interval ?? null,
    next_water: null,
    days_until: null,
    overdue: false,
    basis: "물주기 간격을 넣기 전에는 예정일을 내지 않습니다",
  };
  const last = plant.last_watered;
  if (typeof interval !== "number" || !(interval > 0) || !last || !isDate(last)) return out;
  const next = addDays(last, pyRound(interval));
  return { ...out, next_water: next, days_until: daysBetween(today, next), overdue: next < today, basis: `직접 넣은 간격 ${interval}일` };
}

/** watering.upcoming: due date -> number of plants, for one month ("YYYY-MM"). Past due dates are left out. */
export function upcoming(nextDates: (string | null)[], month: string, today: string): Record<string, number> {
  const due: Record<string, number> = {};
  for (const d of nextDates) if (d && d.startsWith(month) && d >= today) due[d] = (due[d] ?? 0) + 1;
  return due;
}
