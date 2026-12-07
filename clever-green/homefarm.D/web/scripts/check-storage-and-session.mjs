// Live check against the DEVELOPMENT Supabase project with two throw-away email users (A and B):
//   1. Storage API: a user can only upload, read, sign, overwrite and delete inside their own folder.
//   2. Session: the Next.js proxy accepts a real session cookie, refreshes an expired one, rejects garbage.
//
// Run from web/ with the dev server on http://localhost:3000:
//   TEST_PASSWORD=... node scripts/check-storage-and-session.mjs
// The test users are created and removed in SQL by the operator (see supabase/README.md). Nothing secret is printed.
import { readFileSync } from "node:fs";
import { createClient } from "@supabase/supabase-js";
import { createServerClient, combineChunks, createChunks, stringFromBase64URL, stringToBase64URL } from "@supabase/ssr";

const env = Object.fromEntries(
  readFileSync(new URL("../.env.local", import.meta.url), "utf8")
    .split(/\r?\n/)
    .filter((l) => l.includes("=") && !l.startsWith("#"))
    .map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]),
);
const URL_ = env.NEXT_PUBLIC_SUPABASE_URL;
const KEY = env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
const PASSWORD = process.env.TEST_PASSWORD;
const APP = process.env.APP_URL ?? "http://localhost:3000";
const EMAIL_A = "rls-test-a@clever-green.invalid";
const EMAIL_B = "rls-test-b@clever-green.invalid";
if (!URL_ || !KEY || !PASSWORD) {
  console.error("Missing NEXT_PUBLIC_SUPABASE_URL / NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY (.env.local) or TEST_PASSWORD (env).");
  process.exit(2);
}

