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

  // ---------- plants (low poly, D83: 20 shape presets) ----------
  // Every builder gets (pl, R, col): pl.canopy = size in cm (default per shape), pl.potR = pot radius,
  // col.leaf = 4 shades of the group colour, col.dark = stems, col.accent = fruit / flower of the group.
  // The group colour is the same for every shape of a group (D83 decision 4); it never shows plant status.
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
  function mat(c, extra) { return std(c, Object.assign({ flatShading: true, side: THREE.DoubleSide, roughness: 0.65 }, extra || {})); }
  function stemTo(len, r, c) { const geo = new THREE.CylinderGeometry(r * 0.7, r, len, 5); geo.translate(0, len / 2, 0); return new THREE.Mesh(geo, mat(c)); }
  function ball(r, c, sx, sy, sz, detail) {
    const m = new THREE.Mesh(new THREE.IcosahedronGeometry(r, detail || 0), mat(c));
    m.scale.set(sx || 1, sy || 1, sz || 1); return m;
  }
  // a leaf of the given length that leans out from the centre at angle a (around y) and tilt t (from upright)
  function leanLeaf(geo, c, a, t) {
    const h = new THREE.Group(); const m = new THREE.Mesh(geo, mat(c));
    m.rotation.z = Math.PI / 2 - t; h.add(m); h.rotation.y = a; return h;
  }

  function broad_leaf(pl, R, col) {
    const g = new THREE.Group();
    const n = Math.max(3, Math.min(9, pl.leaf || 5));
    const size = pl.canopy || 25;
    for (let i = 0; i < n; i++) {
      const leaf = new THREE.Group();
      const L = size * (0.42 + R() * 0.18);
      const tilt = 0.25 + R() * 0.45;
      const stem = stemTo(L, 0.4, col.dark); stem.rotation.z = -tilt; leaf.add(stem);
      const blade = new THREE.Mesh(heartLeafGeometry(size * (0.42 + R() * 0.1), size * (0.3 + R() * 0.06)), mat(col.leaf[i % 4]));
      const tip = new THREE.Group();
      tip.position.set(Math.sin(tilt) * L, Math.cos(tilt) * L, 0);
      tip.rotation.z = -(0.35 + R() * 0.35); tip.rotation.x = (R() - 0.5) * 0.4;
      tip.add(blade); leaf.add(tip);
      leaf.rotation.y = (i / n) * Math.PI * 2 + R() * 0.5;
      g.add(leaf);
    }
    return g;
  }

  function fern(pl, R, col) { // arching fronds that rise from the centre and droop at the tips
    const g = new THREE.Group();
    const n = 11; const size = pl.canopy || 22;
    const pinna = new THREE.ConeGeometry(0.7, size * 0.14, 3); pinna.rotateX(Math.PI / 2);
    for (let i = 0; i < n; i++) {
      const frond = new THREE.Group(); const segs = 10; const L = size * (0.45 + R() * 0.2);
      const rise = size * (0.35 + R() * 0.2);
      for (let k = 1; k <= segs; k++) {
        const f = k / segs; const x = f * L; const y = rise * Math.sin(f * Math.PI * 0.8) - f * f * size * 0.12;
        for (let s = -1; s <= 1; s += 2) {
          const m = new THREE.Mesh(pinna, mat(col.leaf[(i + k) % 4]));
          m.scale.setScalar(1.1 - f * 0.7); m.position.set(x, y, s * size * 0.06 * (1 - f * 0.6)); m.rotation.y = s * 0.5;
          frond.add(m);
        }
      }
      frond.rotation.y = i * 2.399 + R() * 0.3; frond.position.y = 0.5;
      g.add(frond);
    }
    return g;
  }

  function vine(pl, R, col) { // small mound, strands hanging over the pot rim
    const g = new THREE.Group();
    const size = pl.canopy || 20; const potR = pl.potR || 6;
    const leafGeo = heartLeafGeometry(size * 0.16, size * 0.13);
    for (let i = 0; i < 5; i++) g.add(leanLeaf(leafGeo, col.leaf[i % 4], i * 1.26, 0.9));
    const strands = 5;
    for (let s = 0; s < strands; s++) {
      const a = (s / strands) * Math.PI * 2 + R() * 0.4; const drop = size * (0.7 + R() * 0.4);
      for (let k = 0; k < 7; k++) {
        const f = k / 6; const r = potR * (0.6 + Math.min(1, f * 3) * 0.6);
        const y = 1 - drop * Math.max(0, f - 0.2) * 1.1;
        const lf = new THREE.Mesh(leafGeo, mat(col.leaf[(s + k) % 4]));
        lf.position.set(Math.cos(a) * r, y, Math.sin(a) * r);
        lf.rotation.set(1.2, -a + (k % 2 ? 0.7 : -0.7), 0); lf.scale.setScalar(0.8);
        g.add(lf);
      }
    }
    return g;
  }

  function palm_tree(pl, R, col) { // bare trunk, crown of long fronds
    const g = new THREE.Group();
    const size = pl.canopy || 24; const H = size * 1.1;
    g.add(stemTo(H, size * 0.05, col.dark));
    const frond = new THREE.SphereGeometry(1, 6, 3);
    for (let i = 0; i < 9; i++) {
      const h = new THREE.Group(); h.position.y = H; h.rotation.y = i * 2.399;
      const m = new THREE.Mesh(frond, mat(col.leaf[i % 4]));
      m.scale.set(size * 0.36, size * 0.025, size * 0.09); m.position.set(size * 0.3, 0, 0);
      h.rotation.z = -0.45 - R() * 0.5; h.add(m); g.add(h);
    }
    return g;
  }

  function rosette(pl, R, col) { // lettuce head: ruffled leaves in rings
    const g = new THREE.Group();
    const n = 14; const size = pl.canopy || 18;
    const geo = new THREE.SphereGeometry(1, 7, 4);
    for (let i = 0; i < n; i++) {
      const m = new THREE.Mesh(geo, mat(col.leaf[i % 4]));
      const a = (i / n) * Math.PI * 2 * 2.3; const ring = 0.3 + (i / n) * 0.7;
      m.scale.set(size * 0.3, size * 0.09, size * 0.2);
      m.position.set(Math.cos(a) * size * 0.22 * ring, 1 + (1 - ring) * size * 0.28, Math.sin(a) * size * 0.22 * ring);
      m.rotation.y = -a; m.rotation.z = 0.35 + (1 - ring) * 0.6;
      g.add(m);
    }
    return g;
  }

  function upright_herb(pl, R, col) { // a few upright stems with paired leaves
    const g = new THREE.Group();
    const size = pl.canopy || 18; const leafGeo = heartLeafGeometry(size * 0.2, size * 0.15);
    for (let s = 0; s < 3; s++) {
      const H = size * (0.9 + R() * 0.3); const stem = new THREE.Group();
      stem.add(stemTo(H, 0.35, col.dark));
      for (let k = 0; k < 5; k++) for (let side = 0; side < 2; side++) {
        const h = new THREE.Group(); h.position.y = H * (0.25 + k * 0.17);
        h.rotation.y = (k % 2 ? Math.PI / 2 : 0) + side * Math.PI;
        const m = new THREE.Mesh(leafGeo, mat(col.leaf[(k + side + s) % 4])); m.rotation.z = -0.35; m.scale.setScalar(1 - k * 0.12);
        h.add(m); stem.add(h);
      }
      stem.position.set((s - 1) * size * 0.12, 0, (s % 2) * size * 0.08); stem.rotation.z = (s - 1) * 0.15;
      g.add(stem);
    }
    return g;
  }

  function grass_blade(pl, R, col) { // tuft of thin hollow blades (chives, green onion)
    const g = new THREE.Group();
    const size = pl.canopy || 18;
    for (let i = 0; i < 16; i++) {
      const H = size * (0.9 + R() * 0.5);
      const geo = new THREE.CylinderGeometry(0.15, 0.45, H, 5); geo.translate(0, H / 2, 0);
      const m = new THREE.Mesh(geo, mat(col.leaf[i % 4]));
      const a = i * 2.399; const r = R() * size * 0.1;
      m.position.set(Math.cos(a) * r, 0, Math.sin(a) * r); m.rotation.set(Math.sin(a) * 0.2, 0, Math.cos(a) * 0.2);
      g.add(m);
    }
    return g;
  }

  function bush_fruit(pl, R, col) { // tomato / pepper: stem, leaf clusters, red fruit
    const g = new THREE.Group();
    const size = pl.canopy || 20; const H = size * 1.4;
    g.add(stemTo(H, 0.6, col.dark));
    const leafGeo = new THREE.IcosahedronGeometry(size * 0.11, 0);
    for (let k = 0; k < 6; k++) {
      const c = new THREE.Group(); c.position.y = H * (0.25 + k * 0.13); c.rotation.y = k * 2.1;
      for (let j = 0; j < 4; j++) {
        const m = new THREE.Mesh(leafGeo, mat(col.leaf[(k + j) % 4]));
        m.scale.set(1.3, 0.45, 0.9); m.position.set(size * (0.12 + j * 0.1), -j * 0.6, (R() - 0.5) * 2); c.add(m);
      }
      g.add(c);
    }
    for (let f = 0; f < 5; f++) {
      const m = ball(size * 0.09, col.accent, 1, 1, 1, 1);
      const a = f * 1.9; m.position.set(Math.cos(a) * size * 0.2, H * (0.35 + (f % 3) * 0.15), Math.sin(a) * size * 0.2); g.add(m);
    }
    return g;
  }

  function low_runner(pl, R, col) { // strawberry: low three-part leaves, fruit hanging over the rim
    const g = new THREE.Group();
    const size = pl.canopy || 20; const potR = pl.potR || 6;
    const leaflet = new THREE.SphereGeometry(1, 6, 3);
    for (let i = 0; i < 6; i++) {
      const h = new THREE.Group(); h.rotation.y = i * 1.05 + R() * 0.3; const L = size * (0.2 + R() * 0.08); const t = 0.75 + R() * 0.35;
      const st = stemTo(L, 0.3, col.dark); st.rotation.z = -t; h.add(st);
      const top = new THREE.Group(); top.position.set(Math.sin(t) * L, Math.cos(t) * L, 0); top.rotation.z = -0.35; h.add(top);
      for (let k = 0; k < 3; k++) {
        const m = new THREE.Mesh(leaflet, mat(col.leaf[(i + k) % 4]));
        m.scale.set(size * 0.11, size * 0.025, size * 0.08); m.rotation.y = (k - 1) * 0.9; m.position.set(Math.cos((k - 1) * 0.9) * size * 0.09, 0, -Math.sin((k - 1) * 0.9) * size * 0.09);
        top.add(m);
      }
      g.add(h);
    }
    const berry = new THREE.ConeGeometry(size * 0.06, size * 0.13, 6); berry.rotateX(Math.PI);
    for (let f = 0; f < 4; f++) {
      const a = f * 1.6 + 0.4; const m = new THREE.Mesh(berry, mat(col.accent));
      m.position.set(Math.cos(a) * (potR + 1), -size * 0.12 - f % 2 * 2, Math.sin(a) * (potR + 1)); g.add(m);
    }
    return g;
  }

  function vine_trellis(pl, R, col) { // cucumber / melon: stake with leaves climbing it
    const g = new THREE.Group();
    const size = pl.canopy || 20; const H = size * 1.8;
    const stake = stemTo(H, 0.5, 0xb89a6e); g.add(stake);
    const leafGeo = heartLeafGeometry(size * 0.24, size * 0.24);
    for (let k = 0; k < 9; k++) {
      const h = new THREE.Group(); h.position.y = H * (0.12 + k * 0.095); h.rotation.y = k * 2.0;
      const m = new THREE.Mesh(leafGeo, mat(col.leaf[k % 4])); m.rotation.z = -0.2; m.position.x = 0.6; h.add(m); g.add(h);
    }
    for (let f = 0; f < 2; f++) {
      const m = ball(size * 0.06, col.accent, 1, 2.4, 1, 1);
      m.position.set(f ? -size * 0.1 : size * 0.1, H * (0.35 + f * 0.25), size * 0.05); g.add(m);
    }
    return g;
  }

  function compact_rosette(pl, R, col) { // echeveria
    const g = new THREE.Group();
    const n = 16; const size = pl.canopy || 12;
    const geo = new THREE.ConeGeometry(1, 1, 5); geo.translate(0, 0.5, 0);
    for (let i = 0; i < n; i++) {
      const m = new THREE.Mesh(geo, mat(col.leaf[i % 4], { roughness: 0.5 }));
      const a = i * 2.399; const ring = 1 - i / n;
      m.scale.set(size * 0.16, size * (0.38 + ring * 0.15), size * 0.09);
      m.position.set(0, 0.5, 0);
      m.rotation.order = 'YXZ'; m.rotation.y = a; m.rotation.x = 0.3 + ring * 0.95;
      g.add(m);
    }
    return g;
  }

  function cactus(pl, R, col) { // ribbed column with one arm and a few spines
    const g = new THREE.Group();
    const size = pl.canopy || 12; const H = size * 1.3; const r = size * 0.28;
    const body = new THREE.CylinderGeometry(r, r * 1.05, H, 10); body.translate(0, H / 2, 0);
    g.add(new THREE.Mesh(body, mat(col.leaf[0], { roughness: 0.5 })));
    const cap = ball(r, col.leaf[1], 1, 0.6, 1, 1); cap.position.y = H; g.add(cap);
    const armH = H * 0.35; const arm = new THREE.Group(); arm.position.set(r, H * 0.45, 0);
    const out = new THREE.CylinderGeometry(r * 0.5, r * 0.5, r * 1.1, 8); out.rotateZ(Math.PI / 2); out.translate(r * 0.5, 0, 0);
    arm.add(new THREE.Mesh(out, mat(col.leaf[2])));
    const up = new THREE.CylinderGeometry(r * 0.5, r * 0.5, armH, 8); up.translate(r * 1.05, armH / 2, 0);
    arm.add(new THREE.Mesh(up, mat(col.leaf[2])));
    const tip = ball(r * 0.5, col.leaf[3], 1, 0.7, 1, 1); tip.position.set(r * 1.05, armH, 0); arm.add(tip);
    g.add(arm);
    return g;
  }

  function sword_upright(pl, R, col) { // sansevieria / aloe: stiff upright pointed blades
    const g = new THREE.Group();
    const size = pl.canopy || 14;
    const geo = new THREE.ConeGeometry(1, 1, 4); geo.translate(0, 0.5, 0);
    for (let i = 0; i < 7; i++) {
      const m = new THREE.Mesh(geo, mat(col.leaf[i % 4], { roughness: 0.5 }));
      const H = size * (1.3 + R() * 0.7); m.scale.set(size * 0.13, H, size * 0.04);
      const a = i * 2.399; m.position.set(Math.cos(a) * size * 0.1, 0, Math.sin(a) * size * 0.1);
      m.rotation.order = 'YXZ'; m.rotation.y = a; m.rotation.x = 0.08 + R() * 0.12;
      g.add(m);
    }
    return g;
  }

  function trailing_succulent(pl, R, col) { // string of pearls: bead strands over the rim
    const g = new THREE.Group();
    const size = pl.canopy || 14; const potR = pl.potR || 6;
    const bead = new THREE.IcosahedronGeometry(size * 0.05, 1);
    for (let i = 0; i < 8; i++) {
      const m = new THREE.Mesh(bead, mat(col.leaf[i % 4])); const a = i * 2.399;
      m.position.set(Math.cos(a) * potR * 0.4, size * 0.06, Math.sin(a) * potR * 0.4); g.add(m);
    }
    for (let s = 0; s < 6; s++) {
      const a = (s / 6) * Math.PI * 2 + R() * 0.5; const len = 6 + Math.floor(R() * 5);
      for (let k = 0; k < len; k++) {
        const f = k / len; const r = potR * (0.5 + Math.min(1, f * 4) * 0.62);
        const m = new THREE.Mesh(bead, mat(col.leaf[(s + k) % 4]));
        m.position.set(Math.cos(a) * r, size * 0.05 - Math.max(0, f - 0.15) * size * 1.4, Math.sin(a) * r); g.add(m);
      }
    }
    return g;
  }

  function orchid_stalk(pl, R, col) { // phalaenopsis: flat leaves low, one arching stalk of flowers
    const g = new THREE.Group();
    const size = pl.canopy || 18;
    const leaf = new THREE.SphereGeometry(1, 7, 3);
    for (let i = 0; i < 4; i++) {
      const h = new THREE.Group(); h.rotation.y = i * Math.PI / 2 + 0.3;
      const m = new THREE.Mesh(leaf, mat(col.leaf[i % 4])); m.scale.set(size * 0.32, size * 0.03, size * 0.12);
      m.position.set(size * 0.24, 1.5, 0); m.rotation.z = 0.15; h.add(m); g.add(h);
    }
    const segs = 7; const H = size * 1.5; let prev = new THREE.Vector3(0, 0, 0);
    for (let k = 1; k <= segs; k++) {
      const f = k / segs; const p = new THREE.Vector3(Math.pow(f, 2.2) * size * 0.45, f * H, 0);
      const d = p.clone().sub(prev); const seg = stemTo(d.length(), 0.3, col.dark);
      seg.position.copy(prev); seg.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.clone().normalize()); g.add(seg);
      if (f > 0.55) {
        const fl = ball(size * 0.09, col.accent, 1, 0.5, 1, 0); fl.position.copy(p).add(new THREE.Vector3(0, -size * 0.04, size * 0.03)); g.add(fl);
      }
      prev = p;
    }
    return g;
  }

  function bushy_bloom(pl, R, col) { // geranium / begonia: leaf dome with flower clusters on top
    const g = new THREE.Group();
    const size = pl.canopy || 18;
    for (let i = 0; i < 12; i++) {
      const a = i * 2.399; const r = size * (0.1 + (i % 3) * 0.08);
      const m = ball(size * 0.13, col.leaf[i % 4], 1.2, 0.6, 1.2); m.position.set(Math.cos(a) * r, size * (0.15 + (i % 2) * 0.08), Math.sin(a) * r); g.add(m);
    }
    for (let c = 0; c < 4; c++) {
      const a = c * 1.57 + 0.4; const cl = new THREE.Group(); cl.position.set(Math.cos(a) * size * 0.14, size * 0.42, Math.sin(a) * size * 0.14);
      const st = stemTo(size * 0.12, 0.25, col.dark); st.position.y = -size * 0.12; cl.add(st);
      for (let f = 0; f < 5; f++) { const m = ball(size * 0.045, col.accent, 1, 1, 1, 0); m.position.set((R() - 0.5) * size * 0.08, (R() - 0.3) * size * 0.05, (R() - 0.5) * size * 0.08); cl.add(m); }
      g.add(cl);
    }
    return g;
  }

  function bulb_single(pl, R, col) { // tulip / hyacinth: a few long leaves, one stem, one flower
    const g = new THREE.Group();
    const size = pl.canopy || 14; const H = size * 1.4;
    const leaf = new THREE.SphereGeometry(1, 6, 4);
    for (let i = 0; i < 3; i++) {
      const h = new THREE.Group(); h.rotation.y = i * 2.1;
      const m = new THREE.Mesh(leaf, mat(col.leaf[i % 4])); m.scale.set(size * 0.07, size * 0.5, size * 0.02);
      m.position.set(size * 0.06, size * 0.45, 0); m.rotation.z = -0.22; h.add(m); g.add(h);
    }
    g.add(stemTo(H, 0.4, col.dark));
    const cupPts = [new THREE.Vector2(0.01, 0), new THREE.Vector2(size * 0.1, size * 0.05), new THREE.Vector2(size * 0.12, size * 0.16), new THREE.Vector2(size * 0.09, size * 0.24)];
    const cup = new THREE.Mesh(new THREE.LatheGeometry(cupPts, 6), mat(col.accent)); cup.position.y = H; g.add(cup);
    return g;
  }

  function unknown_cone(pl, R, col) { // not chosen yet: a plain faceted cone
    const g = new THREE.Group();
    const size = pl.canopy || 16;
    const geo = new THREE.ConeGeometry(size * 0.35, size * 0.9, 6); geo.translate(0, size * 0.45, 0);
    g.add(new THREE.Mesh(geo, mat(col.leaf[0], { roughness: 0.9 })));
    return g;
  }

  function moss_mat(pl, R, col) { // cushion moss: low bumpy mat over the soil
    const g = new THREE.Group();
    const potR = pl.potR || 6;
    for (let i = 0; i < 14; i++) {
      const a = i * 2.399; const r = Math.sqrt(i / 14) * potR * 0.8;
      const m = ball(potR * 0.3, col.leaf[i % 4], 1, 0.45, 1, 1); m.position.set(Math.cos(a) * r, 0.4, Math.sin(a) * r); g.add(m);
    }
    return g;
  }

  function bonsai(pl, R, col) { // bent trunk with flat foliage pads
    const g = new THREE.Group();
    const size = pl.canopy || 18;
    const a = stemTo(size * 0.45, size * 0.07, 0x7a5c44); a.rotation.z = 0.35; g.add(a);
    const top = new THREE.Vector3(-Math.sin(0.35) * size * 0.45, Math.cos(0.35) * size * 0.45, 0);
    const b = stemTo(size * 0.4, size * 0.05, 0x7a5c44); b.position.copy(top); b.rotation.z = -0.6; g.add(b);
    const pads = [[top.x - size * 0.12, top.y, 0, 0.9], [top.x + size * 0.22, top.y + size * 0.3, 0, 1], [top.x + size * 0.05, top.y + size * 0.15, size * 0.12, 0.7]];
    pads.forEach(function (p, i) { const m = ball(size * 0.18 * p[3], col.leaf[i % 4], 1.4, 0.45, 1.1, 1); m.position.set(p[0], p[1], p[2]); g.add(m); });
    return g;
  }

  // Smallest width (cm) a plant is drawn at; the measured value itself is not changed (D84, owner set 5 in D85).
  // B2 (D89): a plant with a short tag (its place, e.g. "2-2") shows only the tag until it is picked; then name + tag
  function labelText(l, on) { return l.tag ? (on ? l.name + ' ' + l.tag : l.tag) : l.name; }
  const MIN_DRAW_CM = 5;
  // Width a plant is drawn at: its measured width, at least MIN_DRAW_CM; none = the shape's own default.
  function drawnCanopy(cm) { return cm ? Math.max(MIN_DRAW_CM, cm) : undefined; }

  const BUILD = {
    broad_leaf: broad_leaf, fern: fern, vine: vine, palm_tree: palm_tree,
    rosette: rosette, upright_herb: upright_herb, grass_blade: grass_blade,
    bush_fruit: bush_fruit, low_runner: low_runner, vine_trellis: vine_trellis,
    compact_rosette: compact_rosette, cactus: cactus, sword_upright: sword_upright, trailing_succulent: trailing_succulent,
    orchid_stalk: orchid_stalk, bushy_bloom: bushy_bloom, bulb_single: bulb_single,
    unknown_cone: unknown_cone, moss_mat: moss_mat, bonsai: bonsai
  };
  // the old mockup (app.js) still passes crop ids
  const LEGACY_SHAPE = { alocasia: 'broad_leaf', bostonfern: 'fern', tomato: 'bush_fruit', lettuce: 'rosette', succulent: 'compact_rosette', perilla: 'upright_herb' };

  function colorsOf(pl) {
    const base = new THREE.Color(pl.color || PAL.greens[0]);
    const leaf = [0, 0.05, -0.04, 0.025].map(function (d) { return base.clone().offsetHSL(0, 0, d).getHex(); });
    return { leaf: leaf, dark: base.clone().offsetHSL(0, 0, -0.1).getHex(), accent: pl.accent || base.clone().offsetHSL(0, 0, 0.12).getHex() };
  }
  function makePlant(pl, R) {
    const make = BUILD[pl.shape] || BUILD[LEGACY_SHAPE[pl.crop]] || unknown_cone;
    return make(pl, R, colorsOf(pl));
  }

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
      // a small plant is drawn at least MIN_DRAW_CM wide so its shape stays recognisable (D84, D85); the label keeps pl.name
      pl = Object.assign({}, pl, { canopy: drawnCanopy(pl.canopy) });
      const R = rnd(hashStr(pl.id));
      const potR = Math.max(4, Math.min(8, (pl.canopy || 20) * 0.22)); const potH = potR * 1.5;
      const grp = new THREE.Group();
      const x = Math.max(-W / 2 + potR + 1, Math.min(W / 2 - potR - 1, pl.x != null ? pl.x : (idx - 1) * 14));
      const z = Math.max(-D / 2 + potR + 1, Math.min(D / 2 - potR - 1, pl.z != null ? pl.z : 0));
      grp.position.set(x, bedH, z);
      grp.add(makePot(potR, potH, PAL.pots[idx % PAL.pots.length]));
      const p = shade(makePlant(Object.assign({ potR: potR }, pl), R)); p.position.y = potH * 0.93; grp.add(p);
      grp.userData.plantId = pl.id;
      grp.traverse(function (o) { o.userData.plantId = pl.id; });
      const box = new THREE.Box3().setFromObject(grp);
      // invisible tap area for small plants only, so a phone tap finds them (B0, 44 px goal);
      // larger plants get none: a tall invisible volume would hide the plants behind it
      const hitR = 8, hitH = box.max.y - bedH;
      if ((pl.canopy || 20) < 12) {
        const hit = new THREE.Mesh(new THREE.CylinderGeometry(hitR, hitR, hitH, 12),
          new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false }));
        hit.position.y = hitH / 2; hit.userData.plantId = pl.id; grp.add(hit);
      }
      if (pl.status === 'check') {                              // B2: a "needs check" ring on the pot rim
        const ring = new THREE.Mesh(new THREE.TorusGeometry(potR + 0.8, 0.7, 8, 32), std(0xf2c14e, { roughness: 0.6 }));
        ring.rotation.x = Math.PI / 2; ring.position.y = potH + 0.2; ring.userData.plantId = pl.id; grp.add(ring);
      }
      scene.add(grp); pickables.push(grp);
      maxH = Math.max(maxH, box.max.y);
      labels.push({ id: pl.id, name: pl.name, tag: pl.tag, status: pl.status, anchor: new THREE.Vector3(x, box.max.y + 2, z) });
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
      const el = document.createElement('div'); el.className = 'v-label' + (l.status === 'check' ? ' check' : ''); el.textContent = labelText(l, false); labelLayer.appendChild(el); return el;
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
        labelEls.forEach(function (el, i) { const on = built.labels[i].id === id; el.classList.toggle('on', on); el.textContent = labelText(built.labels[i], on); });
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

  // One plant in its pot on a plain background, as an image (registration preview and legend, D83).
  // Its own small renderer, so it works while the greenhouse viewer is mounted.
  let thumbR = null;
  function thumb(shape, color, accent, px) {
    px = px || 96;
    if (!thumbR) { thumbR = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true }); }
    thumbR.setPixelRatio(1); thumbR.setSize(px, px, false);
    const scene = new THREE.Scene();
    scene.add(new THREE.HemisphereLight(0xf3f6ff, 0xd9d2c3, 0.75));
    const sun = new THREE.DirectionalLight(0xffffff, 0.7); sun.position.set(30, 60, 40); scene.add(sun);
    const potR = 6, potH = 9;
    const grp = new THREE.Group(); grp.add(makePot(potR, potH, PAL.pots[1]));
    const pl = makePlant({ id: shape, shape: shape, color: color, accent: accent, potR: potR }, rnd(hashStr(shape)));
    pl.position.y = potH * 0.93; grp.add(pl); scene.add(grp);
    const box = new THREE.Box3().setFromObject(grp); const ctr = box.getCenter(new THREE.Vector3());
    const r = box.getSize(new THREE.Vector3()).length() * 0.5;
    const cam = new THREE.PerspectiveCamera(30, 1, 1, 1000);
    cam.position.set(ctr.x + r * 1.6, ctr.y + r * 1.25, ctr.z + r * 2.6); cam.lookAt(ctr);
    thumbR.render(scene, cam);
    const url = thumbR.domElement.toDataURL('image/png');
    scene.traverse(function (o) {
      if (o.geometry) o.geometry.dispose();
      if (o.material) { (Array.isArray(o.material) ? o.material : [o.material]).forEach(function (m) { m.dispose(); }); }
    });
    return url;
  }

  return { mount: mount, unmount: unmount, thumb: thumb, shapes: Object.keys(BUILD), drawnCanopy: drawnCanopy, MIN_DRAW_CM: MIN_DRAW_CM };
})();
