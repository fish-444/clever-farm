// Screenshots of the shelf-scan screens at 390 px, driven through headless Edge's DevTools protocol (no packages).
// Needs `DEMO_OPEN_FIXTURE_ROUTES=1 npm run dev` running. Usage: node scripts/shoot-screens.mjs [baseUrl] [records]
// With "records" it walks the 기록 tab instead (add each kind, edit, delete, reload, keyboard, trash) and shoots rec_*.png.
// Viewport emulation sets 390 x 844 directly (a headless Edge window will not go below 526 px on Windows).
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const BASE = process.argv[2] ?? "http://localhost:3123";
const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "docs", "ui_screens", "web");
const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const PORT = 9333;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

mkdirSync(OUT, { recursive: true });
const edge = spawn(EDGE, [
  "--headless=new",
  `--remote-debugging-port=${PORT}`,
  `--user-data-dir=${mkdtempSync(join(tmpdir(), "edge-shots-"))}`,
  "--use-angle=swiftshader",
  "--enable-unsafe-swiftshader",
  "--no-first-run",
  "about:blank",
]);

process.on("exit", () => edge.kill()); // also on failure
let page;
for (let i = 0; i < 50 && !page; i++) {
  await sleep(200);
  try {
    page = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find((t) => t.type === "page");
  } catch {}
}
if (!page) throw new Error("Edge did not start");

const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r, { once: true }));
let seq = 0;
const pending = new Map();
ws.addEventListener("message", (e) => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) {
    pending.get(m.id)(m);
    pending.delete(m.id);
  }
});
const cdp = (method, params = {}) =>
  new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, (m) => (m.error ? reject(new Error(`${method}: ${m.error.message}`)) : resolve(m.result)));
    ws.send(JSON.stringify({ id, method, params }));
  });
