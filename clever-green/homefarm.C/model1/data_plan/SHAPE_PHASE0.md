# Photo → 3D shape suggestion (20 presets) — Phase 0 report (2026-12-07)

Prompt: `CLI_PROMPT_HOMEFARM_C_PHOTO_TO_3D_SHAPE_SUGGESTION_20_PRESETS_2026-12-07.md`. Phase 0 only: nothing was pushed to Kaggle, no photo was downloaded, no model was run. Waits for the owner's answers below.

## 1. What was made

| File | What |
|---|---|
| `model1/shape_suggest/taxon_to_shape.csv` | Draft genus/species → `shape_key` / `crop_group` table, 65 rows, iNaturalist ids filled. Rows marked `CHECK` or `OPEN` need the owner. |
| `model1/shape_suggest/taxon_counts.csv` | iNaturalist observation counts per taxon (CC0 / CC BY photos; all and cultivated), read from the API on 2026-12-07. |
| `model1/shape_suggest/count_taxa.py` | Script that resolved the ids and made the counts (metadata only). |
| `model1/shape_suggest/prompts.csv` | 3 look prompts per shape for 19 shapes (all but `unknown_cone`). They describe the look, not the species. |
| `model1/shape_suggest/owner_sessions.csv` | The owner's 267 photos behind the 1,016 crops: capture date (EXIF) and crop count. No images. |
| `data_plan/notebooks/hfc-inat-shapes-261207/` | Draft pull kernel: copy of the foliage pull for the 43 new taxa, cultivated photos first, cap per taxon. Dry-run on one taxon worked (metadata only). |
| `data_plan/notebooks/hfc-shape-suggest-261207/` | Draft evaluation kernel: zero-shot (BioCLIP 2, OpenCLIP B-32) and probes (DINOv2, BioCLIP 2 + logistic regression / kNN); writes per-shape, confusion, coverage, owner-crop tables. Syntax-checked only, never run. |

## 2. Photos available per shape

Observations = iNaturalist observations holding at least one CC0 / CC BY photo (the API cannot count photos per licence; the dry run gave 1.6 photos per observation for one taxon, the foliage pull about 1.2).
"Pull estimate" = new photos the draft pull would fetch with the proposed cap (1,500 per taxon), about 42,600 photos, about 7.2 GB.

| crop_group | shape_key | Observations | Cultivated | Already on Kaggle | Pull estimate | Taxa |
|---|---|---|---|---|---|---|
| foliage | broad_leaf | 30,693 | 5,350 | about 56,000 photos | 0 | 18 foliage genera / species (Alocasia first) |
| foliage | fern | 23,812 | 962 | 0 | 3,828 | Nephrolepis, Adiantum, Asplenium nidus |
| foliage | vine | 31,397 | 2,129 | 2,773 (Epipremnum) | 2,929 | Epipremnum, Hedera, Scindapsus, Tradescantia zebrina |
| foliage | palm_tree | 3,745 | 1,866 | 3,863 (Dracaena) | 2,289 | Dracaena, Chamaedorea, Dypsis lutescens, Rhapis excelsa |
| leafy_veg | rosette | 335 | 228 | 0 | **503** | Lactuca sativa, Spinacia oleracea |
| leafy_veg | upright_herb | 21,623 | 2,572 | 0 | 4,708 | Ocimum basilicum, Salvia rosmarinus, Mentha, Petroselinum crispum |
| leafy_veg | grass_blade | 1,840 | 385 | 0 | 1,922 | Allium schoenoprasum, Allium fistulosum, Cymbopogon citratus |
| fruit_veg | bush_fruit | 4,136 | 1,376 | 0 | 3,483 | Solanum lycopersicum, Capsicum annuum, Solanum melongena |
| fruit_veg | low_runner | 542 | 216 | 0 | **813** | Fragaria × ananassa |
| fruit_veg | vine_trellis | 866 | 317 | 0 | 1,298 | Cucumis sativus, Pisum sativum |
| succulent | compact_rosette | 5,806 | 1,662 | 0 | 3,574 | Echeveria, Haworthiopsis, Sempervivum |
| succulent | cactus | 6,721 | 965 | 0 | 3,100 | Mammillaria, Gymnocalycium, Astrophytum |
| succulent | sword_upright | 1,948 | 1,293 | 0 | 2,714 | Dracaena trifasciata, Aloe vera |
| succulent | trailing_succulent | 142 | 134 | 0 | **212** | Curio rowleyanus, Sedum morganianum, Ceropegia woodii |
| flower | orchid_stalk | 684 | 629 | 0 | 1,026 | Phalaenopsis |
| flower | bushy_bloom | 18,452 | 4,023 | 0 | 3,000 | Pelargonium, Begonia |
| flower | bulb_single | 7,731 | 2,880 | 0 | 4,177 | Tulipa, Hyacinthus orientalis, Hippeastrum |
| other | moss_mat | 17,661 | **12** | 0 | 3,000 | Leucobryum, Hypnum (almost all wild forest moss) |
| other | bonsai | – | – | – | – | **no labels**: bonsai is a growing style, not a taxon |
| other | unknown_cone | – | – | – | – | not a look (shown when nothing is confident) |
| foliage | (open) | 605 | 390 | 1,221 | – | Chlorophytum comosum fits no foliage shape |

