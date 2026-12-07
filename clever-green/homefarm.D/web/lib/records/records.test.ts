import { describe, expect, it } from "vitest";
import { checkInput, dayMarks, daySpokenLabel, filterRecords, fitMarks, groupTimeline, mergePage, monthGrid, moveDay, NO_FILTER, scanSummary, sortDay } from "./calendar";
import { addDays, isDate, weekday } from "./dates";
import { demoSeed, FixtureRecords } from "./fixture-records";
import { RecordError, waterLog } from "./memory";
import type { RecordInput, RecordItem } from "./types";
import { dueFor } from "./watering";

const TODAY = "2026-12-05";
const rec = (over: Partial<RecordItem>): RecordItem => ({
  id: "r", kind: "water", greenhouse_id: "gh-a", plant_ids: ["p1"], date: TODAY, time: null, memo: "", amount: null, unit: null,
  photo: null, created_at: `${TODAY}T00:00:00.000Z`, readonly: false, ...over,
});
const input = (over: Partial<RecordInput>): RecordInput => ({
  kind: "water", greenhouse_id: "gh-a", plant_ids: ["p1"], date: TODAY, time: null, memo: "", amount: null, unit: null, ...over,
});

describe("month grid", () => {
  it("a month starting on each weekday puts day 1 in that column", () => {
    // 2026: Feb starts Sun, Jun Mon, Sep Tue, Apr Wed, Jan Thu, May Fri, Aug Sat
    const months = [2, 6, 9, 4, 1, 5, 8];
    months.forEach((m, column) => {
      const weeks = monthGrid(2026, m);
      expect(weeks[0].indexOf(`2026-${String(m).padStart(2, "0")}-01`), `month ${m}`).toBe(column);
      expect(weeks.every((w) => w.length === 7)).toBe(true);
      const days = weeks.flat().filter(Boolean) as string[];
      expect(days.every((d, i) => i === 0 || d === addDays(days[i - 1], 1))).toBe(true);
      days.forEach((d) => expect(weeks.find((w) => w.includes(d))!.indexOf(d)).toBe(weekday(d)));
    });
  });

  it("February has 29 days in a leap year and 28 otherwise", () => {
    const count = (y: number) => monthGrid(y, 2).flat().filter(Boolean).length;
    expect([count(2028), count(2026), count(2100), count(2000)]).toEqual([29, 28, 28, 29]);
    expect(monthGrid(2026, 2)).toHaveLength(4); // Sunday start, 28 days: exactly four weeks
    expect(isDate("2028-02-29") && !isDate("2026-02-29") && !isDate("2026-13-01")).toBe(true);
  });
});

describe("day marks", () => {
  const records = [
    rec({ id: "a", kind: "water" }), rec({ id: "b", kind: "water" }), rec({ id: "c", kind: "repot" }), rec({ id: "d", kind: "care" }),
    rec({ id: "e", kind: "scan", readonly: true }), rec({ id: "f", kind: "analysis", readonly: true }), rec({ id: "g", kind: "comment", date: "2026-12-04" }),
  ];

  it("one mark per kind present, in a fixed order, with counts", () => {
    const days = dayMarks(records);
    expect(days.get(TODAY)).toEqual({ marks: ["water", "care", "auto"], counts: { water: 2, care: 2, auto: 2 } });
    expect(days.get("2026-12-04")!.marks).toEqual(["comment"]);
    expect(days.has("2026-12-03")).toBe(false);
  });

  it("more marks than fit become +n", () => {
    expect(fitMarks(["a", "b", "c"], 3)).toEqual({ shown: ["a", "b", "c"], more: 0 });
    expect(fitMarks(["a", "b", "c", "d", "e"], 3)).toEqual({ shown: ["a", "b"], more: 3 });
  });

  it("the spoken label has the date and what the day holds", () => {
    expect(daySpokenLabel(TODAY, TODAY, dayMarks(records).get(TODAY), 1)).toBe(
      "12월 5일 (토), 오늘, 물주기 2, 분갈이·기타 관리 2, 스캔·분석 2, 물 줄 예정 1",
    );
    expect(daySpokenLabel("2026-12-03", TODAY, undefined, 0)).toBe("12월 3일 (목), 기록 없음");
  });
});

