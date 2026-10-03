### Robustness — synthetic data, TM-20260930-f5b08336 validation (4 sheets), scale hidden

| condition | wall F1 | door F1 | window F1 | room F1 | walls within 0.3 m |
|---|---|---|---|---|---|
| long side 512px | 0.9425 | 0.5283 | 1.0 | 0.9524 | 0.814 |
| long side 768px | 0.9647 | 0.6038 | 1.0 | 0.9508 | 0.907 |
| long side 1024px | 0.9647 | 0.7273 | 1.0 | 0.9677 | 0.907 |
| long side 1536px | 0.9647 | 0.6182 | 1.0 | 0.9508 | 0.907 |
| long side 2048px | 0.9524 | 0.6182 | 1.0 | 0.9508 | 0.8837 |
| 150 dpi scan of a 300 dpi drawing | 0.8211 | 0.2273 | 1.0 | 0.9355 | 0.6047 |
| JPEG quality 35 | 0.9524 | 0.5385 | 1.0 | 0.9355 | 0.814 |
| blur σ1.5 | 0.6286 | 0.449 | 0.8214 | 1.0 | 0.3488 |
| noise σ12 | 0.8941 | 0.4688 | 0.8571 | 0.9032 | 0.814 |
| thicker lines | 0.422 | 0.3921 | 0.0 | 0.8966 | 0.3256 |
| thinner lines | 0.4088 | 0.0 | 0.0 | 0.0 | 0.0233 |
| low contrast | 0.9524 | 0.4138 | 0.9153 | 0.871 | 0.8372 |
| faded print | 0.9524 | 0.3492 | 0.9123 | 0.9355 | 0.8372 |
| rotated 4° | 0.0 | 0.0 | 0.0 | 0.9355 | None |
| perspective skew | 0.7561 | 0.6154 | 0.9434 | 0.9355 | None |
| shadow | 0.9524 | 0.4562 | 1.0 | 0.9032 | 0.8837 |
| screenshot | 0.9425 | 0.5926 | 1.0 | 0.9524 | 0.814 |
| phone photo | 0.8095 | 0.1578 | 0.963 | 0.9508 | None |

Notes: F1 at IoU ≥ 0.5. *walls within 0.3 m* is measured after conversion to a HouseModel; `None` means it can't be
measured (after a perspective warp the drawing no longer has one scale). The baseline only finds near-horizontal/vertical
walls, so any rotation defeats it. These are synthetic drawings: real scans will score lower.

### Compared with the Phase 2 baseline (no normalisation, no augmentation)

Same conditions, 3 other synthetic sheets (seeds 501–503), scale hidden; Phase 2.1 = the model above. Walls within 0.3 m, Phase 2 → Phase 2.1:

| condition | Phase 2 | Phase 2.1 |
|---|---|---|
| long side 1024px | 0.37 | 0.86 |
| long side 1536px | 0.00 | 0.91 |
| long side 2048px | 0.00 | 0.89 |
| 150 dpi scan of a 300 dpi drawing | — (nothing converted) | 0.80 |
| blur σ1.5 | 0.00 | 0.63 |
| faded print | — (nothing converted) | 0.83 |
| low contrast | 0.34 | 0.86 |

Still weak: doors under most degradations, thicker/thinner line weights, any rotation, phone photos.
