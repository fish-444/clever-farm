"use client";

import Image from "next/image";
import Link from "next/link";
import { useCallback, useMemo, useRef, useState } from "react";
import { ScanLineIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Plant } from "@/lib/scan/contract";
import { cropShort, groupInfo, lookOf } from "@/lib/scan/crops";
import { autoLayout, drawnCanopy } from "@/lib/scan/layout";
import { summarize } from "@/lib/scan/logic";
import { takenBackNote } from "@/lib/scan/remove-notes";
import { getRepository } from "@/lib/scan/repository";
import { registrationOnly, visibleTabs } from "@/lib/release";
import { cn } from "@/lib/utils";
import { RecordsView } from "@/components/records/records-view";
import { AnalysisTab } from "./analysis-tab";
import { kindOf, PlaceError } from "@/lib/scan/place";
import { PlaceIcon, PlaceSheet } from "./place-sheet";
import { formatWhen, Gone, MarkBadge, scanPhotoSrc, TopBar } from "./parts";
import { EditSheet } from "./sheets";
import { useBusy } from "./use-busy";
import { useShelfData, type ShelfData } from "./use-shelf-data";
import { Viewer3D, type ViewerPlant } from "./viewer-3d";

const TABS = [
  ["rec", "기록"],
  ["plants", "식물"],
  ["ana", "분석"],
  ["scan", "스캔 기록"],
] as const;

export function GreenhouseView({ greenhouseId, tab, plantId }: { greenhouseId: string; tab: string; plantId?: string }) {
  const { data, error } = useShelfData(greenhouseId);
  if (error) return <Gone title="장소" text="불러오지 못했어요. 잠시 뒤 다시 열어 주세요." back="/greenhouses" alert />;
  if (!data) return <p className="p-4 text-muted-foreground">불러오는 중…</p>;
  if (!data.greenhouse) return <Gone title="장소" text="이 장소를 찾을 수 없어요." back="/greenhouses" />;
  const gh = data.greenhouse;
  const base = `/greenhouses/${gh.id}`;
  const tabs = visibleTabs(TABS); // registration release: no 기록 / 분석 (D110)
  const current = tabs.some(([k]) => k === tab) ? tab : "plants"; // old "?tab=3d" and hidden tabs land on 식물
  const empty = data.active.length === 0 && data.archived.length === 0 && data.scans.length === 0;

  return (
    <>
      <TopBar title={gh.name} back="/greenhouses" />
      <div className="space-y-3 p-4 pb-24">
        <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <PlaceIcon kind={kindOf(gh)} className="size-4" />
          {kindOf(gh) === "window" ? "창가" : "선반"}
          {gh.width_cm ? ` · ${gh.width_cm} × ${gh.depth_cm} cm` : ""} · {gh.light}
        </p>
        {empty ? (
          <div className="space-y-3 rounded-2xl border bg-card p-5 text-center">
            <p className="text-lg font-bold">식물장 사진 한 장으로 식물을 한 번에 등록하세요</p>
            <p className="text-sm text-muted-foreground">사진 속 식물을 찾아 칸마다 자동으로 등록해요. 애매한 것만 물어봐요.</p>
            <Link href={`${base}/scan/new`} className="flex h-12 items-center justify-center rounded-xl bg-primary font-semibold text-primary-foreground">
              식물장 스캔 시작
            </Link>
          </div>
        ) : (
          <>
            {/* D121: scanning is a fixed bottom bar (12 + 52 + 12 px, more with a safe area); the page keeps pb-24 so nothing sits under it */}
            {(current === "plants" || current === "scan") && (
              <div className="fixed inset-x-0 bottom-0 z-30 border-t bg-card px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
                <Link href={`${base}/scan/new`} className="mx-auto flex h-13 max-w-md items-center justify-center gap-1.5 rounded-xl bg-primary text-base font-bold text-primary-foreground">
                  <ScanLineIcon aria-hidden className="size-5" />
                  이 장소 스캔하기
                </Link>
              </div>
            )}
            <nav aria-label="온실 탭" className={cn("grid rounded-xl border bg-card p-1", tabs.length === 2 ? "grid-cols-2" : "grid-cols-4")}>
              {tabs.map(([k, label]) => (
                <Link
                  key={k}
                  href={`${base}?tab=${k}`}
                  replace
                  scroll={false}
                  aria-current={current === k ? "page" : undefined}
                  className={cn(
                    "flex min-h-11 items-center justify-center rounded-lg text-base font-semibold text-muted-foreground",
                    current === k && "bg-accent text-accent-foreground",
                  )}
                >
                  {label}
                </Link>
              ))}
            </nav>
            {current === "rec" && <RecordsView key={plantId ?? ""} greenhouseId={gh.id} plantId={plantId} />}
            {current === "plants" && <PlantsTab data={data} plantId={plantId} />}
            {current === "ana" && <AnalysisTab data={data} plantId={plantId} />}
            {current === "scan" && <ScansTab data={data} />}
          </>
        )}
      </div>
    </>
  );
}