describe("filters", () => {
  const records = [
    rec({ id: "a", kind: "water", plant_ids: ["p1", "p2"] }), rec({ id: "b", kind: "fertilizer", plant_ids: ["p2"] }),
    rec({ id: "c", kind: "comment", plant_ids: [] }), rec({ id: "d", kind: "water", plant_ids: ["p3"], greenhouse_id: "gh-b" }),
  ];
  const ids = (f: Partial<typeof NO_FILTER>) => filterRecords(records, { ...NO_FILTER, ...f }).map((r) => r.id);

  it("by plant: records naming one of the plants (greenhouse-wide records are left out)", () => {
    expect(ids({ plantIds: ["p2"] })).toEqual(["a", "b"]);
    expect(ids({ plantIds: ["p1", "p3"] })).toEqual(["a", "d"]);
  });
  it("by kind", () => expect(ids({ marks: ["water"] })).toEqual(["a", "d"]));
  it("by plant and kind together", () => expect(ids({ plantIds: ["p2"], marks: ["fertilizer"] })).toEqual(["b"]));
  it("by greenhouse, and no filter keeps everything", () => {
    expect(ids({ greenhouseIds: ["gh-b"] })).toEqual(["d"]);
    expect(ids({})).toEqual(["a", "b", "c", "d"]);
  });
});

describe("order", () => {
  const records = [
    rec({ id: "late", time: "19:00" }), rec({ id: "none2", created_at: "2026-12-05T03:00:00.000Z" }), rec({ id: "early", time: "08:30" }),
    rec({ id: "none1", created_at: "2026-12-05T01:00:00.000Z" }), rec({ id: "old", date: "2026-11-30" }), rec({ id: "older", date: "2025-12-31" }),
  ];
  it("a day list is in time order, records without a time last", () => {
    expect(sortDay(records.slice(0, 4)).map((r) => r.id)).toEqual(["early", "late", "none1", "none2"]);
  });
  it("the timeline is grouped by date, newest first", () => {
    const groups = groupTimeline(records);
    expect(groups.map((g) => g.date)).toEqual([TODAY, "2026-11-30", "2025-12-31"]);
    expect(groups[0].items.map((r) => r.id)).toEqual(["none2", "none1", "late", "early"]);
  });
  it("a page from several sources stops at the last complete day", () => {
    const full = { full: true, items: [rec({ id: "w1", date: "2026-12-05" }), rec({ id: "w2", date: "2026-12-03" })] };
    const rest = { full: false, items: [rec({ id: "c1", date: "2026-12-04" }), rec({ id: "c2", date: "2026-12-01" })] };
    const page = mergePage([full, rest]);
    expect(page.items.map((r) => r.id).sort()).toEqual(["c1", "w1"]); // 12-03 may have more water rows: next page
    expect(page.nextBefore).toBe("2026-12-04");
    expect(mergePage([rest])).toEqual({ items: rest.items, nextBefore: null });
  });
});

