# Box check result: Open Images Houseplant boxes (2026-12-08)

Brief: BOX_CHECK_BRIEF_OI_HOUSEPLANT.md. Measurement only; the owner decides go / no-go.
Kernel: dolgfish/hfc-oi-boxcheck-261208 (private, CPU), sheets in its output (sheet_g0_01..14, sheet_g1_01..04).
Per-box labels: manifests/box_check_labels.csv (one reviewer, Claude, by eye on the sheets).

## CSV counts (all 24,677 Houseplant boxes)
IsGroupOf=1 1,481 (6.0 %; train 5.1 %), IsDepiction=1 230 (0.9 %), IsTruncated=1 6,754 (27.4 %), flags -1: 30.
Images with only Flowerpot boxes (no Houseplant box): 2,724 of 12,753 (train 2,571).

## Sample (train, seed 0): 160 boxes IsGroupOf=0, 40 boxes IsGroupOf=1
| bucket | IsGroupOf=0 | IsGroupOf=1 | all train (weighted estimate) |
|---|---|---|---|
| whole_plant_with_pot | 107 (66.9 %) | 0 | 63.5 % |
| whole_plant_no_pot | 18 (11.2 %) | 0 | 10.7 % |
| part_of_plant | 9 (5.6 %) | 0 | 5.3 % |
| several_plants | 6 (3.8 %) | 38 (95 %) | 8.4 % |
| not_a_plant_or_wrong | 20 (12.5 %) | 2 (5 %) | 12.1 % |

Weights: train 21,644 boxes IsGroupOf=0, 1,160 IsGroupOf=1.
not_a_plant_or_wrong in IsGroupOf=0 (20): cut flowers in a vase 8, picture / embroidery / decor 4 (only 2 flagged
IsDepiction), box too small to judge 6, empty pot 1, photo collage 1.
several_plants estimate: ~1,100 boxes in IsGroupOf=1 vs ~810 in IsGroupOf=0, so dropping IsGroupOf=1 removes about
58 % of them, not nearly all.
Many boxes are tiny (plant a few pixels wide in a street or building scene).

## Owner decision (2026-12-08)
Drop whole images that have an IsDepiction=1 Houseplant box (117) or a person (1,483); 1,580 images in all (20 overlap).
Left: 11,173 images, 21,621 Houseplant boxes (train 19,946 / test 1,193 / val 482), of which IsGroupOf=1 1,312.
Recorded in docs/decisions.md under C51. IsGroupOf / small boxes / pot: not decided yet.