Thin shapes (few hundred photos or fewer): **trailing_succulent (~210), rosette (~500), low_runner (~810)**. moss_mat has photos but almost none of potted moss. bonsai has none.

Name changes found: iNaturalist files Dracaena trifasciata as *Sansevieria trifasciata* (67710), so it is not inside the Dracaena genus already pulled; Dypsis lutescens is *Chrysalidocarpus lutescens* (276548).

## 3. Owner crops (the only shelf-crop test)

1,016 crops from 267 photos, 26 capture dates. Three days hold most of them: 2026-07-25 (274), 07-26 (255), 07-27 (172). 18 crops have no EXIF date.
In this plan the owner crops are **never used for training** (probes learn from public photos only), so near-copies cannot leak; the date is kept to report results per session. All 1,016 are expected `broad_leaf`; the other 19 shapes are tested on public photos only.

## 4. Models and licences (to re-check on the model cards before Phase 1)

| Model | Use | Licence (as known, not re-read today) |
|---|---|---|
| BioCLIP 2 (`imageomics/bioclip-2`) | zero-shot + probe | MIT |
| OpenCLIP ViT-B-32 `laion2b_s34b_b79k` | zero-shot | MIT (this model was already used in `data/sorted/proposals.csv`) |
| DINOv2-base (`facebook/dinov2-base`) | probe | Apache-2.0 |

## 5. Output contract (C → D) and the D change it needs

Owner decision (chat, 2026-12-07, option 2): **a confident suggestion sets the 3D shape directly; the crop group still needs the user's confirmation.** This changes option B of the prompt for the shape only.

The `shape_suggestion` block of the prompt, plus one field:

```json
"shape_suggestion": {
  "top": [{"shape_key": "broad_leaf", "crop_group": "foliage", "score": 0.0}, "..."],
  "preselect": "broad_leaf | null",
  "auto_shape": "broad_leaf | null",
  "method": "",
  "model_version": "",
  "is_proposal": true
}
```

- `auto_shape`: the top-1 shape when its score (or margin) passes the owner's auto-apply value, else null. Null until the owner picks that value from `coverage.csv`. It may be a stricter value than the one for `preselect`.
- `preselect`: as before, pre-selects Step 1 (`crop_group`) and the shape in the registration form; never confirms the group.

D-side change needed (not made):
- accept the optional `shape_suggestion` in the shelf-scan contract;
- when `auto_shape` is not null, draw the plant in 3D with that shape right away, also before registration, with `shape_source: auto`; `crop_group` stays `other` ("needs check") until the user confirms;
- when the user confirms a group whose shapes do not include `auto_shape`, the shape falls back to that group's default (same rule as a group change);
- a user change of the shape sets `shape_source: user`, and later suggestions never overwrite it.

Until the owner picks the value, D keeps `crop_group: other`, `shape_key: unknown_cone`.

## 6. App path (not measured yet)

The PC must not get `open_clip_torch` or large weights, so the suggestion cannot run inside the current local API as is. Options to compare after Phase 1 measures runtime per crop:
- (a) batch on Kaggle after each scan upload, written back as a proposal (slow, no install);
- (b) a server-side worker with the chosen encoder (needs a host);
- (c) a small model exported to ONNX (for example DINOv2-small + the probe) that runs on CPU without open_clip — needs a separate approval for any install.

## 7. Open choices for the owner

| # | Question | Options (first = proposed) |
|---|---|---|
| S-1 | Taxon table: rows marked CHECK / OPEN | edit `taxon_to_shape.csv`, or answer in chat. Main ones: Philodendron (climbers vs self-heading; Mendeley "heartleaf philodendron" is mapped to `vine`), Syngonium, Monstera, Zamioculcas, Chlorophytum (no shape fits), Mendeley Cryptanthus (no shape fits), Begonia (many are foliage), Dracaena canes as `palm_tree` |
| S-2 | Photos per taxon in the new pull | 1,500, cultivated first (~7.2 GB) / all photos (much larger, wild-heavy) / another number |
| S-3 | Wild photos in probe training | yes, keep `captive` as a column / cultivated only (moss_mat and fern would almost vanish) |
| S-4 | Thin shapes (trailing_succulent, rosette, low_runner) | accept and report as thin / add more taxa (e.g. Curio radicans, Sedum burrito, Brassica rapa chinensis) / add owner photos |
| S-5 | Probe training images per shape | 2,000 / all / another number |
| S-6 | bonsai | zero-shot prompts only (no probe class) / drop from suggestions / owner photos later |
| S-7 | Public photos cropped to the plant (domain-gap check) | a generic open-vocabulary detector ("potted plant") on Kaggle, licence checked first / the existing canopy detector (trained on Alocasia only) / skip in Phase 1 |
| S-8 | Label-noise contact sheets (20 random photos × 18 labelled shapes = 360) | sheets stay in the Kaggle output, the owner downloads and returns a CSV of wrong ones / 18 sheet PNGs copied to a temp folder outside OneDrive for the owner |
| S-9 | Evaluation kernel hardware (~50,000 images × 3 encoders) | GPU (earlier the GPU queue stalled once) / CPU (slow) |

