# C0 report — stop "everything is Alocasia" at shelf registration

Date: 2026-12-06. Status: **read-only findings and proposals.** No code changed, nothing trained, nothing installed.
Addendum: `CLI_ADDENDUM_HOMEFARM_C_CROP_TYPE_GOAL_STOP_ALL_ALOCASIA_ON_SHELF_REGISTER_2026-12-06.md`. Licences and sizes: `D0_REPORT.md`.

## C0-a. Why every plant is Alocasia

It is a plain hard-coded value. There is no crop classifier anywhere in the path.

| Where | What |
|---|---|
| `homefarm.D/api/scan_engine.py:167` | `"crop_type": "alocasia"` for every canopy box |
| `homefarm.D/api/scan_engine.py:168`, `:174` | `crop_prob` and `confidence_parts.crop` = the canopy detector's score (not a crop score) |
| `homefarm.D/api/scan_engine.py:14` | docstring: "Crop: always alocasia (canopy v14 was trained on Alocasia only)" |
| `homefarm.D/web/lib/scan/crops.json` (`contract_crop_map`) | `alocasia → alocasia`, `tomato → tomato`, `other → null` |
| `homefarm.D/web/lib/scan/logic.ts:203`, `:212` | `null` crop → the item is always `needs_check` ("종류 확인 필요") |
| `homefarm.D/web/lib/scan/logic.ts:211` | a re-scanned `same_plant` takes the crop of the registered plant |
| `homefarm.D/web/components/scan/greenhouse-view.tsx:107`, `:115` | 3D view falls back to `"alocasia"` when the crop is empty (display only) |
| `homefarm.D/supabase/migrations/20261204094106_shelf_scan_state.sql:24–26` | the DB default `'alocasia'` was already removed; empty crop is stored as NULL |

Not a cause: detector class name (the class is `canopy`), config, DB default.

**Minimal fix (option, not applied):** line 167 → `"other"`, and the crop score → 0. One line plus its test (`api/tests/test_scan_engine.py:88`).
The web side already handles `other`. Effect: nothing is registered as Alocasia without the owner; **every new plant asks for the crop once**,
including the owner's real Alocasia. Plants already registered are not asked again on re-scan.

## C0-b. Does the canopy detector box non-Alocasia plants? (plan)

Unknown today: canopy v14 saw 175 Alocasia photos only. If it misses other plants, the classifier never sees them, and they are simply absent from the scan.

| Set | Source | When |
|---|---|---|
| P1 | held-out public phone photos of potted non-Alocasia plants: Mendeley originals (confirmed licence) and, if allowed, iNaturalist cultivated | after the download approval |
| P2 | the owner's photos from a greenhouse, shop or nursery (section 4) | later |

Per set: run canopy v14 (Kaggle, or CPU on a small sample), a person counts plants visible, then per photo: boxed / missed / merged (one box over several plants) / extra box.
Reported per genus. No pass mark is proposed. If many are missed, registration of those plants needs canopy data for other plants too; options then:
(a) add other-genus canopy labels (Open Images `Houseplant` as proposals, corrected by hand), (b) keep "Alocasia only" stated in the app, (c) both.

## C0-c. Classifier design (proposal, nothing trained)

- **Input:** the canopy crop the app already cuts (`data/crops/foliage_canopy_v1/`, 1,016 crops, margin 0.15).
- **Positives:** the owner's Alocasia canopy crops.
- **Negatives:** licence-checked public photos, cut to crops the same way. Diversity before species count; look-alike aroids on purpose
  (Colocasia, Xanthosoma, Caladium, Philodendron, Anthurium, Monstera, Syngonium); some pot-only and non-plant crops (Open Images `Flowerpot`).
- **Models to compare (both frozen, no fine-tuning):**

