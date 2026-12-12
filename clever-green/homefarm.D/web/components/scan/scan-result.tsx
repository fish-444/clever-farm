"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import type { ItemState, Plant, ScanRecord } from "@/lib/scan/contract";
import { cropLabel, cropShort, shapeInfo } from "@/lib/scan/crops";
import { compareWithLast, countNote, GONE_REASON, itemReason, summarize, type MissingAction } from "@/lib/scan/logic";
import { takenBackNote } from "@/lib/scan/remove-notes";
import { endVisit } from "@/lib/scan/photo-session";
import { getRepository } from "@/lib/scan/repository";
import { Gone, MarkBadge, ShelfPhoto, TopBar } from "./parts";
import { CheckSheet, EditSheet } from "./sheets";
import { useBusy } from "./use-busy";
import { useShelfData } from "./use-shelf-data";

/** `kept`: old plants that "전부 다시 등록" could not archive (still active next to the new ones). */
export function ScanResult({ greenhouseId, scanId, kept = 0 }: { greenhouseId: string; scanId: string; kept?: number }) {
  const { data, error } = useShelfData(greenhouseId);
  const router = useRouter();
  const [check, setCheck] = useState<{ open: boolean; start: string | null; n: number }>({ open: false, start: null, n: 0 });
  const [edit, setEdit] = useState<{ open: boolean; id: string | null; n: number }>({ open: false, id: null, n: 0 });
  const [askUndo, setAskUndo] = useState(false);
  const undo = useBusy();
  const [hot, setHot] = useState<string | null>(null); // the box a tapped "확인 필요" row points at
  const photo = useRef<HTMLDivElement>(null);

  const back = `/greenhouses/${greenhouseId}`;
  if (error) return <Gone title="스캔 결과" text="불러오지 못했어요. 잠시 뒤 다시 열어 주세요." back={back} alert />;
  if (!data) return <p className="p-4 text-muted-foreground">불러오는 중…</p>;
  const rec = data.scans.find((r) => r.scan_id === scanId);
  if (!data.greenhouse || !rec) return <Gone title="스캔 결과" text="이 스캔을 찾을 수 없어요." back={data.greenhouse ? back : "/greenhouses"} />;
  const gh = data.greenhouse;

  const n = summarize(rec);
  const prev = data.scans.slice(data.scans.indexOf(rec) + 1).find((r) => !r.undone_at);
  const isRescan = !!prev;
  const diff = compareWithLast(rec, prev);
  const signed = (v: number) => (v > 0 ? `+${v}` : `${v}`);
  const potsNote = countNote(rec.scan);
  const isLatest = data.scans[0] === rec;
  // plants that were here before this photo and still are (0 after "처음부터 다시 등록": those were archived)
  const already = rec.snapshot.filter((p) => data.active.some((a) => a.plant_id === p.plant_id)).length;
  const plantOf = (id: string | null) => data.active.find((p) => p.plant_id === id) ?? data.archived.find((p) => p.plant_id === id);
  const itemOf = (id: string) => rec.scan.items.find((x) => x.item_id === id)!;
  const groups: [string, ItemState[]][] = [
    ["확인 필요", rec.items.filter((x) => x.mark === "needs_check")],
    ["등록됨", rec.items.filter((x) => x.mark === "auto" || x.mark === "confirmed" || x.mark === "edited")],
    ["제외", rec.items.filter((x) => x.mark === "excluded")],
  ];
  const openCheck = (start: string | null) => setCheck((c) => ({ open: true, start, n: c.n + 1 }));
  const openEdit = (id: string) => {
    if (!rec.undone_at && itemOf(id) && rec.items.find((x) => x.item_id === id)?.mark === "needs_check") openCheck(id);
    else if (!rec.undone_at) setEdit((e) => ({ open: true, id, n: e.n + 1 }));
  };

  return (
    <>
      <TopBar title={isRescan ? "재스캔 결과" : "스캔 결과"} back={back} />
      <div className="space-y-4 p-4">
        {rec.undone_at && (
          <p role="status" className="rounded-lg bg-info-soft px-3 py-2 text-info">
            이 스캔은 되돌렸어요. 온실은 스캔 전 상태예요.
          </p>
        )}
        <div ref={photo} className="scroll-mt-16">
          <ShelfPhoto rec={rec} onPick={openEdit} hot={hot} />
        </div>
        {diff && (
          <p className="text-sm tabular-nums text-muted-foreground">
            지난 스캔({new Date(diff.prevAt).toLocaleDateString("ko-KR", { month: "long", day: "numeric" })})
            {diff.plantsDiff === 0 && !diff.leavesDiff
              ? "과 같아요"
              : `보다 식물 ${signed(diff.plantsDiff)}${diff.leavesDiff != null ? ` · 잎 ${signed(diff.leavesDiff)}` : ""}`}
          </p>
        )}
        <p className="font-semibold tabular-nums" aria-live="polite">
          자동 등록 {n.auto} · 확인 필요 {n.needs_check} · 이번에 안 보임 {n.missing}
          {n.confirmed + n.edited > 0 && <span className="font-normal text-muted-foreground"> · 확인함 {n.confirmed + n.edited}</span>}
          {n.excluded > 0 && <span className="font-normal text-muted-foreground"> · 제외 {n.excluded}</span>}
        </p>
        {kept > 0 && !rec.undone_at && (
          <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-warn">
            전에 있던 식물 {kept}개를 보관하지 못했어요. 장소 화면의 목록에서 보관해 주세요.
          </p>
        )}
        {already > 0 && n.needs_check > 0 && !rec.undone_at && (
          <p role="status" className="rounded-lg bg-info-soft px-3 py-2 text-info">
            이 장소에 이미 {already}개 있어요. 새 식물만 확인해 주세요. 확인한 식물만 등록돼요.
          </p>
        )}
        {rec.scan.items.length === 0 && (
          <p role="status" className="rounded-lg bg-info-soft px-3 py-2 text-info">
            {getRepository().mode === "fixture" ? "식물을 찾지 못했어요. 지금 모델은 알로카시아만 찾아요." : "식물을 찾지 못했어요. 식물이 잘 보이게 다시 찍어 주세요."}
          </p>
        )}
        {potsNote && !rec.undone_at && (
          <p role="status" className="rounded-lg bg-warn-soft px-3 py-2 text-warn">
            {potsNote}
          </p>
        )}
        {rec.scan.grid_trusted === false && rec.scan.items.length > 0 && (
          <p role="status" className="rounded-lg bg-warn-soft px-3 py-2 text-warn">
            이번 사진은 선반 끝이 비어 있어 자리를 확신할 수 없어요. 확인 필요 항목에서 자리를 골라 주세요.
          </p>
        )}
        {n.needs_check > 0 && !rec.undone_at && (
          <Button size="lg" className="h-12 w-full text-base" onClick={() => openCheck(null)}>
            확인 필요 {n.needs_check}개 확인하기
          </Button>
        )}

        {groups.map(([title, list]) =>
          list.length ? (
            <section key={title} className="rounded-2xl border bg-card px-4">
              <h2 className="pt-3 text-base font-bold">
                {title} {list.length}
              </h2>
              <ul>
                {list.map((st) => {
                  const it = itemOf(st.item_id);
                  const p = plantOf(st.plant_id);
                  const waiting = st.mark === "needs_check";
                  const unknown = waiting && st.crop == null;
                  const maybeOld = waiting && !unknown && it.match === "ambiguous";
                  const crop = cropShort(st.crop);
                  return (
                    <li key={st.item_id} className="border-b last:border-b-0">
                      <button
                        type="button"
                        className="flex min-h-14 w-full items-start gap-3 py-3 text-left"
                        // D121: a waiting row first shows which box it is; the box (or the button above) opens the check
                        onClick={() => {
                          if (!waiting) return openEdit(st.item_id);
                          setHot(st.item_id);
                          photo.current?.scrollIntoView({ block: "start", behavior: "smooth" });
                        }}
                        disabled={!!rec.undone_at}
                      >
                        <span className="mt-0.5 inline-flex size-7 shrink-0 items-center justify-center rounded-lg bg-muted text-sm font-extrabold">
                          {st.item_id}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block font-semibold">
                            {unknown
                              ? `${st.item_id}번 · 어떤 작물인지 골라 주세요`
                              : maybeOld
                                ? `${st.item_id}번 · ${crop}${endsOpen(crop) ? "로" : "으로"} 보여요`
                                : (p?.name ?? (st.mark === "excluded" ? "식물 아님" : "등록 전"))}
                            {isRescan && st.is_new && st.plant_id && (
                              <span className="ml-1 rounded bg-accent px-1.5 text-[13px] text-accent-foreground">새 식물</span>
                            )}
                          </span>
                          {!unknown && !maybeOld && (
                            <span className="block text-sm text-muted-foreground">
                              {cropLabel(st.crop)}
                              {p?.cultivar_name ? ` · ${p.cultivar_name}` : ""}
                            </span>
                          )}
                          {st.crop == null && it.shape_auto && (
                            <span className="block text-sm text-muted-foreground">
                              3D 모양 · {shapeInfo(it.shape_auto).label_ko} (사진 추정)
                            </span>
                          )}
                          {waiting && !unknown && (
                            <span className="block text-sm text-warn">{maybeOld ? "전에 있던 식물인지 확인해 주세요" : itemReason(data.active, it, st).text}</span>
                          )}
                        </span>
                        {!waiting && <MarkBadge mark={st.mark} />}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null,
        )}

        {rec.missing.length > 0 && (
          <section className="rounded-2xl border bg-card px-4">
            <h2 className="pt-3 text-base font-bold">이번 사진에 안 보임 {rec.missing.length}</h2>
            <ul>
              {rec.missing.map((m) => (
                <MissingRow
                  key={m.plant_id}
                  rec={rec}
                  plant={plantOf(m.plant_id) ?? rec.snapshot.find((p) => p.plant_id === m.plant_id)}
                  choice={m.choice}
                  greenhouses={data.greenhouses.filter((g) => g.id !== gh.id)}
                  disabled={!!rec.undone_at}
                />
              ))}
            </ul>
          </section>
        )}

        {isLatest && !rec.undone_at && (
          <div className="grid gap-2">
            {n.needs_check > 0 && (
              // D124: 끝내기 leaves unchecked plants as "확인 필요"; say so where the owner ends
              <div role="status" className="flex items-center gap-2 rounded-lg bg-warn-soft py-1 pr-1 pl-3 text-warn">
                <span className="flex-1">확인 안 한 식물 {n.needs_check}개가 남아 있어요</span>
                <Button variant="outline" className="h-11 shrink-0 border bg-card text-foreground" onClick={() => openCheck(null)}>
                  지금 확인하기
                </Button>
              </div>
            )}
            <Link href={`${back}/scan/new`} className={buttonVariants({ variant: "outline", size: "lg", className: "h-12 border bg-card text-base" })}>
              같은 장소에 사진 더 추가
            </Link>
            <Button
              size="lg"
              className="h-12 text-base"
              onClick={async () => {
                const n = endVisit(gh.id);
                if (n > 0) await getRepository().updateGreenhouse(gh.id, { photos_per_scan: n }).catch(() => undefined);
                router.push(back);
              }}
            >
              끝내기
            </Button>
          </div>
        )}
        {isLatest && data.canUndoLatest && (
          <div className="rounded-2xl border bg-card p-4">
            {!askUndo ? (
              <Button variant="outline" size="lg" className="h-12 w-full text-base" onClick={() => setAskUndo(true)}>
                이번 스캔 되돌리기
              </Button>
            ) : (
              <div className="space-y-2" role="group" aria-label="되돌리기 확인">
                <p>이 스캔 전 상태로 돌아갈까요? 이 스캔으로 옮기거나 바꾼 것은 스캔 전으로 돌아가요.</p>
                <p className="text-sm text-muted-foreground">{takenBackNote(getRepository().mode)}</p>
                <div className="grid grid-cols-2 gap-2">
                  <Button variant="outline" size="lg" className="h-12 text-base" onClick={() => setAskUndo(false)}>
                    취소
                  </Button>
                  <Button
                    size="lg"
                    className="h-12 bg-destructive text-base text-white"
                    disabled={undo.busy}
                    onClick={async () => {
                      if (await undo.run(() => getRepository().undoScan(rec.scan_id))) setAskUndo(false);
                    }}
                  >
                    되돌리기
                  </Button>
                </div>
              </div>
            )}
            {undo.problem && <p role="alert" className="mt-2 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{undo.problem}</p>}
            <p className="mt-2 text-[13px] text-muted-foreground">다음 스캔 전이나 24시간 안에만 되돌릴 수 있어요.</p>
          </div>
        )}

        <details className="rounded-2xl border bg-card px-4 py-1">
          <summary className="flex min-h-11 cursor-pointer items-center text-sm font-semibold text-muted-foreground">근거 보기</summary>
          <div className="space-y-2 pb-3 text-[13px] text-muted-foreground">
            <p>
              엔진:{" "}
              {Object.entries(rec.scan.engine)
                .map(([k, v]) => `${k} ${v}`)
                .join(" · ")}
            </p>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr>
                    {["#", "전체", "검출", "화분 짝", "칸", "작물", "같은 식물"].map((h) => (
                      <th key={h} className="border-b px-1 py-1 font-semibold whitespace-nowrap">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rec.scan.items.map((it) => (
                    <tr key={it.item_id}>
                      {[it.item_id, it.confidence, ...Object.values(it.confidence_parts)].map((v, i) => (
                        <td key={i} className="border-b px-1 py-1">
                          {typeof v === "number" ? v.toFixed(2) : (v ?? "–")}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>자동 등록 여부는 분석 쪽이 정해서 보내요 (화면에는 기준 숫자가 없어요).{getRepository().mode === "fixture" && " 상자는 시연용으로 손으로 놓았어요."}</p>
          </div>
        </details>

        <Link href={`${back}?tab=plants`} className="flex h-12 items-center justify-center rounded-xl border bg-card font-semibold">
            식물 · 3D 보기
          </Link>
      </div>

      <CheckSheet
        key={`c${check.n}`}
        open={check.open}
        onOpenChange={(open) => setCheck((c) => ({ ...c, open }))}
        plants={data.active}
        rec={rec}
        startId={check.start}
      />
      {edit.id && (
        <EditSheet
          key={`e${edit.n}`}
          open={edit.open}
          onOpenChange={(open) => setEdit((e) => ({ ...e, open }))}
          plants={data.active}
          rec={rec}
          itemId={edit.id}
        />
      )}
    </>
  );
}

/** 로 / 으로: no final consonant, or ㄹ, takes 로. */
function endsOpen(word: string) {
  const c = word.charCodeAt(word.length - 1) - 0xac00;
  return c < 0 || c > 11171 || c % 28 === 0 || c % 28 === 8;
}

function MissingRow({
  rec,
  plant,
  choice,
  greenhouses,
  disabled,
}: {
  rec: ScanRecord;
  plant?: Plant;
  choice: string;
  greenhouses: { id: string; name: string }[];
  disabled: boolean;
}) {
  const [moving, setMoving] = useState(false);
  const [target, setTarget] = useState("");
  const { busy, problem, run } = useBusy();
  if (!plant) return null;
  const r = getRepository();
  const choose = (a: MissingAction) => run(() => r.resolveMissing(rec.scan_id, plant.plant_id, a));
  const done =
    choice === "keep"
      ? "그대로 둠"
      : choice === "gone"
        ? `보관함 (${GONE_REASON}) · 식물 탭의 "보관한 식물" 에서 복원할 수 있어요`
        : choice === "moved"
          ? "옮김으로 표시함"
          : null;
  return (
    <li className="space-y-2 border-b py-3 last:border-b-0">
      <p>
        <b>{plant.name}</b>
      </p>
      {done ? (
        <p role="status" className="text-sm font-semibold text-info">
          {done}
        </p>
      ) : moving ? (
        <div className="space-y-2">
          <select className="h-12 w-full rounded-lg border bg-card px-3" value={target} onChange={(e) => setTarget(e.target.value)} aria-label="옮긴 곳">
            <option value="">아직 안 정함</option>
            {greenhouses.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
          <div className="grid grid-cols-2 gap-2">
            <Button variant="outline" className="h-12" onClick={() => setMoving(false)}>
              취소
            </Button>
            <Button className="h-12" disabled={busy} onClick={() => choose({ kind: "moved", greenhouseId: target || null })}>
              옮겼어요
            </Button>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-3 gap-2">
          <Button variant="outline" className="h-12 px-1" disabled={disabled || busy} onClick={() => choose({ kind: "keep" })}>
            그대로 두기
          </Button>
          <Button variant="outline" className="h-12 px-1" disabled={disabled} onClick={() => setMoving(true)}>
            옮겼어요
          </Button>
          <Button variant="outline" className="h-12 px-1" disabled={disabled || busy} onClick={() => choose({ kind: "gone" })}>
            없어졌어요
          </Button>
          <p className="col-span-3 text-[13px] text-muted-foreground">없어졌어요 = 보관이에요. 지우지 않고 기록·사진도 남아요.</p>
        </div>
      )}
      {problem && <p role="alert" className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{problem}</p>}
    </li>
  );
}
