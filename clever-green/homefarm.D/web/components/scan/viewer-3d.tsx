"use client";

import { useEffect, useRef, useState } from "react";

// Thin wrapper around mockup/viewer3d.js (three.js r128, global THREE), copied to /demo/viewer at dev/build time.
// The three scripts load only when the 3D tab opens, so they are not in the first bundle.
export interface ViewerPlant {
  id: string;
  name: string;
  crop: string;
  x: number;
  z: number;
  canopy?: number;
  leaf?: number;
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
    };
  }
}

let loading: Promise<void> | null = null;

function loadViewer(): Promise<void> {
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
    <div className="relative">
      <div
        ref={box}
        role="img"
        aria-label="온실 3D 보기 — 한 손가락으로 돌리고 두 손가락으로 확대"
        className="relative h-[46vh] max-h-[460px] min-h-[300px] touch-none overflow-hidden rounded-2xl border bg-[#eef2ea] [&_canvas]:block [&_canvas]:size-full"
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
  );
}
