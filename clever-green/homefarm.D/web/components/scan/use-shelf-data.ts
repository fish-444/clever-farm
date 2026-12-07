"use client";

import { useEffect, useState } from "react";
import type { Greenhouse, Plant, ScanRecord } from "@/lib/scan/contract";
import { getRepository } from "@/lib/scan/repository";

export interface ShelfData {
  greenhouse: Greenhouse | null;
  greenhouses: Greenhouse[];
  active: Plant[];
  archived: Plant[];
  scans: ScanRecord[]; // newest first
  canUndoLatest: boolean;
}

/** Everything the greenhouse screens show, reloaded after every repository change. */
export function useShelfData(greenhouseId: string): { data?: ShelfData; error: boolean } {
  const [version, setVersion] = useState(0);
  const [got, setGot] = useState<{ key: string; data?: ShelfData; error: boolean } | null>(null);

  useEffect(() => getRepository().subscribe(() => setVersion((v) => v + 1)), []);

  useEffect(() => {
    let live = true;
    const r = getRepository();
    (async () => {
      const [greenhouse, greenhouses, plants, scans] = await Promise.all([
        r.getGreenhouse(greenhouseId),
        r.listGreenhouses(),
        r.listPlants(greenhouseId),
        r.listScans(greenhouseId),
      ]);
      const canUndoLatest = scans[0] ? await r.canUndo(scans[0].scan_id) : false;
      return { greenhouse, greenhouses, ...plants, scans, canUndoLatest };
    })().then(
      (data) => live && setGot({ key: `${greenhouseId}:${version}`, data, error: false }),
      () => live && setGot({ key: `${greenhouseId}:${version}`, error: true }),
    );
    return () => {
      live = false;
    };
  }, [greenhouseId, version]);

  // Keep showing the previous data of the same greenhouse while a reload runs.
  if (!got || !got.key.startsWith(`${greenhouseId}:`)) return { error: false };
  return { data: got.data, error: got.error };
}
