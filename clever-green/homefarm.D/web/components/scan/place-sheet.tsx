"use client";

import { useEffect, useState } from "react";
import { Rows3Icon, SunIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import type { Greenhouse, PlaceKind } from "@/lib/scan/contract";
import { kindOf, PLACE_KINDS, PlaceError } from "@/lib/scan/place";
import { getRepository } from "@/lib/scan/repository";
import { cn } from "@/lib/utils";
import { field, sheetClass } from "./sheets";

// Proposed (report D102): a new place needs a light value and a hidden scan grid until the slot rule is decided.
const LIGHT_OF: Record<PlaceKind, string> = { shelf: "인공광", window: "창가" };
const GRID = { rows: 3, slots: 5 };

export function PlaceIcon({ kind, className }: { kind: PlaceKind; className?: string }) {
  const Icon = kind === "window" ? SunIcon : Rows3Icon;
  return <Icon aria-label={kind === "window" ? "창가" : "선반"} className={cn("size-5 shrink-0 text-muted-foreground", className)} />;
}

export function KindToggle({ value, onChange, name }: { value: PlaceKind; onChange: (k: PlaceKind) => void; name: string }) {
  return (
    <div role="radiogroup" aria-label="종류" className="flex gap-2">
      {PLACE_KINDS.map((k) => (
        <label
          key={k.id}
          className="flex min-h-11 flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg border px-2 text-sm has-checked:border-primary has-checked:bg-accent has-checked:font-semibold"
        >
          <input type="radio" name={name} value={k.id} checked={value === k.id} onChange={() => onChange(k.id)} className="sr-only" />
          <PlaceIcon kind={k.id} className="size-4" />
          {k.label}
        </label>
      ))}
    </div>
  );
}

const failLine = (e: unknown) => (e instanceof PlaceError ? e.message : "저장하지 못했어요 — 다시 시도");

/**
 * The one place sheet (D102): list, "+ 새 장소", rename, change kind, archive.
 * With onPick it is also the place picker: tapping a place picks it.
 */
export function PlaceSheet({
  open,
  onOpenChange,
  onPick,
  current,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onPick?: (id: string) => void;
  current?: string;
}) {
  const [places, setPlaces] = useState<{ g: Greenhouse; n: number }[] | null | "failed">(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  // Picker rows are radios that pick on a tap, so the arrow keys only move the focus (Enter / Space picks).
  function arrows(e: React.KeyboardEvent<HTMLUListElement>) {
    const step = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? -1 : 0;
    if (!step || !onPick) return;
    const rows = [...e.currentTarget.querySelectorAll<HTMLElement>("[role=radio]")];
    const i = rows.indexOf(document.activeElement as HTMLElement);
    if (i < 0) return;
    e.preventDefault();
    rows[(i + step + rows.length) % rows.length].focus();
  }

  useEffect(() => {
    if (!open) return; // the sheet sits closed on every place screen: read only when it opens
    const repo = getRepository();
    let live = true;
    const load = () =>
      repo
        .listGreenhouses()
        .then((all) => Promise.all(all.filter((g) => !g.archived_at).map(async (g) => ({ g, n: (await repo.listPlants(g.id)).active.length }))))
        .then((p) => live && setPlaces(p), () => live && setPlaces("failed"));
    load();
    const off = repo.subscribe(load);
    return () => {
      live = false;
      off();
    };
  }, [open]);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="bottom" className={sheetClass}>
        <SheetHeader className="pb-0">
          <SheetTitle className="text-lg font-bold">{onPick ? "어디에 둘까요?" : "장소 관리"}</SheetTitle>
          {!onPick && <SheetDescription className="text-sm">이름과 종류(선반·창가)만 정하면 돼요.</SheetDescription>}
        </SheetHeader>
        <div className="space-y-3 px-4">
          {places === null && <p className="text-muted-foreground">불러오는 중…</p>}
          {places === "failed" && <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">장소를 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.</p>}
          <ul role={onPick ? "radiogroup" : undefined} aria-label={onPick ? "장소" : undefined} onKeyDown={arrows} className="rounded-2xl border bg-card px-2">
            {places !== "failed" && places?.map(({ g, n }) => (
              <li key={g.id} className="border-b last:border-b-0">
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={!onPick}
                    role={onPick ? "radio" : undefined}
                    aria-checked={onPick ? current === g.id : undefined}
                    className={cn("flex min-h-14 min-w-0 flex-1 items-center gap-2 rounded-xl px-2 text-left", onPick && current === g.id && "bg-accent")}
                    onClick={() => onPick?.(g.id)}
                  >
                    {onPick && (
                      <span aria-hidden className={cn("flex size-5 shrink-0 items-center justify-center rounded-full border-2", current === g.id ? "border-primary" : "border-muted-foreground")}>
                        {current === g.id && <span className="size-2.5 rounded-full bg-primary" />}
                      </span>
                    )}
                    <PlaceIcon kind={kindOf(g)} />
                    <span className="min-w-0 flex-1 truncate font-semibold">{g.name}</span>
                    {onPick && current === g.id && <span className="shrink-0 rounded-full border px-2 py-0.5 text-[13px] text-muted-foreground">지금</span>}
                    <span className="shrink-0 text-sm text-muted-foreground tabular-nums">식물 {n}</span>
                  </button>
                  {!onPick && (
                    <Button variant="outline" className="h-11 shrink-0 px-3" aria-expanded={editing === g.id} onClick={() => setEditing(editing === g.id ? null : g.id)}>
                      수정
                    </Button>
                  )}
                </div>
                {editing === g.id && <PlaceEdit key={g.id} g={g} plants={n} onDone={() => setEditing(null)} />}
              </li>
            ))}
          </ul>
          {onPick && (
            <Button variant="outline" className="h-12 w-full text-base font-semibold" aria-expanded={adding} onClick={() => setAdding(!adding)}>
              + 새 장소 만들기
            </Button>
          )}
          {(!onPick || adding) && <NewPlace onMade={onPick} />}
        </div>
      </SheetContent>
    </Sheet>
  );
}

function PlaceEdit({ g, plants, onDone }: { g: Greenhouse; plants: number; onDone: () => void }) {
  const [name, setName] = useState(g.name);
  const [kind, setKind] = useState(kindOf(g));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function run(patch: Parameters<ReturnType<typeof getRepository>["updateGreenhouse"]>[1]) {
    setBusy(true);
    setProblem(null);
    try {
      await getRepository().updateGreenhouse(g.id, patch);
      onDone();
    } catch (e) {
      setProblem(failLine(e));
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2 px-2 pb-3">
      <input className={field} aria-label="장소 이름" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
      <KindToggle name={`kind-${g.id}`} value={kind} onChange={setKind} />
      {problem && (
        <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">
          {problem}
        </p>
      )}
      <div className="flex gap-2">
        <Button className="h-11 flex-1" disabled={busy} onClick={() => run({ name, kind })}>
          저장
        </Button>
        <Button variant="outline" className="h-11" disabled={busy} onClick={() => run({ archived: true })}>
          보관
        </Button>
      </div>
      {plants > 0 && !problem && <p className="text-[13px] text-muted-foreground">식물 {plants}개가 있는 동안은 보관할 수 없어요.</p>}
    </div>
  );
}

function NewPlace({ onMade }: { onMade?: (id: string) => void }) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState<PlaceKind>("shelf");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      const id = await getRepository().createGreenhouse({ name, kind, light: LIGHT_OF[kind], ...GRID });
      setName("");
      onMade?.(id);
    } catch (err) {
      setProblem(failLine(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-2 rounded-2xl border bg-card p-3">
      {!onMade && <h3 className="font-semibold">+ 새 장소</h3>}
      <input className={field} aria-label="새 장소 이름" required maxLength={60} value={name} placeholder="예: 선반 A, 창가, 베란다" onChange={(e) => setName(e.target.value)} />
      <KindToggle name="kind-new" value={kind} onChange={setKind} />
      {problem && (
        <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">
          {problem}
        </p>
      )}
      <Button type="submit" className="h-11 w-full" disabled={busy}>
        {busy ? "만드는 중…" : "장소 만들기"}
      </Button>
    </form>
  );
}
