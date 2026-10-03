# Baseline evaluation — synthetic data — TM-20260930-f5b08336 / validation

Sheets evaluated: **8**. Model: `ghai-baseline-pixel-hgb` (features hf-2), trained on 48 sheets (TM-20260930-f5b08336 (synthetic data, 48 houses)).

## Pixel segmentation

| class | precision | recall | IoU |
|---|---|---|---|
| wall | 0.9456 | 0.9894 | 0.9361 |
| door | 0.2502 | 0.9453 | 0.2466 |
| window | 0.839 | 0.9927 | 0.8338 |

## Objects (one-to-one match at IoU ≥ 0.5)

| label | predicted | ground truth | matched | precision | recall | F1 | mean IoU of matches |
|---|---|---|---|---|---|---|---|
| wall | 78 | 82 | 75 | 0.9615 | 0.9146 | 0.9375 | 0.8256 |
| door | 44 | 53 | 30 | 0.6818 | 0.566 | 0.6185 | 0.8581 |
| window | 50 | 51 | 50 | 1.0 | 0.9804 | 0.9901 | 0.742 |
| room | 57 | 58 | 52 | 0.9123 | 0.8966 | 0.9044 | 0.8063 |

## Geometric reconstruction (after NormalizedPlan → HouseModel)

- Sheets converted: 8 (valid HouseModel without errors: 8)
- Walls matched within 0.3 m: recall 0.8415, precision 0.8846
- Mean wall endpoint error of matched walls: 0.046 m
- Exact counts — rooms: 7/8, doors: 1/8, windows: 7/8
