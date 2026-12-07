# Roboflow "Houseplants Image Detection" — provenance spot-check (30 images)

Date: 2026-12-06. Dataset: https://universe.roboflow.com/houseplants-dataset-for-bibitunggulid-bangkit-2023/houseplants-image-detection
(2,077 images, declared CC BY 4.0, no source statement). Decision is the owner's; options at the end.

## How

- Image list: Roboflow Universe image search through the owner's Roboflow connector (env `ROBOFLOW_API_KEY` is not set on this PC; no key was read from any file or written anywhere).
- Sample: 25 images = positions 0, 10, 20, 30, 40 of five pages of 50, page offsets drawn with seed 42 (50, 350, 750, 850, 2000);
  plus the first 5 results of the query "Alocasia", so that the class we care about is covered. 30 distinct ids.
- Files: 30 originals, 29.6 MB (the plan said about 10 MB; six are 3–4 MB phone photos), in
  `%LOCALAPPDATA%\Temp\homefarm_data_tmp\roboflow_check\` (outside OneDrive). **Deleted after the check; confirmed gone.**
- Checked: visible watermarks / stock banners / shop logos (by eye, 5 contact sheets), EXIF camera and software, JPEG comment, size, md5 duplicates inside the sample.
- **Not done:** reverse image search (the visible marks already answer the question), comparison with other datasets.

## Result

| Group | Count | Sample numbers |
|---|---|---|
| Visible stock / site / shop mark | **5** | 6 (logo watermark), 22 (site watermark "…Prim.ru"), 26 and 29 (Alamy banner with image id), 27 (Caribbean-Palms.com logo and caption) |
| Phone photo with camera EXIF (looks like the team's own) | **6** | 3, 19, 20, 24 (Xiaomi M2101K6G), 23 (Xiaomi Mi A1), 16 (Samsung SM-A315G) |
| No camera data, looks like a shop / stock / product picture (white or studio background, re-encoded) | **17** | 1, 2, 4, 5, 7, 9, 10, 11, 12, 13, 14, 15, 17, 18, 21, 28, 30 |
| No camera data, unclear | 2 | 8, 25 |

- md5: 30 unique (no duplicates inside the sample).
- **Alocasia images in the sample: 10 (4, 9, 10, 11, 14, 26, 27, 28, 29, 30). Own phone photos among them: 0. With a stock or shop mark: 3.**
  One (29) is a scanned botanical drawing, not a photo.
- Editing traces: Adobe Photoshop (11, 13), Zoner Photo Studio (18), gd-jpeg re-encode (2, 6, 28), software "Google" (30), Nikon D850 / D5200 (13, 22) — professional or web copies, not a student team's phone.

Per image:

| # | id | class | size | camera / software | finding |
|---|---|---|---|---|---|
| 1 | 1oHBD6H3ETXfjlUsNwf4 | Epipremnum | 1200×1800 | – | product shot, white background |
| 2 | 24aAjGNLj1jSb0PDoNgw | Kalanchoe | 1110×607 | gd-jpeg | web copy |
| 3 | 2MmAobbsMltjhGtLbGop | Epipremnum + snake plant + Monstera | 3000×3000 | Xiaomi M2101K6G | own phone photo |
| 4 | 2YWZluSE1fjoYdA6Aaii | Alocasia | 2560×1920 | – | shop-style studio shot |
| 5 | 37AvegtPWhsZUfX2VPX2 | Chlorophytum comosum | 1000×940 | – | web-like |
| 6 | AL92MHDTAwvlg8fTHeoE | FicusElastica | 1000×1000 | gd-jpeg | **logo watermark** |
| 7 | AXTjr7dFHswKxSLKyMwW | Monstera deliciosa | 2040×1360 | – | stock-like |
| 8 | Ao3IxlySMsvx21YQs2pv | Epipremnum | 900×1200 | – | unclear (office snapshot) |
| 9 | AwjhK93gHA4N7upoOWEt | Alocasia | 2560×2560 | – | product shot |
| 10 | BMQuYIL2N0fCXf0CieGj | Alocasia | 2000×2000 | – | product shot, white background |
| 11 | LiBnNfsHwqousqBd1R2T | Alocasia | 1500×1500 | Photoshop CC 2015 | product shot |
| 12 | Lx91JCINau73ty9kj4gd | Peperomia caperata | 1200×800 | – | stock-like macro |
| 13 | MMIJQ0wZr0OtBybWP5Ms | Kalanchoe | 1200×1017 | Nikon D850, Photoshop CC 2019 | professional photo |
| 14 | MhkboXJj9sEf8MPKAPqW | Alocasia | 1280×1200 | – | shop-style |
| 15 | MrnZQOdONyaYa6RwH2LW | snake plant | 1000×1000 | – | product shot |
| 16 | OQ8BYwVapTzWFEoBIuEd | CrassulaPortulaca | 2179×3040 | Samsung SM-A315G | own phone photo |
| 17 | OmaDxHOqjTLrahuynXI6 | Chlorophytum comosum | 1600×1054 | – | stock-like |
| 18 | P79MDOkbl4V07KENNNsJ | Chlorophytum comosum | 1137×758 | Zoner Photo Studio 17 | product shot, white background |
| 19 | PKKJ1QPLkqzGoyxvhnom | snake plant | 1800×4000 | Xiaomi M2101K6G | own phone photo |
| 20 | PX4aP8YnzdGSLaD5on3Y | CrassulaPortulaca + BostonFern | 4000×1800 | Xiaomi M2101K6G | own phone photo |
| 21 | xcvSzZKEQo6uG3XjLc0f | snake plant | 1471×983 | – | stock-like |
| 22 | xpnDvet5hpZfHZ8ERQI5 | BegoniaRex | 480×408 | Nikon D5200, Russian editing software | **site watermark** |
| 23 | yCyJKDqsqcO23Xj4rDFr | CrassulaPortulaca | 4000×2250 | Xiaomi Mi A1 | own phone photo |
| 24 | yb7hOjyiAgnCqXQt5UEr | snake plant | 3000×3000 | Xiaomi M2101K6G | own phone photo |
| 25 | ythw5ywfOWzrLdejnbhO | Kalanchoe | 1280×960 | – | unclear (nursery snapshot) |
| 26 | RsX7SIA4UR2OMe658FxH | Alocasia | 1300×1065 | – | **Alamy stock banner** |
| 27 | JmCRbdunFDFRNwV2Cqyb | Alocasia | 1800×1800 | – | **shop logo and caption** |
| 28 | krg3ptyI9yLo6BJvTB6S | Alocasia | 790×1053 | gd-jpeg | product shot, white background |
| 29 | Xzj6QH6zsgDqZcTZ0EW4 | Alocasia | 898×1390 | – | **Alamy stock banner**, botanical drawing |
| 30 | lyPPDtE9xMYDmTd4G42C | Alocasia | 1006×1200 | software "Google" | studio shot |

## What it means

- The set is a mix: a minority of the team's own phone photos and a majority of pictures copied from shops, stock sites and other web pages.
  The declared CC BY 4.0 cannot cover the copied part (Alamy images are sold under licence).
- The Alocasia class in the sample is entirely web-copied.
- Manifest value for this source: `commercial_ok: false` (not `unconfirmed`): stock-site images are present.
- Extra class names seen beyond the 20 known: `snake plant`, `Jade plant`, `Echeveria` (already known), `BostonFern` (already known).

## Options (owner decides)

| Option | Meaning |
|---|---|
| (a) Drop the set | simplest; nothing from it is used |
| (b) Test only | kept out of training; used only to see how the classifier does on web-style pictures (the Alocasia class gives non-owner Alocasia). No fork; streamed or stored privately on Kaggle; never re-published |
| (c) Own-photo subset only | keep only images with phone EXIF (about 20 % of the sample → roughly 400 of 2,077, **estimate from 30 images**); these have no Alocasia in the sample; use is still under a self-declared licence |
| (d) Use all for training (non-commercial) | allowed by the owner's non-commercial decision only in the sense that nothing is sold; the copied images are still other people's copyrighted pictures, and a model trained on them must be retrained before any commercial use |

The addendum's rule was "pass → training (fork); fail → test only or drop". By the proposal written in the D0 report ("any stock or shop hit = not used for training") this sample **fails** (5 visible marks in 30). No fork was made.
