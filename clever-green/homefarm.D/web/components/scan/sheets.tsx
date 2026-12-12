"use client";

import { useState } from "react";
import { ArrowLeftIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import type { Plant, ScanRecord } from "@/lib/scan/contract";
import { cropLabel, groupInfo, shapeChoice, type CropChoice } from "@/lib/scan/crops";
import { itemReason, type Choice, type ItemAction, type PlantPatch } from "@/lib/scan/logic";
import { takenBackNote } from "@/lib/scan/remove-notes";
import { getRepository } from "@/lib/scan/repository";
import { useBusy } from "./use-busy";
import { CropPicker, sameCrop } from "./crop-picker";
import { BoxThumb, MarkBadge } from "./parts";

export const field = "h-12 w-full rounded-lg border bg-card px-3 text-base";
export const sheetClass = "mx-auto max-h-[88vh] w-full max-w-md overflow-y-auto rounded-t-2xl pb-[max(1rem,env(safe-area-inset-bottom))]";

function itemTitle(rec: ScanRecord, itemId: string, plants: Plant[]) {
  const st = rec.items.find((x) => x.item_id === itemId)!;
  const p = plants.find((x) => x.plant_id === st.plant_id);
  return `${itemId}번 · ${p?.name ?? cropLabel(st.crop)}`;
}

/** "확인 필요" items one at a time: reason line and only the choices that fit. */
export function CheckSheet({
  open,
  onOpenChange,
  plants,
  rec,
  startId,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  plants: Plant[];
  rec: ScanRecord;
  startId: string | null;
}) {
  const queue = rec.items.filter((x) => x.mark === "needs_check").map((x) => x.item_id);
  const [cur, setCur] = useState(startId);
  const [mode, setMode] = useState<null | "link" | "crop" | "place">(null);
  const { busy, problem, setProblem, run } = useBusy();
  const [picked, setDraft] = useState<CropChoice | null>(null);
  const id = cur && queue.includes(cur) ? cur : queue[0];
  const st = rec.items.find((x) => x.item_id === id);
  const it = rec.scan.items.find((x) => x.item_id === id);
  // the picker starts on the automatic shape when there is no crop yet: that start can be saved as it is
  const draft = picked ?? (st?.crop == null && it?.shape_auto ? shapeChoice(it.shape_auto) : null);

  async function act(a: ItemAction) {
    if (!(await run(() => getRepository().applyOwnerAction(rec.scan_id, id, a)))) return; // stays on this item
    setMode(null);
    setDraft(null);
    const rest = queue.filter((x) => x !== id);
    if (rest.length === 0) onOpenChange(false);
    else setCur(rest[Math.min(queue.indexOf(id), rest.length - 1)]);
  }

  function later() {
    setProblem(null);
    setMode(null);
    setDraft(null);
    if (queue.length <= 1) onOpenChange(false);
    else setCur(queue[(queue.indexOf(id) + 1) % queue.length]);
  }

  const reason = st && it ? itemReason(plants, it, st) : null;
  const bound = plants.find((p) => p.plant_id === st?.plant_id);
  const candidate = plants.find((p) => it?.candidate_plant_ids.includes(p.plant_id));
  const label: Record<Choice, string> = {
    confirm: it?.match === "ambiguous" && candidate ? `맞아요 — "${candidate.name}"` : "맞아요",
    link: "다른 식물과 연결",
    not_plant: "식물 아님",
    crop: st?.crop == null ? "작물 고르기" : "작물 바꾸기",
    place: "칸 바꾸기",
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="bottom" className={sheetClass}>
        <SheetHeader className="pb-0">
          <SheetTitle className="text-lg font-bold">확인 {queue.length}개 중 {Math.max(queue.indexOf(id), 0) + 1}번째</SheetTitle>
          <SheetDescription className="text-sm">고른 내용은 바로 저장돼요.</SheetDescription>
        </SheetHeader>
        {st && it && reason ? (
          <div className="space-y-3 px-4">
            <div className="flex items-center gap-3">
              <BoxThumb rec={rec} itemId={id} />
              <span className="min-w-0 flex-1">
                <b className="block text-base">{id}번 식물</b>
                {bound && <span className="block truncate text-sm text-muted-foreground">{bound.name}</span>}
              </span>
            </div>
            <p role="status" className="rounded-lg bg-warn-soft px-3 py-2 text-base text-warn">
              {reason.text}
            </p>
            {problem && <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{problem}</p>}
            {mode === "crop" && (
              <button type="button" className="flex min-h-11 w-full items-center gap-2 rounded-lg text-left text-base font-semibold" onClick={() => setMode(null)}>
                <ArrowLeftIcon aria-label="뒤로" className="size-5 shrink-0" />
                {id}번 · 작물 고르기
              </button>
            )}
            {mode !== "crop" && <div className="grid gap-2">
              {reason.choices.filter((c) => c !== "place").map((c) => ( // D106: no slot step
                <Button
                  key={c}
                  size="lg"
                  variant={c === "confirm" ? "default" : "outline"}
                  disabled={busy}
                  aria-expanded={c === "link" || c === "crop" ? mode === c : undefined}
                  className="h-12 text-base"
                  onClick={() =>
                    c === "confirm" ? act({ kind: "confirm" }) : c === "not_plant" ? act({ kind: "not_plant" }) : setMode(mode === c ? null : c)
                  }
                >
                  {label[c]}
                </Button>
              ))}
            </div>}
            {mode !== "crop" && reason.choices.includes("not_plant") && <p className="text-[13px] text-muted-foreground">식물 아님: {takenBackNote(getRepository().mode)}</p>}
            {mode === "crop" && (
              <div className="space-y-2">
                <CropPicker
                  key={id}
                  value={st.crop}
                  onChange={setDraft}
                  disabled={busy}
                  ask
                  suggest={it.shape_top3 ? { top3: it.shape_top3, auto: it.shape_auto ?? null } : undefined}
                />
                <Button size="lg" className="h-12 w-full text-base" disabled={busy || !draft} onClick={() => draft && act({ kind: "crop", crop: draft })}>
                  이 작물로 저장
                </Button>
              </div>
            )}
            {mode === "link" && (
              <div role="group" aria-label="연결할 식물" className="grid gap-2">
                {plants
                  .filter((p) => p.plant_id !== st.plant_id)
                  .map((p) => (
                    <Button
                      key={p.plant_id}
                      variant="outline"
                      className="h-12 justify-start text-base"
                      disabled={busy}
                      onClick={() => act({ kind: "link", plantId: p.plant_id })}
                    >
                      {p.name}
                    </Button>
                  ))}
                <Button variant="outline" className="h-12 justify-start text-base" disabled={busy} onClick={() => act({ kind: "link", plantId: "new" })}>
                  새 식물로 등록
                </Button>
              </div>
            )}
            <Button variant="ghost" className="h-12 w-full text-base" onClick={later}>
              나중에
            </Button>
          </div>
        ) : (
          <p className="px-4 pb-4">확인할 항목이 없어요.</p>
        )}
      </SheetContent>
    </Sheet>
  );
}

/** Edit any scan item (item mode) or any plant (plant mode). Changed fields become owner actions. */
export function EditSheet({
  open,
  onOpenChange,
  plants,
  rec,
  itemId,
  plant,
  onMove,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  plants: Plant[];
  rec?: ScanRecord;
  itemId?: string;
  plant?: Plant;
  /** Plant mode: "장소 옮기기" (D107). */
  onMove?: () => void;
}) {
  const st = rec?.items.find((x) => x.item_id === itemId);
  const bound = plant ?? plants.find((p) => p.plant_id === st?.plant_id);
  const start = {
    name: bound?.name ?? "",
    crop: (st ? st.crop : bound?.crop) ?? null,
    status: bound?.plant_status ?? "",
    cultivar: bound?.cultivar_name ?? "",
    link: st?.plant_id ?? "",
  };
  const [f, setF] = useState(start);
  const { busy, problem, run: attempt } = useBusy();
  const r = getRepository();

  async function run(work: () => Promise<void>) {
    if (await attempt(work)) onOpenChange(false); // a failure keeps the sheet open with what was typed
  }

  const save = () =>
    run(async () => {
      if (rec && st && itemId) {
        const a: ItemAction[] = [];
        if (f.link !== start.link && f.link) a.push({ kind: "link", plantId: f.link });
        if (f.crop && !sameCrop(f.crop, start.crop)) a.push({ kind: "crop", crop: f.crop });
        if (f.status !== start.status) a.push({ kind: "status", value: f.status });
        if (f.name.trim() && f.name !== start.name) a.push({ kind: "name", name: f.name.trim() });
        if (f.cultivar !== start.cultivar) a.push({ kind: "cultivar", value: f.cultivar });
        for (const x of a) await r.applyOwnerAction(rec.scan_id, itemId, x);
      } else if (bound) {
        const patch: PlantPatch = {};
        if (f.name.trim() && f.name !== start.name) patch.name = f.name.trim();
        if (f.crop && !sameCrop(f.crop, start.crop)) patch.crop = f.crop;
        if (f.status !== start.status) patch.plant_status = f.status;
        if (f.cultivar !== start.cultivar) patch.cultivar_name = f.cultivar;
        if (Object.keys(patch).length) await r.updatePlant(bound.plant_id, patch);
      }
    });

  const title = rec && itemId ? itemTitle(rec, itemId, plants) : (bound?.name ?? "식물");
  // D121: 저장 is live only when a field differs (the same fields save() looks at)
  const dirty =
    (f.name.trim() !== "" && f.name !== start.name) ||
    (!!f.crop && !sameCrop(f.crop, start.crop)) ||
    f.status !== start.status ||
    f.cultivar !== start.cultivar ||
    (!!f.link && f.link !== start.link);
  const h3 = "text-base font-bold text-foreground";
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="bottom" className={sheetClass}>
        <SheetHeader className="pb-0">
          <SheetTitle className="text-lg font-bold">수정 · {title}</SheetTitle>
          <SheetDescription className="flex items-center gap-2 text-sm">
            {st ? <MarkBadge mark={st.mark} /> : null}
            <span>바꾼 칸만 저장돼요.</span>
          </SheetDescription>
        </SheetHeader>
        <div className="space-y-6 px-4">
          <section className="space-y-3">
          <h3 className={h3}>기본</h3>
          <label className="block text-sm text-muted-foreground">
            부를 이름
            <input className={field} value={f.name} maxLength={60} placeholder="등록하면 자동으로 붙어요" aria-describedby="name-help" onChange={(e) => setF({ ...f, name: e.target.value })} />
            <span id="name-help" className="mt-1 block">목록과 3D에 보여요</span>
          </label>
          {st && (
            <label className="block text-sm text-muted-foreground">
              연결된 식물
              <select className={field} value={f.link} onChange={(e) => setF({ ...f, link: e.target.value })}>
                {!start.link && <option value="">아직 등록 안 함</option>}
                {plants.map((p) => (
                  <option key={p.plant_id} value={p.plant_id}>
                    {p.name}
                  </option>
                ))}
                <option value="new">새 식물로 등록</option>
              </select>
            </label>
          )}
          </section>
          <section className="space-y-3 text-sm text-muted-foreground">
            <h3 className={h3}>
              작물 종류
              <span className="ml-2 text-sm font-normal text-muted-foreground">
                {f.crop ? [groupInfo(f.crop.group).label_ko, f.crop.name].filter(Boolean).join(" › ") : cropLabel(null)}
              </span>
            </h3>
            <CropPicker value={f.crop} onChange={(crop) => setF({ ...f, crop })} disabled={busy} />
          </section>
          <details className="rounded-xl border bg-card px-3" open={!!(start.status || start.cultivar)}>
            <summary className={`flex min-h-11 cursor-pointer items-center ${h3}`}>더 적기 · 선택</summary>
            <div className="space-y-3 pb-3">
              <label className="block text-sm text-muted-foreground">
                상태
                <input className={field} value={f.status} placeholder="예: 새 잎 나는 중" maxLength={100} onChange={(e) => setF({ ...f, status: e.target.value })} />
              </label>
              <label className="block text-sm text-muted-foreground">
                품종
                <input className={field} value={f.cultivar} placeholder="예: Frydek" onChange={(e) => setF({ ...f, cultivar: e.target.value })} />
              </label>
            </div>
          </details>
          <div className="grid gap-2 pb-2">
            {problem && <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{problem}</p>}
            <Button size="lg" className="h-12 text-base" disabled={busy || !dirty} onClick={save}>
              저장
            </Button>
            {st && (st.mark === "auto" || st.mark === "needs_check") && st.crop != null && (
              <Button
                size="lg"
                variant="outline"
                className="h-12 text-base"
                disabled={busy}
                onClick={() => run(() => r.applyOwnerAction(rec!.scan_id, itemId!, { kind: "confirm" }))}
              >
                확인했어요 (바꿀 것 없음)
              </Button>
            )}
            {st && st.mark !== "excluded" && (
              <Button
                size="lg"
                variant="outline"
                className="h-12 text-base text-destructive"
                disabled={busy}
                onClick={() => run(() => r.applyOwnerAction(rec!.scan_id, itemId!, { kind: "not_plant" }))}
              >
                식물 아님
              </Button>
            )}
            {st && st.mark !== "excluded" && <p className="text-[13px] text-muted-foreground">식물 아님: {takenBackNote(r.mode)}</p>}
          </div>
          {onMove && (
            <section className="space-y-3 border-t pt-6 pb-2">
              <h3 className={h3}>다른 장소로 옮기기</h3>
              <p className="text-sm text-muted-foreground">옮기면 바로 반영되고, 바로 되돌릴 수 있어요.</p>
              <Button size="lg" variant="outline" className="h-12 w-full text-base" disabled={busy} onClick={onMove}>
                장소 고르기
              </Button>
            </section>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
