"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowLeftIcon, CheckIcon, CircleAlertIcon, CircleSlashIcon, ScanLineIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { ItemMark, ScanRecord } from "@/lib/scan/contract";
import { MARK_LABEL } from "@/lib/scan/logic";
import { useRepositoryMode } from "./demo-banner";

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

/** An error or not-found page with the top bar, so there is always a way back. */
export function Gone({ title, text, back, alert }: { title: string; text: string; back: string; alert?: boolean }) {
  return (
    <>
      <TopBar title={title} back={back} />
      <p role={alert ? "alert" : undefined} className="p-4">
        {text}
      </p>
    </>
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
/** A square cut of one item's box from the scan photo (check sheet, D121). */
export function BoxThumb({ rec, itemId, size = 56 }: { rec: ScanRecord; itemId: string; size?: number }) {
  const it = rec.scan.items.find((x) => x.item_id === itemId);
  const b = it?.canopy_box ?? it?.pot_box;
  if (!b) return null;
  const s = size / Math.max(b[2] - b[0], b[3] - b[1]);
  return (
    <span aria-hidden className="relative block shrink-0 overflow-hidden rounded-lg bg-muted" style={{ width: size, height: size }}>
      {/* eslint-disable-next-line @next/next/no-img-element -- a cut of the photo already on the page */}
      <img
        src={scanPhotoSrc(rec.scan.photo)}
        alt=""
        className="absolute max-w-none"
        style={{ width: rec.scan.photo_size.w * s, left: (size - (b[0] + b[2]) * s) / 2, top: (size - (b[1] + b[3]) * s) / 2 }}
      />
    </span>
  );
}

export function ShelfPhoto({ rec, onPick, hot }: { rec: ScanRecord; onPick?: (itemId: string) => void; /** the box to point at */ hot?: string | null }) {
  const { w, h } = rec.scan.photo_size;
  const demo = useRepositoryMode() === "fixture"; // D129: demo wording only in the demo
  return (
    <figure className="relative overflow-hidden rounded-2xl bg-black">
      <Image
        src={scanPhotoSrc(rec.scan.photo)}
        alt={demo ? "식물장 사진 (예시)" : "식물장 사진"}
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
            aria-label={`${it.item_id}번, ${MARK_LABEL[st.mark]}`}
            className={cn(
              "absolute min-h-11 min-w-11 rounded-md", // 44 px tap area even for a small box
              // D121: waiting = dashed yellow with a fill, registered = thin ink line (no green outside the 3D)
              check
                ? "border-2 border-dashed border-[#f2c14e] bg-[#f2c14e]/25 shadow-[0_0_0_1px_rgb(0_0_0/0.4)]"
                : off
                  ? "border-2 border-dotted border-[#c9c9c9] shadow-[0_0_0_1px_rgb(0_0_0/0.4)]"
                  : "border-[1.5px] border-[#26302b] shadow-[0_0_0_1px_rgb(255_255_255/0.75)]",
              hot === it.item_id && "z-10 ring-4 ring-white",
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
                check ? "bg-[#f2c14e] text-[#3a2600]" : off ? "bg-[#c9c9c9] text-[#222]" : "bg-[#26302b] text-white",
              )}
            >
              {it.item_id}{off ? " · 제외" : ""}
            </span>
          </button>
        );
      })}
      {demo && <figcaption className="absolute right-2 bottom-2 rounded-md bg-black/65 px-2 text-[13px] text-white">시연용 표시</figcaption>}
    </figure>
  );
}

export function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
