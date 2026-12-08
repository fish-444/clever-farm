# Homefarm C/D — crop-type work: results so far (2026-12-06 to 2026-12-07)

Written by Claude Code for a discussion with Claude chat. Everything below was measured or done in this work unless marked "not checked".
No training has been done. No threshold has been chosen. The next step (a classifier plan) needs the owner's approval first.

## 1. The problem

- The shelf-scan app (homefarm.D, CLEVER-GREEN) registered every detected plant as Alocasia.
- The owner grows only Alocasia now, but other foliage plants must not be registered as Alocasia.
- Target: a crop-type decision `alocasia` / `not_alocasia` / `unknown`, plus an optional species suggestion that is never used for registration.

## 2. Cause and the fix already made (D74)

- Cause: `api/scan_engine.py` returned a hard-coded `crop_type: "alocasia"`. There was no classifier at all.
- Fix (decision D74): the engine now returns `crop_type: "other"`, `crop_prob: null`; the web app shows such plants as "needs check" and offers a new crop entry `foliage_other`.
- Tests after the fix: API pytest 51 passed, 1 skipped; web vitest 87 passed; type check and lint pass.
- Not checked: `npm run build`, and the signed-in screen in a browser. The change was uncommitted on 2026-12-06 (state not re-checked since).

## 3. Owner decisions in force

| Topic | Decision |
|---|---|
| Use | Non-commercial for now. Every source carries `commercial_ok` (true / false / unconfirmed). If the project turns commercial, any model trained on data that is not `true` must be retrained without it. |
| iNaturalist CC0 / CC BY | Training and testing, with a held-out test split. |
| Mendeley "Indoor Plant Varieties" | Test only. |
| Roboflow "Houseplants Image Detection" | Test only; never in training, no fork, never re-published. |
| BioCLIP 2 | Kaggle only, no install on the PC. Output is a proposal, never used for registration. |
| Kaggle | Standing approval for runs; private datasets only. |
| Evaluation | Stays on the owner's own photos. Public data and public-model outputs are proposals, not ground truth. |
| Thresholds | Not chosen by Claude Code. The owner picks from a coverage-versus-error table. |

## 4. Data now on Kaggle (private, account-side only; no image bulk on the PC)

| Source | Size | `commercial_ok` | Role | Notes |
|---|---|---|---|---|
| Open Images V7 (`Houseplant`, `Flowerpot` boxes) | 12,753 images, 4.31 GB | unconfirmed | training / pot boxes (mapping not decided) | 1,483 images also contain a person |
| iNaturalist, 21 foliage taxa | 64,100 photos, 9.15 GB, 3,623 observers | false | training 53,231 + test 10,881 | split by observer; cultivated (`captive`) 11,771; Alocasia 4,159 (cultivated 546) |
| Mendeley ct79299k27 | 1,172 photos, 7 classes | true | test only | authors' own phone photos; no Alocasia class |
| Roboflow Houseplants (export v1) | 6,055 images = augmented copies of 2,077; 24 classes; Alocasia 552 | false | test only | a 30-image check found stock-site and shop images; must be de-duplicated before any number is reported |
| Owner's Alocasia canopy crops | 1,016 crops, 448 px | true | Alocasia side | all Alocasia; no other plant yet |

Licence notes: Open Images images are "listed as" CC BY 2.0 and not verified by Google. iNaturalist photo licences allow commercial use, but its Terms of Use reportedly forbid training models for commercial purposes (the Terms page could not be read automatically).

## 5. BioCLIP 2 zero-shot result (proposal only)

Setup: model `imageomics/bioclip-2` used as is (nothing trained). 22 genus names, prompt "a photo of {genus}.", top-1 of a closed list. 13,061 images, 0 unreadable. Public photos are whole photos; the owner's are canopy crops from a shelf.

### Alocasia

| Image set | Alocasia photos | Top-1 = Alocasia | Most common wrong answers |
|---|---|---|---|
| Owner canopy crops | 1,016 | 295 (29 %) | Caladium 543, Syngonium 29 |
| iNaturalist test, cultivated | 118 | 85 (72 %) | Caladium 9, Colocasia 9 |
| iNaturalist test, wild | 898 | 509 (57 %) | Xanthosoma 121, Colocasia 59 |

### Other genera named Alocasia by mistake

