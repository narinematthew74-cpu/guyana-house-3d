# Baseline evaluation — synthetic data — TM-20260930-f5b08336 / validation

Sheets evaluated: **8**. Model: `ghai-baseline-pixel-hgb` (features hf-2), trained on 48 sheets (TM-20260930-f5b08336 (synthetic data, 48 houses)).

## Pixel segmentation

| class | precision | recall | IoU |
|---|---|---|---|
| wall | 0.9925 | 0.9975 | 0.99 |
| door | 0.3075 | 0.9516 | 0.3028 |
| window | 0.9516 | 0.9996 | 0.9512 |

## Objects (one-to-one match at IoU ≥ 0.5)

| label | predicted | ground truth | matched | precision | recall | F1 | mean IoU of matches |
|---|---|---|---|---|---|---|---|
| wall | 78 | 82 | 76 | 0.9744 | 0.9268 | 0.95 | 0.8453 |
| door | 46 | 53 | 37 | 0.8043 | 0.6981 | 0.7474 | 0.8598 |
| window | 50 | 51 | 50 | 1.0 | 0.9804 | 0.9901 | 0.836 |
| room | 57 | 58 | 52 | 0.9123 | 0.8966 | 0.9044 | 0.8249 |

## Geometric reconstruction (after NormalizedPlan → HouseModel)

- Sheets converted: 8 (valid HouseModel without errors: 7)
- Walls matched within 0.3 m: recall 0.8537, precision 0.8974
- Mean wall endpoint error of matched walls: 0.039 m
- Exact counts — rooms: 7/8, doors: 2/8, windows: 6/8
