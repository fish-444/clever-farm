"use client";

import { useEffect, useRef, useState } from "react";
import { GROUPS, SHAPES, groupInfo, shapeInfo } from "@/lib/scan/crops";

// Thin wrapper around mockup/viewer3d.js (three.js r128, global THREE), copied to /demo/viewer at dev/build time.
// The three scripts load only when the 3D tab opens, so they are not in the first bundle.
export interface ViewerPlant {
  id: string;
  name: string;
  /** D83: shape preset and its group colour (lookOf in lib/scan/crops). */
  shape: string;
  color: string;
  accent?: string;
  x: number;
  z: number;
  canopy?: number;
  leaf?: number;
  /** B2 (D89): short label shown until the plant is picked (its place), and a status mark on the pot. */
  tag?: string;
  status?: "check";
}

interface ViewerControl {
  reset(): void;
  toggleLabels(): boolean;
  focus(id: string | null): void;
}

declare global {
  interface Window {
    Viewer3D?: {
      mount(
        el: HTMLElement,
        gh: { w: number | null; d: number | null; light: string },
        plants: ViewerPlant[],
        opts: { onPick?: (id: string | null) => void },
      ): ViewerControl;
      unmount(): void;
      thumb(shape: string, color: string, accent: string | undefined, px?: number): string;
    };
  }
}

let loading: Promise<void> | null = null;

export function loadViewer(): Promise<void> {
  loading ??= ["three.min.js", "OrbitControls.js", "viewer3d.js"]
    .reduce<Promise<void>>(
      (prev, f) =>
        prev.then(
          () =>
            new Promise<void>((resolve, reject) => {
              const s = document.createElement("script");
              s.src = `/demo/viewer/${f}`;
              s.onload = () => resolve();
              s.onerror = () => reject(new Error(f));
              document.head.appendChild(s);
            }),
        ),
      Promise.resolve(),
    )
    .catch((e) => {
      loading = null;
      throw e;
    });
  return loading;
}

/** A small picture of one shape in its group colour, drawn by the viewer script (loaded on first use). */
export function ShapeThumb({ shape, size = 40, className }: { shape: string; size?: number; className?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const info = shapeInfo(shape);
  const g = groupInfo(info.crop_group);
  useEffect(() => {
    let live = true;
    loadViewer().then(
      () => live && window.Viewer3D && setUrl(window.Viewer3D.thumb(info.shape_key, g.color, g.accent, size * 2)),
      () => {},
    );
    return () => {
      live = false;
    };
  }, [info.shape_key, g.color, g.accent, size]);
  return url ? (
    // eslint-disable-next-line @next/next/no-img-element -- a data URL drawn in the browser
    <img src={url} alt={info.label_ko} width={size} height={size} className={className} />
  ) : (
    <span aria-hidden className={className} style={{ display: "inline-block", width: size, height: size, borderRadius: 8, background: g.color, opacity: 0.25 }} />
  );
}

/** Legend under the 3D view (B1, D88): the 6 groups with colour and default shape; a button shows all 20 shapes (D83). */
function Legend() {
  const [all, setAll] = useState(false);
  return (
    <section aria-label="범례" className="space-y-1 text-[13px]">
      <ul className="grid grid-cols-3 gap-x-2 gap-y-1">
        {GROUPS.map((g) => (
          <li key={g.key} className="flex min-w-0 items-center gap-1">
            <span aria-hidden className="size-3 shrink-0 rounded-full ring-1 ring-foreground/50" style={{ background: g.color }} />
            <ShapeThumb shape={g.default_shape} size={24} className="shrink-0" />
            <span className="min-w-0 break-keep">{g.label_ko}</span>
          </li>
        ))}
      </ul>
      <button type="button" aria-expanded={all} className="min-h-11 rounded-lg pr-2 font-medium text-muted-foreground underline" onClick={() => setAll(!all)}>
        {all ? "모양 접기" : "모양 20개 보기"}
      </button>
      {all && (
        <ul className="grid grid-cols-2 gap-1 rounded-xl border bg-card p-2 sm:grid-cols-3 lg:grid-cols-4">
          {SHAPES.map((s) => (
            <li key={s.shape_key} className="flex items-center gap-1">
              <span aria-hidden className="size-2.5 shrink-0 rounded-full ring-1 ring-foreground/50" style={{ background: groupInfo(s.crop_group).color }} />
              <ShapeThumb shape={s.shape_key} size={28} />
              <span className="text-[13px] text-muted-foreground">{s.label_ko}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Viewer3D({
  gh,
  plants,
  onPick,
  focusId,
}: {
  gh: { w: number | null; d: number | null; light: string };
  plants: ViewerPlant[];
  onPick: (id: string | null) => void;
  /** The plant to mark and look at; null = none. */
  focusId: string | null;
}) {
  const box = useRef<HTMLDivElement>(null);
  const ctl = useRef<ViewerControl | null>(null);
  const focusRef = useRef(focusId);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    loadViewer().then(
      () => {
        if (!live || !box.current || !window.Viewer3D) return;
        ctl.current = window.Viewer3D.mount(box.current, gh, plants, { onPick });
        if (focusRef.current) ctl.current.focus(focusRef.current); // the scene was rebuilt: keep the choice
      },
      () => live && setFailed(true),
    );
    return () => {
      live = false;
      ctl.current = null;
      window.Viewer3D?.unmount();
    };
  }, [gh, plants, onPick]);

  useEffect(() => {
    focusRef.current = focusId;
    ctl.current?.focus(focusId);
  }, [focusId]);

  if (failed) return <p className="rounded-xl bg-warn-soft p-3 text-warn">3D 보기를 불러오지 못했어요.</p>;
  return (
    <div className="space-y-2">
    <div className="relative">
      <div
        ref={box}
        role="img"
        aria-label="온실 3D 보기 — 한 손가락으로 돌리고 두 손가락으로 확대"
        // B1 (D88): about 60% of a phone screen, edge to edge; larger on a PC
        className="relative h-[60svh] min-h-[320px] touch-none overflow-hidden border-y bg-[#eef2ea] sm:rounded-2xl sm:border lg:h-[70vh] lg:max-h-[760px] [&_canvas]:block [&_canvas]:size-full"
      />
      <button
        type="button"
        onClick={() => {
          ctl.current?.reset();
          onPick(null);
        }}
        className="absolute right-2.5 bottom-2.5 min-h-11 rounded-xl bg-white/95 px-3 text-sm font-semibold shadow"
      >
        처음 보기
      </button>
    </div>
    <div className="px-4 sm:px-0">
      <Legend />
    </div>
    </div>
  );
}