const js = async (expr) => (await cdp("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result.value;
async function waitFor(expr, ms = 60000) {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(250)) {
    // Edge sometimes turns the page hidden mid-run; a hidden page runs no animation frames, so a closed sheet never leaves.
    if ((await js("document.visibilityState")) !== "visible") await cdp("Page.bringToFront");
    if (await js(expr)) return;
  }
  throw new Error(`timeout: ${expr}`);
}
const hasText = (t) => `document.body && document.body.innerText.includes(${JSON.stringify(t)})`;
async function go(path, text) {
  await cdp("Page.navigate", { url: BASE + path });
  await waitFor(hasText(text));
  await sleep(600);
}
async function click(text) {
  // Polls: a button can be disabled for a moment while the previous action is saved.
  await waitFor(`(() => {
    const scope = document.querySelector('[role=dialog]') ?? document;
    const el = [...scope.querySelectorAll('button,a,label')].find((e) => e.offsetParent !== null && !e.disabled && e.innerText.trim().startsWith(${JSON.stringify(text)}));
    if (!el) return false; el.click(); return true; })()`, 10000);
  await sleep(700);
}
async function shot(name, full = false) {
  let clip;
  if (full) {
    const { cssContentSize: s } = await cdp("Page.getLayoutMetrics");
    clip = { x: 0, y: 0, width: 390, height: Math.ceil(s.height), scale: 1 };
  }
  const { data } = await cdp("Page.captureScreenshot", { format: "png", captureBeyondViewport: full, ...(clip ? { clip } : {}) });
  writeFileSync(join(OUT, `${name}.png`), Buffer.from(data, "base64"));
  console.log("shot", name);
}

await cdp("Page.enable");
await cdp("Runtime.enable");
await cdp("Emulation.setFocusEmulationEnabled", { enabled: true });
// Hide the development-only floating buttons (Next.js badge, "데모 초기화") so they do not sit in the middle of long shots.
await cdp("Page.addScriptToEvaluateOnNewDocument", {
  source: `addEventListener("DOMContentLoaded", () => { const s = document.createElement("style"); s.textContent = "nextjs-portal,[data-dev-only]{display:none!important}"; document.head.appendChild(s); });`,
});
await cdp("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });

if (process.argv[3] === "records") {
  const check = (ok, what) => {
    if (!ok) throw new Error(`FAILED: ${what}`);
    console.log("ok:", what);
  };
  const dialogGone = "!document.querySelector('[role=dialog]')";
  const fill = (sel, value) =>
    js(`(() => { const el = document.querySelector('[role=dialog] ${sel}');
      const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, ${JSON.stringify(value)});
      el.dispatchEvent(new Event('input', { bubbles: true })); return true; })()`);
  const key = async (k, code = 0) => {
    await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: k, code: k, windowsVirtualKeyCode: code, ...(k === "Enter" ? { text: String.fromCharCode(13) } : {}) });
    await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: k, code: k, windowsVirtualKeyCode: code });
    await sleep(250);
  };
  const openAdd = async () => {
    await js("document.querySelector('button.fixed').click(); true");
    await waitFor("!!document.querySelector('[role=dialog]')", 5000);
    await sleep(500);
  };
  const add = async (kind, chips, memo, extra) => {
    await openAdd();
    await click(kind);
    for (const c of chips) await click(c);
    if (extra) await extra();
    await fill("textarea", memo);
    await click("저장");
    await waitFor(dialogGone, 15000);
    await waitFor(hasText(memo));
    console.log("ok: added", kind);
  };
  const dueDays = () => js("[...document.querySelectorAll('[role=gridcell] button, button[role=gridcell]')].filter((b) => (b.getAttribute('aria-label') ?? '').includes('물 줄 예정')).map((b) => b.getAttribute('aria-label')).join(' | ')");

  // Empty state: a greenhouse with plants and no records yet (the demo list emptied by hand).
  await go("/greenhouses/gh-a?tab=rec", "달력");
  await js("localStorage.clear(); localStorage.setItem('clever-green-demo-records-v1', '[]'); true");
  await go("/greenhouses/gh-a?tab=rec", "아직 기록이 없어요");
  await shot("rec_08_empty_state", true);
  await js("localStorage.clear(); true");
  await go("/greenhouses/gh-a?tab=rec", "물 줄 예정");
  await shot("rec_01_calendar_marks");

  // Add each kind on today.
  await add("물주기", ["알로카시아 1", "알로카시아 2"], "저면관수 10분");
  const dueAfterWater = await dueDays();
  await add("비료", ["알로카시아 1"], "액비 희석", async () => {
    await fill("input[type=number]", "5");
  });
  await add("분갈이", ["알로카시아 2"], "화분 한 치수 크게");
  await add("기타 관리", ["알로카시아 2"], "마른 잎 정리");
  await add("코멘트", ["온실 전체"], "환기 30분 했어요");
  await add("사진", ["알로카시아 1"], "새 잎이 나왔어요", async () => {
    const { root } = await cdp("DOM.getDocument");
    const { nodeIds } = await cdp("DOM.querySelectorAll", { nodeId: root.nodeId, selector: "[role=dialog] input[type=file]" });
    await cdp("DOM.setFileInputFiles", { nodeId: nodeIds[1], files: [join(OUT, "..", "..", "..", "web", "public", "demo", "photos", "shelf_example.jpg")] });
    await waitFor("!!document.querySelector('[role=dialog] img[alt=\"고른 사진\"]')", 5000);
  });
  await shot("rec_02_day_list", true);

  // Future date is refused and the text typed stays.
  await openAdd();
  await click("알로카시아 2");
  await fill("textarea", "내일 줄 물");
  await fill("input[type=date]", "2999-01-01");
  await click("저장");
  await waitFor("!!document.querySelector('[role=dialog] [role=alert]')", 5000);
  check((await js("document.querySelector('[role=dialog] textarea').value")) === "내일 줄 물", "future date refused, typed text kept: " + (await js("document.querySelector('[role=dialog] [role=alert]').innerText")));
  await key("Escape", 27);
  await waitFor(dialogGone, 5000);

  // Focus: the sheet takes it, Escape gives it back to the button that opened it.
  await js("document.querySelector('button.fixed').focus(); true");
  await key("Enter", 13);
  await waitFor("!!document.querySelector('[role=dialog]')", 5000);
  await sleep(500);
  await shot("rec_04_add_sheet");
  check(await js("document.querySelector('[role=dialog]').contains(document.activeElement)"), "focus is inside the open sheet");
  for (let i = 0; i < 40; i++) await key("Tab", 9);
  check(await js("document.querySelector('[role=dialog]').contains(document.activeElement)"), "focus stays inside the sheet after 40 Tabs");
  await key("Escape", 27);
  await waitFor(dialogGone, 5000);
  await sleep(400);
  check(await js("document.activeElement === document.querySelector('button.fixed')"), "focus returns to the + 기록 button");

  // Edit one.
  const openRow = (text) => js(`[...document.querySelectorAll('button')].find((b) => (b.getAttribute('aria-label') ?? '').includes('기록 고치기') && b.innerText.includes(${JSON.stringify(text)})).click(); true`);
  await openRow("액비 희석");
  await waitFor("!!document.querySelector('[role=dialog]')", 5000);
  await sleep(500);
  await shot("rec_05_edit_sheet");
  await fill("textarea", "액비 2000배 희석");
  await click("알로카시아 2"); // now two plants on one record
  await sleep(300);
  await click("저장");
  await waitFor(dialogGone, 15000);
  await waitFor(hasText("액비 2000배 희석"));
  check(!(await js(hasText("액비 희석\n"))), "edit changed the record in place");

  // Delete one (the watering): confirm once, and the due mark moves back.
  await openRow("저면관수 10분");
  await waitFor("!!document.querySelector('[role=dialog]')", 5000);
  await click("지우기");
  await shot("rec_06_delete_confirm");
  await js(`[...document.querySelectorAll('[aria-label="지우기 확인"] button')].find((b) => b.innerText.trim() === '지우기').click(); true`);
  await waitFor(dialogGone, 15000);
  await sleep(600);
  check(!(await js(hasText("저면관수 10분"))), "deleted record is gone");
  const dueAfterDelete = await dueDays();
  check(dueAfterWater !== dueAfterDelete, `due marks changed after deleting the watering: [${dueAfterWater}] -> [${dueAfterDelete}]`);

  // Reload: same state.
  const dayText = () => js("document.querySelector('section[aria-label$=\"기록\"]')?.innerText ?? ''");
  const before = await dayText();
  await go("/greenhouses/gh-a?tab=rec", "액비 2000배 희석");
  check(before !== "" && before === (await dayText()), "reload shows the same day list");

  // Keyboard on the calendar: arrows move the day, Enter selects it.
  await js("document.querySelector('[role=grid] [tabindex=\"0\"]').focus(); true");
  await key("ArrowLeft", 37);
  await key("ArrowLeft", 37);
  await key("Enter", 13);
  await sleep(400);
  const focusedDay = await js("(document.activeElement.getAttribute('aria-label') ?? '').split(',')[0]");
  const twoDaysAgo = await js("(() => { const d = new Date(); d.setDate(d.getDate() - 2); return `${d.getMonth() + 1}월 ${d.getDate()}일`; })()");
  check(focusedDay.startsWith(twoDaysAgo) && (await dayText()).startsWith(focusedDay), `arrow keys + Enter: two days back, ${focusedDay} selected`);
  check((await dayText()) !== before, "Enter selected another day (day list changed)");

  // Timeline, filter by plant, all-greenhouse view.
  await click("목록");
  await waitFor(hasText("액비 2000배 희석"));
  await shot("rec_03_timeline", true);
  await go("/greenhouses/gh-a?tab=rec", "달력");
  check(await js("!document.querySelector('[role=grid]')"), "view choice (목록) is remembered after reload");
  await click("달력");
  await go("/greenhouses/gh-a?tab=rec&plant=p2", "달력");
  await sleep(600);
  await shot("rec_07_filter_plant", true);
  check(await js("!!document.querySelector('[aria-label=\"켜진 거르기\"]')"), "opened from a plant: filter chip is shown");
  await go("/records", "전체 기록");
  await sleep(600);
  await shot("rec_09_all_greenhouses", true);

  // Trash (D70): the deleted watering is there; restore puts it back on its day and the due marks follow.
  await go("/records/trash", "저면관수 10분");
  await shot("rec_10_trash", true);
  await click("복원");
  await waitFor(hasText("복원했어요"));
  check(await js(hasText("휴지통이 비어 있어요")), "restored record left the trash");
  await go("/greenhouses/gh-a?tab=rec", "저면관수 10분");
  check((await dueDays()) === dueAfterWater, `due marks are back after restore: [${await dueDays()}]`);

  ws.close();
  edge.kill();
  console.log("records walk-through done ->", OUT);
  process.exit(0);
}

