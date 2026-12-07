# Use decision — crop-type model (owner)

| Date | Decision | Source |
|---|---|---|
| 2026-12-06 | The crop-type model (alocasia / not_alocasia / unknown, with species suggestion) is **non-commercial** for now. | `CLI_ADDENDUM_HOMEFARM_C_CROP_TYPE_D0_OWNER_ANSWERS_FIX_NONCOMMERCIAL_SOURCES_2026-12-06.md` §2 (O-USE-1) |
| 2026-12-06 | iNaturalist CC0 / CC BY photos: used for training and testing, with a held-out test subset. | same, §3 (O-IN-1) |
| 2026-12-06 | Mendeley "Indoor Plant Varieties": included, **test only**. | same, §4 (O-MD-1) |
| 2026-12-06 | Roboflow "Houseplants Image Detection": provenance check done (`RF_PROVENANCE.md`); use not decided yet. | same, §5 (O-RF-1) |
| 2026-12-06 | Roboflow "Houseplants Image Detection": **test only** (option b of `RF_PROVENANCE.md`): never in training, no fork, never re-published. | owner, chat ("b") |
| 2026-12-06 | BioCLIP 2 runs on Kaggle only; no install on the PC. Suggestions are proposals, never used for registration. | same, §6 |
| 2026-12-06 | Kaggle runs need no per-run approval from the owner (notebooks, `APPROVED = True`, private datasets). Private datasets only. | owner, chat |

## Rule that follows

Every source has a `commercial_ok` value (`true` / `false` / `unconfirmed`), written in every manifest row.
**If the project becomes commercial, any model trained with data whose `commercial_ok` is not `true` must be retrained without that data.**
Manifests and attribution CSVs are kept complete so that this retraining is possible.

| Source | `commercial_ok` | Note | Role |
|---|---|---|---|
| Open Images V7 (`Houseplant`, `Flowerpot`) | `unconfirmed` | annotations CC BY 4.0; images "listed as" CC BY 2.0, not verified by Google (read 2026-12-06) | training / pot boxes |
| iNaturalist CC0 + CC BY | `false` | photo licences allow commercial use, but the iNaturalist Terms of Use reportedly forbid using iNaturalist data to train models for commercial purposes (quoted on the iNaturalist forum, post 66140/153; the Terms page could not be read automatically, 2026-12-06) | training + held-out test |
| Mendeley ct79299k27 | `true` | CC BY 4.0, authors' own phone photos (read 2026-12-06) | test only |
| Roboflow Houseplants | `false` | stock-site and shop images found in a 30-image sample (`RF_PROVENANCE.md`, 2026-12-06) | test only |
| Owner's own photos | `true` | owner's photos | training + test |

Models: DINOv2 (Apache-2.0) and BioCLIP 2 (MIT) are commercially usable as models; this table is about the data used to fit the probe.