| Model | Licence | Local state (`.venvs/homefarm_c`, torch 2.15 CPU) | Use |
|---|---|---|---|
| DINOv2 (ViT-S/B) + linear or kNN probe | Apache-2.0 | loadable with installed `transformers` / `timm`; weights not downloaded | Alocasia vs not |
| BioCLIP 2 (ViT-L/14) zero-shot and probe | MIT (weights and code) | **`open_clip_torch` not installed**; weights 1.71 GB; CPU speed not measured | Alocasia vs not, and `species_suggestion` |

  Running either needs an approved install or a Kaggle run. Features can be computed on Kaggle and only small tables brought back.
- **`species_suggestion`:** BioCLIP 2 zero-shot, top 3 genus names with scores, `is_proposal: true`, never used to register. No threshold.
- **Open-set cut:** a table of coverage (share answered `alocasia` or `not_alocasia`) against error, per test set, over a range of cuts. The owner picks where `unknown` starts.
- **Known trap:** positives are the owner's shelf, negatives are other people's photos. A model can learn "this shelf / this camera" instead of "Alocasia".
  Checks: public Alocasia photos (iNaturalist, Roboflow `Alocasia` class) as extra positives in the test, and set P2 later.

### Output contract (proposal)

```json
"crop_type": {
  "value": "alocasia | not_alocasia | unknown",
  "score": 0.0,
  "source": "model name and version",
  "is_proposal": true,
  "registration_status": "auto | needs_check",
  "species_suggestion": [{"name": "Philodendron", "score": 0.0, "is_proposal": true}]
}
```

`alocasia` → `auto`; `not_alocasia` → `needs_check` (the user picks the crop); `unknown` → `needs_check` ("확인 필요").

**What D must change later (no change now):** today D expects a string `crop_type` in {`alocasia`, `tomato`, `other`} and a number `crop_prob`
(`web/lib/scan/contract.ts:7`, `:28–29`). To carry the new contract D needs: the two new values mapped to an empty crop,
two different one-line reasons ("알로카시아가 아닌 것 같아요 — 종류를 골라 주세요" / "종류 확인 필요"), and the suggestion shown as a hint in the crop picker only.
D's crop list has no foliage crop other than Alocasia (`crops.json`: alocasia, tomato, lettuce, succulent, perilla), so a not-Alocasia foliage plant has nothing fitting to pick.

## 3. Test sets

| Side | Set | Split rule | Label on results |
|---|---|---|---|
| Alocasia | owner's canopy crops | by capture session; the same plant never in train and test. Sessions today: `alocasia_2026-07_08`, `alocasia_2026-12-02` — with two sessions the test side is one whole session | own photos |
| Not Alocasia, public | held out before any training; split by observer (iNaturalist) or by source (Mendeley whole set as test is possible); size per genus reported after listing | by observer / source | "tested on public photos only" |
| Not Alocasia, own | section 4 photos | test only at first | own photos |

Per-genus sizes cannot be given before the listing run; upper bounds are the cultivated counts in `D0_REPORT.md` section 2.

## 4. Capture guide for other plants (proposal for the owner)

1. Ask the place first (school greenhouse, plant shop, nursery). No people, price tags or shop names in the frame where possible.
2. 30–60 potted plants that are not Alocasia. At least 8 genera. Include other aroids if present: Philodendron, Monstera, Anthurium, Syngonium, Colocasia, Caladium, Epipremnum.
3. Each plant: 2–3 photos — front at shelf height, slightly from above, one from the side. Phone held as in normal use, no zoom, normal light.
4. 10 or more photos with several pots side by side on a shelf or bench, taken like a shelf scan.
5. A few Alocasia at that place too, if any (Alocasia away from the owner's shelf is the most useful check of all).
6. Note the plant name from the label when there is one (a photo of the label right after the plant is enough).
7. Into `data/phone/<new session>/raw/` by the usual ingest. Use: **test only** at first; a later move of part of it to training is the owner's decision, split by plant.

## 5. Order proposed (each step waits for approval)

1. Decide the minimal fix (C0-a) — it does not depend on any data.
2. Licence choices (`OPEN_CHOICES.md`), then listing runs (manifests only, no images).
3. C0-b check on set P1.
4. Features and the coverage / error table; the owner picks the cut.