// Fresh demo state.
await go("/greenhouses/gh-c", "식물장 사진 한 장으로");
await js("localStorage.clear(); true");
await go("/greenhouses/gh-c", "식물장 사진 한 장으로");
await shot("01_empty_greenhouse");
await go("/greenhouses/gh-a", "알로카시아 2");
await shot("02_greenhouse_plants_before");

// Scan 1
await go("/greenhouses/gh-a/scan/new", "찍는 법");
await shot("s1_01_photo");
await click("예시 사진으로");
await shot("s1_02_analyzing");
await waitFor(hasText("확인 필요 3개 확인하기"));
await sleep(800);
await shot("s1_03_result", true);
await go("/greenhouses/gh-a?tab=3d", "확인 필요 표시");
await sleep(5000);
await shot("s1_08_3d_before_check");
await go("/greenhouses/gh-a/scan/scan-001", "확인 필요 3개 확인하기");
await click("확인 필요 3개 확인하기");
await shot("s1_04_check_sheet_ambiguous");
await click("맞아요");
await click("작물 고르기");
await shot("s1_04_check_sheet_crop");
await click("관엽 (알로카시아)");
await shot("s1_04_check_sheet_pot_only");
await click("식물 아님");
await waitFor("!document.querySelector('[role=dialog]')");
await shot("s1_03_result_after_check", true);
await js(`[...document.querySelectorAll('li button')].find((b) => b.innerText.includes('알로카시아 3')).click(); true`);
await sleep(700);
await shot("s1_05_edit_sheet");
await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
await waitFor("!document.querySelector('[role=dialog]')", 5000);
console.log("Esc closes the edit sheet: ok");
await go("/greenhouses/gh-a?tab=plants", "보관한 식물");
await shot("s1_09_plants_tab", true);
await go("/greenhouses/gh-a?tab=scan", "스캔");
await shot("s1_07_scan_history");