| Image set | Non-Alocasia photos | Top-1 = Alocasia |
|---|---|---|
| iNaturalist test, cultivated | 2,044 | 23 (1.1 %) |
| iNaturalist test, wild | 7,813 | 40 (0.5 %) |
| Mendeley | 1,172 | 5 (0.4 %) |

Half of these 68 mistakes are Xanthosoma (22) and Colocasia (12) photos.

### Top-1 = true genus, per genus (iNaturalist test, cultivated)

| Genus | Photos | Correct | Genus | Photos | Correct |
|---|---|---|---|---|---|
| Aglaonema | 56 | 45 | Goeppertia | 77 | 25 |
| Anthurium | 156 | 110 | Monstera | 150 | 100 |
| Caladium | 103 | 97 | Peperomia | 47 | 45 |
| Calathea | 21 | 18 | Philodendron | 135 | 109 |
| Chlorophytum | 135 | 80 | Pilea | 3 | 0 |
| Colocasia | 97 | 72 | Spathiphyllum | 117 | 103 |
| Dieffenbachia | 53 | 34 | Syngonium | 126 | 108 |
| Dracaena | 377 | 334 | Xanthosoma | 76 | 51 |
| Epipremnum | 80 | 35 | Zamioculcas | 48 | 46 |
| Ficus | 187 | 144 | | | |

Mendeley (whole indoor photos): Zamioculcas 167 / 167, Cryptanthus 150 / 150, Epipremnum 120 / 344, Aglaonema 50 / 187 (126 named Caladium), Rhaphidophora 39 / 166, Philodendron 7 / 158.

### Reading of the result

- Zero-shot BioCLIP 2 rarely calls another plant Alocasia, but it misses many Alocasia photos, and most of the owner's crops (543 of 1,016 go to Caladium).
- So the zero-shot suggestion cannot be used on the owner's shelf photos as it is.
- Not checked: which owner crops go to Caladium (a cultivar, a session, a lighting condition?); where the remaining 149 owner crops went (only the top 3 answers were kept in the count table; the full per-image table is on Kaggle); whether a longer taxonomic prompt changes the result.

## 6. What has not been done

- No classifier trained (waits for the plan and the owner's approval).
- The canopy detector has not been run on any non-Alocasia photo, so no public photo is a canopy crop yet.
- Roboflow set: not de-duplicated, no result reported on it.
- Open Images: the mapping from `Houseplant` / `Flowerpot` boxes to the project's classes is not decided.
- The owner has no photos of non-Alocasia plants on the shelf.

## 7. Planned next step (step 4, not started)

A plan comparing two frozen-backbone probes for `alocasia` / `not_alocasia` / `unknown`:

- DINOv2 embeddings + small classifier (Apache-2.0)
- BioCLIP 2 image embeddings + small classifier (MIT)

Output for the owner: a coverage-versus-error table on held-out data, from which the owner picks the operating point. Fine-tuning the backbone is not planned.

## 8. Questions worth discussing

1. The Alocasia side of the test set is the owner's canopy crops, but the not-Alocasia side has only whole public photos. A probe could learn "shelf crop versus outdoor photo" instead of "Alocasia versus other". How should the not-Alocasia side be made comparable (run the canopy detector on public photos, ask the owner to photograph a few other plants, or both)?
2. Should wild iNaturalist photos (52,341 of 64,112) be used in training, or only cultivated ones (11,771)?
3. Should the near genera (Colocasia, Xanthosoma, Caladium) be treated as a separate hard-negative group in the report?
4. How should the owner's 1,016 crops be split (by session / by plant) so that test crops are not near-copies of training crops?
5. Is a variant "trained on public photos only, tested on the owner's crops" wanted as a comparison row?
6. Is it worth one more zero-shot run with full taxonomic names in the prompt, or skip straight to the probes?

## 9. Where things are

- Reports and decisions: `homefarm.C/model1/data_plan/` — `D0_REPORT.md`, `C0_REPORT.md`, `OPEN_CHOICES.md`, `USE_DECISION.md`, `RF_PROVENANCE.md`, `KAGGLE_RUNS.md`.
- Kaggle kernel sources: `homefarm.C/model1/data_plan/notebooks/`.
- Kaggle kernels (private, account `dolgfish`): `hfc-oi-houseplant-261206`, `hfc-inat-foliage-261206`, `hfc-mendeley-indoor-261206`, `roboflow`, `hfc-bioclip2-suggest-261206`; dataset `hfc-foliage-canopy-crops-448-261206`.
