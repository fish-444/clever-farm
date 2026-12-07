# CLI ADDENDUM — homefarm D mockup rev 3: "식물장 스캔" (register a whole shelf at once) (2026-11-25)

Read together with `CLI_PROMPT_HOMEFARM_D_MOBILE_UI_MOCKUP_REV3_DEMO_CASES_CLEANUP_2026-11-25.md`. Do it **in the same rev 3 run** (if rev 3 is already finished, do this as a short follow-up with the same rules: static mockup, no server/DB/install, nothing edited outside `homefarm.D`, one LOG line). Add **D29** to `docs/decisions.md`.

---

## D29 — "식물장 스캔" button in each greenhouse

The owner wants a **"식물장 스캔"** button in the greenhouse screen that registers **all plants on the shelf from one photo**, the way the alocasia-farm app's scan does.

### Before designing, read (read-only)
In `homefarm.C/alocasiafarm/alocasia-farm/`: the scan flow in `static/index.html` and `main.py` (scan upload, how canopies become plants, `pots`, `scans` with `kind`, how a re-scan matches existing plants, `focus_on_center_canopy` / `_canopy_owner`). Describe it in `docs/20_ui_spec.md` in 5–8 lines. **Do not change the grouping rules**; D's screen only calls what the app already does (API names stay "API 미정 (C 시연 단계 뒤)" until `homefarm.C/docs/app_api.md` exists).

### Where
- S1-1 온실 상세: a clear **"식물장 스캔"** button at the top of the screen (visible on every tab), and as the main action in an empty greenhouse ("식물장 사진 한 장으로 식물을 한 번에 등록하세요").
- The existing **스캔** tab becomes the **scan history** of that greenhouse (date, photo thumbnail, plants found / registered). The button starts a new scan.

### Flow (screens S1-1-scan-1…4)
1. **사진:** take or choose one photo of the whole shelf (tip line: "선반 전체가 한 장에 나오게, 위에서 약간 비스듬히").
2. **찾은 식물:** the photo with a numbered box per plant found, and a list under it. For each: checkbox (keep / not a plant), crop (from `config/crops.json`), name (prefilled "알로카시아 3" style), and **새 식물 / 기존 식물과 연결** (dropdown of this greenhouse's plants). On a re-scan, plants the app matches to existing ones are pre-linked and marked "기존".
3. **확인:** summary ("새로 3 · 기존 5 · 제외 1") → **"전체 등록"**.
4. **결과:** the plants appear in the 식물 tab and as pots in the 3D view at their positions; each new plant's calendar gets the scan photo as its first record; the scan appears in the 스캔 history.
- The user can add a plant the scan missed by drawing a box (mockup: an "직접 추가" button that drops a fake box).
- Engine line under "근거 보기" only (D27): Alocasia canopies from the local v14 canopy detector; other crops "사진 분석 모델 없음 — 직접 확인". In the mockup all boxes are fixed fake overlays with the caption **"시연용 표시"**.

### Mockup data
- Example photo: copy **one** whole-shelf Alocasia photo from `homefarm.C/data/sorted/` (a `foliage_whole` one; read-only on the C side, copy only) to `mockup/demo/photos/shelf_example.jpg`, resized to ≤ 1200 px. If you cannot tell which one is a whole-shelf photo, use a plain drawn placeholder and say so in the report.
- 5–8 fake boxes placed by hand on that photo; one marked "기존", one unchecked as "식물 아님".

### Screens to shoot (390 px)
`S1-1_scan_button.png`, `S1-1-scan-1.png` … `S1-1-scan-4.png`, `S1-1_scan_history.png`, `S1-1_3d_after_scan.png`.

### Report
Add to the rev 3 report: where the button is, the four steps in one line each, how re-scan linking works in the app (from the code), and any open question.
