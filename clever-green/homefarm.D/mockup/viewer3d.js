/* Greenhouse 3D viewer demo (three.js r128 + OrbitControls, global THREE).
   Units: 1 = 1 cm. Renders only when something moves. Fake data only. */
window.Viewer3D = (function () {
  'use strict';
  let ctx = null;

  const PAL = {
    bg: 0xeef2ea, floor: 0xe6eadf, bedWood: 0xd9cdb6, bedTop: 0xc9bb9f,
    pots: [0xc98a64, 0xe8e1d3, 0xa9bfa3, 0xd8c3a5],
    soil: 0x5b4636,
    greens: [0x3f7d4e, 0x4e8f5b, 0x5fa26a, 0x467f52],
    lettuce: [0x8cc56a, 0x9fd27b, 0x7db75d],
    succ: [0x8db7a0, 0x9cc4ad, 0x7fa892],
    flower: 0xf2c94c, stem: 0x5d8a4a,
    frame: 0xf7f5ef, glass: 0xdcebf5, led: 0xf4f8ff, metal: 0xb9c0c4
  };

  function rnd(seed) { // small deterministic random
    let s = seed % 2147483647; if (s <= 0) s += 2147483646;
    return function () { s = (s * 16807) % 2147483647; return (s - 1) / 2147483646; };
  }
  function hashStr(t) { let h = 7; for (let i = 0; i < t.length; i++) h = (h * 31 + t.charCodeAt(i)) | 0; return Math.abs(h) + 1; }

  function noiseTexture(base, amp, size) {
    const c = document.createElement('canvas'); c.width = c.height = size || 128;
    const g = c.getContext('2d'); const col = new THREE.Color(base);
    const img = g.createImageData(c.width, c.height); const r = rnd(42);
    for (let i = 0; i < img.data.length; i += 4) {
      const n = (r() - 0.5) * amp;
      img.data[i] = Math.max(0, Math.min(255, col.r * 255 + n));
      img.data[i + 1] = Math.max(0, Math.min(255, col.g * 255 + n));
      img.data[i + 2] = Math.max(0, Math.min(255, col.b * 255 + n));
      img.data[i + 3] = 255;
    }
    g.putImageData(img, 0, 0);
    const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; return t;
  }

  function std(color, extra) {
    return new THREE.MeshStandardMaterial(Object.assign({ color: color, roughness: 0.85, metalness: 0 }, extra || {}));
  }
  function shade(m) { m.traverse(function (o) { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } }); return m; }

  // ---------- pots ----------
  function makePot(r, h, color) {
    const pts = [
      new THREE.Vector2(0.01, 0), new THREE.Vector2(r * 0.74, 0), new THREE.Vector2(r * 0.8, h * 0.06),
      new THREE.Vector2(r * 0.97, h * 0.86), new THREE.Vector2(r * 1.07, h * 0.88), new THREE.Vector2(r * 1.09, h * 0.94),
      new THREE.Vector2(r * 1.07, h), new THREE.Vector2(r * 0.96, h), new THREE.Vector2(r * 0.94, h * 0.95)
    ];
    const g = new THREE.Group();
    const pot = new THREE.Mesh(new THREE.LatheGeometry(pts, 22), std(color, { roughness: 0.8, side: THREE.DoubleSide }));
    const soil = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.93, r * 0.93, 0.6, 22), std(PAL.soil, { roughness: 1 }));
    soil.position.y = h * 0.93;
    g.add(pot); g.add(soil);
    return shade(g);
  }

  // ---------- plants (low poly) ----------
  function heartLeafGeometry(len, wid) {
    const s = new THREE.Shape();
    s.moveTo(0, 0);
    s.bezierCurveTo(wid * 0.55, -len * 0.12, wid * 0.62, len * 0.45, 0, len);
    s.bezierCurveTo(-wid * 0.62, len * 0.45, -wid * 0.55, -len * 0.12, 0, 0);
    const g = new THREE.ShapeGeometry(s, 4);
    g.rotateX(-Math.PI / 2); // lie flat, extending along -Z
    g.rotateY(-Math.PI / 2); // now extending along +X
    // slight cup: lift edges
    const p = g.attributes.position;
    for (let i = 0; i < p.count; i++) { const z = p.getZ(i); p.setY(i, p.getY(i) + Math.abs(z) * 0.18); }
    g.computeVertexNormals();
    return g;
  }

  function alocasia(pl, R) {
    const g = new THREE.Group();
    const n = Math.max(2, Math.min(9, pl.leaf || 5));
    const size = pl.canopy || 25;
    for (let i = 0; i < n; i++) {
      const leaf = new THREE.Group();
      const L = size * (0.42 + R() * 0.18);
      const tilt = 0.25 + R() * 0.45;
      const stemGeo = new THREE.CylinderGeometry(0.28, 0.4, L, 5); stemGeo.translate(0, L / 2, 0);
      const stem = new THREE.Mesh(stemGeo, std(PAL.stem, { flatShading: true }));
      stem.rotation.z = -tilt; leaf.add(stem);
      const blade = new THREE.Mesh(heartLeafGeometry(size * (0.36 + R() * 0.1), size * (0.26 + R() * 0.06)),
        std(PAL.greens[i % PAL.greens.length], { side: THREE.DoubleSide, flatShading: true, roughness: 0.6 }));
      const tip = new THREE.Group();
      tip.position.set(Math.sin(tilt) * L, Math.cos(tilt) * L, 0);
      tip.rotation.z = -(0.25 + R() * 0.35); tip.rotation.x = (R() - 0.5) * 0.4;
      tip.add(blade); leaf.add(tip);
      leaf.rotation.y = (i / n) * Math.PI * 2 + R() * 0.5;
      g.add(leaf);
    }
    return g;
  }

  function tomato(pl, R) {
    const g = new THREE.Group();
    const H = (pl.canopy || 20) * 1.5;
    const stemGeo = new THREE.CylinderGeometry(0.45, 0.65, H, 6); stemGeo.translate(0, H / 2, 0);
    g.add(new THREE.Mesh(stemGeo, std(PAL.stem, { flatShading: true })));
    const leafGeo = new THREE.IcosahedronGeometry(2.2, 0);
    for (let k = 0; k < 6; k++) {
      const y = H * (0.25 + k * 0.12);
      const cluster = new THREE.Group(); cluster.position.y = y; cluster.rotation.y = k * 2.1;
      for (let j = 0; j < 4; j++) {
        const m = new THREE.Mesh(leafGeo, std(PAL.greens[(k + j) % 4], { flatShading: true }));
        m.scale.set(1.3, 0.45, 0.9); m.position.set(3 + j * 2.2, -j * 0.6, (R() - 0.5) * 2);
        cluster.add(m);
      }
      g.add(cluster);
    }
    const flowerGeo = new THREE.IcosahedronGeometry(0.8, 0);
    const trusses = pl.truss || 0;
    for (let t = 0; t < trusses; t++) {
      const tg = new THREE.Group(); tg.position.set(0, H * (0.55 + t * 0.15), 0); tg.rotation.y = 1 + t * 2.4;
      for (let f = 0; f < 4; f++) {
        const m = new THREE.Mesh(flowerGeo, std(PAL.flower, { flatShading: true, roughness: 0.5, emissive: 0x3a2a00 }));
        m.position.set(2.5 + f * 0.9, -f * 0.5, (f % 2) * 0.8); tg.add(m);
      }
      g.add(tg);
    }
    return g;
  }

  function lettuce(pl, R) {
    const g = new THREE.Group();
    const n = Math.max(6, Math.min(16, pl.leaf || 10));
    const size = pl.canopy || 16;
    const geo = new THREE.SphereGeometry(1, 7, 4);
    for (let i = 0; i < n; i++) {
      const m = new THREE.Mesh(geo, std(PAL.lettuce[i % 3], { flatShading: true, roughness: 0.7 }));
      const a = (i / n) * Math.PI * 2 * 2.3; const ring = 0.3 + (i / n) * 0.7;
      m.scale.set(size * 0.28, size * 0.08, size * 0.18);
      m.position.set(Math.cos(a) * size * 0.22 * ring, 1 + (1 - ring) * size * 0.25, Math.sin(a) * size * 0.22 * ring);
      m.rotation.y = -a; m.rotation.z = 0.35 + (1 - ring) * 0.6;
      g.add(m);
    }
    return g;
  }

  function succulent(pl, R) {
    const g = new THREE.Group();
    const n = Math.max(8, Math.min(18, pl.leaf || 12));
    const size = pl.canopy || 10;
    const geo = new THREE.ConeGeometry(1, 1, 5); geo.translate(0, 0.5, 0);
    for (let i = 0; i < n; i++) {
      const m = new THREE.Mesh(geo, std(PAL.succ[i % 3], { flatShading: true, roughness: 0.5 }));
      const a = i * 2.399; const ring = 1 - i / n;
      m.scale.set(size * 0.13, size * (0.35 + ring * 0.15), size * 0.08);
      m.position.set(0, 0.5, 0);
      m.rotation.order = 'YXZ'; m.rotation.y = a; m.rotation.x = 0.25 + ring * 0.9;
      g.add(m);
    }
    return g;
  }

  function perilla(pl, R) {
    const g = new THREE.Group();
    const H = (pl.canopy || 20) * 1.2;
    const stemGeo = new THREE.CylinderGeometry(0.35, 0.5, H, 5); stemGeo.translate(0, H / 2, 0);
    g.add(new THREE.Mesh(stemGeo, std(PAL.stem, { flatShading: true })));
    const leafGeo = heartLeafGeometry(6, 5);
    const pairs = Math.max(2, Math.min(6, Math.round((pl.leaf || 8) / 2)));
    for (let k = 0; k < pairs; k++) {
      for (let s = 0; s < 2; s++) {
        const holder = new THREE.Group();
        holder.position.y = H * (0.3 + k * (0.65 / pairs));
        holder.rotation.y = (k % 2 ? Math.PI / 2 : 0) + s * Math.PI;
        const m = new THREE.Mesh(leafGeo, std(PAL.greens[(k + s) % 4], { side: THREE.DoubleSide, flatShading: true }));
        m.rotation.z = -0.3; holder.add(m); g.add(holder);
      }
    }
    return g;
  }

  function bostonfern(pl, R) {
    const g = new THREE.Group();
    const n = Math.max(8, Math.min(16, pl.leaf || 12));
    const size = pl.canopy || 18;
    const geo = new THREE.SphereGeometry(1, 6, 3);
    for (let i = 0; i < n; i++) {
      const frond = new THREE.Group();
      const m = new THREE.Mesh(geo, std(PAL.lettuce[i % 3] - 0x202000, { flatShading: true, roughness: 0.8 }));
      m.scale.set(size * 0.42, size * 0.035, size * 0.07); m.position.set(size * 0.36, 0, 0);
      frond.add(m);
      frond.position.y = 1.5; frond.rotation.y = i * 2.399; frond.rotation.z = 0.15 + R() * 0.5;
      g.add(frond);
    }
    return g;
  }

  const BUILD = { bostonfern: bostonfern, alocasia: alocasia, tomato: tomato, lettuce: lettuce, succulent: succulent, perilla: perilla };

  // ---------- scene ----------
  function buildScene(gh, plants) {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(PAL.bg);
    scene.fog = new THREE.Fog(PAL.bg, 260, 620);
    const defaultSize = !(gh.w && gh.d);
    const W = gh.w || 60, D = gh.d || 40;
    const light = gh.light || '인공광';

    const floor = new THREE.Mesh(new THREE.PlaneGeometry(900, 900), std(PAL.floor, { roughness: 1 }));
    floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);

    const bedH = 4;
    const woodTex = noiseTexture(PAL.bedWood, 18, 128); woodTex.repeat.set(4, 1);
    const bed = new THREE.Mesh(new THREE.BoxGeometry(W + 4, bedH, D + 4), std(PAL.bedWood, { map: woodTex, roughness: 0.9 }));
    bed.position.y = bedH / 2; scene.add(shade(bed));
    const topTex = noiseTexture(PAL.bedTop, 26, 128); topTex.repeat.set(3, 2);
    const top = new THREE.Mesh(new THREE.PlaneGeometry(W, D), std(0xffffff, { map: topTex, roughness: 1 }));
    top.rotation.x = -Math.PI / 2; top.position.y = bedH + 0.05; top.receiveShadow = true; scene.add(top);

    // plants
    const pickables = []; const labels = [];
    let maxH = 20;
    plants.forEach(function (pl, idx) {
      const R = rnd(hashStr(pl.id));
      const potR = Math.max(4, Math.min(8, (pl.canopy || 20) * 0.22)); const potH = potR * 1.5;
      const grp = new THREE.Group();
      const x = Math.max(-W / 2 + potR + 1, Math.min(W / 2 - potR - 1, pl.x != null ? pl.x : (idx - 1) * 14));
      const z = Math.max(-D / 2 + potR + 1, Math.min(D / 2 - potR - 1, pl.z != null ? pl.z : 0));
      grp.position.set(x, bedH, z);
      grp.add(makePot(potR, potH, PAL.pots[idx % PAL.pots.length]));
      const make = BUILD[pl.crop] || alocasia;
      const p = shade(make(pl, R)); p.position.y = potH * 0.93; grp.add(p);
      grp.userData.plantId = pl.id;
      grp.traverse(function (o) { o.userData.plantId = pl.id; });
      scene.add(grp); pickables.push(grp);
      const box = new THREE.Box3().setFromObject(grp);
      maxH = Math.max(maxH, box.max.y);
      labels.push({ id: pl.id, name: pl.name, anchor: new THREE.Vector3(x, box.max.y + 2, z) });
    });

    // lights
    scene.add(new THREE.HemisphereLight(0xf3f6ff, 0xd9d2c3, light === '창가' ? 0.6 : 0.55));
    const shadowFit = Math.max(W, D) * 0.9 + 20;
    function setupShadow(l) {
      l.castShadow = true; l.shadow.mapSize.set(1024, 1024);
      const c = l.shadow.camera; c.left = -shadowFit; c.right = shadowFit; c.top = shadowFit; c.bottom = -shadowFit; c.near = 1; c.far = 600;
      l.shadow.bias = -0.0006; l.shadow.normalBias = 0.02;
    }
    const both = light === '둘 다';
    if (light === '인공광' || both) {
      const ledY = maxH + 22;
      const frameMat = std(PAL.metal, { roughness: 0.4, metalness: 0.4 });
      // two posts each side + top rails
      [[-W / 2 - 3, -D / 2 - 3], [W / 2 + 3, -D / 2 - 3], [-W / 2 - 3, D / 2 + 3], [W / 2 + 3, D / 2 + 3]].forEach(function (pp) {
        const post = new THREE.Mesh(new THREE.CylinderGeometry(0.6, 0.6, ledY, 8), frameMat);
        post.position.set(pp[0], ledY / 2, pp[1]); scene.add(shade(post));
      });
      [-D / 2 - 3, D / 2 + 3].forEach(function (zz) {
        const rail = new THREE.Mesh(new THREE.BoxGeometry(W + 7, 1, 1), frameMat); rail.position.set(0, ledY, zz); scene.add(rail);
      });
      const bars = 3;
      for (let b = 0; b < bars; b++) {
        const zz = -D / 2 + (D / (bars + 1)) * (b + 1);
        const housing = new THREE.Mesh(new THREE.BoxGeometry(W + 6, 1.2, 3), std(0xe9ecef, { roughness: 0.5 }));
        housing.position.set(0, ledY, zz); scene.add(housing);
        const lens = new THREE.Mesh(new THREE.BoxGeometry(W + 4, 0.3, 2.2),
          new THREE.MeshStandardMaterial({ color: PAL.led, emissive: 0xe8f0ff, emissiveIntensity: 1.0 }));
        lens.position.set(0, ledY - 0.7, zz); scene.add(lens);
      }
      const led = new THREE.DirectionalLight(0xeef4ff, both ? 0.55 : 0.85);
      led.position.set(8, 240, 18); setupShadow(led); scene.add(led);
      const fill = new THREE.PointLight(0xeef4ff, 0.25, 0, 2); fill.position.set(0, ledY - 3, 0); scene.add(fill);
    }
    if (light === '창가' || both) {
      const wz = -D / 2 - 14, ww = Math.max(W * 1.3, 70), wh = Math.max(maxH + 30, 70), wy0 = 6;
      const fm = std(PAL.frame, { roughness: 0.6 });
      const t = 2.4;
      [[0, wy0, ww + t, t], [0, wy0 + wh, ww + t, t]].forEach(function (b) {
        const m = new THREE.Mesh(new THREE.BoxGeometry(b[2], b[3], 3), fm); m.position.set(b[0], b[1], wz); scene.add(m);
      });
      [-ww / 2, 0, ww / 2].forEach(function (xx) {
        const m = new THREE.Mesh(new THREE.BoxGeometry(t, wh, 3), fm); m.position.set(xx, wy0 + wh / 2, wz); scene.add(m);
      });
      const sill = new THREE.Mesh(new THREE.BoxGeometry(ww + 10, 1.6, 10), fm); sill.position.set(0, wy0 - 1, wz + 4); scene.add(sill);
      const glass = new THREE.Mesh(new THREE.PlaneGeometry(ww, wh),
        new THREE.MeshStandardMaterial({ color: PAL.glass, emissive: 0xeaf4fb, emissiveIntensity: 0.9, transparent: true, opacity: 0.92, roughness: 0.1 }));
      glass.position.set(0, wy0 + wh / 2, wz - 0.5); scene.add(glass);
      const wall = new THREE.Mesh(new THREE.PlaneGeometry(ww * 3, wh * 2.2), std(0xdcd6c8, { roughness: 1 }));
      wall.position.set(0, wh * 1.1 - 2, wz - 2); wall.receiveShadow = true; scene.add(wall);
      const sun = new THREE.DirectionalLight(0xfff1dc, both ? 0.55 : 0.75);
      scene.add(new THREE.AmbientLight(0xfff8ee, 0.22));   // lifts shadow darkness
      sun.position.set(-60, 150, wz - 160); setupShadow(sun); scene.add(sun);
    }

    return { scene: scene, pickables: pickables, labels: labels, W: W, D: D, maxH: maxH, defaultSize: defaultSize };
  }

  function mount(container, gh, plants, opts) {
    unmount();
    opts = opts || {};
    container.innerHTML = '';
    const built = buildScene(gh, plants);
    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: false });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.appendChild(renderer.domElement);

    const labelLayer = document.createElement('div'); labelLayer.className = 'viewer-labels'; container.appendChild(labelLayer);
    const labelEls = built.labels.map(function (l) {
      const el = document.createElement('div'); el.className = 'v-label'; el.textContent = l.name; labelLayer.appendChild(el); return el;
    });

    const camera = new THREE.PerspectiveCamera(38, 1, 1, 2000);
    const span = Math.max(built.W, built.D, built.maxH);
    camera.position.set(span * 0.75, built.maxH * 1.25 + 30, span * 1.45 + 40);
    const controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.target.set(0, built.maxH * 0.38, 0);
    controls.enableDamping = true; controls.dampingFactor = 0.08;
    controls.minDistance = 25; controls.maxDistance = 450;
    controls.maxPolarAngle = Math.PI * 0.47;
    controls.touches = { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN };
    controls.update(); controls.saveState();

    const c = ctx = { container: container, renderer: renderer, scene: built.scene, camera: camera, controls: controls,
      built: built, labelEls: labelEls, labelsOn: true, pending: false, disposed: false, frames: 0 };

    function requestRender() { if (!c.pending && !c.disposed) { c.pending = true; requestAnimationFrame(render); } }
    function render() {
      c.pending = false; if (c.disposed) return;
      controls.update();
      renderer.render(c.scene, camera);
      c.frames++;
      updateLabels();
      window.__viewerFrames = c.frames;
    }
    const v = new THREE.Vector3();
    function updateLabels() {
      const w = container.clientWidth, h = container.clientHeight;
      const items = built.labels.map(function (l, i) {
        v.copy(l.anchor).project(camera);
        return { i: i, x: (v.x + 1) / 2 * w, y: (1 - v.y) / 2 * h, z: v.z, d: camera.position.distanceTo(l.anchor) };
      }).sort(function (a, b) {                                   // the focused label first, then nearer labels win
        return (built.labels[b.i].id === c.focusId) - (built.labels[a.i].id === c.focusId) || a.d - b.d;
      });
      const placed = [];
      items.forEach(function (it) {
        const el = labelEls[it.i];
        if (!c.labelsOn || it.z > 1) { el.style.display = 'none'; return; }
        el.style.display = 'block';
        const bw = el.offsetWidth || 60, bh = el.offsetHeight || 20;
        function rect(y) { return { l: it.x - bw / 2, r: it.x + bw / 2, t: y - bh, b: y }; }
        function hits(r) { return placed.some(function (q) { return r.l < q.r + 2 && r.r > q.l - 2 && r.t < q.b + 2 && r.b > q.t - 2; }); }
        let y = it.y, r = rect(y);
        if (hits(r)) { y = it.y - bh - 4; r = rect(y); }       // try once just above
        if (hits(r)) { el.style.display = 'none'; return; }    // still overlapping: hide the farther label
        placed.push(r);
        el.style.left = it.x + 'px'; el.style.top = y + 'px';
      });
    }
    function resize() {
      const w = container.clientWidth || 1, h = container.clientHeight || 1;
      renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); requestRender();
    }
    controls.addEventListener('change', requestRender);
    c.ro = new ResizeObserver(resize); c.ro.observe(container); resize();

    // tap to pick
    const ray = new THREE.Raycaster(); const ndc = new THREE.Vector2(); let down = null;
    function onDown(e) { down = { x: e.clientX, y: e.clientY }; }
    function onUp(e) {
      if (!down) return; const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y); down = null;
      if (moved > 6) return;
      const r = renderer.domElement.getBoundingClientRect();
      ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(ndc, camera);
      const hit = ray.intersectObjects(built.pickables, true)[0];
      if (opts.onPick) opts.onPick(hit ? hit.object.userData.plantId : null);
    }
    renderer.domElement.addEventListener('pointerdown', onDown);
    renderer.domElement.addEventListener('pointerup', onUp);

    c.requestRender = requestRender;
    requestRender();
    return {
      reset: function () { controls.reset(); requestRender(); },
      toggleLabels: function () { c.labelsOn = !c.labelsOn; requestRender(); return c.labelsOn; },
      // Marks one plant's label and looks at it from the current direction, closer. null clears the mark.
      focus: function (id) {
        c.focusId = id;
        labelEls.forEach(function (el, i) { el.classList.toggle('on', built.labels[i].id === id); });
        const l = built.labels.filter(function (q) { return q.id === id; })[0];
        if (l) {
          const dir = camera.position.clone().sub(controls.target).setLength(Math.max(45, span * 0.85));
          controls.target.set(l.anchor.x, l.anchor.y * 0.6, l.anchor.z);
          camera.position.copy(controls.target).add(dir);
        }
        requestRender();
      },
      defaultSize: built.defaultSize, W: built.W, D: built.D
    };
  }

  function unmount() {
    if (!ctx) return;
    const c = ctx; ctx = null; c.disposed = true;
    try { c.ro.disconnect(); } catch (e) { }
    c.controls.dispose();
    c.scene.traverse(function (o) {
      if (o.geometry) o.geometry.dispose();
      if (o.material) { (Array.isArray(o.material) ? o.material : [o.material]).forEach(function (m) { if (m.map) m.map.dispose(); m.dispose(); }); }
    });
    c.renderer.dispose();
    if (c.renderer.domElement.parentNode) c.renderer.domElement.parentNode.removeChild(c.renderer.domElement);
  }

  return { mount: mount, unmount: unmount };
})();