describe("keyboard and checks", () => {
  it("arrow keys move the day, also across months and years", () => {
    expect(moveDay("2026-12-01", "ArrowLeft")).toBe("2026-11-30");
    expect(moveDay("2026-12-31", "ArrowRight")).toBe("2027-01-01");
    expect(moveDay("2026-12-05", "ArrowUp")).toBe("2026-11-28");
    expect(moveDay("2026-12-05", "ArrowDown")).toBe("2026-12-12");
    expect(moveDay("2026-12-05", "Enter")).toBeNull();
  });
  it("a future date is refused, today is fine", () => {
    expect(checkInput(input({ date: "2026-12-06" }), TODAY, true)).toBe("앞으로 올 날짜에는 기록할 수 없어요");
    expect(checkInput(input({}), TODAY, true)).toBeNull();
  });
  it("each kind needs what it is about", () => {
    expect(checkInput(input({ plant_ids: [] }), TODAY, true)).toBe("물 준 식물을 골라 주세요");
    expect(checkInput(input({ kind: "comment", plant_ids: [] }), TODAY, true)).toBe("코멘트 내용을 써 주세요");
    expect(checkInput(input({ kind: "comment", plant_ids: [], memo: "온실 전체 메모" }), TODAY, true)).toBeNull();
    expect(checkInput(input({ kind: "photo" }), TODAY, true)).toBe("사진을 골라 주세요");
    expect(checkInput(input({ kind: "photo" }), TODAY, false)).toBeNull(); // editing keeps the stored photo
    expect(checkInput(input({ kind: "fertilizer", amount: 0 }), TODAY, true)).toBe("양은 0보다 큰 숫자로 써 주세요");
    expect(checkInput(input({ date: "2026-02-30" }), TODAY, true)).toBe("날짜를 골라 주세요");
  });
  it("a scan row says how many were registered and how many need a check", () => {
    const items = [{ mark: "auto" }, { mark: "auto" }, { mark: "needs_check" }, { mark: "confirmed" }, { mark: "excluded" }];
    expect(scanSummary(items, false)).toBe("스캔: 자동 등록 2 · 확인 필요 1 · 확인함 1");
    expect(scanSummary([], true)).toBe("스캔: 자동 등록 0 · 확인 필요 0 (되돌린 스캔)");
  });
});

