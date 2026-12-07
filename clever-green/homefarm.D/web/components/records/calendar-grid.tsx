"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronLeftIcon, ChevronRightIcon, DropletIcon } from "lucide-react";
import { daySpokenLabel, fitMarks, monthGrid, moveDay, type DayMarks } from "@/lib/records/calendar";
import { monthOf, WEEKDAY_NAMES } from "@/lib/records/dates";
import { MARKS, type Mark } from "@/lib/records/types";
import { PROVISIONAL_LABEL } from "@/lib/records/watering";
import { cn } from "@/lib/utils";

/** Marks that fit under a day number at 390 px. */
const MAX_MARKS = 3;
/** A sideways drag longer than this many pixels changes the month. */
const SWIPE_PX = 60;

const ICON = Object.fromEntries(MARKS.map((m) => [m.id, m.icon])) as Record<Mark, (typeof MARKS)[number]["icon"]>;

/** Outline only: a day when watering is due is not a record. */
function DueMark() {
  return (
    <span className="inline-flex size-3.5 items-center justify-center rounded-full border border-dashed border-info text-info">
      <DropletIcon aria-hidden className="size-2" />
    </span>
  );
}

export function CalendarGrid({
  year,
  month,
  today,
  selected,
  days,
  due,
  onSelect,
  onMonth,
  onToday,
}: {
  year: number;
  month: number;
  today: string;
  selected: string;
  days: Map<string, DayMarks>;
  /** date -> number of plants due for watering */
  due: Record<string, number>;
  onSelect: (date: string) => void;
  /** Show the month that holds this date. */
  onMonth: (by: number) => void;
  onToday: () => void;
}) {
  const weeks = monthGrid(year, month);
  const inMonth = (d: string) => monthOf(d).year === year && monthOf(d).month === month;
  // Arrow keys move the focus, Enter picks the day. The focus can leave the month: the month follows.
  const [focus, setFocus] = useState(selected);
  const wantFocus = useRef(false);
  const tabStop = inMonth(focus) ? focus : inMonth(selected) ? selected : weeks.flat().find(Boolean)!;
  const touch = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => {
    if (!wantFocus.current) return;
    wantFocus.current = false;
    document.getElementById(`day-${focus}`)?.focus();
  }, [focus, year, month]);

  function onKey(e: React.KeyboardEvent, date: string) {
    const to = moveDay(date, e.key);
    if (!to) return;
    e.preventDefault();
    wantFocus.current = true;
    setFocus(to);
    if (!inMonth(to)) onMonth(to < date ? -1 : 1);
  }

  return (
    <section aria-label="달력" className="rounded-2xl border bg-card p-2">
      <div className="flex items-center gap-1">
        <button type="button" aria-label="이전 달" className="inline-flex size-11 items-center justify-center rounded-xl active:bg-muted" onClick={() => onMonth(-1)}>
          <ChevronLeftIcon aria-hidden className="size-5" />
        </button>
        <h2 aria-live="polite" className="flex-1 text-center text-base font-bold">
          {year}년 {month}월
        </h2>
        <button type="button" aria-label="다음 달" className="inline-flex size-11 items-center justify-center rounded-xl active:bg-muted" onClick={() => onMonth(1)}>
          <ChevronRightIcon aria-hidden className="size-5" />
        </button>
        <button type="button" className="min-h-11 rounded-xl border px-3 text-sm font-semibold" onClick={onToday}>
          오늘
        </button>
      </div>
      {/* above the grid: below it, the floating "+ 기록" button covered it (D69) */}
      <ul aria-label="표시 설명" className="my-1 flex flex-wrap gap-x-3 gap-y-1 border-b px-1 pb-2 text-[13px] text-muted-foreground">
        {MARKS.map((m) => (
          <li key={m.id} className="inline-flex items-center gap-1">
            <m.icon aria-hidden className="size-3.5" />
            {m.label}
          </li>
        ))}
        <li className="inline-flex items-center gap-1">
          <DueMark />물 줄 예정 ({PROVISIONAL_LABEL})
        </li>
      </ul>
      <div
        role="grid"
        aria-label={`${year}년 ${month}월`}
        onTouchStart={(e) => (touch.current = { x: e.touches[0].clientX, y: e.touches[0].clientY })}
        onTouchEnd={(e) => {
          const start = touch.current;
          touch.current = null;
          if (!start) return;
          const dx = e.changedTouches[0].clientX - start.x;
          const dy = e.changedTouches[0].clientY - start.y;
          if (Math.abs(dx) > SWIPE_PX && Math.abs(dx) > Math.abs(dy) * 2) onMonth(dx < 0 ? 1 : -1);
        }}
      >
        <div role="row" className="grid grid-cols-7 text-center text-[13px] text-muted-foreground">
          {WEEKDAY_NAMES.map((w) => (
            <span key={w} role="columnheader" className="py-1">
              {w}
            </span>
          ))}
        </div>
        {weeks.map((week, i) => (
          <div key={i} role="row" className="grid grid-cols-7">
            {week.map((date, j) => {
              if (!date) return <span key={j} role="gridcell" />;
              const day = days.get(date);
              const dueCount = due[date] ?? 0;
              const isToday = date === today;
              const isSelected = date === selected;
              const marks: (Mark | "due")[] = [...(dueCount ? (["due"] as const) : []), ...(day?.marks ?? [])];
              const { shown, more } = fitMarks(marks, MAX_MARKS);
              return (
                <span key={j} role="gridcell" aria-selected={isSelected}>
                  <button
                    type="button"
                    id={`day-${date}`}
                    tabIndex={date === tabStop ? 0 : -1}
                    aria-label={daySpokenLabel(date, today, day, dueCount)}
                    aria-pressed={isSelected}
                    aria-current={isToday ? "date" : undefined}
                    onClick={() => {
                      setFocus(date);
                      onSelect(date);
                    }}
                    onKeyDown={(e) => onKey(e, date)}
                    className={cn(
                      "flex min-h-[62px] w-full flex-col items-center gap-0.5 rounded-lg border border-transparent py-1 outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
                      isSelected && "border-primary bg-accent",
                    )}
                  >
                    <span
                      className={cn(
                        "flex size-7 items-center justify-center rounded-full text-sm",
                        isSelected && "bg-primary font-bold text-primary-foreground",
                        isToday && !isSelected && "font-bold ring-2 ring-primary",
                      )}
                    >
                      {+date.slice(8)}
                    </span>
                    {/* text, so today is not told apart by colour alone */}
                    {isToday && <span className="text-[11px] leading-none font-bold">오늘</span>}
                    <span className="flex min-h-3.5 items-center gap-0.5 text-muted-foreground">
                      {shown.map((m) => {
                        if (m === "due") return <DueMark key={m} />;
                        const Icon = ICON[m];
                        return <Icon key={m} aria-hidden className="size-3" />;
                      })}
                      {more > 0 && <span className="text-[11px] leading-none">+{more}</span>}
                    </span>
                  </button>
                </span>
              );
            })}
          </div>
        ))}
      </div>
    </section>
  );
}
