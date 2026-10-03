# Baseline evaluation — synthetic data — FE-20260930-dfc90ab8 / test

Sheets evaluated: **8**. Model: `ghai-baseline-pixel-hgb` (features hf-2), trained on 48 sheets (TM-20260930-f5b08336 (synthetic data, 48 houses)).

## Pixel segmentation

| class | precision | recall | IoU |
|---|---|---|---|
| wall | 0.9933 | 0.9982 | 0.9915 |
| door | 0.2934 | 0.9759 | 0.2913 |
| window | 0.893 | 1.0 | 0.893 |

## Objects (one-to-one match at IoU ≥ 0.5)

| label | predicted | ground truth | matched | precision | recall | F1 | mean IoU of matches |
|---|---|---|---|---|---|---|---|
| wall | 79 | 85 | 78 | 0.9873 | 0.9176 | 0.9512 | 0.8514 |
| door | 46 | 54 | 41 | 0.8913 | 0.7593 | 0.82 | 0.8759 |
| window | 50 | 50 | 50 | 1.0 | 1.0 | 1.0 | 0.8141 |
| room | 62 | 62 | 62 | 1.0 | 1.0 | 1.0 | 0.8116 |

## Geometric reconstruction (after NormalizedPlan → HouseModel)

- Sheets converted: 8 (valid HouseModel without errors: 8)
- Walls matched within 0.3 m: recall 0.8941, precision 0.962
- Mean wall endpoint error of matched walls: 0.086 m
- Exact counts — rooms: 8/8, doors: 3/8, windows: 8/8
