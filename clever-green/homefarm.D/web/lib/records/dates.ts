// Calendar dates as "YYYY-MM-DD" strings, never Date objects with a time: a time zone can then never move a
// record to the neighbouring day (decision D49). "Today" is the date on the user's device.

const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;

/** True for a real calendar date written as YYYY-MM-DD ("2026-02-30" is false). */
export function isDate(s: unknown): s is string {
  if (typeof s !== "string") return false;
  const m = ISO.exec(s);
  if (!m) return false;
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  return d.getUTCFullYear() === +m[1] && d.getUTCMonth() === +m[2] - 1 && d.getUTCDate() === +m[3] && +m[1] >= 1;
}

function utc(s: string): number {
  const m = ISO.exec(s)!;
  return Date.UTC(+m[1], +m[2] - 1, +m[3]);
}

function fromUtc(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

export function addDays(s: string, n: number): string {
  return fromUtc(utc(s) + n * 86_400_000);
}

/** b - a in days. */
export function daysBetween(a: string, b: string): number {
  return Math.round((utc(b) - utc(a)) / 86_400_000);
}

/** The device's local calendar date of a moment. */
export function localDate(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** 0 = Sunday ... 6 = Saturday. */
export function weekday(s: string): number {
  return new Date(utc(s)).getUTCDay();
}

export function monthOf(s: string): { year: number; month: number } {
  return { year: +s.slice(0, 4), month: +s.slice(5, 7) };
}

export function monthStart(year: number, month: number): string {
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-01`;
}

export function monthEnd(year: number, month: number): string {
  return fromUtc(Date.UTC(year, month, 0));
}

export function shiftMonth(year: number, month: number, by: number): { year: number; month: number } {
  const d = new Date(Date.UTC(year, month - 1 + by, 1));
  return { year: d.getUTCFullYear(), month: d.getUTCMonth() + 1 };
}

const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"];

/** "12월 5일 (금)" */
export function dateLabel(s: string): string {
  const { month } = monthOf(s);
  return `${month}월 ${+s.slice(8, 10)}일 (${WEEKDAYS[weekday(s)]})`;
}

export const WEEKDAY_NAMES = WEEKDAYS;
