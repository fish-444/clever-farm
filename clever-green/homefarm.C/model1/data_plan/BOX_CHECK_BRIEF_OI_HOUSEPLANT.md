# Brief: do Open Images "Houseplant" boxes cover one whole plant? (2026-12-08)

For another agent. Report in Korean to the owner (소유자님), short, decisions first. Code and files in English.

## Why

homefarm.C will train a new YOLO "plant finder" that boxes every plant in a photo, so each plant can be cropped and
given a 3D shape suggestion. The plan merges Open Images `Houseplant` boxes with the owner's `canopy` boxes into one
class. The owner's rule: **if the Houseplant boxes enclose one whole individual plant, training goes ahead; small
errors are fine.** Your job is only to measure this. Do not train anything and do not decide the go / no-go.

The owner's `canopy` box = the leafy part of one plant (pot not included). A Houseplant box that also includes the pot
still counts as "whole plant" for this purpose; note it separately.

## Data (Kaggle only, private, account `dolgfish`)

- Kernel output of `dolgfish/hfc-oi-houseplant-261206` (source: `notebooks/hfc-oi-houseplant-261206/run.py`):
  - `boxes_open_images.csv`: one row per box, Open Images columns as published (`ImageID`, `LabelName`, normalised
    `XMin XMax YMin YMax`, `IsOccluded IsTruncated IsGroupOf IsDepiction IsInside`), class MIDs: Houseplant `/m/03fp41`,
    Flowerpot `/m/0fm3zh`.
  - `manifest_open_images.csv`: image id, split, `n_houseplant_boxes`, `n_flowerpot_boxes`, `has_person`, `commercial_ok`.
  - `images_NNN.tar`: images as `images/<ImageID>.jpg`.
- Read them by adding that kernel to `kernel_sources` of a new private script kernel. Never download the tar files to
  the PC.

## Task

1. Count from the CSV alone: Houseplant boxes in total and per split, and the share with `IsGroupOf=1` (box drawn around
   several plants — a likely mismatch), `IsDepiction=1` (picture of a plant), `IsTruncated=1`.
2. Draw a random sample (fixed seed, about 200 Houseplant boxes from train, `IsGroupOf=0` and `=1` reported apart) on
   numbered contact sheets inside a Kaggle kernel (CPU is enough). Look at the sheets and put each box in one bucket:
   `whole_plant_no_pot` / `whole_plant_with_pot` / `part_of_plant` / `several_plants` / `not_a_plant_or_wrong`.
3. Report a table of the bucket shares (with counts) for all boxes, for `IsGroupOf=0` only, and how many images have no
   Houseplant box but only Flowerpot boxes. Add whether dropping `IsGroupOf=1` boxes would remove most `several_plants`.
4. Give the owner the table and the sheet links; the owner decides. If you suggest dropping a box type, present it as
   an option, not a decision.

## Rules

- No commit, no push, no installers on the PC, no image bulk under OneDrive (at most 30 check images locally, outside
  OneDrive). Kaggle datasets / kernels private only.
- Never open `작업물저장소/api.txt`, `farm_env.bat`, `farm_env.sh`. Keys only from env / Kaggle Secrets.
- Use is non-commercial (`USE_DECISION.md`); Open Images stays `commercial_ok = unconfirmed`.
- Check kernel status only when the owner asks ("확인"); no background polling.
- At the end append one line to `홈팜/handoff/LOG.md`: `date | Claude | what | files`.
