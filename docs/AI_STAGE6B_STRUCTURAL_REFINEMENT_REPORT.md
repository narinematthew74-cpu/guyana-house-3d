# Stage 6B — structural refinement and regression prevention

Completed isolated development and evaluation on 26 October 2026. **Do not deploy.** Validation selected the existing sine tile blend and identity continuity. The conservative repair candidates made no changes on validation; neither alternative tile blend improved wall IoU. Consequently Stage 6B reproduces Stage 6A, rather than improving its fragmentation or resolving its regressions. This is a negative experimental result, not an architectural accuracy improvement.

Production checkpoints, preprocessing, packaged application and saved user projects were preserved. No training, checkpoint creation, model promotion, dataset acquisition or paid service was used. Research files remain outside commercial runtime payloads. A pre-change source ZIP and a post-change ZIP are recorded in the verification seal.

## 1. Protocol, separation and reproducibility

Development used the existing 12 official validation drawings only: three blending alternatives × three continuity settings. Parameters and promotion gates were written before held-out scoring, then frozen in `.verification/stage6b/frozen.json`. The worker checks frozen source hashes. All 76 prior drawings replay exact saved float32 tile outputs; sine masks and wall/opening/room geometry must equal the sealed Stage 6A outputs. Production baseline metrics come from the original exact evaluations, not the float16 display replay.

An additional 12 previously unevaluated official test drawings (four per source style) were reserved by a fixed source-ID hash before parameter freeze. The reservation excludes prior archived evaluation source IDs, validation/training pools, reserved 64 examples, known duplicate families, incompatible labels and sources above the 12-megapixel bound. All prior result hashes are retained in `unseen-reservation.json`. These are newly evaluated drawings from the same dataset, not an external regional generalization study. Unknown near duplicates remain possible despite the existing family audit. No source images or original annotations were changed.

CubiCasa5K remains noncommercial research data: archive CC BY-NC-SA 4.0; repository CC BY-NC 4.0 restrictions were reviewed in the sealed preceding stages. This stage uses the already authorized local copy. No Guyanese/Caribbean cohort was available. Official partitions and existing final-test reservations remain unchanged.

