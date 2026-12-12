import { describe, expect, it } from "vitest";
import type { SupabaseClient } from "@supabase/supabase-js";
import { DATA_FILE } from "./export-data";
import { readBackup, RestoreError, restoreFromZip } from "./restore-data";
import { zipStore } from "./zip";

const enc = new TextEncoder();
const backup = (tables: Record<string, unknown[]>, photos: Record<string, string> = {}) =>
  zipStore(
    [
      { name: DATA_FILE, data: enc.encode(JSON.stringify({ kind: "clever-green-export", version: 1, tables })) },
      ...Object.entries(photos).map(([name, s]) => ({ name, data: enc.encode(s) })),
    ],
    new Date("2026-12-06T01:00:00Z"),
  );

/** rpc answers `answer` (or `error`); uploads to a path in `existing` fail as "already exists", to `broken` fail otherwise. */
function fake(opts: { answer?: unknown; error?: { code: string; message?: string; details?: string }; existing?: string[]; broken?: string[] } = {}) {
  const calls: { rpc: unknown[]; uploads: { path: string; upsert: unknown }[] } = { rpc: [], uploads: [] };
  const client = {
    auth: { getUser: async () => ({ data: { user: { id: "me" } } }) },
    rpc: async (name: string, args: unknown) => {
      calls.rpc.push([name, args]);
      return opts.error ? { data: null, error: opts.error } : { data: opts.answer ?? {}, error: null };
    },
    storage: {
      from: () => ({
        upload: async (path: string, _b: Blob, o: { upsert?: boolean }) => {
          calls.uploads.push({ path, upsert: o.upsert });
          if (opts.existing?.includes(path)) return { error: { message: "The resource already exists" } };
          if (opts.broken?.includes(path)) return { error: { message: "network" } };
          return { error: null };
        },
      }),
    },
  } as unknown as SupabaseClient;
  return { client, calls };
}

describe("restore from a backup zip (D73)", () => {
  it("sends the tables to import_my_data and puts photos into my own folder without overwriting", async () => {
    const plants = [{ id: "p1", name: "알로카시아 1" }];
    const { client, calls } = fake({ answer: { plants: { added: 1, skipped: 0 }, water_logs: { added: 2, skipped: 3 }, place_cleared: 1 }, existing: ["me/gh/b.jpg"], broken: ["me/gh/c.jpg"] });
    const r = await restoreFromZip(client, backup({ plants }, { "photos/gh/a.jpg": "A", "photos/gh/b.jpg": "B", "photos/gh/c.jpg": "C" }));
    expect(calls.rpc).toHaveLength(1);
    const [name, args] = calls.rpc[0] as [string, { p_tables: Record<string, unknown[]> }];
    expect(name).toBe("import_my_data");
    expect(args.p_tables.plants).toEqual(plants);
    expect(args.p_tables.water_logs).toEqual([]); // every exported table is sent, missing ones empty
    expect(calls.uploads.map((u) => u.path)).toEqual(["me/gh/a.jpg", "me/gh/b.jpg", "me/gh/c.jpg"]);
    expect(calls.uploads.every((u) => u.upsert === false)).toBe(true);
    expect(r).toEqual({ added: 3, skipped: 3, placeCleared: 1, photos: { added: 1, skipped: 1, failed: ["photos/gh/c.jpg"] } });
  });

  it("a place name I already use: stops and names it (D129)", async () => {
    const { client, calls } = fake({ error: { code: "23505", message: "place_name_taken", details: "선반 A" } });
    await expect(restoreFromZip(client, backup({ workbenches: [{ id: "x" }] }, { "photos/a.jpg": "A" }))).rejects.toThrow(
      "같은 이름의 장소가 있어요: 선반 A. 이름을 바꾼 뒤 다시 복원해 주세요.",
    );
    expect(calls.uploads).toEqual([]);
  });

  it("another account's file: refused with a clear message and no photo is uploaded", async () => {
    for (const code of ["42501", "23503"]) {
      const { client, calls } = fake({ error: { code } });
      await expect(restoreFromZip(client, backup({ plants: [{ id: "x" }] }, { "photos/a.jpg": "A" }))).rejects.toThrow(/다른 계정/);
      expect(calls.uploads).toHaveLength(0);
    }
  });

  it("refuses files that are not our backup before writing anything", () => {
    expect(() => readBackup(enc.encode("not a zip at all, just text"))).toThrow(RestoreError);
    const other = zipStore([{ name: DATA_FILE, data: enc.encode('{"kind":"something-else","version":1,"tables":{}}') }], new Date());
    expect(() => readBackup(other)).toThrow(RestoreError);
    const compressed = backup({});
    new DataView(compressed.buffer).setUint16(compressed.length - 22 - (46 + DATA_FILE.length) + 10, 8, true); // method 8 = deflate
    expect(() => readBackup(compressed)).toThrow(RestoreError);
    const damaged = backup({ plants: [] });
    damaged[30 + DATA_FILE.length + 5] ^= 0xff; // a byte of the JSON (after the 30-byte header and the name): the CRC no longer matches
    expect(() => readBackup(damaged)).toThrow(RestoreError);
  });

  it("ignores entries that try to leave the photos folder", () => {
    const { photos } = readBackup(backup({}, { "photos/../../x.jpg": "X", "photos/ok.jpg": "O", "other.txt": "T" }));
    expect([...photos.keys()]).toEqual(["photos/ok.jpg"]);
  });
});
