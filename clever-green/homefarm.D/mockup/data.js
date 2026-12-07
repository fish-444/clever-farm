/* Fake data for the wireframe only. Nothing here is a real record (except the owner's demo photos). */
window.FAKE = (function () {
  const TODAY = '2026-11-25';

  // Same shape as the proposed config/crops.json (docs/20_ui_spec.md §8, D20). Grows with updates.
  const CROPS_CONFIG = {
    version: 1,
    crops: [
      { id: 'alocasia', label: '관엽 (알로카시아)', group: '관엽', order: 1,
        photo_models: { canopy: 'canopy_detector_v14', leaf_count: 'leaf_box_detector_v14', stage: 'roboflow_july', colour: 'leafcolor_box' },
        solution_topics: ['물주기', '비료', '온습도', '빛 조절', '화분갈이', '지지대'] },
      { id: 'bostonfern', label: '관엽 (보스턴고사리)', group: '관엽', order: 2, photo_models: {},
        solution_topics: ['물주기', '온습도', '빛 조절', '화분갈이'] },
      { id: 'tomato', label: '토마토', order: 3,
        photo_models: { truss: 'tomato_top_nonboard_v4' },
        solution_topics: ['물주기', '비료', '지지대', '빛 조절', '온습도', '화분갈이'] },
      { id: 'lettuce', label: '상추', order: 4, photo_models: {}, solution_topics: ['물주기', '빛 조절', '온습도', '비료'] },
      { id: 'succulent', label: '다육이', order: 5, photo_models: {}, solution_topics: ['물주기', '빛 조절', '화분갈이'] },
      { id: 'perilla', label: '깻잎', order: 6, photo_models: {}, solution_topics: ['물주기', '빛 조절', '비료', '지지대'] }
    ]
  };

  // D26: four demo cases. The sentences are the target output of a future model, shown as "시연 결과".
  // mark: hand-placed overlay in % of the photo (caption "시연용 표시").
  const CASES = [
    { id: 1, crop: 'alocasia', plant: 'p2', photo: 'demo/photos/case1_alocasia_leaning.jpg', type: 'plant',
      sees: '줄기(주경)·잎자루가 한쪽으로 기울어 있음', solution: '지지대를 설치해 주세요', topic: '지지대',
      why: '줄기가 잎 무게를 버티지 못해 기울었을 수 있음', pic: 'demo/solutions/case1_stake.png',
      mark: { shape: 'ellipse', cx: 47, cy: 58, rx: 22, ry: 26 } },
    { id: 2, crop: 'bostonfern', plant: 'p7', photo: 'demo/photos/case2_bostonfern_dead_leaflets.jpg', type: 'plant',
      sees: '일부 잎(소엽)이 갈색으로 말라 죽음', solution: '물을 줄 때 잎에 물이 닿지 않게 하고, 물을 준 뒤 환기를 잘해 주세요', topic: '물주기',
      why: '잎에 물이 남고 공기가 잘 안 통해 소엽이 상했을 수 있음', pic: 'demo/solutions/case2_water_base_ventilate.png',
      mark: { shape: 'ellipse', cx: 48, cy: 47, rx: 13, ry: 12 } },
    { id: 3, crop: 'tomato', plant: 'p3', photo: 'demo/photos/case3_tomato_rootbound_side.jpg', type: 'root',
      sees: '화분 벽 전체에 뿌리가 가득 참', solution: '화분갈이를 해 주세요', topic: '화분갈이',
      why: '화분이 작아 뿌리가 더 뻗을 자리가 없을 수 있음', pic: 'demo/solutions/case3_repot.png',
      mark: { shape: 'rect', x: 21, y: 20, w: 58, h: 66 } },
    { id: 4, crop: 'alocasia', plant: 'p1', photo: 'demo/photos/case4_alocasia_leaf_burn.jpg', type: 'plant',
      sees: '잎 한쪽 끝이 갈색으로 탐', solution: '빛을 약하게 해 주세요', topic: '빛 조절',
      why: '강한 빛에 잎이 탔을 수 있음', pic: 'demo/solutions/case4_less_light.png',
      mark: { shape: 'ellipse', cx: 30, cy: 33, rx: 11, ry: 17 } }
  ];

  const greenhouses = [
    { id: 'ghA', name: '예시 온실 A', w: 70, d: 40, light: '인공광', memo: '선반 위 LED, 하루 12시간 (예시)' },
    { id: 'ghB', name: '예시 온실 B', w: null, d: null, light: '창가', memo: '남향 창 (예시)' },
    { id: 'ghC', name: '예시 온실 C (비어 있음)', w: 40, d: 25, light: '둘 다', memo: '빈 온실 예시' },
    { id: 'ghX', name: '예시 — homefarm A 레일 온실', w: null, d: null, light: '인공광', memo: '나중 단계 (D11). 지금은 이름만', later: true }
  ];

  const plants = [
    { id: 'p1', gh: 'ghA', name: '알로카시아 1', crop: 'alocasia', x: -15, z: 6, leaf: 7, canopy: 26,
      stage: { shoot: 1, mature: 5, old: 1 }, stageOk: true, lastPhoto: '2026-11-24', water: { last: '2026-11-21', next: '2026-11-28', profile: true } },
    { id: 'p2', gh: 'ghA', name: '알로카시아 2', crop: 'alocasia', x: -6, z: 12, leaf: 4, canopy: 20,
      stageOk: false, lastPhoto: '2026-11-22', water: { last: '2026-11-20', next: '2026-11-25', profile: true } },
    { id: 'p3', gh: 'ghA', name: '토마토 1', crop: 'tomato', x: 8, z: -12, truss: 2, trussFirst: '2026-11-19', canopy: 18, leafManual: 11,
      lastPhoto: '2026-11-23', water: { last: '2026-11-24', next: null } },
    { id: 'p4', gh: 'ghB', name: '상추', crop: 'lettuce', x: -14, z: 0, leaf: 12, canopy: 18, lastPhoto: '2026-11-25', water: { last: '2026-11-24', next: null } },
    { id: 'p5', gh: 'ghB', name: '다육이', crop: 'succulent', x: 0, z: 6, leaf: 14, canopy: 10, lastPhoto: '2026-11-18', water: { last: '2026-11-10', next: null } },
    { id: 'p6', gh: 'ghB', name: '깻잎', crop: 'perilla', x: 15, z: -4, leaf: 10, canopy: 20, lastPhoto: '2026-11-21', water: { last: '2026-11-23', next: null } },
    { id: 'p7', gh: 'ghB', name: '보스턴고사리', crop: 'bostonfern', x: 2, z: -10, leaf: 12, canopy: 22, lastPhoto: '2026-11-25', water: { last: '2026-11-22', next: null } }
  ];

  // kind: photo | comment | water | care (care = D13 log)
  const events = [
    { date: '2026-11-03', gh: 'ghA', plant: 'p1', kind: 'photo', text: '사진 1장 · 잎 6' },
    { date: '2026-11-05', gh: 'ghA', plant: 'p1', kind: 'care', type: '비료', text: '액체비료 희석해서 줌', amount: '10 mL' },
    { date: '2026-11-07', gh: 'ghB', plant: 'p4', kind: 'water', text: '물주기' },
    { date: '2026-11-10', gh: 'ghB', plant: 'p5', kind: 'water', text: '물주기' },
    { date: '2026-11-12', gh: 'ghA', plant: 'p3', kind: 'care', type: '지지대', text: '대나무 지지대 세움' },
    { date: '2026-11-14', gh: 'ghA', plant: null, kind: 'comment', text: 'LED 높이를 5 cm 올림' },
    { date: '2026-11-16', gh: 'ghB', plant: 'p6', kind: 'care', type: '화분갈이', text: '12 cm 화분으로 옮김' },
    { date: '2026-11-19', gh: 'ghA', plant: 'p3', kind: 'photo', text: '사진 1장 · 보이는 꽃 화방 1 (처음 보임)' },
    { date: '2026-11-20', gh: 'ghA', plant: 'p2', kind: 'water', text: '물주기' },
    { date: '2026-11-21', gh: 'ghA', plant: 'p1', kind: 'water', text: '물주기' },
    { date: '2026-11-21', gh: 'ghB', plant: 'p6', kind: 'photo', text: '사진 1장' },
    { date: '2026-11-22', gh: 'ghA', plant: 'p2', kind: 'photo', text: '사진 1장 · 잎 4' },
    { date: '2026-11-22', gh: 'ghB', plant: 'p7', kind: 'water', text: '물주기' },
    { date: '2026-11-23', gh: 'ghA', plant: 'p3', kind: 'photo', text: '사진 1장 · 보이는 꽃 화방 2' },
    { date: '2026-11-23', gh: 'ghB', plant: 'p6', kind: 'water', text: '물주기' },
    { date: '2026-11-24', gh: 'ghA', plant: 'p1', kind: 'photo', text: '사진 1장 · 잎 7 (새 잎 1)' },
    { date: '2026-11-24', gh: 'ghA', plant: 'p1', kind: 'comment', text: '새 잎이 말려서 올라옴' },
    { date: '2026-11-24', gh: 'ghA', plant: 'p3', kind: 'water', text: '물주기' },
    { date: '2026-11-24', gh: 'ghA', plant: 'p1', kind: 'care', type: '비료', text: '반 농도로 줌', amount: '5 mL' },
    { date: '2026-11-24', gh: 'ghB', plant: 'p4', kind: 'water', text: '물주기' },
    { date: '2026-11-25', gh: 'ghB', plant: 'p4', kind: 'photo', text: '사진 1장' },
    { date: '2026-11-25', gh: 'ghB', plant: 'p7', kind: 'photo', text: '사진 1장 · 갈색 소엽 보임' }
  ];

  const scans = [
    { id: 'sc1', gh: 'ghA', date: '2026-11-17', found: 3, registered: 3, photo: null },
    { id: 'sc2', gh: 'ghA', date: '2026-11-10', found: 2, registered: 2, photo: null }
  ];

  // D29 shelf scan demo: fixed hand-placed boxes on demo/photos/shelf_example.jpg (% of photo).
  const SHELF = {
    photo: 'demo/photos/shelf_example.jpg', w: 1200, h: 900,
    boxes: [
      { n: 1, x: 7, y: 0, w: 19, h: 30, crop: 'alocasia', name: '알로카시아 1', link: 'p1', keep: true },
      { n: 2, x: 21, y: 6, w: 21, h: 62, crop: 'alocasia', name: '알로카시아 3', link: 'new', keep: true },
      { n: 3, x: 33, y: 18, w: 42, h: 72, crop: 'alocasia', name: '알로카시아 4', link: 'new', keep: true },
      { n: 4, x: 67, y: 0, w: 15, h: 40, crop: 'alocasia', name: '알로카시아 5', link: 'new', keep: true },
      { n: 5, x: 82, y: 4, w: 18, h: 32, crop: 'alocasia', name: '알로카시아 6', link: 'new', keep: true },
      { n: 6, x: 63, y: 47, w: 37, h: 53, crop: 'bostonfern', name: '보스턴고사리 2', link: 'new', keep: true },
      { n: 7, x: 0, y: 60, w: 11, h: 24, crop: 'alocasia', name: '빈 화분', link: 'new', keep: false, note: '식물 아님' }
    ],
    extra: { n: 8, x: 8, y: 33, w: 14, h: 22, crop: 'alocasia', name: '알로카시아 7', link: 'new', keep: true, manual: true }
  };

  const stock = [
    { id: 's1', name: '액체비료 (예시)', amount: 235, unit: 'mL', memo: '1000배 희석' },
    { id: 's2', name: '플라스틱 화분 12 cm', amount: 4, unit: '개', memo: '' },
    { id: 's3', name: '배양토', amount: 3, unit: 'L', memo: '' },
    { id: 's4', name: '대나무 지지대', amount: 6, unit: '개', memo: '60 cm' }
  ];

  const imports = [
    { file: 'data/features/canopy_features.csv', at: '예시 11-25 09:10', rows: 128, status: '정상' },
    { file: 'data/features/leaf_features.csv', at: '예시 11-25 09:10', rows: 904, status: '정상' },
    { file: 'data/features/plant_summary.csv', at: '—', rows: 0, status: '파일 없음' }
  ];

  return { TODAY, CROPS_CONFIG, CASES, greenhouses, plants, events, scans, SHELF, stock, imports };
})();
