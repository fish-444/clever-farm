# Open choices for the owner (2026-12-06)

Nothing below is decided. "Recommended" is a suggestion only. Details: `D0_REPORT.md`, `C0_REPORT.md`.

## First

| Id | Question | Options |
|---|---|---|
| O-FIX-1 | Apply the one-line fix now (`scan_engine.py:167` → `other`)? | (a) yes, now: nothing auto-registers as Alocasia, every new plant asks for its crop once — recommended while no classifier exists; (b) no, wait for the classifier; (c) yes, but only after D has a foliage choice other than Alocasia in its crop list |
| O-USE-1 | Is the model meant for commercial use (CLEVER-GREEN as a paid or public service)? | (a) yes or maybe → only sources marked commercial-safe; (b) research / personal for now → wider choice, to be redone before any release |

## iNaturalist

| Id | Question | Options |
|---|---|---|
| O-IN-1 | Terms of Use clause on commercial AI training (could not be read from here) | (a) the owner opens https://www.inaturalist.org/pages/terms and reads the AI clause, then decides — recommended; (b) use iNaturalist photos for **testing only**, never training; (c) do not use; (d) ask iNaturalist by email (a forum user reported no answer) |
| O-IN-2 | Include photos that are not "cultivated"? | (a) cultivated only, ~7,450 observations, closest to pots but labels less checked; (b) all, ~35,300, many outdoor plants; (c) cultivated for the test set, all for training |
| O-IN-3 | Photo size | (a) medium 500 px, ~0.17 MB each — enough for a frozen-feature classifier; (b) large 1024 px, ~0.6 MB each |
| O-IN-4 | Extra genera beyond the 21 listed | (a) keep the list; (b) add more for diversity (e.g. Schefflera, Begonia, ferns, succulents, palms) |

## Open Images

| Id | Question | Options |
|---|---|---|
| O-OI-0 | Use it at all in this step? (the addendum makes it optional) | (a) later; (b) now, `Flowerpot` for pot boxes; (c) now, also `Houseplant` crops as generic not-Alocasia |
| O-OI-1 | How many images | (a) all (likely 6–10 GB); (b) a cap, e.g. validation + test splits only first (about 2k boxes, well under 1 GB) — recommended as a first look |
| O-OI-2 | Drop `IsGroupOf` and `IsDepiction` boxes? | yes / no |
| O-OI-3 | Drop images that also contain a person or face box? | yes (recommended) / no |
| O-OI-4 | Accept "listed as CC BY 2.0, not verified by Google" as good enough? | yes / no / yes for training only, never re-published |

## Roboflow "Houseplants Image Detection"

| Id | Question | Options |
|---|---|---|
| O-RF-1 | Run the 30-image provenance check (needs 30 images in a temp folder outside OneDrive, deleted after)? Pass rule? | (a) run; any stock / shop hit = set not used for training; (b) run; owner judges from the table; (c) skip the set |
| O-RF-2 | If used: where | B fork in the owner's Roboflow workspace / A Kaggle private |

## Mendeley "Indoor Plant Varieties"

| Id | Question | Options |
|---|---|---|
| O-MD-1 | Include it? Licence is confirmed (CC BY 4.0, authors' own phone photos, 0.77 GB) | (a) yes, as held-out test for not-Alocasia (phone, nursery) — recommended; (b) yes, for training; (c) no |

## Storage and mapping

| Id | Question | Options |
|---|---|---|
| O-ST-1 | Storage per source | A Kaggle private dataset (repeatable) / C stream by id (nothing stored, may not repeat) / B Roboflow fork (Roboflow set only) |
| O-MAP-1 | Open Images `Houseplant` box vs our leaf-only canopy box | (a) not used as canopy; (b) separate "plant + pot" class; (c) proposals corrected by hand |
| O-MAP-2 | Open Images `Flowerpot` → pot box | (a) as is; (b) only in images that also have a `Houseplant` box |

## Classifier and tests

| Id | Question | Options |
|---|---|---|
| O-CL-1 | Where to compute features | (a) Kaggle (no install on the PC); (b) install `open_clip_torch` in `.venvs/homefarm_c` and download BioCLIP 2 (1.71 GB, outside OneDrive) |
| O-CL-2 | Models | (a) both DINOv2 and BioCLIP 2, compared — as in the addendum; (b) one only |
| O-CL-3 | Alocasia test split | (a) whole session `alocasia_2026-12-02` as test; (b) another split by session the owner names |
| O-CL-4 | Photos of other plants (capture guide, `C0_REPORT.md` section 4) | when and where; until then every not-Alocasia result says "tested on public photos only" |
| O-D-1 | D has no foliage crop other than Alocasia to pick | (a) pass to D as a request (e.g. "관엽 (기타)"); (b) leave |
