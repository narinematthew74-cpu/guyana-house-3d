# Stage 5C: controlled real-world AI training

Date: 2026-10-25. **One research-only pilot completed; no production model, preprocessing, application or performance-component deployment. Do not recommend this candidate for deployment.**

The production baseline reproduced exactly on all 64 original CubiCasa drawings. One bounded pilot then completed **8 updates in 54.922 seconds**. Early stopping retained the **four-update** validation-safe checkpoint. Its fully evaluated results are below, including real-drawing, rendered and synthetic regressions. Dataset rights and one-seed evidence independently prevent commercial deployment, even if an aggregate score improves.

**No meaningful original-drawing recognition gain was demonstrated.** Door native F1 changed 0.0416→0.0413, window F1 0.1057→0.1007, and room pixel IoU 0.6657→0.6683. Doors still match 15/681 source objects, with five additional false positives; matched windows fall from 53/565 to 50/565. Rendered valid houses fall from 63/64 to 62/64. Keep the existing production model.

Machine-readable [results/gates](benchmarks/stage5c-v1/results-summary.json), [training audit](benchmarks/stage5c-v1/training-audit.json) and [readiness summary](benchmarks/stage5c-v1/dataset-readiness-summary.json) accompany this report.

## Dataset readiness and leakage checks

Reverified **4,977** converted annotations: the 4,976 main examples plus the separate large-source supplement. Each main example was matched against its original SVG objects, class-eligibility flags, annotation/image SHA256 and official partition. Original files and the 4200/400/400 official lists remain unchanged. The resource-exception large source remains outside training/evaluation.

The **23 rejected sources** all contain malformed direct `Column FreeShape` polygons. Their original failure types are {'A linearring requires at least 4 coordinates.': 15, 'Malformed source polygon coordinates': 8}, across partitions {'test': 3, 'train': 19, 'validation': 1}. Degenerate closed rings reduce to fewer than three vertices; other coordinate lists are too short. These unsupported-column failures conservatively reject the whole sample. All remain excluded; none were repaired or silently relabelled. Exact source IDs, XML paths and failures: [rejection audit](benchmarks/stage5c-v1/rejected-examples.json). [All-source visual sheet](../.verification/stage5c/source-review-v2/all-23-rejections.jpg).

Preserved the 44 previously flagged duplicate pairs, including 12 cross-partition pairs, and quarantined every implicated source from pilot training/monitoring. Visual review confirmed the concern: some canonical splits contain identical or near-identical drawings, including `high_quality/1506` and training relative `1742`. That relative is not in this pilot. Additional eight-orientation raw-image screening against all 800 official validation/test sources and cross-source reserved layout-fingerprint checks found no pilot overlap. This establishes no **known scoped-pilot leakage**, not certified global building-family independence. Reserved ResPlan final-test pixels were not read.

The frozen pool is **48 CubiCasa train + 48 ResPlan train**, monitoring **32+32**, and the same **64 CubiCasa official test** IDs reserved for evaluation. Actual optimizer exposure was **16+16** unique examples; the retained four-update checkpoint saw **8+8**. Pool size is not a claim that all examples were trained on. Original-drawing, rendered and synthetic cohorts remain separate. No correction exports or unknown-rights drawings entered training.

