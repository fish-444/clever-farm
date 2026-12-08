# Kaggle runs — foliage public data (2026-12-06)

Account `dolgfish`. Everything is private. Images live only in the kernel outputs (tar / zip files); nothing was stored on the PC.
Kernel sources: `notebooks/<kernel name>/`. Logs are read with `kaggle kernels logs`; outputs are never downloaded in bulk.

| Kernel / dataset | State | Result | `commercial_ok` | Role |
|---|---|---|---|---|
| `hfc-oi-houseplant-261206` | complete | 12,753 images, 4.31 GB, 0 failed, 4 tar files; 1,483 images also contain a person (column `has_person`); 0 dropped for licence | `unconfirmed` | training / pot boxes (mapping not decided) |
| `hfc-inat-foliage-261206` | complete | 64,100 photos (12 failed), 9.15 GB, 9 tar files, 500 px; 3,623 observers | `false` | training + held-out test |
| `hfc-mendeley-indoor-261206` | complete | 1,172 photos, 0.77 GB zip, sha256 matches the dataset page | `true` | test only |
| `roboflow` (owner's notebook, key from Kaggle Secrets) | ran in the owner's editor session: 6,055 images in export v1 (augmented copies of 2,077), 339 MB, 24 classes, Alocasia 552. **A saved version with this output is not confirmed** (the last API-visible version is the failed run pushed from the CLI) | `false` | test only |
| dataset `hfc-foliage-canopy-crops-448-261206` | ready | owner's 1,016 Alocasia canopy crops, 448 px JPEG copies, 45 MB | `true` | Alocasia side |
| `hfc-bioclip2-suggest-261206` | version 2 (CPU) complete 2026-12-07: 12,045 images (Mendeley 1,172 + iNaturalist test 10,873), 0 unreadable; **owner crops were not read** (Kaggle unpacks the dataset zip, the code looked for the zip). Version 5 (CPU, same fix; versions 3 and 4 were replaced before finishing) complete 2026-12-07: 13,061 images, 0 unreadable. **Owner canopy crops: Alocasia named first on 295 / 1,016; Caladium on 543, Syngonium on 29** (public-photo counts unchanged) | top-3 genus suggestion table. Version 2 counts: Alocasia named first on 85 / 118 cultivated and 509 / 898 wild iNaturalist Alocasia photos; named Alocasia by mistake on 23 / 2,044 cultivated, 40 / 7,813 wild, 5 / 1,172 Mendeley photos of other genera | – | proposal only |
| `hfc-inat-shapes-261207` | complete 2026-12-07 | 48,777 photos (11 failed), 6.77 GB, 43 new taxa, 9,229 test | `false` | shape training + test |
| `hfc-shape-sheets-261207` | complete 2026-12-07 | 18 contact sheets (20 photos each; upright_herb 19) + `marks_template.csv`, waiting for the owner's marks | – | label-noise check |
| `hfc-shape-suggest-261207` | version 2 (GPU) complete 2026-12-08 (v1 failed: OWLv2 post-process moved to `image_processor`) | 53,201 images; results in `SHAPE_PHASE0.md` section 9 | – | proposal only |
| `hfc-shape-check30-261208` | pushed 2026-12-08 (CPU) | 30 check images from `probe_logreg_bioclip2` | – | report only |

## Open Images counts (boxes / images)

| Split | Houseplant | Flowerpot |
|---|---|---|
| train | 22,834 / 8,932 | 22,760 / 7,352 |
| validation | 520 / 296 | 406 / 184 |
| test | 1,323 / 801 | 936 / 495 |

## iNaturalist photo counts (CC0 + CC BY, per photo)

Split is by observer (1 of 5 hash buckets = test; proposed, not tuned). "Cultivated" = `captive` true.

| Taxon | All | Cultivated | Wild | Train | Test | Cultivated in test |
|---|---|---|---|---|---|---|
| Alocasia | 4,159 | 546 | 3,613 | 3,137 | 1,022 | 118 |
| Colocasia | 4,469 | 399 | 4,070 | 3,848 | 621 | 97 |
| Xanthosoma | 2,936 | 314 | 2,622 | 2,397 | 539 | 76 |
| Caladium | 1,350 | 422 | 928 | 1,106 | 244 | 103 |
| Philodendron | 7,209 | 751 | 6,458 | 5,905 | 1,304 | 135 |
| Anthurium | 8,724 | 1,014 | 7,710 | 7,325 | 1,399 | 156 |
| Monstera | 4,309 | 932 | 3,377 | 3,593 | 716 | 150 |
| Syngonium | 3,820 | 531 | 3,289 | 3,093 | 727 | 126 |
| Epipremnum | 2,773 | 608 | 2,165 | 2,309 | 464 | 80 |
| Aglaonema | 510 | 289 | 221 | 426 | 84 | 56 |
| Zamioculcas | 283 | 265 | 18 | 232 | 51 | 48 |
| Spathiphyllum | 949 | 553 | 396 | 793 | 156 | 117 |
| Dieffenbachia | 1,398 | 344 | 1,054 | 1,189 | 209 | 53 |
| Ficus elastica | 1,159 | 729 | 430 | 966 | 193 | 141 |
| Ficus lyrata | 314 | 287 | 27 | 262 | 52 | 46 |
| Dracaena | 3,863 | 2,039 | 1,824 | 3,127 | 736 | 377 |
| Goeppertia | 2,058 | 463 | 1,595 | 1,706 | 352 | 77 |
| Calathea | 918 | 95 | 823 | 799 | 119 | 21 |
| Peperomia | 11,628 | 483 | 11,145 | 9,977 | 1,651 | 47 |
| Chlorophytum comosum | 1,221 | 645 | 576 | 982 | 239 | 135 |
| Pilea peperomioides | 62 | 62 | 0 | 59 | 3 | 3 |
| **Total** | **64,112** | **11,771** | **52,341** | **53,231** | **10,881** | **2,162** |

Notes: the Alocasia test share is 25 % (1,022 of 4,159), not 20 %, because the split is by observer and a few observers hold many photos.
Peperomia and Anthurium are mostly wild photos. Pilea has only 3 test photos.

## Known limits

- Kaggle Secrets are not readable in a kernel pushed from the CLI (`ConnectionError`); a kernel that needs a secret must be run by the owner in the Kaggle editor.
- None of the public photos are canopy crops yet; the canopy detector has not been run on them (C0-b).
- Roboflow export v1 holds augmented copies: de-duplicate by source name before reporting any number on it.
