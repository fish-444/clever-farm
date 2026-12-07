# D0 report — foliage public data: licence check and cloud-only plan

Date: 2026-12-06. Status: **plan only.** No image, dataset or model weight was downloaded, no fork, no Kaggle dataset,
no install, no code change. Sources: `licences/licence_snippets_2026-12-06.md` (quotes and URLs).
Companion: `C0_REPORT.md` (why everything is Alocasia, classifier design), `OPEN_CHOICES.md`.

## 1. Per-source table

| Source | Licence: annotations | Licence: images | Commercial use | Count after filter | GB | Proposed storage | Main risk |
|---|---|---|---|---|---|---|---|
| Open Images V7 `Houseplant` + `Flowerpot` | CC BY 4.0 (Google) | "listed as" CC BY 2.0, per image, **not verified by Google** | yes, with attribution; licence status is the user's risk | boxes ~22.8k + ~22.8k in train (V4 count from a blog, V7 not published); **images unknown**, at most ~46k | at most ~13 GB, likely 6–10 GB (0.29 MB per image, dataset mean) | A (Kaggle private) or C (stream by id) | licence is a 2016–17 Flickr snapshot; people in indoor photos; a `Houseplant` box may include the pot (not defined) |
| iNaturalist open data, CC0 + CC BY, 21 taxa | none (labels are community identifications) | CC0 / CC BY per photo, confirmed | photo licence: yes. **Training for commercial use: `licence_unconfirmed`** (Terms of Use clause, section 2) | ~35,300 observations (any), ~7,450 cultivated only; about 1.5 photos each | any: ~9 GB medium / ~31 GB large. Cultivated only: ~1.9 GB / ~6.7 GB | A (Kaggle private) or C (stream by photo id) | Terms clause; cultivated photos are "casual" grade (labels less checked); Alocasia / Colocasia / Xanthosoma are often confused |
| Roboflow "Houseplants Image Detection" | CC BY 4.0, self-declared | **`licence_unconfirmed`**: CC BY 4.0 is Roboflow's default, no source statement, no description | unconfirmed | 2,077 images, 24 classes (one is `Alocasia`), boxes | size not published; estimate under 1 GB | B (fork in Roboflow) or A — only after the provenance check | images may be scraped from the web |
| Mendeley "Indoor Plant Varieties" | CC BY 4.0 (class folders) | CC BY 4.0, authors' own phone photos at nurseries | **yes**, with attribution | 1,172 original photos, 7 classes, no Alocasia, no boxes | 0.77 GB (original zip; the 4.26 GB augmented zip is not needed) | A (Kaggle private) | few genera (7); whole-plant close-ups, 3000×3000 |

Out of scope, reason confirmed: Kaggle "House Plant Species" (CC BY-NC-SA, from Bing Images), "Healthy and Wilted Houseplant Images" (© original authors, from Google Images).

Under the rule "unverifiable → `licence_unconfirmed`, do not plan to use it", **today only Open Images and Mendeley are usable without a further check.**

## 2. iNaturalist: the point that needs the owner

- The photo licences (CC0, CC BY) allow commercial use, and each photo carries its licence and observer.
- A forum post quotes the iNaturalist Terms of Use: "Users may not use any iNaturalist data for training artificial intelligence ... for commercial purposes."
  The Terms page could not be opened from here (403; a bot check in the browser, which was not bypassed).
  Whether the clause covers CC0 / CC BY photos taken from the AWS bucket is disputed, with no staff answer found.
- This matters because iNaturalist was the planned main source of not-Alocasia photos. Options are in `OPEN_CHOICES.md` O-IN-1.

Observation counts with at least one CC0 / CC BY photo (API, 2026-12-06 06:00–06:04 UTC):

| Taxon | id | all | cultivated (`captive=true`) | wild (`captive=false`) | research grade |
|---|---|---|---|---|---|
| Alocasia | 69234 | 2,494 | 373 | 2,121 | 1,377 |
| Colocasia | 122839 | 2,947 | 247 | 2,700 | 1,675 |
| Xanthosoma | 141449 | 1,594 | 160 | 1,434 | 452 |
| Caladium | 141506 | 1,040 | 339 | 701 | 564 |
| Philodendron | 69807 | 3,900 | 474 | 3,426 | 2,201 |
| Anthurium | 49181 | 3,987 | 601 | 3,386 | 1,247 |
| Monstera (M. deliciosa 1,027 / 495 inside) | 122522 | 2,583 | 599 | 1,984 | 1,482 |
| Syngonium | 143209 | 2,150 | 326 | 1,824 | 664 |
| Epipremnum (E. aureum 1,283 / 373 inside) | 69226 | 1,771 | 426 | 1,345 | 1,250 |
| Aglaonema | 141512 | 314 | 205 | 109 | 29 |
| Zamioculcas | 367278 | 193 | 183 | 10 | 6 |
| Spathiphyllum | 206271 | 574 | 353 | 221 | 62 |
| Dieffenbachia | 147272 | 900 | 252 | 648 | 286 |
| Ficus elastica | 126507 | 617 | 404 | 213 | 112 |
| Ficus lyrata | 201458 | 174 | 161 | 13 | 8 |
| Dracaena (incl. Sansevieria) | 124826 | 2,218 | 1,292 | 926 | 712 |
| Goeppertia | 846898 | 1,087 | 301 | 786 | 478 |
| Calathea | 68039 | 479 | 53 | 426 | 273 |
| Peperomia | 123622 | 5,600 | 273 | 5,327 | 2,614 |
| Chlorophytum comosum | 322492 | 605 | 390 | 215 | 166 |
| Pilea peperomioides | 125439 | 40 | 40 | 0 | 0 |
| **Sum** | | **~35,300** | **~7,450** | | |

