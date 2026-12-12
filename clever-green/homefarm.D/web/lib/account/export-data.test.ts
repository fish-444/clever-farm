import { describe, expect, it } from "vitest";
import type { SupabaseClient } from "@supabase/supabase-js";
import { buildExport, DATA_FILE, exportMyData, exportMyZip, readAll } from "./export-data";
import { crc32, unzipStore, zipStore } from "./zip";

const unzip = (zip: Uint8Array) => Object.fromEntries(unzipStore(zip));

/** A client that serves `rows` per table in pages, the way the API does (range is inclusive). */
function fake(rows: Record<string, unknown[]>, files: Record<string, string | null> = {}) {
  const asked: string[] = [];
  const client = {
    auth: { getUser: async () => ({ data: { user: { id: "u1" } } }) },
    storage: {
      from: () => ({
        // one flat folder is enough here; sub-folders are covered by account deletion's use of the same lister
        list: async (prefix: string) => ({
          data: Object.keys(files).filter((k) => k.startsWith(prefix + "/")).map((k) => ({ id: k, name: k.slice(prefix.length + 1) })),
          error: null,
        }),
        download: async (path: string) =>
          files[path] == null ? { data: null, error: new Error("gone") } : { data: new Blob([files[path]!]), error: null },
      }),
    },
    from: (table: string) => ({
      select: () => ({
        order: () => ({
          range: async (a: number, b: number) => {
            asked.push(`${table}:${a}-${b}`);
            return { data: (rows[table] ?? []).slice(a, b + 1), error: null };
          },
        }),
        then: (ok: (v: unknown) => unknown) => ok({ data: rows[table] ?? [], error: null }), // profiles: one row, no paging
      }),
    }),
  } as unknown as SupabaseClient;
  return { client, asked };
}

describe("export", () => {
  it("reads past the 1000-row page limit", async () => {
    const { client, asked } = fake({ water_logs: Array.from({ length: 2001 }, (_, i) => ({ id: i })) });
    expect(await readAll(client, "water_logs")).toHaveLength(2001);
    expect(asked).toEqual(["water_logs:0-999", "water_logs:1000-1999", "water_logs:2000-2999"]);
  });

  it("one file with counts, the photo paths and every table; trashed rows keep their mark", async () => {
    const { client } = fake({
      plants: [{ id: "p1", deleted_at: null }, { id: "p2", deleted_at: "2026-12-06T00:00:00Z" }],
      photos: [{ id: "f1", storage_path: "u/gh/2026-12/a.jpg" }],
      profiles: [{ nickname: "농부" }],
    });
    const out = await exportMyData(client, new Date("2026-12-06T01:00:00Z"));
    expect(out.tables.profiles).toEqual([{ nickname: "농부" }]);
    expect(out).toMatchObject({ kind: "clever-green-export", version: 1, exported_at: "2026-12-06T01:00:00.000Z", photo_paths: ["u/gh/2026-12/a.jpg"] });
    expect(out.counts).toMatchObject({ plants: 2, photos: 1, workbenches: 0, corrections: 0 });
    expect(out.tables.plants[1]).toMatchObject({ deleted_at: "2026-12-06T00:00:00Z" });
  });

  it("an empty account still gives a valid file", () => {
    expect(buildExport({}, "t")).toMatchObject({ counts: {}, photo_paths: [], tables: {} });
  });

  it("crc32 matches the standard check value", () => {
    expect(crc32(new TextEncoder().encode("123456789"))).toBe(0xcbf43926);
  });

  it("zip: the JSON and the photo files come back out byte for byte; an unreadable photo is listed, not fatal", async () => {
    const { client } = fake({ photos: [{ id: "f1", storage_path: "u1/a.jpg" }] }, { "u1/a.jpg": "JPEGDATA", "u1/b.jpg": null });
    const zip = await exportMyZip(client, new Date("2026-12-06T01:00:00Z"));
    const files = unzip(zip);
    expect(Object.keys(files)).toEqual([DATA_FILE, "photos/a.jpg"]);
    expect(new TextDecoder().decode(files["photos/a.jpg"])).toBe("JPEGDATA");
    const json = JSON.parse(new TextDecoder().decode(files[DATA_FILE]));
    expect(json).toMatchObject({ photo_files: ["photos/a.jpg"], missing_photos: ["u1/b.jpg"], counts: { photos: 1 } });
  });

  it("zip keeps Korean names", () => {
    expect(Object.keys(unzip(zipStore([{ name: "사진/잎.jpg", data: new Uint8Array([1, 2]) }], new Date())))).toEqual(["사진/잎.jpg"]);
  });
});