### Owner answers (chat, 2026-12-07: "너 제안대로" = the first option of each row)

S-1 draft table kept as is (CHECK rows keep the drafted shape; Chlorophytum and Mendeley Cryptanthus stay unmapped and are left out); S-2 1,500 per taxon, cultivated first; S-3 wild photos used in training, `captive` kept; S-4 thin shapes accepted and reported as thin; S-5 2,000 training images per shape; S-6 bonsai by zero-shot prompts only; S-7 generic open-vocabulary detector — OWLv2 `google/owlv2-base-patch16-ensemble`, Apache-2.0 (Hugging Face model metadata, read 2026-12-07); S-8 contact sheets stay in the Kaggle output; S-9 GPU.

Licences re-read on the Hugging Face model metadata on 2026-12-07: BioCLIP 2 MIT, OpenCLIP ViT-B-32 laion2b MIT, DINOv2-base Apache-2.0.

## 8. Not done / not checked

- No pull, no run, no contact sheet: Phase 1 waits for approval.
- Photo counts are estimates from observation counts; the real count comes from the pull's manifest.
- The evaluation draft was only syntax-checked; its first real run may fail.
- Model licences were not re-read on the model cards today.
- The table dataset `hfc-shape-suggest-tables-261207` (taxon table, prompts, sessions) named in the draft metadata does not exist yet.

## 9. Phase 1 results (2026-12-08, Kaggle `hfc-shape-suggest-261207` v2, GPU, 98 min)

Pull `hfc-inat-shapes-261207`: 48,777 photos (11 failed). Eval: 53,201 images read (0 unreadable), 30,086 train.
Top-1 / top-3 / crop_group accuracy (proposals vs genus-derived labels; owner crops assumed broad_leaf):

| method | iNat captive (6,659) | iNat wild (13,190) | iNat cropped (1,228) | Mendeley (1,022) | owner crops (1,016) |
|---|---|---|---|---|---|
| zeroshot_bioclip2 | .387/.716/.506 | .272/.651/.411 | .397/.665/.546 | .211/.864/.841 | .687/.957/.730 |
| zeroshot_openclip_b32 | .428/.684/.530 | .201/.410/.267 | .434/.637/.546 | .169/.506/.714 | .854/.957/.856 |
| probe_logreg_bioclip2 | .938/.989/.976 | .930/.991/.980 | .928/.963/.952 | .583/.980/.926 | .936/.963/.955 |
| probe_knn_bioclip2 | .956/.985/.978 | .936/.988/.982 | .936/.958/.950 | .918/.998/.991 | .802/.958/.916 |
| probe_logreg_dinov2_base | .922/.985/.971 | .895/.978/.964 | .923/.964/.950 | .569/.992/.966 | .900/.968/.951 |
| probe_knn_dinov2_base | .945/.983/.973 | .884/.976/.964 | .917/.949/.948 | .849/.998/.996 | .840/.967/.963 |

OWLv2 crop check: 1,710 photos, 482 with no box at 0.1. Runtime per image on Kaggle GPU: BioCLIP 2 0.056 s, OpenCLIP B-32 0.008 s, DINOv2-base 0.020 s.
Full tables (per shape, confusion, coverage grid, per-session owner crops) stay in the Kaggle output. No threshold chosen.

Owner decision (chat, 2026-12-08): method `probe_logreg_bioclip2`, `auto_shape` when top-1 score >= 0.5, otherwise show the top 3 for the user to pick; `crop_group` always user-confirmed. Recorded as D-012 in `docs/90_결정기록.md`. Below 0.5 the top 3 are shown with no pre-selected answer unless the owner later sets a separate pre-select value.

Label-noise check (owner, chat 2026-12-08): all 18 contact sheets viewed (359 photos), 0 marked wrong. No relabelling. With 0 / 359 the overall label error is below about 0.8 % (rule of three, 95 %); per shape (0 / 20) it is only below about 14 %.
Run location (owner, chat 2026-12-08): server, not an on-phone model.

Owner rule (chat, 2026-12-08): wild (non-captive) iNaturalist photos are excluded from now on, for training and testing. This replaces S-3. D-012 numbers above were measured with wild photos in training and are re-checked by `hfc-shape-export-261208` v2 (captive only).

Owner rule (chat, 2026-12-08): wild (non-captive) iNaturalist photos are excluded from now on, for training and testing. This replaces S-3. The D-012 numbers above were measured with wild photos in training; `hfc-shape-export-261208` v2 (captive only) re-checks them. v1 (wild included) was cancelled by the owner.
