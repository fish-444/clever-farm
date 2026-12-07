/* homefarm D clickable wireframe (rev 3): hash router + screens. Fake data, no network. */
(function () {
  'use strict';
  const F = window.FAKE;
  const view = document.getElementById('view');
  const titleEl = document.getElementById('title');
  const backBtn = document.getElementById('backBtn');
  const gearBtn = document.getElementById('gearBtn');
  const bottomNav = document.getElementById('bottomNav');
  const UI = { dev: false };   // "개발 표시" switch (S4), memory only
  // Login (D33): fake, remembered for this tab only. Real app asks /auth/me.
  function loadUser() { try { return sessionStorage.getItem('hf_mock_user'); } catch (e) { return null; } }
  function saveUser(n) { try { if (n) sessionStorage.setItem('hf_mock_user', n); else sessionStorage.removeItem('hf_mock_user'); } catch (e) { /* storage blocked: memory only */ } }
  UI.user = loadUser();

  // ---------- helpers ----------
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function gh(id) { return F.greenhouses.find(function (g) { return g.id === id; }); }
  function plant(id) { return F.plants.find(function (p) { return p.id === id; }); }
  function crop(id) { return F.CROPS_CONFIG.crops.find(function (c) { return c.id === id; }); }
  function caseOf(id) { return F.CASES.find(function (c) { return String(c.id) === String(id); }); }
  function casesForPlant(pid) { return F.CASES.filter(function (c) { return c.plant === pid; }); }
  function hasModel(cid) { const c = crop(cid); return !!(c && Object.keys(c.photo_models).length); }
  function plantsIn(gid) { return F.plants.filter(function (p) { return p.gh === gid; }); }
  function md(d) { if (!d) return '—'; const p = d.split('-'); return (+p[1]) + '/' + (+p[2]); }
  function tag(kind) { return kind === 'c' ? '<span class="tag c">C 기반</span>' : kind === 'n' ? '<span class="tag n">새로 만듦</span>' : '<span class="tag l">나중</span>'; }
  function sizeText(g) { return (g.w && g.d) ? ('가로 ' + g.w + ' × 세로 ' + g.d + ' cm') : '크기 미입력'; }
  function basis(inner) { return '<details class="basis-box"><summary>근거 보기</summary><div class="basis">' + inner + '</div></details>'; }
  const KIND = { photo: '사진', comment: '코멘트', water: '물주기', care: '관리' };
  const DEMO = '<span class="demo-tag">시연 결과</span>';

  // fake photo: small drawn square (no real photos)
  function thumb(seed, cls) {
    const hues = [128, 140, 100, 150, 90, 160]; let h = 0; for (let i = 0; i < seed.length; i++) h += seed.charCodeAt(i);
    const hue = hues[h % hues.length];
    return '<svg class="thumb ' + (cls || '') + '" viewBox="0 0 56 56" aria-label="예시 사진" role="img">' +
      '<rect width="56" height="56" rx="10" fill="hsl(' + hue + ',25%,88%)"/>' +
      '<path d="M28 44 C 14 36 14 18 28 12 C 42 18 42 36 28 44 Z" fill="hsl(' + hue + ',35%,42%)"/>' +
      '<path d="M28 44 L28 18" stroke="hsl(' + hue + ',30%,80%)" stroke-width="1.5"/></svg>';
  }
  function photoThumb(src, cls) { return '<img class="thumb ' + (cls || '') + '" src="' + src + '" alt="">'; }

  function parseHash() {
    const raw = (location.hash || '#S0').slice(1);
    const q = raw.indexOf('?');
    const route = q < 0 ? raw : raw.slice(0, q);
    const params = {};
    if (q >= 0) raw.slice(q + 1).split('&').forEach(function (kv) { const p = kv.split('='); if (p[0]) params[p[0]] = decodeURIComponent(p[1] || ''); });
    return { route: route || 'S0', params: params };
  }
  function go(h) { location.hash = h; }

  const TOP = { S0: 1, S1: 1, S2: 1, S3: 1 };
  const PARENT = { 'S1-new': 'S1', 'S1-1': 'S1', 'S1-2': 'S1', 'S1-3': 'S1', 'S2-1': 'S2', 'S2-2': 'S2', 'S2-3': 'S2', 'S3-new': 'S3', S4: 'S0',
    'S1-1-scan-1': 'S1', 'S1-1-scan-2': 'S1', 'S1-1-scan-3': 'S1', 'S1-1-scan-4': 'S1' };

  // ---------- shelf scan demo state (D29) ----------
  const SCAN = { boxes: F.SHELF.boxes.map(function (b) { return Object.assign({}, b); }), extraBox: Object.assign({}, F.SHELF.extra), extra: false, done: {} };
  function scanBoxes() { return SCAN.extra ? SCAN.boxes.concat([SCAN.extraBox]) : SCAN.boxes; }
  function scanCounts() {
    let n = 0, e = 0, x = 0;
    scanBoxes().forEach(function (b) { if (!b.keep) x++; else if (b.link === 'new') n++; else e++; });
    return { n: n, e: e, x: x };
  }
  function applyScan(gid) {
    if (SCAN.done[gid]) return;
    SCAN.done[gid] = true;
    const g = gh(gid); const W = g.w || 60, D = g.d || 40;
    const boxes = scanBoxes(); let kept = 0;
    boxes.forEach(function (b) {
      if (!b.keep) return; kept++;
      const u = (b.x + b.w / 2) / 100, v = (b.y + b.h / 2) / 100;
      const x = Math.round((u - 0.5) * W), z = Math.round((v - 0.5) * D);   // photo top = back of the shelf (as the app does)
      if (b.link === 'new') {
        const id = 'n' + b.n;
        F.plants.push({ id: id, gh: gid, name: b.name, crop: b.crop, x: x, z: z, leaf: b.crop === 'bostonfern' ? 12 : 4, canopy: b.crop === 'bostonfern' ? 18 : 15,
          lastPhoto: F.TODAY, stageOk: true, stage: { shoot: 1, mature: 3, old: 0 }, water: { last: null, next: null }, fromScan: true });
        F.events.push({ date: F.TODAY, gh: gid, plant: id, kind: 'photo', text: '식물장 스캔 사진 (첫 기록)' });
      } else {
        const p = plant(b.link); if (p) { p.x = x; p.z = z; p.lastPhoto = F.TODAY; }
        F.events.push({ date: F.TODAY, gh: gid, plant: b.link, kind: 'photo', text: '식물장 스캔으로 갱신' });
      }
    });
    F.scans.unshift({ id: 'sc_new', gh: gid, date: F.TODAY, found: boxes.length, registered: kept, photo: F.SHELF.photo });
  }

  // ---------- calendar ----------
  const calSel = {};
  function calendar(key, evs, showGh) {
    const year = 2026, month = 11;
    const first = new Date(year, month - 1, 1).getDay();
    const days = new Date(year, month, 0).getDate();
    const latest = evs.map(function (e) { return e.date; }).filter(function (d) { return d <= F.TODAY; }).sort().pop();
    const sel = calSel[key] || latest || F.TODAY;
    let html = '<div class="cal"><div class="cal-head"><button class="icon-btn" aria-label="이전 달" data-noop>&#8249;</button><b>2026년 11월</b><button class="icon-btn" aria-label="다음 달" data-noop>&#8250;</button></div><div class="cal-grid">';
    '일월화수목금토'.split('').forEach(function (d) { html += '<div class="dow">' + d + '</div>'; });
    for (let i = 0; i < first; i++) html += '<button class="out" tabindex="-1"></button>';
    for (let d = 1; d <= days; d++) {
      const ds = '2026-11-' + String(d).padStart(2, '0');
      const kinds = {}; evs.forEach(function (e) { if (e.date === ds) kinds[e.kind] = 1; });
      const dots = Object.keys(kinds).map(function (k) { return '<i class="k-' + k + '"></i>'; }).join('');
      html += '<button data-cal="' + key + '" data-day="' + ds + '" class="' + (ds === F.TODAY ? 'today ' : '') + (ds === sel ? 'sel' : '') + '">' + d + '<span class="dots">' + dots + '</span></button>';
    }
    html += '</div><div class="legend"><span><i class="k-photo"></i>사진</span><span><i class="k-comment"></i>코멘트</span><span><i class="k-water"></i>물주기</span><span><i class="k-care"></i>관리 기록</span></div></div>';
    const list = evs.filter(function (e) { return e.date === sel; });
    html += '<h2>' + md(sel) + ' 기록 <span class="muted">(' + list.length + ')</span></h2>';
    if (!list.length) html += '<p class="muted">이 날 기록이 없습니다.</p>';
    list.forEach(function (e) {
      const p = e.plant ? plant(e.plant) : null; const g = gh(e.gh);
      const isScan = /식물장 스캔/.test(e.text);
      html += '<div class="day-item"><span class="k k-' + e.kind + '"></span><div class="grow">' +
        '<b>' + KIND[e.kind] + (e.type ? ' · ' + esc(e.type) : '') + '</b> <span class="muted">' + (p ? esc(p.name) : '온실 전체') + (showGh && g ? ' · ' + esc(g.name) : '') + '</span>' +
        '<div>' + esc(e.text) + (e.amount ? ' <span class="chip">' + esc(e.amount) + '</span>' : '') + '</div>' +
        (e.kind === 'photo' ? '<div class="thumbs">' + (isScan ? photoThumb(F.SHELF.photo) : thumb((e.plant || 'x') + e.date)) + '</div>' : '') +
        '</div></div>';
    });
    return html;
  }

  // ---------- screens ----------
  const S = {};

  S.S0 = function () {
    const due = F.plants.filter(function (p) { return p.water && p.water.next && p.water.next <= F.TODAY; });
    const recent = F.events.slice().sort(function (a, b) { return a.date < b.date ? 1 : -1; }).slice(0, 3);
    let html = '<div class="home-grid">' +
      '<a class="home-card big" href="#S1"><span class="num">①</span><span class="name">내 온실 관리</span><span class="sub">온실 ' + F.greenhouses.filter(function (g) { return !g.later; }).length + '개 · 식물 ' + F.plants.length + '개</span></a>' +
      '<a class="home-card" href="#S2"><span class="num">②</span><span class="name">식물 분석</span><span class="sub">사진 → 결과·솔루션</span></a>' +
      '<a class="home-card" href="#S3"><span class="num">③</span><span class="name">커뮤니티</span><span class="sub">자랑 · 질문 · 판매</span></a>' +
      '</div>';
    html += '<div class="card" style="margin-top:14px"><h3>오늘 물 줄 식물</h3>' +
      (due.length ? due.map(function (p) {
        return '<div class="row"><a class="go" href="#S1-1?gh=' + p.gh + '&tab=plants">' + thumb(p.id) + '<div class="grow"><b>' + esc(p.name) + '</b><div class="muted">' + esc(gh(p.gh).name) + ' · 예정 ' + md(p.water.next) + '</div></div>' +
          (p.water.profile ? '<span class="chip">잠정 프로필</span>' : '') + '</a></div>';
      }).join('') : '<p class="muted">오늘은 없습니다.</p>') + '</div>';
    html += '<div class="card"><h3>최근 기록</h3>' + recent.map(function (e) {
      const p = e.plant ? plant(e.plant) : null;
      return '<div class="day-item"><span class="k k-' + e.kind + '"></span><div class="grow"><b>' + KIND[e.kind] + (e.type ? ' · ' + esc(e.type) : '') + '</b> <span class="muted">' + md(e.date) + ' · ' + (p ? esc(p.name) : esc(gh(e.gh).name)) + '</span><div>' + esc(e.text) + '</div></div></div>';
    }).join('') + '<a class="btn block" href="#S1-3" style="margin-top:8px">전체 기록 보기</a></div>';
    return { title: '홈팜', html: html };
  };

  S.S1 = function (p) {
    let html = '';
    if (p.deleted) html += '<div class="note ok">"' + esc(p.deleted) + '" 을(를) 삭제했습니다 (삭제 전에 자동 백업).</div>';
    F.greenhouses.forEach(function (g) {
      const n = plantsIn(g.id).length;
      html += '<div class="card gh-card"' + (g.later ? ' style="opacity:.7"' : '') + '>' +
        (g.later ? '<div>' : '<a class="go-block" href="#S1-1?gh=' + g.id + '">') +
        '<h3>' + esc(g.name) + (g.later ? ' <span class="chip">나중</span>' : '') + '</h3>' +
        '<div class="chips"><span class="chip">' + sizeText(g) + '</span><span class="chip">' + esc(g.light) + '</span><span class="chip">식물 ' + n + '</span></div>' +
        (g.memo ? '<div class="muted">' + esc(g.memo) + '</div>' : '') +
        (g.later ? '</div>' : '</a><button class="icon-btn more" data-more="' + g.id + '" aria-label="더보기">&#8943;</button>') +
        '<div class="menu" id="menu-' + g.id + '" hidden><button class="menu-item danger" data-del="' + g.id + '">삭제</button><button class="menu-item" data-close="' + g.id + '">닫기</button></div>' +
        '<div class="sheet" id="del-' + g.id + '" hidden></div>' +
        '</div>';
    });
    html += '<a class="btn block" href="#S1-new" style="margin-bottom:12px">+ 온실 추가</a>';
    html += '<div class="btn-row"><a class="btn" href="#S1-2">자재 관리</a><a class="btn" href="#S1-3">전체 기록 보기</a></div>';
    return { title: '내 온실', html: html, after: function () {
      view.querySelectorAll('[data-more]').forEach(function (b) { b.onclick = function () { const m = document.getElementById('menu-' + b.dataset.more); m.hidden = !m.hidden; }; });
      view.querySelectorAll('[data-close]').forEach(function (b) { b.onclick = function () { document.getElementById('menu-' + b.dataset.close).hidden = true; }; });
      view.querySelectorAll('[data-del]').forEach(function (b) {
        b.onclick = function () {
          const g = gh(b.dataset.del); const n = plantsIn(g.id).length; const box = document.getElementById('del-' + g.id);
          document.getElementById('menu-' + g.id).hidden = true; box.hidden = false;
          box.innerHTML = n
            ? '<div class="note warn"><b>삭제할 수 없습니다.</b> 이 온실에 식물 ' + n + '개가 있습니다. 먼저 다른 온실로 옮기거나 식물을 지우세요.</div><div class="btn-row"><button class="btn" data-cancel>닫기</button><button class="btn" data-noop>식물 옮기기</button></div>'
            : '<p>"' + esc(g.name) + '" 을(를) 삭제할까요? 스캔·화분 위치·조명·보정 기록도 함께 지워집니다. 삭제 전에 자동으로 백업합니다.</p><div class="btn-row"><button class="btn" data-cancel>취소</button><button class="btn danger-fill" data-ok>삭제</button></div>';
          box.querySelector('[data-cancel]').onclick = function () { box.hidden = true; };
          box.querySelectorAll('[data-noop]').forEach(function (x) { x.onclick = function (e) { e.preventDefault(); }; });
          const ok = box.querySelector('[data-ok]');
          if (ok) ok.onclick = function () { F.greenhouses.splice(F.greenhouses.indexOf(g), 1); go('#S1?deleted=' + encodeURIComponent(g.name)); };
        };
      });
      if (p.del) { const b = view.querySelector('[data-more="' + p.del + '"]'); if (b) { b.click(); if (p.try) view.querySelector('[data-del="' + p.del + '"]').click(); } }
    } };
  };

  S['S1-new'] = function () {
    return { title: '온실 추가', html:
      '<p class="muted">필수는 이름뿐입니다. 크기는 비워 둘 수 있어요.</p>' +
      '<label class="field"><span>이름 *</span><input type="text" id="nName" placeholder="예: 거실 선반"></label>' +
      '<div class="inline-2"><label class="field"><span>가로 (cm, 선택)</span><input type="number" id="nW" inputmode="numeric" placeholder="50"></label>' +
      '<label class="field"><span>세로 (cm, 선택)</span><input type="number" id="nD" inputmode="numeric" placeholder="30"></label></div>' +
      '<label class="field"><span>빛</span></label><div class="seg" id="nLight"><button class="chip on" data-v="창가">창가</button><button class="chip" data-v="인공광">인공광</button><button class="chip" data-v="둘 다">둘 다 (창가 + 보조 LED)</button></div>' +
      '<label class="field"><span>기타 메모</span><textarea id="nMemo" placeholder="예: 남향 창, 겨울엔 LED 추가"></textarea></label>' +
      '<p class="muted" id="nPreview">미리보기: —</p>' +
      '<button class="btn primary block" id="nSave">저장</button>',
      after: function () {
        let light = '창가';
        const seg = document.getElementById('nLight');
        function preview() {
          const w = document.getElementById('nW').value, d = document.getElementById('nD').value;
          document.getElementById('nPreview').textContent = '미리보기: ' + ((w && d) ? ('가로 ' + w + ' × 세로 ' + d + ' cm') : '크기 미입력') + ' / ' + light;
        }
        seg.querySelectorAll('button').forEach(function (b) { b.onclick = function () { seg.querySelectorAll('button').forEach(function (x) { x.classList.remove('on'); }); b.classList.add('on'); light = b.dataset.v; preview(); }; });
        ['nW', 'nD'].forEach(function (id) { document.getElementById(id).addEventListener('input', preview); });
        preview();
        document.getElementById('nSave').onclick = function () {
          const name = document.getElementById('nName').value.trim() || '새 온실';
          const w = +document.getElementById('nW').value || null, d = +document.getElementById('nD').value || null;
          const id = 'gh' + Date.now();
          F.greenhouses.splice(F.greenhouses.length - 1, 0, { id: id, name: name, w: w, d: d, light: light, memo: document.getElementById('nMemo').value });
          go('#S1-1?gh=' + id);
        };
      } };
  };

  function plantCard(p) {
    let body = '', why = '';
    const c = crop(p.crop);
    if (p.crop === 'alocasia') {
      body += '<div>잎 <b>' + p.leaf + '</b>장' + (p.stageOk && p.stage ? ' · 새순 ' + p.stage.shoot + ' · 성숙 ' + p.stage.mature + ' · 오래됨 ' + p.stage.old : '') + '</div>';
      if (!p.stageOk) body += '<div class="note warn" style="margin:6px 0">단계: 연결 안 됨 — 단계 구분 없음</div>';
      why = '잎 수·포기: 로컬 v14 잎·포기 검출기 (cv_only) — 같은 기기·같은 장소 사진을 무작위로 나눈 점수<br>단계: Roboflow 7월 모델 (Roboflow 자체 점수만)';
    } else if (p.crop === 'tomato') {
      body += '<div>보이는 꽃 화방 (꽃·봉오리) <b>' + p.truss + '</b> · 처음 보인 날 ' + md(p.trussFirst) + '</div>' +
        '<div>잎 수 ' + p.leafManual + ' <span class="chip">직접 입력</span></div>';
      why = '화방: v4 (Roboflow, 미채점) · 사진 전체 (포기 구분 없음)<br>잎 수·단계·크기: 직접 입력 (토마토 잎 모델 없음)';
    } else {
      body += '<div class="muted">사진 분석 모델 없음 — 기록과 입력값만</div>';
    }
    const w = p.water || {};
    body += '<div style="margin-top:6px">마지막 물 ' + md(w.last) + ' · ' +
      (w.next ? '다음 물주기 <b>' + md(w.next) + '</b> <span class="chip">잠정 프로필</span>' : '다음 예정일 없음') + '</div>';
    if (why) body += basis(why);
    const cs = casesForPlant(p.id);
    return '<div class="card"><div class="row" style="border:0;padding:0">' + (cs.length ? photoThumb(cs[0].photo) : thumb(p.id)) +
      '<div class="grow"><h3>' + esc(p.name) + (p.fromScan ? ' <span class="chip">스캔으로 등록</span>' : '') + '</h3><span class="muted">' + esc(c.label) + ' · 마지막 사진 ' + md(p.lastPhoto) + '</span></div></div>' +
      body +
      (cs.length ? '<a class="btn block" style="margin-top:10px" href="#S2-2?case=' + cs[0].id + '">사진 분석 결과 보기 ' + DEMO + '</a>' : '') +
      '<div class="btn-row"><a class="btn" href="#S1-1?gh=' + p.gh + '&tab=rec&plant=' + p.id + '">달력</a><a class="btn" href="#S2-1?crop=' + p.crop + '&plant=' + p.id + '">분석하기</a></div>' +
      '<a class="btn block" style="margin-top:10px" href="#S3-new?cat=brag&plant=' + p.id + '">자랑하기</a></div>';
  }

  S['S1-1'] = function (p) {
    const g = gh(p.gh) || F.greenhouses[0]; const tab = p.tab || 'rec';
    if (p.after === 'scan') applyScan(g.id);
    const ps = plantsIn(g.id);
    const tabs = [['rec', '기록'], ['plants', '식물'], ['3d', '3D'], ['scan', '스캔 기록']];
    let html = '<div class="chips" style="margin-top:0"><span class="chip">' + sizeText(g) + '</span><span class="chip">' + esc(g.light) + '</span></div>';
    html += '<div class="btn-row" style="margin:6px 0 12px"><a class="btn primary" href="#S1-1-scan-1?gh=' + g.id + '">식물장 스캔</a>' +
      '<a class="btn" href="#S3-new?cat=brag' + (ps[0] ? '&plant=' + (p.plant || ps[0].id) : '') + '">내 식물 자랑</a></div>';
    if (!ps.length) {
      html += '<div class="card empty-cta"><h3>식물장 사진 한 장으로 식물을 한 번에 등록하세요</h3><p class="muted">선반 전체가 한 장에 나오게 찍으면 화분마다 식물을 찾아 등록합니다.</p>' +
        '<a class="btn primary block" href="#S1-1-scan-1?gh=' + g.id + '">식물장 스캔 시작</a><a class="btn block" style="margin-top:8px" data-noop href="#">한 개씩 추가</a></div>';
    }
    html += '<nav class="tabs">' + tabs.map(function (t) { return '<a href="#S1-1?gh=' + g.id + '&tab=' + t[0] + '" class="' + (t[0] === tab ? 'on' : '') + '">' + t[1] + '</a>'; }).join('') + '</nav>';
    let after = null;
    if (tab === 'rec') {
      const pf = p.plant ? plant(p.plant) : null;
      const key = 'gh-' + g.id + (pf ? pf.id : '');
      const evs = F.events.filter(function (e) { return e.gh === g.id && (!pf || e.plant === pf.id); });
      if (pf) html += '<div class="note info">' + esc(pf.name) + ' 기록만 보는 중 · <a href="#S1-1?gh=' + g.id + '&tab=rec">전체 보기</a></div>';
      html += calendar(key, evs);
      html += '<div class="btn-row"><button class="btn" id="addComment">+ 코멘트</button><button class="btn" id="addCare">+ 관리 기록</button></div>';
      html += '<div class="sheet" id="formComment" hidden><label class="field"><span>코멘트</span><textarea id="cText" placeholder="오늘 본 것"></textarea></label><button class="btn primary block" id="cSave">저장</button></div>';
      html += '<div class="sheet" id="formCare" hidden>' +
        '<label class="field"><span>식물</span><select id="lPlant">' + ps.map(function (x) { return '<option value="' + x.id + '"' + (pf && pf.id === x.id ? ' selected' : '') + '>' + esc(x.name) + '</option>'; }).join('') + '</select></label>' +
        '<label class="field"><span>종류</span><select id="lType"><option>비료</option><option>화분갈이</option><option>지지대</option><option>가지치기</option><option>기타</option></select></label>' +
        '<label class="field"><span>날짜</span><input type="date" id="lDate" value="' + F.TODAY + '"></label>' +
        '<label class="field"><span>내용</span><input type="text" id="lText" placeholder="예: 액체비료 반 농도"></label>' +
        '<label class="field"><span>양 (선택)</span><input type="text" id="lAmt" placeholder="예: 5 mL"></label>' +
        '<p class="muted">관리 기록을 써도 자재 재고는 자동으로 줄지 않습니다.</p>' +
        '<button class="btn primary block" id="lSave">저장</button></div>';
      after = function () {
        document.getElementById('addComment').onclick = function () { document.getElementById('formComment').hidden = false; document.getElementById('formCare').hidden = true; };
        document.getElementById('addCare').onclick = function () { document.getElementById('formCare').hidden = false; document.getElementById('formComment').hidden = true; };
        document.getElementById('cSave').onclick = function () {
          F.events.push({ date: calSel[key] || F.TODAY, gh: g.id, plant: pf ? pf.id : null, kind: 'comment', text: document.getElementById('cText').value || '(빈 코멘트)' }); route();
        };
        document.getElementById('lSave').onclick = function () {
          const d = document.getElementById('lDate').value || F.TODAY;
          F.events.push({ date: d, gh: g.id, plant: document.getElementById('lPlant').value, kind: 'care', type: document.getElementById('lType').value,
            text: document.getElementById('lText').value || '(내용 없음)', amount: document.getElementById('lAmt').value });
          calSel[key] = d; route();
        };
      };
    } else if (tab === 'plants') {
      ps.forEach(function (x) { html += plantCard(x); });
    } else if (tab === '3d') {
      html += '<div class="viewer-wrap" id="viewer"></div>' +
        '<div class="viewer-help">한 손가락: 돌리기 · 두 손가락: 확대·이동 · 식물을 누르면 카드</div>';
      after = function () {
        const wrap = document.getElementById('viewer');
        const host = document.createElement('div'); host.style.cssText = 'position:absolute;inset:0'; wrap.appendChild(host);
        const api = window.Viewer3D.mount(host, g, ps, { onPick: function (id) { showCard(id); } });
        const badge = document.createElement('div'); badge.className = 'viewer-badge';
        badge.textContent = (api.defaultSize ? '크기 미입력 — 기본 크기 ' + api.W + '×' + api.D + ' cm' : api.W + '×' + api.D + ' cm') + ' · ' + g.light;
        wrap.appendChild(badge);
        const tools = document.createElement('div'); tools.className = 'viewer-tools';
        tools.innerHTML = '<button id="vReset">처음 시점</button><button id="vLabels">이름표 끄기</button>';
        wrap.appendChild(tools);
        const card = document.createElement('div'); card.className = 'viewer-card'; card.hidden = true; wrap.appendChild(card);
        document.getElementById('vReset').onclick = function () { api.reset(); };
        document.getElementById('vLabels').onclick = function () { const on = api.toggleLabels(); this.textContent = on ? '이름표 끄기' : '이름표 켜기'; };
        function showCard(id) {
          const x = id && plant(id); if (!x) { card.hidden = true; return; }
          const last = F.events.filter(function (e) { return e.plant === x.id; }).sort(function (a, b) { return a.date < b.date ? 1 : -1; })[0];
          card.innerHTML = '<button class="icon-btn x" aria-label="닫기">&#215;</button><b>' + esc(x.name) + '</b><div class="muted">' + esc(crop(x.crop).label) + '</div>' +
            '<div>마지막 사진 ' + md(x.lastPhoto) + (last ? ' · 마지막 기록 ' + md(last.date) + ' ' + KIND[last.kind] : '') + '</div>' +
            '<div class="btn-row"><a class="btn" href="#S1-1?gh=' + g.id + '&tab=rec&plant=' + x.id + '">달력</a><a class="btn" href="#S3-new?cat=brag&plant=' + x.id + '">자랑하기</a></div>';
          card.hidden = false; card.querySelector('.x').onclick = function () { card.hidden = true; };
        }
        if (p.pick) showCard(p.pick);
      };
    } else {
      const list = F.scans.filter(function (s) { return s.gh === g.id; });
      html += '<p class="muted">이 온실의 식물장 스캔 기록입니다. 새 스캔은 위의 "식물장 스캔".</p>';
      if (!list.length) html += '<div class="card muted">아직 스캔이 없습니다.</div>';
      else html += '<div class="card">' + list.map(function (s) {
        return '<div class="row">' + (s.photo ? photoThumb(s.photo) : thumb(s.id)) + '<div class="grow"><b>' + md(s.date) + ' 스캔</b>' + (s.id === 'sc_new' ? ' <span class="chip">방금</span>' : '') +
          '<div class="muted">찾음 ' + s.found + ' · 등록 ' + s.registered + '</div></div></div>';
      }).join('') + '</div>';
    }
    return { title: g.name, html: html, after: after };
  };

  // ----- shelf scan flow (D29) -----
  function scanHead(step, label) {
    return '<div class="steps">' + [1, 2, 3, 4].map(function (i) { return '<span class="' + (i === step ? 'on' : i < step ? 'done' : '') + '">' + i + '</span>'; }).join('') + '<b>' + label + '</b></div>';
  }
  function badgeCls(b) { return !b.keep ? 'off' : b.link !== 'new' ? 'old' : 'new'; }
  function shelfPhoto(withBoxes) {
    let h = '<div class="shelf-photo"><img src="' + F.SHELF.photo + '" alt="식물장 사진 (예시)">';
    if (withBoxes) scanBoxes().forEach(function (b) {
      h += '<div class="sbox ' + badgeCls(b) + (b.manual ? ' manual' : '') + '" style="left:' + b.x + '%;top:' + b.y + '%;width:' + b.w + '%;height:' + b.h + '%"><span>' + b.n + '</span></div>';
    });
    return h + (withBoxes ? '<div class="demo-cap">시연용 표시</div>' : '') + '</div>';
  }

  S['S1-1-scan-1'] = function (p) {
    const g = gh(p.gh) || F.greenhouses[0];
    return { title: '식물장 스캔', html: scanHead(1, '사진') +
      '<p class="muted">' + esc(g.name) + ' 의 식물을 사진 한 장으로 등록합니다.</p>' +
      shelfPhoto(false) +
      '<div class="note info">선반 전체가 한 장에 나오게, 위에서 약간 비스듬히 찍으세요.</div>' +
      '<div class="btn-row"><button class="btn" data-noop>사진 찍기</button><button class="btn" data-noop>앨범에서 고르기</button></div>' +
      '<a class="btn primary block" style="margin-top:12px" href="#S1-1-scan-2?gh=' + g.id + '">이 사진으로 찾기</a>' };
  };

  S['S1-1-scan-2'] = function (p) {
    const g = gh(p.gh) || F.greenhouses[0];
    if (p.added) SCAN.extra = true;
    const existing = plantsIn(g.id).filter(function (x) { return !x.fromScan; });
    const bs = scanBoxes();
    let html = scanHead(2, '찾은 식물') + shelfPhoto(true) +
      basis('알로카시아 포기: 로컬 v14 포기 검출기 (앱의 기존 스캔 흐름)<br>다른 작물: 사진 분석 모델 없음 — 직접 확인<br>상자 위치는 이 시안에서 손으로 놓은 것입니다.');
    html += '<div class="card" style="margin-top:10px">';
    bs.forEach(function (b, i) {
      html += '<div class="scan-row' + (b.keep ? '' : ' off') + '"><label class="chk"><input type="checkbox" data-keep="' + i + '"' + (b.keep ? ' checked' : '') + ' aria-label="' + b.n + '번 등록"><span class="num-badge ' + badgeCls(b) + '">' + b.n + '</span></label>' +
        '<div class="grow">' +
        (b.keep ? '' : '<div class="muted"><b>식물 아님</b> — 등록하지 않음</div>') +
        '<div class="stack"><input type="text" data-name="' + i + '" value="' + esc(b.name) + '" aria-label="이름"><select data-crop="' + i + '" aria-label="작물">' + F.CROPS_CONFIG.crops.map(function (c) { return '<option value="' + c.id + '"' + (c.id === b.crop ? ' selected' : '') + '>' + esc(c.label) + '</option>'; }).join('') + '</select>' +
        '<select data-link="' + i + '" aria-label="새 식물 또는 기존 식물"><option value="new"' + (b.link === 'new' ? ' selected' : '') + '>새 식물</option>' +
        existing.map(function (x) { return '<option value="' + x.id + '"' + (b.link === x.id ? ' selected' : '') + '>기존 식물과 연결: ' + esc(x.name) + '</option>'; }).join('') + '</select></div>' +
        '<div class="chips">' + (b.link !== 'new' && b.keep ? '<span class="chip old-chip">기존</span>' : '') + (b.manual ? '<span class="chip">직접 추가</span>' : '') + '</div>' +
        '</div></div>';
    });
    html += '</div><button class="btn block" id="addBox"' + (SCAN.extra ? ' disabled' : '') + '>+ 직접 추가 (상자 그리기)</button>';
    html += '<a class="btn primary block" style="margin-top:12px" href="#S1-1-scan-3?gh=' + g.id + '">다음</a>';
    return { title: '식물장 스캔', html: html, after: function () {
      view.querySelectorAll('[data-keep]').forEach(function (el) { el.onchange = function () { bs[+el.dataset.keep].keep = el.checked; route(); }; });
      view.querySelectorAll('[data-crop]').forEach(function (el) { el.onchange = function () { bs[+el.dataset.crop].crop = el.value; }; });
      view.querySelectorAll('[data-name]').forEach(function (el) { el.oninput = function () { bs[+el.dataset.name].name = el.value; }; });
      view.querySelectorAll('[data-link]').forEach(function (el) { el.onchange = function () { bs[+el.dataset.link].link = el.value; route(); }; });
      document.getElementById('addBox').onclick = function () { SCAN.extra = true; route(); };
    } };
  };

  S['S1-1-scan-3'] = function (p) {
    const g = gh(p.gh) || F.greenhouses[0]; const c = scanCounts();
    const html = scanHead(3, '확인') +
      '<div class="summary"><div><b>' + c.n + '</b><span>새로</span></div><div><b>' + c.e + '</b><span>기존</span></div><div><b>' + c.x + '</b><span>제외</span></div></div>' +
      '<div class="card">' + scanBoxes().map(function (b) {
        const st = !b.keep ? '제외 (식물 아님)' : b.link === 'new' ? '새 식물' : '기존: ' + esc(plant(b.link) ? plant(b.link).name : b.link);
        return '<div class="row"><span class="num-badge ' + badgeCls(b) + '">' + b.n + '</span><div class="grow"><b>' + esc(b.name) + '</b><div class="muted">' + esc(crop(b.crop).label) + ' · ' + st + '</div></div></div>';
      }).join('') + '</div>' +
      '<p class="muted">등록하면 새 식물마다 이 사진이 달력의 첫 기록이 되고, 3D 화면에 사진 속 자리대로 화분이 놓입니다.</p>' +
      '<a class="btn primary block" href="#S1-1-scan-4?gh=' + g.id + '">전체 등록</a>';
    return { title: '식물장 스캔', html: html };
  };

  S['S1-1-scan-4'] = function (p) {
    const g = gh(p.gh) || F.greenhouses[0]; const c = scanCounts();
    applyScan(g.id);
    const news = F.plants.filter(function (x) { return x.gh === g.id && x.fromScan; });
    const html = scanHead(4, '결과') +
      '<div class="note ok"><b>등록했습니다.</b> 새로 ' + c.n + ' · 기존 갱신 ' + c.e + ' · 제외 ' + c.x + '</div>' +
      '<div class="card"><h3>새로 등록한 식물</h3>' + news.map(function (x) {
        return '<div class="row">' + photoThumb(F.SHELF.photo) + '<div class="grow"><b>' + esc(x.name) + '</b><div class="muted">' + esc(crop(x.crop).label) + ' · 첫 기록 ' + md(F.TODAY) + ' (스캔 사진)</div></div></div>';
      }).join('') + '</div>' +
      '<div class="btn-row"><a class="btn" href="#S1-1?gh=' + g.id + '&tab=plants&after=scan">식물 보기</a><a class="btn" href="#S1-1?gh=' + g.id + '&tab=3d&after=scan">3D 에서 보기</a></div>' +
      '<a class="btn block" style="margin-top:10px" href="#S1-1?gh=' + g.id + '&tab=scan&after=scan">스캔 기록</a>';
    return { title: '식물장 스캔', html: html };
  };

  S['S1-2'] = function (p) {
    let html = '<p class="muted">내 용품이 얼마나 남았는지. 직접 고칩니다 — 관리 기록과 연결되지 않습니다.</p><div class="card">';
    F.stock.forEach(function (s) {
      html += '<div class="row" id="st-' + s.id + '"><div class="grow"><b>' + esc(s.name) + '</b>' + (s.memo ? '<div class="muted">' + esc(s.memo) + '</div>' : '') + '</div>' +
        '<div class="stepper"><button data-step="-1" data-id="' + s.id + '" aria-label="줄이기">−</button><input type="number" value="' + s.amount + '" data-amt="' + s.id + '" aria-label="남은 양"><button data-step="1" data-id="' + s.id + '" aria-label="늘리기">+</button></div>' +
        '<span class="muted" style="width:30px">' + esc(s.unit) + '</span></div>';
    });
    html += '</div><div class="sheet" id="stAdd" hidden>' +
      '<label class="field"><span>이름</span><input type="text" id="aName" placeholder="예: 펄라이트"></label>' +
      '<div class="inline-2"><label class="field"><span>남은 양</span><input type="number" id="aAmt" placeholder="2"></label><label class="field"><span>단위</span><input type="text" id="aUnit" placeholder="L"></label></div>' +
      '<label class="field"><span>메모 (선택)</span><input type="text" id="aMemo"></label><button class="btn primary block" id="aSave">추가</button></div>' +
      '<button class="btn block" id="stAddBtn">+ 자재 추가</button><p class="muted" id="stMsg"></p>';
    return { title: '자재 관리', html: html, after: function () {
      function setAmt(id, v) {
        const s = F.stock.find(function (x) { return x.id === id; }); s.amount = Math.max(0, v); view.querySelector('[data-amt="' + id + '"]').value = s.amount;
        const row = document.getElementById('st-' + id); row.classList.remove('edited'); void row.offsetWidth; row.classList.add('edited');
        document.getElementById('stMsg').textContent = '"' + s.name + '" 남은 양을 ' + s.amount + ' ' + s.unit + '(으)로 고쳤습니다.';
      }
      view.querySelectorAll('[data-step]').forEach(function (b) { b.onclick = function () { const s = F.stock.find(function (x) { return x.id === b.dataset.id; }); setAmt(s.id, s.amount + (+b.dataset.step) * (s.unit === 'mL' ? 5 : 1)); }; });
      view.querySelectorAll('[data-amt]').forEach(function (i) { i.onchange = function () { setAmt(i.dataset.amt, +i.value); }; });
      document.getElementById('stAddBtn').onclick = function () { document.getElementById('stAdd').hidden = false; this.hidden = true; };
      document.getElementById('aSave').onclick = function () {
        F.stock.push({ id: 's' + Date.now(), name: document.getElementById('aName').value || '새 자재', amount: +document.getElementById('aAmt').value || 0, unit: document.getElementById('aUnit').value || '개', memo: document.getElementById('aMemo').value }); route();
      };
      if (p.demo) setAmt('s1', 230);
    } };
  };

  S['S1-3'] = function (p) {
    const sel = p.gh || 'all';
    const evs = F.events.filter(function (e) { return sel === 'all' || e.gh === sel; });
    let html = '<div class="seg" style="margin-bottom:12px">' +
      '<a class="chip ' + (sel === 'all' ? 'on' : '') + '" href="#S1-3" style="min-height:44px;text-decoration:none">전체</a>' +
      F.greenhouses.filter(function (g) { return !g.later; }).map(function (g) { return '<a class="chip ' + (sel === g.id ? 'on' : '') + '" href="#S1-3?gh=' + g.id + '" style="min-height:44px;text-decoration:none">' + esc(g.name) + '</a>'; }).join('') + '</div>';
    html += calendar('all-' + sel, evs, true);
    return { title: '전체 기록', html: html };
  };

  // ----- analysis -----
  function caseCard(c) {
    return '<a class="row case-row" href="#S2-2?case=' + c.id + '">' + photoThumb(c.photo) + '<div class="grow"><div class="muted">' + esc(crop(c.crop).label) + (c.type === 'root' ? ' · 뿌리 사진' : '') + '</div><b>' + esc(c.solution) + '</b></div><span class="chev">&#8250;</span></a>';
  }

  S.S2 = function () {
    let html = '<p class="muted">식물 종류를 고르세요.</p><div class="card">';
    F.CROPS_CONFIG.crops.slice().sort(function (a, b) { return a.order - b.order; }).forEach(function (c) {
      const n = F.CASES.filter(function (k) { return k.crop === c.id; }).length;
      html += '<div class="row"><a class="go" href="#S2-1?crop=' + c.id + '"><div class="grow"><b>' + esc(c.label) + '</b>' + (n ? ' <span class="chip">시연 사진 ' + n + '</span>' : '') +
        '<div class="' + (hasModel(c.id) ? '' : 'muted') + '">' + (hasModel(c.id) ? '사진으로 상태 확인' : '사진 분석 모델 없음 — 입력값 기준 안내만') + '</div></div><span class="chev">&#8250;</span></a></div>';
    });
    html += '</div><h2>시연 사진</h2><div class="card">' + F.CASES.map(caseCard).join('') + '</div>';
    return { title: '식물 분석', html: html };
  };

  S['S2-1'] = function (p) {
    const c = crop(p.crop) || crop('alocasia');
    const candidates = F.plants.filter(function (x) { return x.crop === c.id; });
    const pre = (p.plant && plant(p.plant)) || candidates[0];
    const cs = F.CASES.filter(function (k) { return k.crop === c.id; });
    let html = '<h2>' + esc(c.label) + '</h2>';
    if (cs.length) html += '<div class="card"><h3>시연 사진</h3>' + cs.map(caseCard).join('') + '</div>';
    html += '<label class="field"><span>사진 종류</span></label><div class="seg" id="ptype"><button class="chip on">식물 사진</button><button class="chip">뿌리 사진 (화분 옆면) · 구현 중</button></div>';
    html += '<div class="card" style="text-align:center;margin-top:10px">' + thumb((pre ? pre.id : c.id) + 'new', 'lg') + '<button class="btn block" style="margin-top:8px" data-noop>사진 찍기 / 고르기</button>' +
      (hasModel(c.id) ? '' : '<p class="muted">사진 분석 모델 없음 — 사진은 기록으로 저장되고 안내는 입력값 기준입니다.</p>') + '</div>';
    html += '<label class="field"><span>어느 식물?</span><select id="iPlant">' +
      candidates.map(function (x) { return '<option value="' + x.id + '"' + (pre && pre.id === x.id ? ' selected' : '') + '>' + esc(x.name) + ' — ' + esc(gh(x.gh).name) + '</option>'; }).join('') +
      '<option value="new">+ 새 식물로 등록</option></select></label>' +
      '<h2>입력</h2>' +
      '<div class="inline-2"><label class="field"><span>마지막 물 준 날</span><input type="date" value="2026-11-21"></label><label class="field"><span>물주기 간격 (일)</span><input type="number" placeholder="7"></label></div>' +
      '<label class="field"><span>흙배합</span></label><div class="seg" id="mix"><button class="chip on">배양토</button><button class="chip">배양토+펄라이트</button><button class="chip">마사토 섞음</button><button class="chip">수경</button><button class="chip">직접 입력</button></div>' +
      '<input type="text" placeholder="예: 배양토 6 : 펄라이트 3 : 바크 1" style="margin-top:8px">' +
      '<p class="muted">흙이 마르는 속도(빨리 마름·보통·잘 안 마름)는 식물 정보에서 따로 고릅니다.</p>' +
      '<div class="inline-2"><label class="field"><span>온도 (°C)</span><input type="number" value="22"></label><label class="field"><span>습도 (%)</span><input type="number" value="45"></label></div>' +
      '<div class="inline-2"><label class="field"><span>마지막 비료</span><input type="date" value="2026-09-24"></label><label class="field"><span>비료 종류</span><input type="text" placeholder="액체비료"></label></div>' +
      '<label class="field"><span>기타</span><input type="text" placeholder="예: 새 잎이 말려 있음"></label>' +
      '<button class="btn primary block" id="doAnalyze">분석하기</button>';
    return { title: '사진과 입력', html: html, after: function () {
      ['mix', 'ptype'].forEach(function (id) { const s = document.getElementById(id); s.querySelectorAll('button').forEach(function (b) { b.onclick = function () { s.querySelectorAll('button').forEach(function (x) { x.classList.remove('on'); }); b.classList.add('on'); }; }); });
      document.getElementById('doAnalyze').onclick = function () { const v = document.getElementById('iPlant').value; go('#S2-2?crop=' + c.id + (v !== 'new' ? '&plant=' + v : '')); };
    } };
  };

  function markSvg(m) {
    const s = m.shape === 'rect'
      ? '<rect x="' + m.x + '" y="' + m.y + '" width="' + m.w + '" height="' + m.h + '" rx="3"/>'
      : '<ellipse cx="' + m.cx + '" cy="' + m.cy + '" rx="' + m.rx + '" ry="' + m.ry + '"/>';
    return '<svg class="mark" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">' + s + '</svg>';
  }
  function askBtn(pl, text) {
    return '<a class="btn primary block" href="#S3-new?cat=ask' + (pl ? '&plant=' + pl.id : '') + '&q=' + encodeURIComponent(text) + '">질문하기</a>';
  }

  S['S2-2'] = function (p) {
    const k = caseOf(p.case);
    if (k) {
      const c = crop(k.crop); const pl = plant(k.plant);
      let html = '<div class="res-head"><span class="muted">' + esc(c.label) + (pl ? ' · ' + esc(pl.name) : '') + '</span>' + DEMO + '</div>';
      if (k.type === 'root') html += '<div class="note warn"><b>뿌리 사진 — 구현 중</b></div>';
      html += '<div class="res-photo"><img src="' + k.photo + '" alt="분석한 사진">' + markSvg(k.mark) + '<div class="demo-cap">시연용 표시</div></div>';
      html += '<div class="card result"><div class="muted">보이는 것</div><p>' + esc(k.sees) + '</p>' +
        '<div class="muted" style="margin-top:8px">할 일</div><p class="solution">' + esc(k.solution) + '</p>' +
        basis('왜: ' + esc(k.why) + '<br>이 문장은 앞으로 만들 모델의 목표 출력입니다 (시연 결과).' +
          (hasModel(k.crop) ? '<br>지금 연결된 모델은 이 판단을 하지 않습니다.' : '<br>' + esc(c.label) + ': 사진 분석 모델 없음.')) + '</div>';
      html += askBtn(pl, (pl ? pl.name : c.label) + ': ' + k.sees + '. 어떻게 하면 좋을까요?');
      html += '<a class="btn block" style="margin-top:10px" href="#S2-3?case=' + k.id + '">솔루션 보기 — ' + esc(k.topic) + '</a>';
      if (pl) html += '<p class="muted" style="margin-top:12px">이 결과는 ' + esc(pl.name) + ' 의 달력에 저장됩니다. <a href="#S1-1?gh=' + pl.gh + '&tab=rec&plant=' + pl.id + '">달력에서 보기</a></p>';
      return { title: '분석 결과', html: html };
    }
    const c = crop(p.crop) || crop('alocasia');
    const pl = p.plant ? plant(p.plant) : null;
    let html = '<div class="res-head"><span class="muted">' + esc(c.label) + (pl && pl.name !== c.label ? ' · ' + esc(pl.name) : '') + '</span></div>';
    if (c.id === 'alocasia' && pl) {
      html += '<div class="card result"><p>잎 <b>' + pl.leaf + '</b>장 (지난번보다 +1, 새 잎)</p>' +
        (pl.stageOk && pl.stage ? '<p>새순 ' + pl.stage.shoot + ' · 성숙 ' + pl.stage.mature + ' · 오래됨 ' + pl.stage.old + '</p>' : '<div class="note warn">단계: 연결 안 됨 — 단계 구분 없음</div>') +
        basis('잎 수·포기: 로컬 v14 잎·포기 검출기 (cv_only) — 같은 기기·같은 장소 사진을 무작위로 나눈 점수<br>단계: Roboflow 7월 모델 (Roboflow 자체 점수만)') + '</div>';
    } else if (c.id === 'tomato' && pl) {
      html += '<div class="card result"><p>보이는 꽃 화방 (꽃·봉오리) <b>' + pl.truss + '</b></p><p>잎 수·단계·크기: 직접 입력</p>' +
        basis('화방: v4 (Roboflow, 미채점) · 사진 전체 (포기 구분 없음)<br>토마토 잎 모델 없음') + '</div>';
    } else {
      html += '<div class="note warn"><b>사진 분석 모델 없음 — 입력값 기준 안내만</b></div>' +
        '<div class="card result"><p>물 준 지 4일 지났고 습도가 낮습니다. <b>잎 끝이 마를 수 있음</b>.</p>' +
        basis('입력: 마지막 물 11/21 (4일 전), 습도 45 % · 입력값 기준 안내 (예시 규칙)') + '</div>';
    }
    html += askBtn(pl, (pl ? pl.name : c.label) + ' 분석 결과를 보고 질문드려요: ');
    html += '<h2>솔루션</h2><div class="seg">' + c.solution_topics.map(function (t) { return '<a class="chip" style="min-height:44px;text-decoration:none" href="#S2-3?crop=' + c.id + '&topic=' + encodeURIComponent(t) + '">' + t + '</a>'; }).join('') + '</div>';
    if (pl) html += '<p class="muted" style="margin-top:12px">이 결과는 ' + esc(pl.name) + ' 의 달력에 저장됩니다. <a href="#S1-1?gh=' + pl.gh + '&tab=rec&plant=' + pl.id + '">달력에서 보기</a></p>';
    return { title: '분석 결과', html: html };
  };

  S['S2-3'] = function (p) {
    const k = caseOf(p.case);
    const c = k ? crop(k.crop) : (crop(p.crop) || crop('alocasia'));
    const topic = k ? k.topic : (p.topic || '물주기');
    let html = '<div class="res-head"><span class="muted">' + esc(c.label) + ' · ' + esc(topic) + '</span>' + (k ? DEMO : '') + '</div>';
    if (k) html += '<p class="solution">' + esc(k.solution) + '</p>';
    const titles = k ? ['이렇게 해 주세요', '준비물', '며칠 뒤 다시 보기'] : ['상태 확인하기', '하기', '며칠 뒤 다시 보기'];
    titles.forEach(function (t, i) {
      const pic = (k && i === 0) ? '<img class="pic43" src="' + k.pic + '" alt="' + esc(k.solution) + ' 그림">' : '<div class="pic43 ph">그림 준비 중</div>';
      html += '<div class="step43">' + pic + '<b>' + (i + 1) + '. ' + t + '</b><p class="muted">예시 문구 — 작성 예정</p></div>';
    });
    const rel = F.stock.filter(function (s) { return topic === '비료' ? /비료/.test(s.name) : topic === '화분갈이' ? /화분|배양토/.test(s.name) : topic === '지지대' ? /지지대/.test(s.name) : false; });
    html += '<div class="card" style="margin-top:14px"><h3>보유 자재 <span class="muted">(읽기만)</span></h3>' +
      (rel.length ? rel.map(function (s) { return '<div>' + esc(s.name) + ' — ' + s.amount + ' ' + esc(s.unit) + '</div>'; }).join('') : '<div class="muted">관련 자재 없음</div>') + '</div>';
    return { title: '솔루션', html: html };
  };

  // ----- community (D30/D31): now = share sheet; at deployment = account feed + category hashtags -----
  const CATS = {
    brag: { label: '내 식물 자랑', tag: '#홈팜자랑' },
    ask: { label: '질문', tag: '#홈팜질문' },
    sell: { label: '판매', tag: '#홈팜판매' }
  };
  const FEED = [
    ['f1', 'brag', '새 잎이 올라왔어요 · 알로카시아', '11/24', 'p1'], ['f2', 'ask', '잎 끝이 갈색으로 변해요. 물이 부족할까요?', '11/23', 'p4'],
    ['f3', 'sell', '알로카시아 자구 분양 2촉 · 직거래', '11/22', 'p2'], ['f4', 'brag', '첫 꽃 화방 · 토마토', '11/19', 'p3'],
    ['f5', 'ask', '다육이 화분갈이 시기 질문', '11/18', 'p5'], ['f6', 'brag', '깻잎 화분갈이 완료', '11/16', 'p6'],
    ['f7', 'sell', '배양토 남은 것 나눔', '11/14', 'p4'], ['f8', 'brag', '상추 수확 직전', '11/12', 'p4'], ['f9', 'brag', 'LED 높이 조절 뒤', '11/10', 'p2']
  ];

  S.S3 = function (p) {
    const viewMode = p.view === 'list' ? 'list' : 'grid';
    const cat = CATS[p.cat] ? p.cat : 'all';
    const q = function (extra) {
      const o = { view: viewMode, cat: cat }; Object.keys(extra).forEach(function (k) { o[k] = extra[k]; });
      return '#S3?' + Object.keys(o).filter(function (k) { return o[k] && o[k] !== 'all'; }).map(function (k) { return k + '=' + o[k]; }).join('&');
    };
    let html = '<h2>글 올리기</h2><div class="seg" style="margin-bottom:6px">' +
      Object.keys(CATS).map(function (k) { return '<a class="btn" style="flex:1;min-width:0;padding:10px 8px" href="#S3-new?cat=' + k + '">' + CATS[k].label + '</a>'; }).join('') + '</div>' +
      '<p class="muted">지금은 폰의 공유 창으로 Instagram 에 올립니다.</p>';
    html += '<h2>피드</h2><div class="note info">피드는 배포 때 열립니다 (홈팜 계정 + 분류 해시태그). 아래는 예시.</div>';
    html += '<div class="seg" style="margin-bottom:8px">' +
      [['all', '전체']].concat(Object.keys(CATS).map(function (k) { return [k, CATS[k].label]; })).map(function (c) {
        return '<a class="chip ' + (cat === c[0] ? 'on' : '') + '" style="min-height:44px;text-decoration:none" href="' + q({ cat: c[0] }) + '">' + c[1] + '</a>';
      }).join('') + '</div>' +
      '<div class="tabs" style="grid-template-columns:1fr 1fr;max-width:220px;margin-left:auto">' +
      '<a class="' + (viewMode === 'grid' ? 'on' : '') + '" href="' + q({ view: 'grid' }) + '">▦ 격자</a>' +
      '<a class="' + (viewMode === 'list' ? 'on' : '') + '" href="' + q({ view: 'list' }) + '">☰ 목록</a></div>';
    const items = FEED.filter(function (f) { return cat === 'all' || f[1] === cat; });
    if (viewMode === 'grid') {
      html += '<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:4px">' + items.map(function (f) {
        return '<div style="position:relative">' + thumb(f[4] + f[0], 'lg').replace('class="thumb lg"', 'class="thumb" style="width:100%;height:auto;aspect-ratio:1;border-radius:6px"') +
          (f[1] !== 'brag' ? '<span class="chip feed-chip">' + CATS[f[1]].label + '</span>' : '') + '</div>';
      }).join('') + '</div>';
    } else {
      html += '<div class="card">' + items.map(function (f) {
        return '<div class="row">' + thumb(f[4] + f[0]) + '<div class="grow"><span class="chip" style="min-height:0;padding:0 8px">' + CATS[f[1]].label + '</span>' +
          '<div><b>' + esc(f[2]) + '</b></div><div class="muted">@예시_사용자 · ' + f[3] + ' · ' + CATS[f[1]].tag + '</div></div></div>';
      }).join('') + '</div>';
    }
    return { title: '커뮤니티', html: html };
  };

  S['S3-new'] = function (p) {
    const cat = CATS[p.cat] ? p.cat : 'brag';
    const pl = (p.plant && plant(p.plant)) || F.plants[0];
    const c = crop(pl.crop);
    const cropTag = '#' + c.label.replace(/[^가-힣A-Za-z0-9]/g, '');
    let caption = '';
    if (cat === 'brag') caption = pl.name + ' 근황! ' + (pl.crop === 'tomato' ? '보이는 꽃 화방 ' + pl.truss + '개' : '잎 ' + (pl.leaf || '') + '장');
    if (cat === 'ask') caption = p.q ? p.q : pl.name + ' 질문드려요: ';
    if (cat === 'sell') caption = pl.name + ' 분양합니다.';
    let html = '<div class="tabs" style="grid-template-columns:repeat(3,1fr)">' + Object.keys(CATS).map(function (k) {
      return '<a class="' + (k === cat ? 'on' : '') + '" href="#S3-new?cat=' + k + '&plant=' + pl.id + '">' + CATS[k].label + '</a>';
    }).join('') + '</div>';
    html += '<label class="field"><span>어느 식물?</span><select id="pPlant">' + F.plants.map(function (x) {
      return '<option value="' + x.id + '"' + (x.id === pl.id ? ' selected' : '') + '>' + esc(x.name) + ' — ' + esc(gh(x.gh).name) + '</option>';
    }).join('') + '</select></label>';
    const cs = casesForPlant(pl.id);
    html += '<div class="card"><div class="muted" style="margin-bottom:6px">올라갈 이미지 (자동으로 만듦)</div>' +
      '<div class="post-card">' + (cs.length ? photoThumb(cs[0].photo) : thumb(pl.id + 'post')) +
      '<div><b>' + esc(pl.name) + '</b><div>' + esc(c.label) + ' · ' + md(pl.lastPhoto) + '</div>' +
      (cat === 'ask' && p.q ? '<div>분석 결과 포함</div>' : '') + '<div class="muted">홈팜 · ' + CATS[cat].label + '</div></div></div></div>';
    html += '<label class="field"><span>글</span><textarea id="pText">' + esc(caption) + '</textarea></label>';
    if (cat === 'sell') {
      html += '<div class="inline-2"><label class="field"><span>가격 (원)</span><input type="number" placeholder="15000"></label>' +
        '<label class="field"><span>지역 (선택)</span><input type="text" placeholder="예: 수원"></label></div>' +
        '<label class="field"><span>거래 방법</span></label><div class="seg"><button class="chip on">직거래</button><button class="chip">택배</button><button class="chip">둘 다</button></div>' +
        '<div class="note warn">거래·결제는 앱 밖에서 사용자끼리 합니다. 앱은 글만 만듭니다.</div>';
    }
    html += '<div class="muted">해시태그: #홈팜 ' + CATS[cat].tag + ' ' + esc(cropTag) + '</div>';
    html += '<div class="btn-row"><button class="btn" id="pCopy">글·해시태그 복사</button><button class="btn primary" id="pShare">공유하기…</button></div>' +
      '<p class="muted" id="pMsg">공유 창에서 Instagram 을 고르세요. 글이 자동으로 붙지 않을 수 있어 먼저 복사하세요.</p>';
    return { title: '글 올리기 · ' + CATS[cat].label, html: html, after: function () {
      document.getElementById('pPlant').onchange = function () { go('#S3-new?cat=' + cat + '&plant=' + this.value); };
      document.getElementById('pCopy').onclick = function () { document.getElementById('pMsg').textContent = '복사했습니다.'; };
      document.getElementById('pShare').onclick = function () { document.getElementById('pMsg').textContent = '여기서 폰의 공유 창이 열립니다 (시안에서는 열지 않음).'; };
    } };
  };

  S['S-login'] = function (p) {
    const note = p.msg === 'cancelled' ? '<div class="note warn">로그인이 취소됐어요</div>' : p.msg === 'logged_out' ? '<div class="note ok">로그아웃했어요</div>' : '';
    const html = '<div class="login-box"><div class="login-logo">&#127793;</div><h2 class="login-name">홈팜</h2>' +
      '<div class="muted">식물 기록을 내 계정에 모아 둬요</div>' + note +
      '<button class="btn block kakao" id="kakaoBtn">카카오 로그인</button>' +
      '<div class="muted login-sub">닉네임만 사용해요</div>' +
      '<div class="dev-only muted">시안: 로고 그림 없음 — 최종 버튼은 카카오 공식 디자인 가이드·리소스 · <a href="#S-login?msg=cancelled">취소 화면 보기</a></div></div>';
    return { title: '로그인', html: html, after: function () {
      document.getElementById('kakaoBtn').onclick = function () { UI.user = '토마토집사'; saveUser(UI.user); go('#S0'); };
    } };
  };
  S.S4 = function (p) {
    if (p.dev) UI.dev = true;
    let html = '<div class="card"><div class="row" style="border:0;padding:0"><div class="grow"><b>로그인: ' + esc(UI.user || '—') + '</b><div class="muted">카카오 · 닉네임만 사용</div></div>' +
      '<button class="btn" id="logoutBtn">로그아웃</button></div></div>';
    html += '<div class="card"><div class="row" style="border:0;padding:0"><div class="grow"><b>개발 표시</b><div class="muted">화면마다 "C 기반 / 새로 만듦 / 나중" 표시</div></div>' +
      '<button class="switch' + (UI.dev ? ' on' : '') + '" id="devSw" role="switch" aria-checked="' + UI.dev + '" aria-label="개발 표시"><span></span></button></div></div>';
    html += '<h2>백업 ' + tag('c') + '</h2><div class="card"><div>마지막 백업: 11/25 09:00 (예시)</div>' +
      '<div class="muted">JSON + 손으로 넣은 기록의 CSV. 사진은 포함 안 됨.</div>' +
      '<div class="btn-row"><button class="btn primary" data-noop>지금 백업</button><button class="btn" data-noop>복원…</button></div></div>';
    html += '<h2>가져오기 상태 ' + tag('n') + '</h2><div class="card scroll-x"><table class="t"><tr><th>파일 (C data/features/)</th><th>행</th><th class="nw">상태</th></tr>' +
      F.imports.map(function (r) { return '<tr><td>' + esc(r.file.split('/').pop()) + '<div class="muted">' + esc(r.at) + '</div></td><td>' + r.rows + '</td><td class="nw">' + esc(r.status) + '</td></tr>'; }).join('') +
      '</table><div class="btn-row"><button class="btn" data-noop>가져오기</button><button class="btn" data-noop>다시 만들기</button></div></div>';
    html += '<h2>분석 표 (phone_analysis) ' + tag('n') + '</h2><div class="card scroll-x"><table class="t"><tr><th>세션</th><th>canopy</th><th>plant_id</th><th>잎</th></tr>' +
      '<tr><td>예시_세션</td><td>o001</td><td>unknown</td><td>6</td></tr><tr><td>예시_세션</td><td>o002</td><td>unknown</td><td>3</td></tr></table></div>';
    html += '<h2>작물 목록</h2><div class="card"><code>config/crops.json</code> · ' + F.CROPS_CONFIG.crops.length + '종 · 읽기만</div>';
    return { title: '설정', html: html, after: function () {
      document.getElementById('devSw').onclick = function () { UI.dev = !UI.dev; route(); };
      document.getElementById('logoutBtn').onclick = function () { UI.user = null; saveUser(null); go('#S-login?msg=logged_out'); };
    } };
  };

  // ---------- router ----------
  function route() {
    window.Viewer3D.unmount();
    const h = parseHash();
    if (h.params.dev) UI.dev = true;
    if (h.params.login && !UI.user) { UI.user = '토마토집사'; saveUser(UI.user); }   // for screenshots / direct links
    if (!UI.user && h.route !== 'S-login') { h.route = 'S-login'; h.params = {}; }   // not logged in → S-login only
    if (UI.user && h.route === 'S-login') { h.route = 'S0'; h.params = {}; }
    const login = h.route === 'S-login';
    const known = !!S[h.route];
    const fn = known ? S[h.route] : S.S0;
    const out = fn(h.params);
    document.body.classList.toggle('dev', UI.dev);
    titleEl.textContent = out.title;
    view.innerHTML = out.html;
    document.title = out.title + ' — 홈팜 D 시안';
    const top = !known || !!TOP[h.route];
    backBtn.hidden = top || login;
    gearBtn.hidden = known && h.route !== 'S0';
    bottomNav.hidden = !top || login;
    document.body.classList.toggle('has-nav', top && !login);
    bottomNav.querySelectorAll('a').forEach(function (a) { a.classList.toggle('on', a.dataset.nav === (known ? h.route : 'S0')); });
    view.querySelectorAll('[data-cal]').forEach(function (b) { b.addEventListener('click', function () { calSel[b.dataset.cal] = b.dataset.day; route(); }); });
    view.querySelectorAll('[data-noop]').forEach(function (b) { b.addEventListener('click', function (e) { e.preventDefault(); b.blur(); }); });
    if (out.after) out.after();
    window.scrollTo(0, 0);
  }
  backBtn.addEventListener('click', function () {
    const h = parseHash();
    if (history.length > 1) { history.back(); return; }
    go('#' + (PARENT[h.route] || 'S0'));
  });
  window.addEventListener('hashchange', route);
  route();
})();