- These are observations, not photos. Only about 5 % of Alocasia observations are CC0 / CC BY (2,494 of 51,658).
- "Cultivated" also covers garden beds and botanical gardens, and the flag is set by users. "Research grade" is almost only wild plants, so it is the wrong filter for houseplants.
- The open-data metadata files have no cultivated column and are 21 GB + 14 GB compressed. The plan therefore lists photo ids through the API (about 200–400 requests, limit guidance 10,000 per day) and fetches the photos from the S3 bucket.

## 3. Filters (defined, not run)

| Source | Filter |
|---|---|
| Open Images | box `LabelName` in {`/m/03fp41`, `/m/0fm3zh`}; image `License` in an allow-list (CC BY 2.0, CC0); other licences dropped and counted; optional: drop `IsGroupOf` / `IsDepiction` boxes, drop images that also have `Person` / `Human face` boxes |
| iNaturalist | observation query `photo_license=cc0,cc-by`, then **each photo's own `license_code`** checked again (an observation can mix licences); taxon ids above; `captive` = owner choice; one row per photo id |
| Roboflow | version 1, all classes; source images de-duplicated from augmented copies before any split |
| Mendeley | original zip only |

## 4. Provenance spot-check for the Roboflow set (plan, not run)

1. Roboflow API (key from env `ROBOFLOW_API_KEY`), list image ids, draw 30 with a fixed seed, stratified so `Alocasia` gets at least 5.
2. Fetch those 30 into `%LOCALAPPDATA%\Temp\homefarm_data_tmp\roboflow_check\` (outside OneDrive, about 10 MB, deleted at the end of the step).
3. For each: reverse image search (Google Lens / TinEye, by hand in the browser), and look for watermarks, stock-site marks, shop logos, collage or screenshot borders, very small sizes typical of thumbnails.
4. Record per image: `found_elsewhere` (URL), `watermark`, `looks_own_photo`. Table goes to `manifests/` (column `provenance_check` already in the template).
5. The pass rule is the owner's (O-RF-1). Proposal to choose from: any stock or shop hit = not used for training.

## 5. Format mapping (options only, nothing decided)

| Our label | Public label | Mismatch |
|---|---|---|
| canopy box (leaves only) | Open Images `Houseplant` | the box may include the pot and stand; not defined by Open Images, needs a look at ~50 samples; `IsGroupOf` boxes cover several plants |
| pot box | Open Images `Flowerpot` | empty pots and decorative pots included; labelling is not exhaustive (a missing box is not "no pot") |
| crop type `alocasia` / `not_alocasia` | iNaturalist taxon, Roboflow class, Mendeley folder | whole photo, not a canopy crop: needs our canopy detector (or the Roboflow box) to cut a crop first; iNaturalist photos can be flowers, fruit or close-ups |
| canopy box | Roboflow boxes | box rule unknown until samples are seen |

Options for `Houseplant` → canopy: (a) do not use as canopy boxes, only as generic not-Alocasia crops; (b) use as "plant + pot" boxes for a separate whole-plant class;
(c) use as canopy proposals to be corrected by hand. Options for `Flowerpot` → pot: (a) use as is; (b) only boxes in images that also have a `Houseplant` box.

## 6. Attribution file

One CSV per source, columns `image_id, source_url, licence, author, attribution_text`, written by the notebook next to the images, so it is inside the same Kaggle dataset.
Templates: `manifests/attribution_*.TEMPLATE.csv`. Roboflow has no per-image author, so its rows carry the dataset-level credit and say "self-declared".

## 7. Storage

| Option | Fits | Note |
|---|---|---|
| A. Kaggle private dataset | all four | the notebook writes into `/kaggle/working` (about 20 GB limit); the owner clicks Save Version → Output → New Dataset (private). No Kaggle API key in any file |
| B. Roboflow fork | Roboflow set only | stays in Roboflow; a fork is an action in the owner's workspace, so it waits for approval |
| C. Stream by id | Open Images, iNaturalist | nothing stored; a photo removed at the source disappears from our set, so results may not repeat |

Notebook drafts (script form with `# %%` cells, **not run**, each stops unless the owner sets `APPROVED = True`): `notebooks/`.
The Mendeley zip link and the Roboflow package call were not tested.

## 8. Local disk used by this step

| Place | Size |
|---|---|
| `model1/data_plan/` (reports, licence notes, 8 empty templates, 4 notebook drafts) | 16 files, about 44 KB (target was under 50 MB) |
| images | 0 |
| temp folder outside OneDrive | not created |

## 9. Not verified

- Open Images: V7 per-class image counts; whether `Houseplant` boxes include the pot.
- iNaturalist: Terms of Use text (first hand); photo counts (only observation counts); whether cultivated photos are indoor pots.
- Roboflow: the page itself (403), 4 of 24 class names, image source, GB.
- BioCLIP 2: accuracy on Alocasia; CPU speed; `open_clip_torch` is not installed in `.venvs/homefarm_c`.
