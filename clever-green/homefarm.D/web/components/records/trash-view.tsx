"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { recordText } from "@/lib/records/calendar";
import { dateLabel } from "@/lib/records/dates";
import { RecordError } from "@/lib/records/memory";
import { getRecordsRepository } from "@/lib/records/repository";
import { KIND_LABEL, type TrashEntry } from "@/lib/records/types";
import { useRecordsContext, useRecordsVersion } from "./use-records";

const keyOf = (e: TrashEntry) => (e.kind === "plant" ? `p-${e.id}` : `r-${e.record.id}`);
const when = (iso: string) => new Date(iso).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" });

/** 휴지통 (D70): deleted records, and plants a scan made that were taken back. Restore, or delete for good. */
export function TrashView() {
  const ctx = useRecordsContext(null);
  const version = useRecordsVersion();
  const [got, setGot] = useState<{ list?: TrashEntry[]; error: boolean }>({ error: false });
  const [ask, setAsk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getRecordsRepository()
      .listTrash()
      .then(
        (list) => live && setGot({ list, error: false }),
        () => live && setGot({ error: true }),
      );
    return () => {
      live = false;
    };
  }, [version]);

  async function run(work: () => Promise<string | null | void>, done: string) {
    setBusy(true);
    setNote(null);
    try {
      setNote((await work()) || done);
      setAsk(null);
    } catch (e) {
      setNote(e instanceof RecordError ? e.message : "처리하지 못했어요. 잠시 뒤 다시 해 주세요");
    } finally {
      setBusy(false);
    }
  }

  const plantName = (id: string) => ctx.data?.plants.find((p) => p.plant_id === id)?.name ?? "식물";
  const ghName = (id: string | null) => ctx.data?.greenhouses.find((g) => g.id === id)?.name ?? "온실";

  if (got.error) return <p role="alert" className="p-4">휴지통을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.</p>;
  if (!got.list) return <p className="p-4 text-muted-foreground">불러오는 중…</p>;

  return (
    <div className="space-y-3 p-4">
      <p className="text-sm text-muted-foreground">
        지운 기록·사진과, 되돌린 스캔이나 &quot;식물 아님&quot; 으로 빠진 식물이 여기 있어요. 복원하면 원래 날짜·식물·온실로 돌아가요. 저절로 비워지지 않아요.
      </p>
      {note && (
        <p role="status" className="rounded-lg bg-info-soft px-3 py-2 text-info">
          {note}
        </p>
      )}
      {got.list.length === 0 ? (
        <p className="rounded-2xl border bg-card p-6 text-center text-muted-foreground">휴지통이 비어 있어요.</p>
      ) : (
        <ul className="space-y-2">
          {got.list.map((e) => {
            const key = keyOf(e);
            const title =
              e.kind === "plant"
                ? `식물 · ${e.name}`
                : `${KIND_LABEL[e.record.kind]} · ${dateLabel(e.record.date)} · ${e.record.plant_ids.length ? e.record.plant_ids.map(plantName).join(", ") : "온실 전체"}`;
            const detail =
              e.kind === "plant"
                ? `${ghName(e.greenhouse_id)} · 함께 온 기록 ${e.records}개`
                : [ghName(e.record.greenhouse_id), recordText(e.record)].filter(Boolean).join(" · ");
            return (
              <li key={key} className="space-y-2 rounded-2xl border bg-card p-3">
                <div>
                  <b className="block text-base">{title}</b>
                  <span className="block text-sm text-muted-foreground">{detail}</span>
                  <span className="block text-[13px] text-muted-foreground">지운 때 {when(e.deleted_at)}</span>
                </div>
                {ask === key ? (
                  <div role="group" aria-label="완전히 지우기 확인" className="space-y-2">
                    <p className="font-semibold">
                      완전히 지울까요? {e.kind === "plant" ? "이 식물과 함께 온 기록·사진 파일까지" : e.record.kind === "photo" ? "사진 파일까지" : "이 기록이"} 지워지고 되돌릴 수 없어요.
                    </p>
                    <div className="grid grid-cols-2 gap-2">
                      <Button variant="outline" className="h-11" disabled={busy} onClick={() => setAsk(null)}>
                        취소
                      </Button>
                      <Button variant="destructive" className="h-11" disabled={busy} onClick={() => run(() => getRecordsRepository().purge(e), "완전히 지웠어요.")}>
                        완전히 지우기
                      </Button>
                    </div>
                  </div>
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    <Button className="h-11" disabled={busy} onClick={() => run(() => getRecordsRepository().restore(e), "복원했어요.")}>
                      복원
                    </Button>
                    <Button variant="outline" className="h-11" disabled={busy} onClick={() => setAsk(key)}>
                      완전히 지우기
                    </Button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