function openChecks(data: ShelfData) {
  const latest = data.scans.find((r) => !r.undone_at);
  return latest ? latest.items.filter((x) => x.mark === "needs_check").map((x) => ({ rec: latest, st: x })) : [];
}

/** 식물 tab: the 3D view on top, the list under it. Tapping a row or a pot marks that plant in both. */
function PlantsTab({ data, plantId }: { data: ShelfData; plantId?: string }) {
  const gh = data.greenhouse!;
  const [edit, setEdit] = useState<{ plant: Plant | null; open: boolean; n: number }>({ plant: null, open: false, n: 0 });
  const [picked, setPicked] = useState<string | null>(plantId ?? null); // ?plant= from the 분석 tab picks it here too
  const onPick = useCallback((id: string | null) => setPicked(id), []);
  const viewer = useRef<HTMLDivElement>(null);
  const checks = openChecks(data);
  const [moving, setMoving] = useState<string[] | null>(null); // plant ids waiting for a place
  const [selecting, setSelecting] = useState(false);
  const [sel, setSel] = useState<string[]>([]);
  const [moved, setMoved] = useState<{ ids: string[]; from: string[]; to: string } | null>(null);
  const [moveError, setMoveError] = useState<string | null>(null);
  const restore = useBusy((e) => (e instanceof PlaceError ? e.message : "복원하지 못했어요 — 다시 시도"));
  const layout = useMemo(() => autoLayout(data.active, gh.width_cm, gh.depth_cm), [data.active, gh.width_cm, gh.depth_cm]);
  const orderOf = new Map(layout.map((l) => [l.plant.plant_id, l.order]));
  const pots = useMemo<ViewerPlant[]>(() => {
    const asked = (id: string) => checks.some(({ st }) => st.plant_id === id);
    // D108: registration order, left to right from the front; the tag is that order number.
    return layout.map(({ plant: p, order, x, z }) => ({
      id: p.plant_id,
      name: `${p.name}${asked(p.plant_id) ? " · 확인 필요" : ""}`,
      tag: String(order),
      status: asked(p.plant_id) ? ("check" as const) : undefined,
      ...lookOf(p.crop),
      canopy: drawnCanopy(p),
      x,
      z,
    }));
    // data changes identity on every repository change; that is when the scene must be rebuilt
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);
  const shelf3d = kindOf(gh) === "shelf"; // shortcut: only shelves have a 3D look; draw windows when the owner picks one
  const viewGh = useMemo(() => ({ w: gh.width_cm, d: gh.depth_cm, light: gh.light }), [gh]);
  const pickedPot = pots.find((p) => p.id === picked);
  const pickedName = pickedPot && `${pickedPot.name} ${pickedPot.tag ?? ""}`.trim();

  function show(p: Plant) {
    setPicked(p.plant_id);
    viewer.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  // B1 (D88): phone = 3D edge to edge with the list under it; PC (lg) = 3D 2/3 left, list 1/3 right.
  // data-wide lets the greenhouses layout grow past the phone column for this tab only.
  return (
    <div data-wide className="space-y-3 lg:grid lg:grid-cols-3 lg:items-start lg:gap-4 lg:space-y-0">
      <div className="space-y-3 lg:sticky lg:top-16 lg:col-span-2">
      {checks.length > 0 && (
        <Link
          href={`/greenhouses/${gh.id}/scan/${checks[0].rec.scan_id}`}
          className="flex min-h-12 items-center gap-2 rounded-xl bg-warn-soft px-3 font-semibold text-warn"
        >
          <MarkBadge mark="needs_check" /> 마지막 스캔에서 {checks.length}개를 확인해 주세요
        </Link>
      )}
      {pots.length > 0 && (
        <div ref={viewer} className="scroll-mt-16 space-y-2">
          {/* D103: a window place has no 3D yet; its plants show as the list only */}
          {shelf3d && (
            <div className="-mx-4 sm:mx-0">
              <Viewer3D gh={viewGh} plants={pots} onPick={onPick} focusId={picked} />
            </div>
          )}
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {pickedName ? `고른 식물: ${pickedName}` : shelf3d ? "목록이나 화분을 누르면 그 식물을 가까이 보여 줘요." : registrationOnly() ? "" : "목록에서 식물을 누르면 분석과 기록으로 갈 수 있어요."}
          </p>
          {!registrationOnly() && picked && data.active.some((p) => p.plant_id === picked) && (
            <div className="grid grid-cols-2 gap-2">
              <Link href={`/greenhouses/${gh.id}?tab=ana&plant=${picked}`} className="flex min-h-11 items-center justify-center rounded-xl border bg-card font-semibold">
                이 식물 분석
              </Link>
              <Link href={`/greenhouses/${gh.id}?tab=rec&plant=${picked}`} className="flex min-h-11 items-center justify-center rounded-xl border bg-card font-semibold">
                이 식물 기록 보기
              </Link>
            </div>
          )}
        </div>
      )}
      </div>
      <div className="space-y-3">
      <section className="rounded-2xl border bg-card px-2">
        <div className="flex items-center gap-2 px-2 pt-3">
          <h2 className="flex-1 text-base font-bold">식물 {data.active.length}</h2>
          {data.active.length > 1 && (
            <Button variant="outline" className="h-11" aria-pressed={selecting} onClick={() => { setSelecting(!selecting); setSel([]); }}>
              {selecting ? "고르기 끝" : "여러 개 옮기기"}
            </Button>
          )}
        </div>
        {selecting && (
          <div className="flex items-center gap-2 px-2 pt-2">
            <span className="flex-1 text-sm text-muted-foreground">옮길 식물을 눌러 고르세요 · {sel.length}개</span>
            <Button className="h-11" disabled={sel.length === 0} onClick={() => setMoving(sel)}>
              장소 옮기기
            </Button>
          </div>
        )}
        {moved && (
          <p role="status" className="mx-2 mt-2 flex items-center gap-2 rounded-lg bg-info-soft px-3 py-2 text-sm text-info">
            <span className="flex-1">식물 {moved.ids.length}개를 옮겼어요. 기록은 그대로예요.</span>
            {moved.from.length === 1 && (
              <button
                type="button"
                className="min-h-11 font-semibold underline"
                onClick={async () => {
                  setMoveError(null);
                  try {
                    await getRepository().movePlants(moved.ids, moved.from[0]);
                    setMoved(null);
                  } catch (e) {
                    setMoveError(e instanceof PlaceError ? e.message : "되돌리지 못했어요. 잠시 뒤 다시 해 주세요.");
                  }
                }}
              >
                되돌리기
              </button>
            )}
          </p>
        )}
        {moveError && <p role="alert" className="mx-2 mt-2 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{moveError}</p>}
        {data.active.length === 0 && <p className="px-2 py-3 text-muted-foreground">등록된 식물이 없어요.</p>}
        <ul>
          {layout
            .map(({ plant: p }) => (
              <li key={p.plant_id} className="flex items-center gap-1 border-b last:border-b-0">
                <button
                  type="button"
                  aria-pressed={selecting ? sel.includes(p.plant_id) : picked === p.plant_id}
                  aria-label={selecting ? `${p.name} 옮기기 고르기` : `${p.name} 3D 에서 보기`}
                  className={cn(
                    "flex min-h-14 min-w-0 flex-1 items-center gap-2 rounded-xl px-2 py-3 text-left",
                    (selecting ? sel.includes(p.plant_id) : picked === p.plant_id) && "bg-accent",
                  )}
                  onClick={() =>
                    selecting
                      ? setSel((s) => (s.includes(p.plant_id) ? s.filter((x) => x !== p.plant_id) : [...s, p.plant_id]))
                      : show(p)
                  }
                >
                  <span className="inline-flex h-7 w-11 shrink-0 items-center justify-center rounded-lg bg-muted px-1 text-sm font-semibold tabular-nums">
                    {selecting ? (sel.includes(p.plant_id) ? "✓" : "") : orderOf.get(p.plant_id)}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="line-clamp-2 font-semibold break-words">{p.name}</span>
                    <span className="flex items-center gap-1.5 text-sm text-muted-foreground">
                      {p.crop && <span aria-hidden className="size-2.5 shrink-0 rounded-full ring-1 ring-foreground/50" style={{ background: groupInfo(p.crop.group).color }} />}
                      <span className="min-w-0 truncate">{p.crop ? cropShort(p.crop) : "종류 확인 필요"}</span>
                      {/* D121: a chip only where the owner has something to do */}
                      {checks.some(({ st }) => st.plant_id === p.plant_id) && <MarkBadge mark="needs_check" />}
                    </span>
                    {p.plant_status && <span className="block truncate text-sm">상태 · {p.plant_status}</span>}
                  </span>
                </button>
                <Button
                  variant="outline"
                  className="h-11 w-14 shrink-0 px-0"
                  aria-label={`${p.name} 수정`}
                  onClick={() => setEdit((e) => ({ plant: p, open: true, n: e.n + 1 }))}
                >
                  수정
                </Button>
              </li>
            ))}
        </ul>
      </section>
      <section className="rounded-2xl border bg-card px-4">
        <h2 className="pt-3 text-base font-bold">보관한 식물 {data.archived.length}</h2>
        {restore.problem && <p role="alert" className="mt-2 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{restore.problem}</p>}
        {data.archived.length === 0 && <p className="py-3 text-sm text-muted-foreground">보관한 식물이 없어요. 없어진 식물은 지우지 않고 여기에 보관해요.</p>}
        {data.archived.length > 0 && <p className="pt-1 text-sm text-muted-foreground">보관한 식물은 장소를 옮길 수 없어요. 먼저 복원해 주세요.</p>}
        <ul>
          {data.archived.map((p) => (
            <li key={p.plant_id} className="flex min-h-14 items-center gap-3 border-b py-3 last:border-b-0">
              <span className="min-w-0 flex-1">
                <span className="block font-semibold">{p.name}</span>
                <span className="block text-sm text-muted-foreground">
                  {p.archived_reason} · {p.archived_at ? formatWhen(p.archived_at) : ""} · 기록은 그대로 있어요
                </span>
              </span>
              <Button variant="outline" className="h-11" disabled={restore.busy} onClick={() => restore.run(() => getRepository().restorePlant(p.plant_id))}>
                복원
              </Button>
            </li>
          ))}
        </ul>
      </section>
      </div>
      {edit.plant && (
        <EditSheet
          key={edit.n}
          open={edit.open}
          onOpenChange={(open) => setEdit((e) => ({ ...e, open }))}
          plants={data.active}
          plant={edit.plant}
          onMove={() => {
            setEdit((e) => ({ ...e, open: false }));
            setMoving([edit.plant!.plant_id]);
          }}
        />
      )}
      <PlaceSheet
        open={moving != null}
        onOpenChange={(o) => !o && setMoving(null)}
        current={gh.id}
        onPick={async (to) => {
          const ids = moving ?? [];
          setMoving(null);
          setMoveError(null);
          if (to === gh.id || ids.length === 0) return;
          try {
            const { from } = await getRepository().movePlants(ids, to);
            setMoved({ ids, from, to });
            setSelecting(false);
            setSel([]);
          } catch (e) {
            setMoveError(e instanceof PlaceError ? e.message : "옮기지 못했어요. 잠시 뒤 다시 해 주세요.");
          }
        }}
      />
    </div>
  );
}

function ScansTab({ data }: { data: ShelfData }) {
  const gh = data.greenhouse!;
  const undo = useBusy();
  if (data.scans.length === 0) return <p className="rounded-2xl border bg-card p-6 text-center text-muted-foreground">아직 스캔이 없어요. 아래 &quot;이 장소 스캔하기&quot;로 시작하세요.</p>;
  return (
    <>
    {undo.problem && <p role="alert" className="mb-2 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{undo.problem}</p>}
    <ul className="space-y-2">
      {data.scans.map((rec, i) => {
        const n = summarize(rec);
        return (
          <li key={rec.scan_id} className="flex items-center gap-3 rounded-2xl border bg-card p-3">
            <Image src={scanPhotoSrc(rec.scan.photo)} alt="" width={64} height={48} unoptimized className="h-12 w-16 rounded-lg object-cover" />
            <Link href={`/greenhouses/${gh.id}/scan/${rec.scan_id}`} className="min-w-0 flex-1">
              <span className="block font-semibold">
                {formatWhen(rec.applied_at)} 스캔
                {rec.undone_at && <span className="ml-1 rounded bg-muted px-1.5 text-[13px]">되돌림</span>}
              </span>
              <span className="block text-sm text-muted-foreground">
                자동 {n.auto} · 확인함 {n.confirmed} · 수정함 {n.edited} · 제외 {n.excluded}
                {n.needs_check ? ` · 확인 필요 ${n.needs_check}` : ""}
              </span>
            </Link>
            {i === 0 && data.canUndoLatest && (
              <Button variant="outline" className="h-11" disabled={undo.busy} onClick={() => window.confirm(`이 스캔 전 상태로 되돌릴까요? ${takenBackNote(getRepository().mode)}`) && undo.run(() => getRepository().undoScan(rec.scan_id))}
              >
                되돌리기
              </Button>
            )}
          </li>
        );
      })}
    </ul>
    </>
  );
}
