# Baseline evaluation — synthetic-dev / test

Sheets evaluated: **6**. Model: `ghai-baseline-pixel-hgb` (features hf-1), trained on 28 sheets (synthetic-dev (synthetic)).

## Pixel segmentation

| class | precision | recall | IoU |
|---|---|---|---|
| wall | 0.999 | 0.9987 | 0.9977 |
| door | 0.5011 | 0.9882 | 0.4981 |
| window | 0.9989 | 0.9994 | 0.9983 |

## Objects (one-to-one match at IoU ≥ 0.5)

| label | predicted | ground truth | matched | precision | recall | F1 | mean IoU of matches |
|---|---|---|---|---|---|---|---|
| wall | 58 | 60 | 58 | 1.0 | 0.9667 | 0.9831 | 0.8604 |
| door | 35 | 38 | 33 | 0.9429 | 0.8684 | 0.9041 | 0.8909 |
| window | 35 | 35 | 35 | 1.0 | 1.0 | 1.0 | 0.8683 |
| room | 42 | 42 | 42 | 1.0 | 1.0 | 1.0 | 0.8491 |

## Geometric reconstruction (after NormalizedPlan → HouseModel)

- Sheets converted: 6 (valid HouseModel without errors: 6)
- Walls matched within 0.3 m: recall 0.95, precision 0.9828
- Mean wall endpoint error of matched walls: 0.019 m
- Exact counts — rooms: 6/6, doors: 2/6, windows: 6/6

## Resolution shift (unseen seeds; trained at 40 px/m)

| px per metre | wall F1 | door F1 | window F1 | room F1 | walls within 0.3 m (recall) |
|---|---|---|---|---|---|
| 28 | 0.6279 | 0.0323 | 0.9873 | 0.814 | 0.4576 |
| 40 | 0.9831 | 0.6957 | 1.0 | 0.9783 | 0.9322 |
| 60 | 0.6447 | 0.7734 | 0.0 | 1.0 | 0.3559 |

The baseline's features are scale-dependent: preprocess real drawings to ~40 px/m, and expect
much lower numbers on real plans than on synthetic ones. These results are NOT real-world accuracy.