describe("FixtureRecords: add, edit, delete", () => {
  function setup() {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v), removeItem: (k: string) => void store.delete(k) } as Storage;
    const scan = { scan_id: "s1", greenhouse_id: "gh-a", applied_at: new Date(2026, 11, 3, 10, 5).toISOString(), items: [{ mark: "auto" }, { mark: "needs_check" }], undone_at: null };
    const make = () => new FixtureRecords(storage, async () => [scan], () => new Date(2026, 11, 5, 12, 0), async () => "data:image/jpeg;base64,xx");
    return { repo: make(), make };
  }
  const all = (repo: FixtureRecords) => repo.listRange({ greenhouseId: null }, "2000-01-01", "2100-01-01");
  const find = async (repo: FixtureRecords, f: (r: RecordItem) => boolean) => (await all(repo)).find(f)!;

  it("starts from the seed plus the automatic scan row", async () => {
    const { repo } = setup();
    const list = await all(repo);
    expect(list).toHaveLength(demoSeed(TODAY).length + 1);
    expect(list.find((r) => r.kind === "scan")).toMatchObject({ date: "2026-12-03", time: "10:05", readonly: true, href: "/greenhouses/gh-a/scan/s1", memo: "스캔: 자동 등록 1 · 확인 필요 1" });
    expect(await repo.listRange({ greenhouseId: "gh-c" }, "2000-01-01", "2100-01-01")).toEqual([]);
  });

  it("add: one record for several plants; it survives a reload", async () => {
    const { repo, make } = setup();
    let calls = 0;
    repo.subscribe(() => calls++);
    await repo.save(input({ kind: "fertilizer", plant_ids: ["p1", "p2"], memo: " 액비 ", amount: 3, unit: "ml", date: "2026-12-02", time: "07:10" }));
    expect(calls).toBe(1);
    const added = await find(make(), (r) => r.kind === "fertilizer" && r.date === "2026-12-02");
    expect(added).toMatchObject({ plant_ids: ["p1", "p2"], memo: "액비", amount: 3, unit: "ml", time: "07:10", readonly: false });
    expect((await all(repo)).filter((r) => r.date === "2026-12-02")).toHaveLength(1);
  });

  it("edit changes that one record only, whatever number of plants it covers", async () => {
    const { repo } = setup();
    const before = await all(repo);
    const target = before.find((r) => r.id === "demo-r4")!; // water, p1 + p2
    await repo.save(input({ plant_ids: ["p2"], date: "2026-11-30", memo: "저녁에" }), target);
    const after = await all(repo);
    expect(after).toHaveLength(before.length);
    expect(after.find((r) => r.id === "demo-r4")).toMatchObject({ plant_ids: ["p2"], date: "2026-11-30", memo: "저녁에", created_at: target.created_at });
    expect(after.filter((r) => r.id !== "demo-r4")).toEqual(before.filter((r) => r.id !== "demo-r4"));
  });

  it("delete removes that record only", async () => {
    const { repo } = setup();
    const before = await all(repo);
    await repo.remove(before.find((r) => r.id === "demo-r5")!);
    expect((await all(repo)).map((r) => r.id).sort()).toEqual(before.map((r) => r.id).filter((id) => id !== "demo-r5").sort());
  });

  it("one watering per plant per day: a second record that day takes the plant over", async () => {
    const { repo } = setup();
    await repo.save(input({ plant_ids: ["p1"], date: "2026-12-01" })); // seed r4 has p1 + p2 on 12-01
    const day = (await all(repo)).filter((r) => r.kind === "water" && r.date === "2026-12-01");
    expect(day.map((r) => r.plant_ids).sort()).toEqual([["p1"], ["p2"]]);
    expect(waterLog(await all(repo), "p1")).toEqual(["2026-11-23", "2026-12-01"]);
  });

  it("deleting or editing a watering record changes the due date", async () => {
    const { repo } = setup();
    const due = async () => {
      const log = waterLog(await all(repo), "p1");
      return dueFor({ crop: "alocasia", water_log: log, last_watered: log.at(-1) ?? null }, TODAY, ["alocasia"]).next_water;
    };
    expect(await due()).toBe("2026-12-09"); // watered 12-01, December interval 8 days
    await repo.save(input({ plant_ids: ["p1", "p2"], date: "2026-12-03" }), await find(repo, (r) => r.id === "demo-r4"));
    expect(await due()).toBe("2026-12-11");
    await repo.remove(await find(repo, (r) => r.id === "demo-r4"));
    expect(await due()).toBe("2026-12-01"); // back to the watering of 11-23
    await repo.remove(await find(repo, (r) => r.id === "demo-r2"));
    expect(await due()).toBeNull(); // never watered: no due date
  });

  it("a future date is refused and nothing is saved", async () => {
    const { repo } = setup();
    const before = await all(repo);
    await expect(repo.save(input({ date: "2026-12-06" }))).rejects.toBeInstanceOf(RecordError);
    expect(await all(repo)).toEqual(before);
  });

  it("automatic rows cannot be edited or deleted", async () => {
    const { repo } = setup();
    const scan = await find(repo, (r) => r.kind === "scan");
    await expect(repo.remove(scan)).rejects.toThrow("자동으로 생긴 기록은 여기서 지울 수 없어요");
    await expect(repo.save(input({ kind: "comment", memo: "x" }), scan)).rejects.toThrow("자동으로 생긴 기록은 여기서 고칠 수 없어요");
    expect(await find(repo, (r) => r.kind === "scan")).toEqual(scan);
  });

  it("a photo record keeps its picture; editing does not replace it", async () => {
    const { repo } = setup();
    await repo.save(input({ kind: "photo", plant_ids: ["p1"], file: new Blob(["x"]) }));
    const photo = await find(repo, (r) => r.kind === "photo");
    expect(photo.photo).toBe("data:image/jpeg;base64,xx");
    await repo.save(input({ kind: "photo", plant_ids: [], memo: "새 잎" }), photo);
    expect(await find(repo, (r) => r.kind === "photo")).toMatchObject({ photo: photo.photo, plant_ids: [], memo: "새 잎" });
  });

  it("the timeline pages by whole days, newest first", async () => {
    const { repo } = setup();
    const first = await repo.listPage({ greenhouseId: "gh-a" }, "2026-12-06", 2);
    expect(new Set(first.items.map((r) => r.date))).toEqual(new Set(["2026-12-03"]));
    expect(first.nextBefore).toBe("2026-12-03");
    const second = await repo.listPage({ greenhouseId: "gh-a" }, first.nextBefore!, 100);
    expect(second.nextBefore).toBeNull();
    expect(first.items.length + second.items.length).toBe(demoSeed(TODAY).length + 1);
  });
});

