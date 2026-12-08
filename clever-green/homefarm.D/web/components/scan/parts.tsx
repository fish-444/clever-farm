"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowLeftIcon, CheckIcon, CircleAlertIcon, CircleSlashIcon, ScanLineIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Greenhouse, ItemMark, Plant, ScanRecord } from "@/lib/scan/contract";
import { MARK_LABEL, placeLabel } from "@/lib/scan/logic";

/** Mark as icon + text, never colour alone. */
export function MarkBadge({ mark, className }: { mark: ItemMark; className?: string }) {
  const Icon = { auto: ScanLineIcon, needs_check: CircleAlertIcon, confirmed: CheckIcon, edited: CheckIcon, excluded: CircleSlashIcon }[mark];
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[13px] font-semibold",
        mark === "needs_check" && "border-warn/30 bg-warn-soft text-warn",
        mark === "auto" && "border-foreground/25 bg-card text-foreground",
        (mark === "confirmed" || mark === "edited") && "border-info/20 bg-info-soft text-info",
        mark === "excluded" && "bg-muted text-muted-foreground",
        className,
      )}
    >
      <Icon aria-hidden className="size-3.5" />
      {MARK_LABEL[mark]}
    </span>
  );
}

export function TopBar({ title, back, children }: { title: string; back: string; children?: React.ReactNode }) {
  return (
    <header
      className="sticky top-0 z-20 flex items-center gap-1 border-b bg-card px-2 py-1"
      style={{ paddingTop: "max(0.25rem, env(safe-area-inset-top))" }}
    >
      <Link href={back} aria-label="뒤로" className="inline-flex size-11 items-center justify-center rounded-xl active:bg-muted">
        <ArrowLeftIcon aria-hidden className="size-5" />
      </Link>
      <h1 className="flex-1 truncate text-lg font-bold">{title}</h1>
      {children}
    </header>
  );
}

/** A stored photo arrives as a full (signed) URL; a fixture photo is a file name under /demo/. */
export function scanPhotoSrc(photo: string): string {
  return /^(https?:|blob:)/.test(photo) ? photo : `/demo/${photo}`;
}

/** The scan photo with numbered boxes: number and place on each, plus 확인/제외 where the owner must look. */
export function ShelfPhoto({ rec, onPick }: { rec: ScanRecord; onPick?: (itemId: string) => void }) {
  const { w, h } = rec.scan.photo_size;
  return (
    <figure className="relative overflow-hidden rounded-2xl bg-black">
      <Image
        src={scanPhotoSrc(rec.scan.photo)}
        alt="식물장 사진 (예시)"
        width={w}
        height={h}
        unoptimized
        priority
        className="block h-auto w-full"
      />
      {rec.scan.items.map((it, i) => {
        const st = rec.items[i];
        const b = it.canopy_box ?? it.pot_box;
        if (!b) return null;
        const check = st.mark === "needs_check";
        const off = st.mark === "excluded";
        return (
          <button
            key={it.item_id}
            type="button"
            onClick={() => onPick?.(it.item_id)}
            aria-label={`${it.item_id}번, ${placeLabel(st.row, st.slot)}, ${MARK_LABEL[st.mark]}`}
            className={cn(
              "absolute min-h-11 min-w-11 rounded-md border-2 shadow-[0_0_0_1px_rgb(0_0_0/0.4)]", // 44 px tap area even for a small box
              check ? "border-dashed border-[#f2c14e]" : off ? "border-dotted border-[#c9c9c9]" : "border-[#b9e3c6]",
            )}
            style={{
              left: `${(b[0] / w) * 100}%`,
              top: `${(b[1] / h) * 100}%`,
              width: `${((b[2] - b[0]) / w) * 100}%`,
              height: `${((b[3] - b[1]) / h) * 100}%`,
            }}
          >
            <span
              className={cn(
                "absolute -top-px px-1.5 text-[13px] leading-6 font-semibold whitespace-nowrap tabular-nums",
                b[2] / w > 0.8 ? "-right-px rounded-bl-md" : "-left-px rounded-br-md", // keep labels inside the photo
                check ? "bg-[#f2c14e] text-[#3a2600]" : off ? "bg-[#c9c9c9] text-[#222]" : "bg-[#b9e3c6] text-[#16351f]",
              )}
            >
              {it.item_id} · {placeLabel(st.row, st.slot)}{check ? " · 확인" : off ? " · 제외" : ""}
            </span>
          </button>
        );
      })}
      <figcaption className="absolute right-2 bottom-2 rounded-md bg-black/65 px-2 text-[13px] text-white">시연용 표시</figcaption>
    </figure>
  );
}

/** Rows × slots of a greenhouse; back row on top. Tapping an occupied place offers a swap. */
export function PlaceGrid({
  gh,
  plants,
  selfId,
  value,
  onPick,
}: {
  gh: Greenhouse;
  plants: Plant[];
  selfId: string | null;
  value: { row: number; slot: number } | null;
  onPick: (row: number, slot: number) => void;
}) {
  const rows = Array.from({ length: gh.rows }, (_, i) => gh.rows - i);
  const slots = Array.from({ length: gh.slots }, (_, i) => i + 1);
  return (
    <div role="group" aria-label="칸 고르기" className="space-y-1">
      <p className="text-center text-[13px] text-muted-foreground">안쪽</p>
      {rows.map((r) => (
        <div key={r} className="grid gap-1" style={{ gridTemplateColumns: `repeat(${gh.slots}, minmax(0, 1fr))` }}>
          {slots.map((s) => {
            const who = plants.find((p) => p.row === r && p.slot === s && p.plant_id !== selfId);
            const on = value?.row === r && value?.slot === s;
            return (
              <button
                key={s}
                type="button"
                aria-pressed={on}
                onClick={() => onPick(r, s)}
                className={cn(
                  "flex min-h-14 flex-col items-center justify-center rounded-lg border px-0.5 text-[13px] leading-tight",
                  on ? "border-primary bg-primary text-primary-foreground" : who ? "bg-muted" : "bg-card",
                )}
              >
                <b>
                  {r}-{s}
                </b>
                {who && <span className="w-full truncate">{who.name}</span>}
                {who && !on && <span className="text-[13px] underline">바꾸기</span>}
              </button>
            );
          })}
        </div>
      ))}
      <p className="text-center text-[13px] text-muted-foreground">앞쪽 · 왼쪽부터 1칸</p>
    </div>
  );
}

export function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
