"use client";

import { useState } from "react";
import { exportMyZip } from "@/lib/account/export-data";
import { restoreFromZip, RestoreError } from "@/lib/account/restore-data";
import { createClient } from "@/lib/supabase/client";

/** "내 데이터 내려받기": one .zip with the user's own rows (JSON) and photo files (D70, D72). */
export function ExportButton() {
  const [state, setState] = useState<"idle" | "busy" | "done" | "failed">("idle");
  const [photos, setPhotos] = useState<[number, number] | null>(null);

  async function download() {
    setState("busy");
    setPhotos(null);
    try {
      const now = new Date();
      const zip = await exportMyZip(createClient(), now, (done, total) => setPhotos([done, total]));
      const url = URL.createObjectURL(new Blob([zip], { type: "application/zip" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `clever-green-${now.toISOString().slice(0, 10)}.zip`;
      a.click();
      URL.revokeObjectURL(url);
      setState("done");
    } catch {
      setState("failed");
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <button type="button" className="h-11 rounded-lg border px-4 text-sm font-medium" disabled={state === "busy"} onClick={download}>
        {state === "busy" ? (photos ? `사진 모으는 중… ${photos[0]}/${photos[1]}` : "모으는 중…") : "내 데이터 내려받기 (zip)"}
      </button>
      <p role="status" className="text-sm text-muted-foreground">
        {state === "done"
          ? "내려받았어요. 이 기기의 다운로드 폴더를 보세요."
          : state === "failed"
            ? "내려받지 못했어요. 잠시 뒤 다시 해 주세요."
            : "온실·식물·기록·스캔·조작 기록 (JSON) 과 사진 파일이 zip 하나로 내려와요. 사진이 많으면 시간이 걸려요. 이 파일은 아래 '파일에서 되살리기' 로 다시 넣을 수 있어요."}
      </p>
    </div>
  );
}

/** "파일에서 되살리기" (D73): pick a zip from "내 데이터 내려받기", confirm, then add what is missing. */
export function RestoreButton() {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [photos, setPhotos] = useState<[number, number] | null>(null);
  const [note, setNote] = useState<{ text: string; error: boolean } | null>(null);

  async function restore() {
    if (!file) return;
    setBusy(true);
    setNote(null);
    try {
      const r = await restoreFromZip(createClient(), new Uint8Array(await file.arrayBuffer()), (done, total) => setPhotos([done, total]));
      const parts = [`기록 ${r.added}개를 되살렸어요`, `이미 있던 ${r.skipped}개는 그대로 뒀어요`, `사진 ${r.photos.added}장을 올렸어요`];
      if (r.photos.skipped) parts.push(`이미 있던 사진 ${r.photos.skipped}장은 그대로 뒀어요`);
      if (r.placeCleared) parts.push(`자리에 다른 식물이 있던 ${r.placeCleared}개는 자리 없이 돌아왔어요`);
      if (r.photos.failed.length) parts.push(`사진 ${r.photos.failed.length}장은 올리지 못했어요. 다시 하면 그 사진만 더 올려요`);
      setNote({ text: parts.join(". ") + ".", error: false });
      setFile(null);
    } catch (e) {
      setNote({ text: e instanceof RestoreError ? e.message : "되살리지 못했어요. 잠시 뒤 다시 해 주세요.", error: true });
    } finally {
      setBusy(false);
      setPhotos(null);
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <label className="flex h-11 cursor-pointer items-center justify-center rounded-lg border px-4 text-sm font-medium">
        파일에서 되살리기 (zip 고르기)
        <input
          type="file"
          accept=".zip,application/zip"
          className="sr-only"
          disabled={busy}
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setNote(null);
            e.target.value = "";
          }}
        />
      </label>
      {file && (
        <div role="group" aria-label="되살리기 확인" className="space-y-2 rounded-lg border p-3">
          <p className="text-sm">
            <b>{file.name}</b> 에서 지금 계정에 <b>없는 것만 더해요.</b> 이미 있는 온실·식물·기록·사진은 바꾸지 않아요. 휴지통에 있던 것은 휴지통으로 돌아와요. 다른 계정의 파일이면 하나도 되살리지 않아요.
          </p>
          <div className="grid grid-cols-2 gap-2">
            <button type="button" className="h-11 rounded-lg border text-sm" disabled={busy} onClick={() => setFile(null)}>
              취소
            </button>
            <button type="button" className="h-11 rounded-lg bg-primary text-sm font-medium text-primary-foreground" disabled={busy} onClick={restore}>
              {busy ? (photos ? `사진 올리는 중… ${photos[0]}/${photos[1]}` : "되살리는 중…") : "되살리기"}
            </button>
          </div>
        </div>
      )}
      {note && (
        <p role={note.error ? "alert" : "status"} className={note.error ? "text-sm text-destructive" : "text-sm text-muted-foreground"}>
          {note.text}
        </p>
      )}
    </div>
  );
}
