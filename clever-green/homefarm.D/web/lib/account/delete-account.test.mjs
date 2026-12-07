// Run from web/:  node --test lib/account/
import assert from "node:assert/strict";
import { test } from "node:test";
import { deleteAccount, REMOVE_BATCH } from "./delete-account.ts";

const USER = "11111111-1111-1111-1111-111111111111";
const OTHER = "22222222-2222-2222-2222-222222222222";

function fakeDeps(overrides = {}) {
  const calls = [];
  const deps = {
    getKakaoId: async () => "123456789",
    listPhotoPaths: async () => [`${USER}/w/2026-12/a.jpg`, `${USER}/w/2026-12/b.jpg`],
    listStoredPaths: async () => [`${USER}/w/2026-12/b.jpg`, `${USER}/w/2026-12/orphan.jpg`],
    unlinkKakao: async (id) => void calls.push(["unlink", id]),
    removeFiles: async (paths) => void calls.push(["remove", paths]),
    deleteUser: async (id) => void calls.push(["deleteUser", id]),
    ...overrides,
  };
  return { deps, calls };
}

test("happy path: unlink, then files, then user, in that order", async () => {
  const { deps, calls } = fakeDeps();
  const result = await deleteAccount(deps, USER);
  assert.deepEqual(result, { ok: true, filesRemoved: 3, kakaoUnlinked: true });
  assert.deepEqual(
    calls.map((c) => c[0]),
    ["unlink", "remove", "deleteUser"],
  );
  assert.deepEqual(calls[0], ["unlink", "123456789"]);
  assert.deepEqual(calls[2], ["deleteUser", USER]);
});

test("table paths and stored paths are merged without duplicates", async () => {
  const { deps, calls } = fakeDeps();
  await deleteAccount(deps, USER);
  assert.deepEqual(calls[1][1].sort(), [`${USER}/w/2026-12/a.jpg`, `${USER}/w/2026-12/b.jpg`, `${USER}/w/2026-12/orphan.jpg`]);
});

test("a path outside the user's folder is never removed", async () => {
  const { deps, calls } = fakeDeps({ listPhotoPaths: async () => [`${OTHER}/w/2026-12/x.jpg`, `${USER}/w/2026-12/a.jpg`, "../etc"] });
  await deleteAccount(deps, USER);
  const removed = calls.filter((c) => c[0] === "remove").flatMap((c) => c[1]);
  assert.ok(removed.every((p) => p.startsWith(`${USER}/`)));
  assert.ok(!removed.includes(`${OTHER}/w/2026-12/x.jpg`));
});

test("no Kakao identity: unlink is skipped, the rest still runs", async () => {
  const { deps, calls } = fakeDeps({ getKakaoId: async () => null });
  const result = await deleteAccount(deps, USER);
  assert.equal(result.ok, true);
  assert.equal(result.kakaoUnlinked, false);
  assert.deepEqual(
    calls.map((c) => c[0]),
    ["remove", "deleteUser"],
  );
});

test("no files: remove is not called", async () => {
  const { deps, calls } = fakeDeps({ listPhotoPaths: async () => [], listStoredPaths: async () => [] });
  const result = await deleteAccount(deps, USER);
  assert.deepEqual(result, { ok: true, filesRemoved: 0, kakaoUnlinked: true });
  assert.deepEqual(
    calls.map((c) => c[0]),
    ["unlink", "deleteUser"],
  );
});

test("more files than one batch are removed in batches", async () => {
  const many = Array.from({ length: REMOVE_BATCH * 2 + 5 }, (_, i) => `${USER}/w/2026-12/${i}.jpg`);
  const { deps, calls } = fakeDeps({ listPhotoPaths: async () => many, listStoredPaths: async () => [] });
  const result = await deleteAccount(deps, USER);
  assert.equal(result.filesRemoved, many.length);
  assert.deepEqual(
    calls.filter((c) => c[0] === "remove").map((c) => c[1].length),
    [REMOVE_BATCH, REMOVE_BATCH, 5],
  );
});

test("reading fails: nothing is changed", async () => {
  const { deps, calls } = fakeDeps({
    listStoredPaths: async () => {
      throw new Error("storage down");
    },
  });
  assert.deepEqual(await deleteAccount(deps, USER), { ok: false, step: "read" });
  assert.deepEqual(calls, []);
});

test("Kakao unlink fails: files and user are untouched", async () => {
  const { deps, calls } = fakeDeps({
    unlinkKakao: async () => {
      throw new Error("kakao 500");
    },
  });
  assert.deepEqual(await deleteAccount(deps, USER), { ok: false, step: "unlink_kakao" });
  assert.deepEqual(calls, []);
});

test("file removal fails: the user is not deleted, so the deletion can be retried", async () => {
  const { deps, calls } = fakeDeps({
    removeFiles: async () => {
      throw new Error("storage 500");
    },
  });
  assert.deepEqual(await deleteAccount(deps, USER), { ok: false, step: "delete_files" });
  assert.ok(!calls.some((c) => c[0] === "deleteUser"));
});

test("user deletion fails: reported as its own step", async () => {
  const { deps } = fakeDeps({
    deleteUser: async () => {
      throw new Error("auth 500");
    },
  });
  assert.deepEqual(await deleteAccount(deps, USER), { ok: false, step: "delete_user" });
});
