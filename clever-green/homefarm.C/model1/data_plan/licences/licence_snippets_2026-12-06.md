# Licence snippets — foliage public data (read 2026-12-06)

Nothing was downloaded. Quotes were taken through a page-reading tool, so some are fragments:
**re-read the full sentence at the URL before relying on any of them.** "Second-hand" = not read on the source page.

## 1. Open Images V7 (`Houseplant` /m/03fp41, `Flowerpot` /m/0fm3zh)

| What | Licence | Quote | URL |
|---|---|---|---|
| Annotations | CC BY 4.0 | "The annotations are licensed by Google LLC under CC BY 4.0 license." | https://storage.googleapis.com/openimages/web/factsfigures_v7.html |
| Images | listed as CC BY 2.0, **not verified by Google** | "The images are listed as having a CC BY 2.0 license." / "we make no representations or warranties regarding the license status of each image" / "you should verify the license for each image yourself." | same page |

- Per-image metadata exists (header read from the validation CSV):
  `ImageID,Subset,OriginalURL,OriginalLandingURL,License,AuthorProfileURL,Author,Title,OriginalSize,OriginalMD5,Thumbnail300KURL,Rotation`
- Class ids from https://storage.googleapis.com/openimages/v7/oidv7-class-descriptions-boxable.csv
- Image copies: "The images are rescaled to have at most 1024 pixels on their longest side" — https://github.com/cvdfoundation/open-images-dataset
- Commercial use: allowed by CC BY 2.0 / 4.0 with attribution. The licence value is a 2016–2017 snapshot from Flickr.

## 2. Roboflow Universe "Houseplants Image Detection"

URL: https://universe.roboflow.com/houseplants-dataset-for-bibitunggulid-bangkit-2023/houseplants-image-detection
(the page returned 403 to the reader; facts are from the Roboflow Universe search API)

- Declared: `"license":"CC BY 4.0"`, 2,077 images, object detection, 24 classes (20 names seen, one is `Alocasia`), 1 version, updated 2023-05-22, `"description":null`.
- No statement of where the images came from; the Bangkit capstone repo was not found.
- Roboflow terms (https://roboflow.com/terms): CC BY 4.0 is the **default** when the uploader picks nothing — "such User Content shall be licensed pursuant to the Creative Commons CC BY4.0 License" (s.23(B)); "Company has not reviewed, and cannot review, all of the material ... posted" (s.18); the uploader warrants the rights (s.4(b)).
- **Status: `licence_unconfirmed` for the images** (self-declared, possibly a default, no provenance).

## 3. iNaturalist open data

| What | Quote | URL |
|---|---|---|
| Dataset licences | "Creative Commons or Public Domain (CC0), varying by image." (NC / ND photos are in the bucket too: filter per photo) | https://registry.opendata.aws/inaturalist-open-data/ |
| Path | "s3://inaturalist-open-data/photos/[photo_id]/medium.[extension]" | https://github.com/inaturalist/inaturalist-open-data |
| Attribution | 'Photos with a CC0 license can be attributed as "[observer name, or observer login], no rights reserved (CC0)".' / '"© [observer name, or observer login], some rights reserved ([license abbreviation])".' | same repo |
| Photo licence is separate | "your observations can be licensed separately from your photos and sounds" / "you cannot retroactively revoke the license" | https://help.inaturalist.org/en/support/solutions/articles/151000173511 |
| API limits | "The API is intended to support application development, not data scraping." / "max of 100 requests per minute ... keep it to 60 requests per minute or lower, and to keep under 10,000 requests per day." | https://api.inaturalist.org/v1/docs/ |
| **Terms of Use, second-hand** | "Prohibited Use for Commercial AI Training. Users may not use any iNaturalist data for training artificial intelligence, machine learning models, large language models, or similar networks, algorithms, or systems for commercial purposes." | quoted in https://forum.inaturalist.org/t/what-is-this-inaturalist-and-generative-ai/66140/153 ; terms page https://www.inaturalist.org/pages/terms **could not be opened** (403, and a Cloudflare check in the browser) |

- Photo licences CC0 / CC BY themselves allow commercial use.
- Whether the Terms clause also covers CC0 / CC BY photos taken from the AWS bucket is disputed on the forum, no staff answer found
  (https://forum.inaturalist.org/t/can-i-use-inaturalist-aws-open-data-to-train-commercial-ai-model/77663).
- **Status: photo licence confirmed; commercial *training* use `licence_unconfirmed` until the owner reads the Terms page.**

## 4. Mendeley Data "Indoor Plant Varieties for Computer Vision Applications" (10.17632/ct79299k27.1)

URL: https://data.mendeley.com/datasets/ct79299k27/1 (page and public API both read)

- Licence: **CC BY 4.0** (not NC). Authors: Sajib Bin Mamun, Md Asraful Sharker Nirob, Md Taimur Ahad, Mashreka Akter, Pranta Saha, Md Assaduzzaman (Daffodil International University; City University, Bangladesh). Published 2024-11-04.
- Own photos: "Images were captured using a Xiaomi M2101K61 smartphone." (BADC Kashimpur and nearby nurseries, 28 Oct – 20 Nov 2023).
- 1,172 original images, 7 classes (Aglaonema, Cryptanthus, Devil's Ivy, Heartleaf Philodendron, N-Joy Pothos, Rhaphidophora, ZZ Plant). No Alocasia. Classification only, no boxes.
- **Status: confirmed, commercial use allowed with attribution.**

## 5. Models

| Model | Licence | Quote | URL |
|---|---|---|---|
| BioCLIP 2 weights | MIT | "License: MIT" | https://huggingface.co/imageomics/bioclip-2 |
| BioCLIP 2 code | MIT | "BioCLIP 2 is released under the MIT License." | https://github.com/Imageomics/bioclip-2 |
| DINOv2 | Apache-2.0 | "DINOv2 code and model weights are released under the Apache License 2.0." | https://github.com/facebookresearch/dinov2 |

Note: BioCLIP 2 was trained on TreeOfLife-200M, which includes iNaturalist photos; the licence of that training data was not checked.

## 6. Out of scope (reason confirmed)

- Kaggle `kacpergregorowicz/house-plant-species`: CC BY-NC-SA 4.0, "Collected from Bing Images".
- Kaggle `russellchan/healthy-and-wilted-houseplant-images`: "Data files © Original Authors", collected from Google Images.