Licensing/provenance: [official CubiCasa repository](https://github.com/CubiCasa/CubiCasa5k), [official Zenodo archive 2613548](https://zenodo.org/records/2613548). Repository notice: CC BY-NC 4.0; archive metadata: **CC BY-NC-SA 4.0**, retained as noncommercial research-only. Archive SHA256 `a4a3398534d6abb7db7b8c6ca8877a6edf18897dcbd20f4582b3fdd3c46632a5`; acquisition receipt/notices remain local. ResPlan retention data is CC BY 4.0. No new download, paid service or system installation occurred.

## Class and coordinate compatibility

Native SVG coordinates match `F1_scaled.png`; do not resize them from a mismatched viewBox. Source semantic groups, not decorative panel/control polygons, define objects. Whole-frame training letterboxes use actual rounded raster dimensions for exact image/mask transforms; paired augmentation preserves all mask content. Nine training-input/mask alignments were visually inspected.

Classes remain background/wall/door/window/generic room. `Space` subtypes including Outdoor map to generic room; room type and enclosure are not recognized. Stairs, columns, furniture, railings and unrepresented source categories are preserved as original metadata, not invented production outputs. Missing/invalid/out-of-frame categories are unavailable, never verified negatives. Training uses complete-core sources; this selection can bias against plans without annotated objects.

## Baseline and frozen experiment

Production: `R20261003-124349-commercial_compatible-quick`, SHA256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. The original 64-example Stage 5B pixel counts, native matches, exact preprocessing matrices and geometry diagnostics reproduced **exactly** before optimizer work. The 64 rendered and two synthetic controls were also rerun before the pilot.

Candidate: `C20261025-152506-mixed-frozen-s42-bc6850ac`, SHA256 `006aeb4867d2f6e88cb05e9500faac7ca32c6f965a54b1932368318afd90327b`. All new checkpoints remain in its uniquely named research directory; no existing checkpoint is overwritten or selected.

The [frozen policy](../ai/experiments/stage5c/pilot-v1.json) allows one CPU run, seed 42, at most 12 updates or 120 training/monitoring wall seconds, RSS ≤2.5 GiB and free RAM ≥1 GiB. Same five-class U-Net/base 16/input 256; AdamW 1e-5, weight decay 1e-4, batch 4 with exactly two examples per source; fixed CE weights `[0.25,0.70,2.01,1.77,0.27]` + 0.5 foreground Dice; gradient clipping 1. Encoder stages 0/1 and all BN statistics are frozen. Augmentation: paired 90° rotations/mirroring and mild brightness changes; no crops/zoom/structural erasure.

Checkpoints every four updates; strict validation selection protects wall/window/room IoU and precision in each domain (0.005 tolerance), with a 0.02 hard regression stop and patience 1. Eight updates raised mean validation IoU but failed strict wall precision in both domains, so early stopping retained step four. This is one combined pilot, not a causal ablation of mixing/freezing/weighting. No retry, second seed or additional variant ran.

| Updates | Checkpoint | SHA256 | Mean monitor IoU | Strict critical selection |
|---|---|---|---|---|
| 4 | step-004.pt | 006aeb4867d2f6e88cb05e9500faac7ca32c6f965a54b1932368318afd90327b | 0.5885 | passed |
| 8 | step-008.pt | 2ba5b96558aad9a074cf3497446a4d1aae675fb6e8a34f308cbc687ea09d9e20 | 0.5890 | cubicasa:wall:precision; resplan:wall:precision |

Independent tensor inspection verified unchanged early-encoder and BN state, changed trainable tensors, source-balanced batches, frozen input hashes and no held-out optimizer exposure. Every trained checkpoint explicitly carries research-only lineage.

## Original real drawings: per-class results

Same 64 original PNGs, unchanged production adaptation/extraction/reconstruction, max-side 2048 and neural input 256. Exact transforms map predictions to a whole-frame ≤1024 reference raster for scoring/display only. Cropped-away structures count as missing. Pixel metrics are micro-averaged over eligible references; wall scoring needs compatible wall/opening truth and room scoring needs all core classes.

| Class | Scored cases | Baseline P | Baseline R | Baseline IoU | Candidate P | Candidate R | Candidate IoU |
|---|---|---|---|---|---|---|---|
| wall | 57 | 0.3858 | 0.6998 | 0.3310 | 0.3833 | 0.7048 | 0.3303 |
| door | 64 | 0.1007 | 0.0562 | 0.0374 | 0.1020 | 0.0561 | 0.0376 |
| window | 63 | 0.2904 | 0.2111 | 0.1393 | 0.2933 | 0.2088 | 0.1389 |
| room | 45 | 0.8583 | 0.7479 | 0.6657 | 0.8686 | 0.7435 | 0.6683 |

Source-native grouped polygon instances use IoU ≥0.5. Missing annotation is not an absent object.

| Native object | Cases | Baseline P / R / F1 | Candidate P / R / F1 | Baseline FP / misses | Candidate FP / misses |
|---|---|---|---|---|---|
| door | 64 | 0.3659 / 0.0220 / 0.0416 | 0.3261 / 0.0220 / 0.0413 | 26 / 666 | 31 / 666 |
| window | 63 | 0.1210 / 0.0938 / 0.1057 | 0.1168 / 0.0885 / 0.1007 | 385 / 512 | 378 / 515 |
| room | 51 | 0.1925 / 0.2545 / 0.2192 | 0.1947 / 0.2512 / 0.2194 | 650 / 454 | 633 / 456 |

Matched localization errors in reference pixels (matched objects only): door 2.6581 → 2.6976; window 3.9215 → 3.3805. These are not errors for missed objects, physical distances or overall localization accuracy. Room instance coverage (51) differs from pixel coverage (45) because its reference prerequisites differ.

| Official style | Cases | Wall B | Wall C | Door B | Door C | Window B | Window C | Room B | Room C | Room native F1 B | Room native F1 C |
|---|---|---|---|---|---|---|---|---|---|---|---|
| colorful | 6 | 0.4646 | 0.4641 | 0.1208 | 0.1207 | 0.3509 | 0.3539 | 0.7914 | 0.7917 | 0.3478 | 0.3429 |
| high_quality | 13 | 0.3790 | 0.3780 | 0.0490 | 0.0485 | 0.2674 | 0.2665 | 0.7281 | 0.7282 | 0.2671 | 0.2847 |
| high_quality_architectural | 45 | 0.3029 | 0.3022 | 0.0279 | 0.0282 | 0.0874 | 0.0867 | 0.6169 | 0.6206 | 0.1882 | 0.1835 |

| Official style | Cases | Door native F1 B | Door native F1 C | Window native F1 B | Window native F1 C |
|---|---|---|---|---|---|
| colorful | 6 | 0.2456 | 0.2456 | 0.2373 | 0.2414 |
| high_quality | 13 | 0.0462 | 0.0611 | 0.2767 | 0.2564 |
| high_quality_architectural | 45 | 0.0187 | 0.0148 | 0.0611 | 0.0591 |

Style counts are total examples; per-class coverage is retained in JSON. Small style slices and one seed cannot establish statistical significance or broad generalization. No permissioned Guyanese/Caribbean originals are available. Existing project-generated CAD fixtures are not regional real drawings.

## Reconstruction and boundaries

| Original-drawing reconstruction measure | Baseline | Candidate |
|---|---|---|
| Valid-house rate | 1.0000 | 1.0000 |
| Endpoint-connectivity diagnostic | 0.6385 | 0.6405 |
| Mean closed wall enclosures (diagnostic) | 7.7031 | 8.1875 |
| Reconstructed wall occupancy IoU | 0.3282 | 0.3290 |

| Source boundary | Eligible cases | Mean boundary distance B (px) | Mean boundary distance C (px) |
|---|---|---|---|
| wall | 57 | 27.5076 | 27.5199 |
| room | 45 | 28.1227 | 28.0170 |

Boundary distances are symmetric raster distances, not physical measurement or topology correctness. Endpoint connectivity and closed enclosures describe generated geometry, not independently labelled source wall-graph or room-closure accuracy. Openings have valid generated support links, but correct source wall association is unmeasured. Physical scale, absolute dimensions, independently annotated footprint similarity and true wall connectivity remain **unavailable/null**; the 15 m image span and default heights in 3D are illustrative assumptions.

Schema-valid output is not faithful reconstruction. Invalid houses remain in the denominator and receive zero reconstructed-wall fidelity where truth exists. Original-image execution errors: baseline 0, candidate 0.

Connectivity/enclosure diagnostics are averaged over valid generated houses; validity-rate and reconstructed-wall metrics retain invalid cases in their denominators. Their conditional means must not conceal newly invalid outputs.

## Rendered and synthetic regression controls

| Cohort | Class | Baseline IoU | Candidate IoU | Baseline P | Candidate P |
|---|---|---|---|---|---|
| real_geometry_rendered | wall | 0.8412 | 0.8424 | 0.9061 | 0.9036 |
| real_geometry_rendered | door | 0.6701 | 0.6714 | 0.7438 | 0.7444 |
| real_geometry_rendered | window | 0.7248 | 0.7276 | 0.7499 | 0.7532 |
| real_geometry_rendered | room | 0.9437 | 0.9436 | 0.9790 | 0.9814 |
| synthetic | wall | 0.7473 | 0.7432 | 0.7922 | 0.7842 |
| synthetic | door | 0.4900 | 0.4912 | 0.5059 | 0.5065 |
| synthetic | window | 0.6756 | 0.6796 | 0.7088 | 0.7131 |
| synthetic | room | 0.7646 | 0.7850 | 0.7756 | 0.7975 |

Rendered valid-house rate: 0.9844 → 0.9688; native room F1 0.6951 → 0.6878. New invalid reconstructions: resplan-11974. [Exact geometry errors](benchmarks/stage5c-v1/new-invalid-reconstructions.json). Native precision/recall/localization and reconstruction diagnostics for both cohorts are in the JSON comparison. No aggregate segmentation average overrides these failures.

## Door/window limitation investigation

On the 48-image CubiCasa training-source audit, **200/436 doors** project to a thinner bounding dimension below 2 px at input 256, including **39 below 1 px**. At 512 these counts fall to 39 and 10. Windows: 42/420 below 2 px at 256, versus 2 at 512. This is projected source geometry, not model accuracy, and it does not guarantee each object survives rasterization. Background/room dominance and rare openings motivate source-balanced batches and fixed class-aware loss, but a tiny pilot does not establish an optimal weighting.

Training-pool pixel shares at the actual 256 input (not test-derived loss weights):

| Training source | Background | Wall | Door | Window | Generic room |
|---|---|---|---|---|---|
| cubicasa | 61.974% | 5.547% | 0.605% | 1.213% | 30.661% |
| resplan | 53.492% | 5.995% | 0.727% | 1.009% | 38.778% |

Six validation-only truth-mask controls isolate resolution/extraction from neural prediction:

| Oracle control | Native object | Validation cases | F1 after existing extraction |
|---|---|---|---|
| source-truth-reference | door | 6 | 0.4421 |
| source-truth-reference | window | 6 | 0.7143 |
| source-truth-reference | room | 6 | 0.7725 |
| source-truth-256-restored | door | 6 | 0.3297 |
| source-truth-256-restored | window | 6 | 0.5103 |
| source-truth-256-restored | room | 6 | 0.7582 |

These are explicitly **ground-truth controls, not AI predictions or calibrated confidence**. The existing axis-oriented extractor imposes wall support, size/shape and swing-arc conditions; door predictions without sufficient arc evidence can become plain openings. Even source-truth segmentation does not guarantee perfect native door/window/room instances. Scanned symbols, sliding/cased openings and thin detail can therefore fail at both recognition and extraction layers.

Evidence does not establish that every segmentation architecture is fundamentally unsuitable. A separately approved study should compare higher-resolution whole-footprint recognition and a specialized opening detector against the same baselines, while reconciling source door/opening semantics. Increasing model width alone does not restore lost spatial detail. No detector or new output class was introduced into production.

## Performance, resource use and experimental optimization

Hardware: Intel Core i5-1335U, 12 logical CPUs, ~15.65 GiB RAM, existing Windows/Python environment; PyTorch 2.14.1+cpu/OpenCV 5.0.0. Training/monitoring wall time 54.922 s, process CPU time 213.125 s across four Torch threads, peak process RSS 700.3 MiB. Preparation/initial monitor took 18.875 s separately. No GPU training or GPU-memory accuracy number is claimed.

Mean phase wall seconds over the same original drawings:

| Phase | Baseline seconds | Candidate seconds |
|---|---|---|
| deskew | 1.2099 | 1.3527 |
| geometryExtraction | 10.2101 | 14.9861 |
| geometryNormalization | 0.0377 | 0.0340 |
| houseReconstruction | 0.0318 | 0.1083 |
| imageDecode | 0.1029 | 0.2429 |
| imagePreparation | 4.4700 | 8.3370 |
| modelInitialization | 0.1376 | 0.1470 |
| neuralInference | 0.2506 | 0.4724 |
| pageRectification | 0.0266 | 0.0286 |

Baseline mean/p95/max production-call seconds: 20.1113 / 40.0299 / 47.9510; candidate 31.3156 / 104.8741 / 207.3594. Observed production calls exceeding the desktop's 180-second reference limit: 0/64 and 1/64. These batch calls do not enforce the HTTP deadline, so they are **not** 64 measured application timeout requests. Host contention was uncontrolled; case CPU versus wall times show scheduling effects. Do not attribute a wall-time difference entirely to the candidate weights.

Mean recorded per-case process CPU seconds were 21.2883 and 17.6963; these can differ substantially from wall time under load. The actual installed production application completed its separate HTTP smoke import in **44.516 s**, with **0/1 observed HTTP timeouts** on that project-owned synthetic fixture. This is not a real-world or heavy-load timeout-rate estimate, and the candidate was never served through the production app.

Fresh interpreter import timings: OpenCV 0.530 s, PyTorch 8.718 s, with normal OS cache. Per-call model loading is comparatively small; caching-only/thread probes preserved exact outputs on one validation source, but the control's cProfile overhead and sequential cache order prevent a causal speed claim.

cProfile found repeated swing-arc sampling a major extraction hotspot (~12 seconds in one control). An isolated vectorized implementation preserves the original sample search and floating-point score operations. Thirty-two randomized score comparisons and two full validation examples preserved **exact float32 neural outputs, confidence, objects, transforms and 3D geometry**. Observed whole-call times were 26.001→16.544 s and 37.079→19.065 s. Timing is exploratory; these two cases are not enough for production validation. The optimization is in `ghai/realworld`, excluded from the desktop payload, and temporarily patched only in its probe process. No cropping, image-resolution reduction, room removal or production timeout change occurred.

## Visual inspection and failures

Offline galleries show original display image, native truth, both checkpoint predictions, differences and both actual 3D HouseModels:

- [Original real drawings](../.verification/stage5c/comparison-real-v1/index.html)
- [Rendered/synthetic controls](../.verification/stage5c/comparison-retention-v1/index.html)
- [Pilot input alignment](../.verification/stage5c/source-review-v2/pilot-input-alignment.jpg)

Confidence values include uncalibrated softmax/rule-derived values; no calibrated architectural probabilities are fabricated. Ground-truth class eligibility and unavailable reasons accompany each example. Research images/overlays remain gitignored and outside commercial assets.

Known failure mechanisms include cropping an entire layout from multi-layout drawings (unchanged input transforms), thin openings, source door symbols rejected by arc rules, imperfect room separation and new invalid reconstructed houses. The frozen structural gates prevent selecting by mean IoU alone. Pilot monitoring used pixel metrics; it did not perform full geometric validation every four updates, so a validation-safe model can still regress in held-out reconstruction.

Development failures retained in logs: one hand-built test fixture lacked required annotation-validation metadata; a first oracle collector passed two-point boxes to polygon matching. Both were corrected without source-image, model or production-code changes. Malformed-column exclusions remain unresolved as source data and stay quarantined.

## Verification, eligibility and next steps

| Cohort | Numerical regression gates | Failures |
|---|---|---|
| CubiCasa originals | passed | none |
| real_geometry_rendered | failed | new invalid reconstructions: resplan-11974 |
| synthetic | failed | endpoint connectivity diagnostic |

Exploratory ≥0.02 native F1 gain achieved: door False, window False. These thresholds are diagnostic, not statistical significance. Reproducibility across seeds is **not established** because only one pilot was authorized. Research-only data rights do not permit commercial promotion under project policy. **No deployment recommendation or automatic promotion.**

Regression results: frontend 613 passed, backend 22 passed, frontend typecheck/lint passed, safe Python suite **473 passed / 1 skipped**, including 15 Stage 5C safety/optimization tests. Three existing training-bearing integration modules were intentionally excluded to avoid unauthorized training. Existing Vite configuration and backend dependency warnings remain. Paired gallery browser checks and actual desktop verification are recorded in [final verification](benchmarks/stage5c-v1/verification.json).

All 219 protected source/checkpoint/reservation hashes and the selected production model remain unchanged. Source checkpoints preserve the preexisting dirty workspace; experimental weights never enter `ai/runs` or packaged runtime. User project storage is isolated from test data.

The actual installed application passed all **11** offline import/correction/undo/redo/3D/persistence/backup/security checks using its original selected model. Canonical, build-tree, portable and installed payload identities match; each verifies 338 immutable payload files and 84 current-source files. Research weights and experimental code are absent from those payloads. The original default-data snapshot (zero files) is unchanged; functional project/backup preservation is proven using isolated fixtures, not a claim of recovering preexisting user projects.

Recommended next work, requiring separate approval: validate the arc optimization on the complete accuracy/regression cohorts and under controlled native-app load; review door-versus-opening annotation policy; add geometry-validity/native-instance checks to checkpoint monitoring; then consider one isolated higher-resolution or specialized-opening research experiment with a measured resource budget and compatible permissioned data. Obtain suitable Guyanese/Caribbean examples and commercial rights before regional/commercial claims. **No additional training, resume, second seed, model replacement or performance rollout is authorized by this completed pilot.**