Selected production SHA-256: `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. No YOLOX inference or research weights were introduced.

## 2. All 13 prior regressions

The following table records every Stage 6A wall-occupancy regression. “Recognition” means wall segmentation also worsened; “extraction” means segmentation improved while the final wall geometry worsened. These measured stage separations identify where to investigate; they do not prove a single causal mechanism. “Components” are connected finite wall-band components, not correct architectural junction counts.

| Drawing | Original pixels | A wall IoU | 6A/6B wall IoU | Change | Segmentation change | Components A → 6A | Main observed bottleneck |
|---|---:|---:|---:|---:|---:|---:|---|
| high_quality_architectural/6269 | 1014×1145 | 0.4378 | 0.3025 | -0.1353 | -0.1286 | 2 → 17 | Recognition |
| high_quality_architectural/4589 | 3164×1385 | 0.2505 | 0.1839 | -0.0667 | -0.0583 | 9 → 66 | Recognition |
| high_quality_architectural/479 | 916×1254 | 0.3034 | 0.2926 | -0.0107 | 0.1412 | 3 → 11 | Extraction |
| high_quality/20197 | 1260×1259 | 0.7510 | 0.7344 | -0.0166 | -0.0218 | 2 → 2 | Recognition |
| high_quality_architectural/8573 | 1658×833 | 0.5260 | 0.4303 | -0.0957 | -0.0204 | 1 → 9 | Recognition |
| high_quality_architectural/7715 | 1024×824 | 0.2505 | 0.1157 | -0.1348 | -0.0266 | 5 → 5 | Recognition |
| high_quality_architectural/1284 | 1691×1221 | 0.3333 | 0.2047 | -0.1286 | -0.0729 | 6 → 33 | Recognition |
| high_quality_architectural/3860 | 874×2618 | 0.1930 | 0.1361 | -0.0569 | 0.0543 | 4 → 49 | Extraction |
| high_quality_architectural/9886 | 1149×958 | 0.4366 | 0.2985 | -0.1382 | -0.2257 | 3 → 15 | Recognition |
| high_quality_architectural/9185 | 1437×833 | 0.1771 | 0.1278 | -0.0493 | -0.0964 | 4 → 11 | Recognition |
| high_quality_architectural/5760 | 1598×948 | 0.3737 | 0.3159 | -0.0578 | -0.0323 | 2 → 18 | Recognition |
| high_quality_architectural/1165 | 1702×773 | 0.3196 | 0.2904 | -0.0292 | 0.1046 | 1 → 20 | Extraction |
| high_quality_architectural/2149 | 742×1274 | 0.1844 | 0.1809 | -0.0035 | 0.0567 | 4 → 15 | Extraction |

Per-drawing visual findings (observational, not a substitute for annotation truth):

- **high_quality_architectural/6269**: Sparse full-plan geometry misses long horizontal exterior and interior runs; production mask is much broader. Yellow source highlighting and stairs/roof-like diagonal symbols coexist with wall strokes. Segmentation and occupancy both regress.
- **high_quality_architectural/4589**: Dense dimensions and a two-panel drawing leave disconnected short wall pieces; the heavy lower border also receives wall geometry. Both missing structural runs and extra nonbuilding strokes are visible.
- **high_quality_architectural/479**: Thin partition runs and the stair/bathroom cluster produce breaks and short false pieces despite the better aggregate full-plan segmentation metric. The failure persists in vector extraction.
- **high_quality/20197**: The clean drawing remains largely recognizable. Differences are subtle wall-band thickness/extent and opening cuts rather than a wholesale missing plan; consult pixel and matched-thickness measurements.
- **high_quality_architectural/8573**: The sepia source has separated top/right perimeter geometry and many short fixture-adjacent pieces. Long outlines do not form reliably connected structural bands.
- **high_quality_architectural/7715**: Several major left/top/bottom building runs are missing from extracted geometry; porch/stair linework creates small isolated detections. Such large omissions cannot be repaired by the bounded endpoint extension.
- **high_quality_architectural/1284**: Large exterior and room-separating runs are absent; isolated central fixture/stair strokes remain. This is more extensive than small collinear junction gaps.
- **high_quality_architectural/3860**: A small, cluttered, rotated plan has sparse extracted internal geometry and isolated lines outside the dense room cluster; segmentation gain does not translate into occupancy gain.
- **high_quality_architectural/9886**: Major top/bottom wall spans and interior partitions are incomplete while fixture-like rectangles on the left become wall pieces. This is the largest measured occupancy and segmentation regression among the 13.
- **high_quality_architectural/9185**: Long horizontal bands remain but the right perimeter and internal room dividers are incomplete. External sheet-border strokes also appear in the geometry; angled corner detail is poorly represented.
- **high_quality_architectural/5760**: Dimension and border lines above/outside the building receive geometry, while internal partition continuity is weak. Merely joining all nearby endpoints could reinforce these false structures.
- **high_quality_architectural/1165**: Thin exterior/partition runs are lost or disconnected while small stair/fixture pieces and annotation-adjacent strokes remain. The improved segmentation score alone does not explain the extracted geometry loss.
- **high_quality_architectural/2149**: A rotated source with projecting rooms has fragmented side/internal boundaries. Some long perimeter bands remain, but full-plan segmentation gain does not survive wall-band reconstruction.

Grouped result: {'recognition': 9, 'extraction': 4}. The full paired records include FP/FN pixel counts, missing/extra connected pixel regions, conditional wall-thickness errors, endpoint distance to verified source axes, room/geometry diagnostics, actual IoU changes and annotated structural extents.

No independent building-footprint or junction graph exists for these annotations. Bounding rectangles of annotated walls/rooms are stored as extent proxies and explicitly not scored as footprint truth. Missing/extra pixel regions are not mislabeled as semantic missing/extra wall counts. Thickness statistics apply only to matched, representable source-wall parts; endpoint distances are in native pixels, not surveyed metres or junction-position accuracy. All original 13 outputs pass basic geometry validation despite their accuracy regressions.

| Drawing | Missing occupancy pixels A → 6A | Extra occupancy pixels A → 6A | Matched thickness relative error A → 6A | Tile-boundary wall IoU / away |
|---|---:|---:|---:|---:|
| high_quality_architectural/6269 | 21176 → 60461 | 75480 → 22528 | 0.1173 → 0.2298 | 0.2588 / 0.3012 |
| high_quality_architectural/4589 | 15940 → 27371 | 47386 → 15853 | 0.1681 → 0.1110 | 0.2776 / 0.1975 |
| high_quality_architectural/479 | 21054 → 37999 | 90212 → 38165 | 0.1839 → 0.4771 | 0.3160 / 0.4454 |
| high_quality/20197 | 10369 → 11304 | 11987 → 12742 | 0.2314 → 0.2224 | 0.8025 / 0.8056 |
| high_quality_architectural/8573 | 6475 → 17946 | 26154 → 14806 | 0.2042 → 0.2306 | 0.6147 / 0.4675 |
| high_quality_architectural/7715 | 54829 → 71002 | 23190 → 4674 | 0.1004 → 0.1818 | unavailable / 0.1919 |
| high_quality_architectural/1284 | 11039 → 35180 | 65154 → 18994 | 0.2402 → 0.2559 | 0.2573 / 0.2457 |
| high_quality_architectural/3860 | 3837 → 14208 | 58207 → 14154 | unavailable → 0.2092 | 0.1742 / 0.2323 |
| high_quality_architectural/9886 | 51404 → 72759 | 25972 → 18012 | 0.1865 → 0.3077 | 0.1967 / 0.3212 |
| high_quality_architectural/9185 | 33755 → 36566 | 50269 → 67663 | 0.0853 → 0.2378 | 0.2104 / 0.1544 |
| high_quality_architectural/5760 | 6557 → 23072 | 54798 → 20450 | 0.1029 → 0.2390 | 0.3129 / 0.2929 |
| high_quality_architectural/1165 | 9181 → 23017 | 53358 → 14955 | 0.2814 → 0.3447 | 0.5984 / 0.4327 |
| high_quality_architectural/2149 | 20481 → 31361 | 77833 → 20016 | 0.2734 → 0.4125 | 0.2406 / 0.2221 |

Internal tile-boundary bands are descriptive ±8-source-pixel bands, projected to the fixed scoring grid. They are usually covered by overlapping tiles; comparisons with the rest of the drawing are not a causal seam experiment. Source pixels are fully covered, but each 1024 tile still enters a 256-pixel model. Full coverage does not eliminate thin-line/resolution or symbol-recognition errors.

## 3. Continuity and tile-merging experiments

The isolated continuity module accepts only explicitly identified automatic walls. It proposes bounded collinear extensions or endpoint-to-existing-segment junctions, verifies source ink and neural wall support along the entire added strip, blocks existing or uncertain opening polygons, limits whole-plan added area to 5%, preserves wall properties and room polygons, and rebinds opening offsets to preserve world positions. It never merges displaced parallel axes. Same-band duplicates reuse the existing reversible normalization. Failed preservation/validation rolls back the house and stable-ID map. Defaults protect all manual geometry.

On validation, sine/supported generated 3 eligible extension proposals; rejection breakdown: `{'insufficient-source-wall-evidence': 3}`. No proposal was applied. Most disconnected geometry did not meet exact-axis/property/distance prerequisites; the few offered strips lacked enough source evidence. The tests prove the mechanism can join a supported gap, but the real validation evidence does not demonstrate useful repair coverage. The identity setting won the predefined tie-break. These candidates remain research prototypes.

| Blend | Wall IoU | Door IoU | Window IoU | Room IoU |
|---|---:|---:|---:|---:|
| sine | 0.5194 | 0.1851 | 0.2513 | 0.7331 |
| uniform | 0.5188 | 0.1801 | 0.2509 | 0.7324 |
| centre-owner | 0.5192 | 0.1863 | 0.2479 | 0.7328 |

All strategies preserve every source pixel and use the same cached float32 predictions. Sine weights, uniform averages and centre-owner selection differ only in overlap merging. Geometry extraction runs once globally after merging, avoiding per-tile geometry duplication. Tile/network transforms preserve pixel-centre conventions and square padding. Tests cover outer-edge rooms and exact constant-field reproduction; production padding and preprocessing are unchanged.

## 4. Paired benchmark results

A = production, B = Stage 6A, C = frozen Stage 6B, F = experimental fallback. All eligible examples are included; unavailable annotation classes are omitted rather than treated as absent. Wall occupancy uses reference-compatible wall volumes including opening cuts; this is not complete-house accuracy.

### Reused held-out drawings (76)

| Variant | Wall segmentation IoU | Wall occupancy IoU | Room occupancy IoU | Band components | Python valid |
|---|---:|---:|---:|---:|---:|
| A | 0.3297 | 0.3230 | 0.5159 | 3.4342 | 76/76 |
| B | 0.5271 | 0.4844 | 0.7686 | 13.5395 | 76/76 |
| C | 0.5271 | 0.4844 | 0.7686 | 13.5395 | 76/76 |
| F | 0.5271 | 0.4844 | 0.7686 | 13.5395 | 76/76 |

| Comparison, wall occupancy | Eligible | Improved / unchanged / regressed | Mean change | Paired 95% bootstrap interval | Severe loss >0.10 |
|---|---:|---:|---:|---|---:|
| B-A | 69 | 56 / 0 / 13 | 0.1614 | [0.12290825249796128, 0.20074116270718573] | 4 |
| C-A | 69 | 56 / 0 / 13 | 0.1614 | [0.12290825249796128, 0.20074116270718573] | 4 |
| C-B | 69 | 0 / 69 / 0 | 0.0000 | [0.0, 0.0] | 0 |
| F-A | 69 | 56 / 0 / 13 | 0.1614 | [0.12290825249796128, 0.20074116270718573] | 4 |
| F-C | 69 | 0 / 69 / 0 | 0.0000 | [0.0, 0.0] | 0 |
### Previously unevaluated official test drawings (12)

| Variant | Wall segmentation IoU | Wall occupancy IoU | Room occupancy IoU | Band components | Python valid |
|---|---:|---:|---:|---:|---:|
| A | 0.4067 | 0.4139 | 0.6657 | 2.7500 | 12/12 |
| B | 0.6183 | 0.5705 | 0.8154 | 5.0000 | 12/12 |
| C | 0.6183 | 0.5705 | 0.8154 | 5.0000 | 12/12 |
| F | 0.6183 | 0.5705 | 0.8154 | 5.0000 | 12/12 |

| Comparison, wall occupancy | Eligible | Improved / unchanged / regressed | Mean change | Paired 95% bootstrap interval | Severe loss >0.10 |
|---|---:|---:|---:|---|---:|
| B-A | 12 | 10 / 0 / 2 | 0.1567 | [0.07885688424703771, 0.22916314252907413] | 0 |
| C-A | 12 | 10 / 0 / 2 | 0.1567 | [0.07885688424703771, 0.22916314252907413] | 0 |
| C-B | 12 | 0 / 12 / 0 | 0.0000 | [0.0, 0.0] | 0 |
| F-A | 12 | 10 / 0 / 2 | 0.1567 | [0.07885688424703771, 0.22916314252907413] | 0 |
| F-C | 12 | 0 / 12 / 0 | 0.0000 | [0.0, 0.0] | 0 |

| Cohort / variant | Mean wall pieces | Endpoint connectivity diagnostic | Closed-enclosure diagnostic |
|---|---:|---:|---:|
| reused76 / A | 36.3026 | 0.6456 | 7.6053 |
| reused76 / B | 36.9474 | 0.0093 | 3.0263 |
| reused76 / C | 36.9474 | 0.0093 | 3.0263 |
| unseen12 / A | 31.4167 | 0.6469 | 8.0000 |
| unseen12 / B | 17.5833 | 0.0155 | 1.9167 |
| unseen12 / C | 17.5833 | 0.0155 | 1.9167 |

Endpoint contact fractions and polygonized enclosure counts are geometry diagnostics, not verified connection/room-closure accuracy. A connected false wall can improve such a diagnostic while damaging recognition.

On the 12 unseen drawings, wall occupancy improves in 10 and regresses in 2 relative to production; none loses more than 0.10 wall IoU. Room occupancy also improves in 10 and regresses in 2, including a severe room regression on high_quality/8230: 0.9245 ? 0.7862 (?0.1383). This is another unresolved full-plan limitation, not a Stage 6B improvement.

Confidence intervals resample paired drawings 2,000 times with seed 6002. They describe this sampled dataset, not architectural-style or regional generalization. The 12-case unseen interval is particularly uncertain. Exact B/C equality yields a zero-width difference interval; it is evidence of unchanged output, not certainty of correctness. Per-style and per-class precision/recall/IoU are in the machine-readable summary.

## 5. Fallback reliability and opening preservation

The selector receives houses and preservation flags only. It does not inspect source IDs, ground-truth annotations or IoU. Three rules were compared: always C; fallback on invalid geometry/preservation failure; and additionally fallback to B if component count increases. All tied on validation and selected C. Production A is a last-resort validity option, not an accuracy oracle. No validated learned or calibrated quality score was created. Component count and validation success do not guarantee correctness; recommend user-controlled A/B/C comparison instead of automatic switching.

Post-freeze observational feature correlations: `{'components': {'n': 81, 'pearsonCorrelationWithWallOccupancyIoU': -0.6532850681852005, 'notCalibratedConfidence': True}, 'walls': {'n': 81, 'pearsonCorrelationWithWallOccupancyIoU': -0.5099260074086877, 'notCalibratedConfidence': True}, 'centrelineContacts': {'n': 81, 'pearsonCorrelationWithWallOccupancyIoU': -0.20212358595486363, 'notCalibratedConfidence': True}}`. These correlations were not used to choose parameters. No fallback benefit was measured, and the original 13 regressions remain.

Existing Stage 6A opening world geometry/properties were preserved on 88/88 drawings; continuity changed 0/88 houses. Room polygons are unchanged. Uncertain neural opening proposals are retained in outputs for review. No new detector, automatic wall deletion or door/window inference was introduced. Ground-truth wall association cannot be scored independently with the available correspondence, and unchanged placements can still be wrong.

| Cohort / variant | Door precision / recall / F1 | Window precision / recall / F1 |
|---|---|---|
| reused76 / A | 0.4318 / 0.0234 / 0.0443 | 0.1477 / 0.0972 / 0.1172 |
| reused76 / B | 0.6690 / 0.1193 / 0.2025 | 0.2200 / 0.2268 / 0.2234 |
| reused76 / C | 0.6690 / 0.1193 / 0.2025 | 0.2200 / 0.2268 / 0.2234 |
| unseen12 / A | 0.7143 / 0.0641 / 0.1176 | 0.1163 / 0.0877 / 0.1000 |
| unseen12 / B | 0.8182 / 0.2308 / 0.3600 | 0.1864 / 0.1930 / 0.1897 |
| unseen12 / C | 0.8182 / 0.2308 / 0.3600 | 0.1864 / 0.1930 / 0.1897 |

## 6. Visual inspection

[Open the offline inspector](../.verification/stage6b/evaluation-report-v1/index.html). It prioritizes the original 13 regressions and shows the unchanged drawing, annotation geometry, A/B/C wall and opening geometry, connected-component colors, endpoint dots, B-to-C band changes, two interactive 3D views and fallback reasons. The inspector is blocked from network requests and uses local assets. All 88 drawings are selectable by style/cohort; F selects the frozen fallback house. The inspection does not certify engineering validity.

Visual review evidence: `All 13 prior regressions visually inspected. Large missing runs, fixture/dimension-line confusion and thickness/extent differences dominate; they are not merely tiny collinear gaps. Exact Stage6A/6B equality was verified before using sealed Stage6A overlays for these contact sheets.`. [Detailed regression records](../.verification/stage6b/regression-diagnostics.json) retain the limitations and source-frame measurements.

## 7. Performance and Windows compatibility

Evaluation replay timings include cached probability loading, diagnostics and scoring; they are not neural import latency. Fresh controlled import-to-preview runs use the first validation drawing of each style, sequentially, once per mode. The experimental reply is intercepted in a disposable browser session using the installed service and existing viewer; no service or persistent correction-store integration is claimed. Production replies include additional review/persistence payloads. Timings exclude human review and startup and are not payload-equivalent speedup estimates. This is one pass on a shared workstation (Intel Core i5-1335U, 12 logical CPUs, approximately 16 GiB RAM), with background report/inspector generation during part of the measurements; it is not an isolated-machine latency distribution or stress test.

| Drawing | Installed production import-to-preview s | Experimental import-to-preview s | Experimental worker peak MiB |
|---|---:|---:|---:|
| colorful/14935 | 47.4866 | 32.1804 | 352.0352 |
| high_quality/4550 | 51.4451 | 36.1619 | 417.3750 |
| high_quality_architectural/3195 | 65.6451 | 40.3039 | 544.9141 |

| Drawing | Model load s | Neural tiles s | Resampling/blending s | Extraction s | Reconstruction s | Continuity s |
|---|---:|---:|---:|---:|---:|---:|
| colorful/14935 | 0.2932 | 1.1935 | 0.7582 | 0.6923 | 0.0841 | 0.0026 |
| high_quality/4550 | 0.2616 | 3.3815 | 2.6263 | 2.5286 | 1.3791 | 0.0085 |
| high_quality_architectural/3195 | 0.2885 | 4.2205 | 3.3200 | 4.1328 | 1.5393 | 0.0112 |

Controlled experimental timeouts: 0/3; installed control timeouts: 0/3. Replay and unseen workers use a 240-second deadline, 3-GiB RSS bound, 12-megapixel source bound, two Torch threads and one OpenCV thread. Requests above a bound stop without returning cropped or partial geometry. Fresh unseen profiles separately retain decoding/preparation, neural inference, tile blending, extraction, reconstruction and continuity timings. Peak RSS is process-wide, not a per-phase allocation measure.

Verification: 613 frontend tests; 295 Python tests passed in the development environment; its one skipped COCO-evaluator test passed separately in the existing isolated Stage 5E environment (296 Python tests covered); 22 backend tests; frontend typecheck and lint passed. The Python list explicitly excludes classifier-fitting and neural-training fixtures. Fifteen Stage 6B tests cover supported joins, unsupported gaps, manual protection, displaced parallel walls, thickness, openings/rooms, junctions, rollback IDs, deterministic/idempotent behavior, full coverage and label-independent fallback. The first isolated test invocation hit a shared Windows pytest temporary-directory cleanup permission error after its assertions; rerunning in a dedicated stage directory passed. One diagnostic script initially needed the legacy prepared-image shape loaded from its replay cache; report aggregation also needed precision/recall derived from legacy TP/FP/FN counts rather than assuming those fields were already stored. These reporting-only fixes did not change frozen inference or selection.

Native installed Tauri/WebView2 smoke test passed: `True`. It exercises offline inference, corrections, stable 3D updates, undo/redo, invalid-geometry recovery, image export, project migration, disk save/reopen, backups/recovery, authentication/origin checks and shutdown using disposable app data. Four runtime payloads and three executable hashes match the sealed prior stage. Existing user project directories were not opened by the test. Existing frontend validators checked 352 A/B/C/F houses; strict C passes: 88/88. Production A passes basic frontend validation on 87/88 and strict correction validation on 85/88; its Python validator accepts 88/88. The pre-existing validators have different contracts, so Python success is not treated as equivalent to strict frontend acceptance. No validators were weakened and no binaries rebuilt or deployed.

## 8. Deployment readiness and Stage 6C

| Predefined gate | Result |
|---|---|
| wallOccupancyGainOverProduction | PASS |
| noMeanLossVsStage6A | PASS |
| tenPercentFragmentationReduction | FAIL |
| noNewInvalidHouses | PASS |
| existingOpeningsPreserved | PASS |
| unseenOfficialTestCohortEvaluated | PASS |
| unseenEvidenceOfIncrementalImprovementOver6A | FAIL |
| acceptableControlledPreviewTime | PASS |
| commercialRightsForResearchAssets | FAIL |
| severeRegressionsResolved | FAIL |

**No deployment recommendation.** Stage 6B fails the required fragmentation reduction and incremental improvement. Prior severe regressions remain, and the research dataset rights do not authorize commercial packaging. Basic/strict validation success is insufficient evidence of architectural accuracy. The 12 newly evaluated drawings strengthen diagnosis but do not turn an unchanged method into an improvement.

Recommended Stage 6C, subject to new approval:

1. Improve wall primitive extraction and thickness/axis representation before widening gap-closing rules. Measure representable wall-part recall and source-supported junction correctness on separately annotated validation drawings. Keep all original-image coverage and opening guards.
2. Build a small permissioned junction/footprint/opening-parent annotation cohort, including Guyanese plans where available; current masks cannot establish true connectivity or complete-house accuracy.
3. Prototype user-controlled A/B comparison and review of uncertain structural segments. Measure actual correction tasks before claiming lower user effort.
4. Revisit multi-scale structural recognition only after the extraction and resolution diagnostics isolate the residual error. Any training, production preprocessing change or deployment requires separate approval. Do not automatically reopen these held-out drawings for parameter tuning.

Reproduce with the Stage 6B tools under `ai/tools`, the frozen protocol in `ai/experiments/stage6b/protocol-v1.json`, and [the verification seal](benchmarks/stage6b-v1/verification.json). Completed source/evidence can be checked read-only with `backend/.venv/Scripts/python.exe tools/stage6b_verify.py`. Research outputs and originals are deliberately not bundled with the Windows application.