describe("trash (D70) and the latest watering however old", () => {
  function setup() {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v), removeItem: (k: string) => void store.delete(k) } as Storage;
    const make = () => new FixtureRecords(storage, async () => [], () => new Date(2026, 11, 5, 12, 0));
    return { repo: make(), make };
  }
  const all = (repo: FixtureRecords) => repo.listRange({ greenhouseId: null }, "2000-01-01", "2100-01-01");
  const byId = async (repo: FixtureRecords, id: string) => (await all(repo)).find((r) => r.id === id);

  it("delete -> in the trash, out of the lists -> restore brings it back with its plants and day", async () => {
    const { repo, make } = setup();
    const r4 = (await byId(repo, "demo-r4"))!;
    await repo.remove(r4);
    expect(await byId(repo, "demo-r4")).toBeUndefined();
    const trash = await make().listTrash(); // survives a reload
    expect(trash).toHaveLength(1);
    expect(trash[0]).toMatchObject({ kind: "record", record: { id: "demo-r4", plant_ids: ["p1", "p2"], date: "2026-12-01" } });
    await repo.restore(trash[0]);
    expect(await byId(repo, "demo-r4")).toMatchObject({ plant_ids: ["p1", "p2"], date: "2026-12-01", deleted_at: null });
    expect(await repo.listTrash()).toEqual([]);
  });

  it("restore after a newer watering of the same plant and day does not make a second one", async () => {
    const { repo } = setup();
    await repo.remove((await byId(repo, "demo-r4"))!); // p1 + p2 on 12-01
    await repo.save(input({ plant_ids: ["p1"], date: "2026-12-01", memo: "new" })); // p1 that day again
    await repo.restore((await repo.listTrash())[0]);
    const day = (await all(repo)).filter((r) => r.kind === "water" && r.date === "2026-12-01");
    expect(day.map((r) => `${r.memo}:${r.plant_ids}`).sort()).toEqual([":p2", "new:p1"]);
  });

  it("final delete removes it for good; only trashed records can go", async () => {
    const { repo } = setup();
    await repo.remove((await byId(repo, "demo-r5"))!);
    await repo.purge((await repo.listTrash())[0]);
    expect(await repo.listTrash()).toEqual([]);
    expect(await byId(repo, "demo-r5")).toBeUndefined();
  });

  it("latest watering per plant: older than 31 days, several plants, none; edit, delete and restore change it", async () => {
    const { repo } = setup();
    expect(await repo.lastWaterings()).toEqual({ p1: "2026-12-01", p2: "2026-12-01" });
    await repo.save(input({ plant_ids: ["p3"], date: "2026-09-01" })); // 95 days ago
    await repo.save(input({ plant_ids: ["p2"], date: "2026-11-10" }), (await byId(repo, "demo-r4"))!); // edit: p2 only, earlier
    expect(await repo.lastWaterings()).toEqual({ p1: "2026-11-23", p2: "2026-11-23", p3: "2026-09-01" });
    expect((await repo.lastWaterings()).p4).toBeUndefined(); // never watered: no date
    await repo.remove((await byId(repo, "demo-r2"))!); // 11-23, p1 + p2
    expect(await repo.lastWaterings()).toEqual({ p2: "2026-11-10", p3: "2026-09-01" });
    await repo.restore((await repo.listTrash())[0]);
    expect((await repo.lastWaterings()).p1).toBe("2026-11-23");
  });

  it("a watering older than the month on screen still gives a due date (overdue, D67 limit gone)", () => {
    const r = dueFor({ crop: "alocasia", water_log: ["2026-09-01"], last_watered: "2026-09-01" }, TODAY, ["alocasia"]);
    expect(r.next_water! < TODAY && r.overdue).toBe(true);
  });
});
