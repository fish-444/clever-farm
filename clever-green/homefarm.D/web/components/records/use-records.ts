"use client";

import { useCallback, useEffect, useState } from "react";
import { getRecordsRepository } from "@/lib/records/repository";
import type { PlantCare, RecordItem, Scope } from "@/lib/records/types";
import { TIMELINE_PAGE } from "@/lib/records/types";
import type { Greenhouse, Plant } from "@/lib/scan/contract";
import { getRepository } from "@/lib/scan/repository";

export interface RecordsContext {
  greenhouses: Greenhouse[];
  /** Active and archived plants of the scope (archived ones still have records). */
  plants: Plant[];
  care: Record<string, PlantCare>;
}

/** Greenhouses, plants and their watering values for one greenhouse, or for all (null). */
export function useRecordsContext(greenhouseId: string | null): { data?: RecordsContext; error: boolean } {
  const [version, setVersion] = useState(0);
  const [got, setGot] = useState<{ data?: RecordsContext; error: boolean }>({ error: false });

  useEffect(() => getRepository().subscribe(() => setVersion((v) => v + 1)), []);

  useEffect(() => {
    let live = true;
    (async () => {
      const scans = getRepository();
      const all = await scans.listGreenhouses();
      const greenhouses = greenhouseId ? all.filter((g) => g.id === greenhouseId) : all;
      const [lists, care] = await Promise.all([Promise.all(greenhouses.map((g) => scans.listPlants(g.id))), getRecordsRepository().plantCare()]);
      return { greenhouses, plants: lists.flatMap((l) => [...l.active, ...l.archived]), care };
    })().then(
      (data) => live && setGot({ data, error: false }),
      () => live && setGot({ error: true }),
    );
    return () => {
      live = false;
    };
  }, [greenhouseId, version]);

  return got;
}

/** Bumps on every change of the records (a save, a delete, a scan). */
export function useRecordsVersion(): number {
  const [version, setVersion] = useState(0);
  useEffect(() => getRecordsRepository().subscribe(() => setVersion((v) => v + 1)), []);
  return version;
}

/** plant id -> latest watering day, however old (D70); read again on every change of the records. */
export function useLastWaterings(version: number): Record<string, string> | undefined {
  const [got, setGot] = useState<Record<string, string>>();
  useEffect(() => {
    let live = true;
    getRecordsRepository()
      .lastWaterings()
      .then(
        (w) => live && setGot(w),
        () => live && setGot({}), // shown as "no watering record": never a made-up date
      );
    return () => {
      live = false;
    };
  }, [version]);
  return got;
}

/** Records with from <= date <= to; the previous list stays on screen while a reload runs. */
export function useRangeRecords(scope: Scope, from: string, to: string, version: number): { records?: RecordItem[]; error: boolean } {
  const [got, setGot] = useState<{ key: string; records?: RecordItem[]; error: boolean } | null>(null);
  const scopeKey = scope.greenhouseId ?? "*";

  useEffect(() => {
    let live = true;
    const key = `${scopeKey}:${from}:${to}`;
    getRecordsRepository()
      .listRange({ greenhouseId: scopeKey === "*" ? null : scopeKey }, from, to)
      .then(
        (records) => live && setGot({ key, records, error: false }),
        () => live && setGot({ key, error: true }),
      );
    return () => {
      live = false;
    };
  }, [scopeKey, from, to, version]);

  if (!got || !got.key.startsWith(`${scopeKey}:`)) return { error: false };
  return { records: got.records, error: got.error };
}

export interface Timeline {
  items: RecordItem[];
  /** null = nothing older. */
  nextBefore: string | null;
  loading: boolean;
  error: boolean;
  loaded: boolean;
}

/** The 목록 view: pages of whole days, newest first. Starts again whenever the records change. */
export function useTimeline(scope: Scope, startBefore: string, version: number): Timeline & { more: () => void } {
  const scopeKey = scope.greenhouseId ?? "*";
  const [state, setState] = useState<Timeline & { key: string }>({ key: "", items: [], nextBefore: startBefore, loading: false, error: false, loaded: false });
  const key = `${scopeKey}:${version}`;

  const load = useCallback(
    (before: string, keep: RecordItem[]) => {
      setState((s) => ({ ...s, key, loading: true, error: false }));
      getRecordsRepository()
        .listPage({ greenhouseId: scopeKey === "*" ? null : scopeKey }, before, TIMELINE_PAGE)
        .then(
          (page) => setState((s) => (s.key === key ? { key, items: [...keep, ...page.items], nextBefore: page.nextBefore, loading: false, error: false, loaded: true } : s)),
          () => setState((s) => (s.key === key ? { ...s, loading: false, error: true, loaded: true } : s)),
        );
    },
    [key, scopeKey],
  );

  // eslint-disable-next-line react-hooks/set-state-in-effect -- (re)start the list when the scope or the data changes
  useEffect(() => load(startBefore, []), [load, startBefore]);

  const more = useCallback(() => {
    if (!state.loading && state.nextBefore && state.key === key) load(state.nextBefore, state.items);
  }, [state, key, load]);

  return { ...state, more };
}

/** Stored photos -> URLs the browser can show (signed for a while; asked again when the set changes). */
export function usePhotoUrls(records: RecordItem[]): Record<string, string> {
  const [urls, setUrls] = useState<Record<string, string>>({});
  const wanted = [...new Set(records.map((r) => r.photo).filter((p): p is string => !!p))].sort().join("\n");

  useEffect(() => {
    let live = true;
    const missing = wanted ? wanted.split("\n") : [];
    if (missing.length === 0) return;
    getRecordsRepository()
      .photoUrls(missing)
      .then(
        (got) => live && setUrls((u) => ({ ...u, ...got })),
        () => undefined, // the row still shows, without its thumbnail
      );
    return () => {
      live = false;
    };
  }, [wanted]);

  return urls;
}