// Scan 2: first try fails (server not reachable), retry gives the re-scan
await go("/greenhouses/gh-a/scan/new?demo=fail", "찍는 법");
await click("예시 사진으로");
await waitFor(hasText("분석 서버에 연결할 수 없어요"));
await shot("s2_02_failed");
await click("분석 다시 시도");
await waitFor(hasText("재스캔 결과"));
await sleep(800);
await shot("s2_06_rescan_result", true);
await click("확인 필요");
await shot("s2_04_check_sheet_slot");
await click("칸 바꾸기");
await shot("s2_04_check_sheet_place_grid", true);
await js("document.querySelector('[role=dialog] button[aria-label=\"닫기\"], [role=dialog] [data-slot=sheet-close]').click(); true");
await waitFor("!document.querySelector('[role=dialog]')", 5000);
await click("없어졌어요");
await shot("s2_06_rescan_missing_archived", true);
await go("/greenhouses/gh-a?tab=3d", "확인 필요 표시");
await sleep(5000);
await shot("s2_08_3d");
await go("/greenhouses/gh-a?tab=plants", "보관한 식물");
await shot("s2_09_plants_tab_archived", true);
await go("/greenhouses/gh-a?tab=scan", "되돌리기");
await shot("s2_07_scan_history");
await go("/greenhouses/gh-a/scan/scan-002", "이번 스캔 되돌리기");
await click("이번 스캔 되돌리기");
await shot("s2_10_undo_confirm", true);
await js(`[...document.querySelectorAll('[aria-label="되돌리기 확인"] button')].find((b) => b.innerText.trim() === '되돌리기').click(); true`);
await waitFor(hasText("이 스캔은 되돌렸어요"));
await shot("s2_11_undone", true);

ws.close();
edge.kill();
console.log("done ->", OUT);