let failed = 0;
function check(name, ok, detail = "") {
  if (!ok) failed += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`);
}

async function signIn(email) {
  const client = createClient(URL_, KEY, { auth: { persistSession: false, autoRefreshToken: false } });
  const { data, error } = await client.auth.signInWithPassword({ email, password: PASSWORD });
  if (error) throw new Error(`sign-in failed for ${email}: ${error.message}`);
  return { client, userId: data.user.id };
}

// Smallest valid JPEG header is enough for Storage; the content is never decoded.
const JPEG = new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 16, 0x4a, 0x46, 0x49, 0x46, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 0xff, 0xd9])], {
  type: "image/jpeg",
});

async function storageChecks() {
  const a = await signIn(EMAIL_A);
  const b = await signIn(EMAIL_B);
  const anon = createClient(URL_, KEY, { auth: { persistSession: false } });
  const bucketA = a.client.storage.from("photos");
  const bucketB = b.client.storage.from("photos");
  const pathA = `${a.userId}/check/2026-12/own.jpg`;

  const up = await bucketA.upload(pathA, JPEG, { contentType: "image/jpeg" });
  check("S01 A uploads into own folder", !up.error, up.error?.message);

  const upForeign = await bucketA.upload(`${b.userId}/check/2026-12/evil.jpg`, JPEG, { contentType: "image/jpeg" });
  check("S02 A cannot upload into B's folder", !!upForeign.error);

  const upText = await bucketA.upload(`${a.userId}/check/2026-12/note.txt`, new Blob(["x"], { type: "text/plain" }), {
    contentType: "text/plain",
  });
  check("S03 non-image file type is refused", !!upText.error);

  const dlOwn = await bucketA.download(pathA);
  check("S04 A downloads own file", !dlOwn.error && dlOwn.data.size === JPEG.size, dlOwn.error?.message);

  const dlB = await bucketB.download(pathA);
  check("S05 B cannot download A's file", !!dlB.error);

  const listB = await bucketB.list(`${a.userId}/check/2026-12`);
  check("S06 B lists 0 files in A's folder", !listB.error && listB.data.length === 0, `${listB.data?.length}`);

  const signB = await bucketB.createSignedUrl(pathA, 60);
  check("S07 B cannot create a signed URL for A's file", !!signB.error);

  const overwriteB = await bucketB.upload(pathA, JPEG, { contentType: "image/jpeg", upsert: true });
  check("S08 B cannot overwrite A's file", !!overwriteB.error);

  const removeB = await bucketB.remove([pathA]);
  const stillThere = await bucketA.download(pathA);
  check("S09 B's delete of A's file removes nothing", (removeB.data?.length ?? 0) === 0 && !stillThere.error);

  const dlAnon = await anon.storage.from("photos").download(pathA);
  check("S10 signed-out client cannot download", !!dlAnon.error);

  const publicUrl = bucketA.getPublicUrl(pathA).data.publicUrl;
  const publicRes = await fetch(publicUrl);
  check("S11 bucket is private (public URL does not serve the file)", !publicRes.ok, `http ${publicRes.status}`);

  const signA = await bucketA.createSignedUrl(pathA, 60);
  const signedRes = signA.error ? null : await fetch(signA.data.signedUrl);
  check("S12 A's signed URL serves the file", !!signedRes && signedRes.ok, signA.error?.message);

  const removeA = await bucketA.remove([pathA]);
  const listAfter = await bucketA.list(`${a.userId}/check/2026-12`);
  check(
    "S13 A deletes own file through the Storage API (gone from the listing at once)",
    !removeA.error && removeA.data.length === 1 && !listAfter.error && listAfter.data.length === 0,
    `error ${removeA.error?.message ?? "none"}, removed ${removeA.data?.length}, listed after ${listAfter.data?.length}`,
  );

  // A download right after the delete can still be answered for a moment; measure how long.
  const started = Date.now();
  let goneAfterMs = null;
  while (Date.now() - started < 180000) {
    const again = await bucketA.download(pathA);
    if (again.error) {
      goneAfterMs = Date.now() - started;
      break;
    }
    await new Promise((r) => setTimeout(r, 5000));
  }
  check("S14 deleted file stops being served to its owner within 180 s", goneAfterMs !== null, goneAfterMs === null ? "still served after 180 s" : `${goneAfterMs} ms`);

  await a.client.auth.signOut();
  await b.client.auth.signOut();
}

async function sessionChecks() {
  const jar = new Map();
  const server = createServerClient(URL_, KEY, {
    cookies: {
      getAll: () => [...jar].map(([name, value]) => ({ name, value })),
      setAll: (list) => list.forEach(({ name, value }) => (value ? jar.set(name, value) : jar.delete(name))),
    },
  });
  const { error } = await server.auth.signInWithPassword({ email: EMAIL_A, password: PASSWORD });
  if (error) throw new Error(`cookie sign-in failed: ${error.message}`);
  const cookieHeader = () => [...jar].map(([n, v]) => `${n}=${v}`).join("; ");
  const cookieName = [...jar.keys()][0].replace(/\.\d+$/, "");

  const signedOut = await fetch(`${APP}/`, { redirect: "manual" });
  check("P01 no cookie -> redirect to /login", signedOut.status === 307 && (signedOut.headers.get("location") ?? "").endsWith("/login"));

  const ok = await fetch(`${APP}/`, { redirect: "manual", headers: { cookie: cookieHeader() } });
  const html = ok.status === 200 ? await ok.text() : "";
  check("P02 real session cookie -> home page with the user's nickname", ok.status === 200 && html.includes("test A"), `http ${ok.status}`);

  const loginWhileIn = await fetch(`${APP}/login`, { redirect: "manual", headers: { cookie: cookieHeader() } });
  check("P03 signed-in visit to /login -> redirect to /", loginWhileIn.status === 307);

  // Make the stored session look expired: the proxy must refresh it with the refresh token and set new cookies.
  const raw = await combineChunks(cookieName, (name) => jar.get(name));
  const session = JSON.parse(stringFromBase64URL(raw.replace(/^base64-/, "")));
  const oldAccessToken = session.access_token;
  session.expires_at = Math.floor(Date.now() / 1000) - 60;
  session.expires_in = 0;
  const expired = createChunks(cookieName, "base64-" + stringToBase64URL(JSON.stringify(session)));
  const expiredHeader = expired.map(({ name, value }) => `${name}=${value}`).join("; ");
  const refreshed = await fetch(`${APP}/`, { redirect: "manual", headers: { cookie: expiredHeader } });
  const setCookies = refreshed.headers.getSetCookie().filter((c) => c.startsWith(cookieName));
  let newToken = null;
  if (setCookies.length > 0) {
    const fresh = new Map(setCookies.map((c) => c.split(";")[0]).map((c) => [c.slice(0, c.indexOf("=")), c.slice(c.indexOf("=") + 1)]));
    const combined = await combineChunks(cookieName, (name) => fresh.get(name));
    newToken = combined ? JSON.parse(stringFromBase64URL(decodeURIComponent(combined).replace(/^base64-/, ""))).access_token : null;
  }
  check(
    "P04 expired session cookie -> page still opens and the proxy sets a refreshed session cookie",
    refreshed.status === 200 && !!newToken && newToken !== oldAccessToken,
    `http ${refreshed.status}, set-cookie ${setCookies.length}`,
  );

  const garbage = await fetch(`${APP}/`, { redirect: "manual", headers: { cookie: `${cookieName}=base64-${stringToBase64URL('{"access_token":"x"}')}` } });
  check("P05 forged cookie -> redirect to /login", garbage.status === 307);

  const accountOut = await fetch(`${APP}/account`, { redirect: "manual" });
  check("P06 signed-out visit to /account -> redirect to /login", accountOut.status === 307);

  // Wrong confirmation word: nothing is deleted (safe to run even when the server keys are configured).
  const wrongWord = await fetch(`${APP}/account/delete`, {
    method: "POST",
    redirect: "manual",
    headers: { cookie: cookieHeader(), origin: APP, "content-type": "application/x-www-form-urlencoded" },
    body: "confirm=no",
  });
  check(
    "P07 deletion without the confirmation word is refused",
    wrongWord.status === 303 && (wrongWord.headers.get("location") ?? "").includes("/account?msg=confirm"),
    `http ${wrongWord.status}`,
  );

  const foreignOrigin = await fetch(`${APP}/account/delete`, {
    method: "POST",
    redirect: "manual",
    headers: { cookie: cookieHeader(), origin: "https://evil.example", "content-type": "application/x-www-form-urlencoded" },
    body: "confirm=x",
  });
  check("P08 deletion request from another site is refused", foreignOrigin.status === 403, `http ${foreignOrigin.status}`);

  const stillIn = await fetch(`${APP}/`, { redirect: "manual", headers: { cookie: cookieHeader() } });
  check("P09 the account still exists after the refused requests", stillIn.status === 200);

  await server.auth.signOut();
}

try {
  await storageChecks();
  await sessionChecks();
} catch (e) {
  failed += 1;
  console.log(`UNEXPECTED  ${e.message}`);
}
console.log(failed === 0 ? "ALL PASS" : `${failed} FAILED`);
process.exit(failed === 0 ? 0 : 1);
