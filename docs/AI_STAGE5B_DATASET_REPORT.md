# Stage 5B: real-world dataset integration

Date: 2026-10-25. **No neural training, checkpoint replacement, production preprocessing change, paid service or experimental recognizer deployment.**

The official CubiCasa5K archive has been acquired, checked and converted into a separate research dataset. Both the selected production model and the preserved Stage 4B uniform pilot have been evaluated on the same 64 original architectural drawings. Their low door/window recall confirms a substantial real-drawing recognition gap. **Do not promote the previous pilot:** its wall, window and room pixel IoU are lower on this cohort.

The selected checkpoint remains `R20261003-124349-commercial_compatible-quick`, SHA256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. It was trained on ResPlan, not CubiCasa or synthetic images. Existing checkpoints, reservation ledgers, frontend source and production inference code are preserved against the initial snapshot. Machine-readable comparisons and final verification are in [Stage 5B evidence](benchmarks/stage5b-v1/verification.json).

## 1. Desktop runtime repair

The stale build-tree application contained old frontend/Python resources alongside otherwise compatible dependencies and the correct selected checkpoint. This was a packaging synchronization failure, not evidence of an OpenCV/PyTorch ABI failure.

| Evidence | Old build-tree runtime | Preserved working Stage 3/source |
|---|---|---|
| Frontend BUILD_ID | `H35Nok6MXvIFeBp5_1hqV` | `lJPN9zKWKdMyMn0EjJC4O` |
| `nn/infer.py` SHA256 | `45c6e61c3b12fabd9231be4ea78710538b1432eb2e0aed65954c4817f8ff0575` | `b3c786bc3259d2de206f3c1fae335b329ef076953a1a1952e07068acd9845df2` |
| `to_house.py` SHA256 | `40616284da258024c6cebb0878214a8a29c44471967e3ca5acd4393ca2c77dac` | `b95e25cdb60b3cc5f0381416f211ab553ec438db01092186d94f288f3731e18c` |

Rebuilt the Next standalone frontend, debug native shell and release shell. The refreshed payload has BUILD_ID `TBjaSzOo1EGks6ZVeCnJG`, 338 identity-checked payload files and 84 current-source comparisons. Runtime identity SHA256: `8787b05f6278525fe0ee29f5234aacaed81a625d34b2cf9cb3d3463b55426faf`.

Build/package changes:

- Hash frontend resources, production Python code, interpreters, key native extensions and the selected model together. Refuse stale/mixed resources and mismatched source trees before staging.
- Synchronize the verified runtime into the debug/release tree after a successful desktop build/bundle. Preserve the previous directory rather than discard it.
- Package fresh generated code while excluding isolated research modules/data. Preserve the independent working Stage 3 application.
- Package portable archives from the verified release runtime, use unique filenames, and reject overwriting existing archives.
- Fix the debug Cargo working directory; preflight running release executables before bundling to avoid Windows file-lock failures.
- Exclude Next's generated route-response cache from immutable payload identity, while still checking compiled routes. A first-launch favicon cache initially triggered a false stale-payload warning; the regression test verifies cache creation is accepted and obsolete application code is rejected. Prune dependency/cache directories before traversing the identity file set.

The portable artifact is `.verification/stage5b/GuyanaHouse-3D-stage5b-Windows-x64-portable.zip` (369,820,432 bytes; SHA256 `7621e7bbb134c3eb6e79e49b62b3476c5649d01258bae7fedda41233a194a955`). A containment-checked extractor handles long Torch-header paths with Win32 extended paths, without modifying Windows settings. The rebuilt NSIS installer completed successfully and installed to `%LOCALAPPDATA%\Programs\GuyanaHouse 3D`; installer SHA256 `e4b9e441ba2d850cc539a26a4dee2cc7e8badda9987dce118a1fbc71bb8ba570`. No previous registered installation was replaced, shortcuts were suppressed, and no existing user project was opened.

Canonical/build-tree/portable/installed payload identities match. Release, portable and installed executable SHA256 values also match: `868637dacaa91675399e76cae19b04ef9d3ba71ebeabff51f368add00aaefb90`. Actual installed and freshly extracted portable applications each pass the same 11-check native workflow. Fresh-path inference took 147.993 s portable and 103.952 s installed under concurrent verification work, within the unchanged 180 s limit. These are observed tests, not a latency guarantee or controlled performance comparison.

Runtime verification is recorded in the test table below. Tests use dedicated application-data directories, preserving user project storage. The initial default desktop data snapshot contained zero files; fixture-based save/reopen/backup checks establish persistence, rather than claiming recovery of preexisting user projects.

Failures retained for diagnosis: the first debug command used the wrong Cargo directory; the first NSIS attempt met Windows lock error 32 while a release smoke test was running. The first portable import returned the existing 180-second inference timeout while evaluation/packaging were active. Direct imports and inference succeeded; the subsequent complete native correction workflow passed. The precise source of that first-request latency is not established. No timeout or production preprocessing was silently relaxed.

## 2. Dataset installation, provenance and licensing

Use only the [official CubiCasa repository](https://github.com/CubiCasa/CubiCasa5k) and [official Zenodo record 2613548](https://zenodo.org/records/2613548). The [repository license notice](https://raw.githubusercontent.com/CubiCasa/CubiCasa5k/master/LICENSE) states CC BY-NC 4.0; the archive's official metadata states **CC BY-NC-SA 4.0**. The stricter archive notice is retained. Mark all source data and converted outputs **noncommercial research-only**. Commercial use requires separate permission; no production-distribution permission is inferred.

Archive: `cubicasa5k.zip`, 5,469,495,706 bytes, published MD5 `0ce0b203d1e3c125b51087b219bd23b9`, verified SHA256 `a4a3398534d6abb7db7b8c6ca8877a6edf18897dcbd20f4582b3fdd3c46632a5`. Official API metadata, license and acquisition receipt are stored with the unchanged archive. Archive members were CRC-checked and extracted with containment/symlink checks. No upstream code, model weights or 105 GB LMDB were installed.

| Location under `ai/datasets/public/research_only/cubicasa5k/` | Purpose |
|---|---|
| `acquisition-stage5b-v1/` | Original archive, notices, published checksum and provenance |
| `raw-stage5b-v1/cubicasa5k/` | Unmodified originals and canonical split files |
| `converted-stage5b-v2/` | Completed common-schema conversion, validation, inventory and frozen evaluation IDs |
| `converted-stage5b-v1/` | Retained incomplete serial attempt; not the completed dataset |

The acquisition procedure was documented before downloading: [CubiCasa setup](AI_STAGE5B_CUBICASA_SETUP.md). Attribution: Kalervo, Ylioinas, Häikiö, Karhu and Kannala, *CubiCasa5K: A Dataset and an Improved Multi-Task Model for Floorplan Image Analysis* (2019).

## 3. Validation and conversion coverage

| Measurement | Result |
|---|---:|
| Unique official plan folders | 5,000 |
| Canonical train / validation / test | 4,200 / 400 / 400 |
| Fully decoded primary `F1_scaled.png` images | 5,000 |
| Fully decoded image variants, including secondary/original variants | 12,342 |
| Common-schema converted examples, including separate large-source supplement | 4,977 |
| Conversion rejections with source/error records | 23 |
| Main-audit semantic labels retained in metadata | 153 |
| Main-audit semantic groups / groups with converted direct polygons | 461,207 / 311,211 |
| Exact/rotation-aware perceptual duplicate candidate pairs | 44 |
| Candidate pairs spanning official partitions | 12 |

Converted does not mean every class is valid: invalid, incomplete or unsupported class references are flagged and withheld from affected metrics. The main audit converted 4,976 examples, decoded 4,999 primary images and 12,340 variants. One 14,304 × 6,316 source (90,344,064 pixels) exceeded its 60 MP worker guard. Its two images and annotation were separately decoded/converted under a bounded resource check, with unchanged hashes; its invalid room polygon remains flagged. It does not automatically join training or evaluation. The 23 remaining conversions fail malformed polygon construction; originals and errors remain available. No silent ring repair or reassignment to another partition occurred.

Counts of semantic groups/labels above cover successful main conversions, excluding the rejected conversions and separate large-source supplement. Original SVGs preserve all source categories. No assertion is made that every source category now has production-model support.

Important annotation compatibility findings:

- Official semantic polygons use native `F1_scaled.png` pixel coordinates. SVG viewport dimensions can disagree with the PNG; applying generic viewBox rescaling misaligns truth. The audited adapter follows the official source loader's direct coordinates.
- A wall/door/window semantic group is an object; decorative leaf panels and dimension-marker polygons are not additional detections. Multipart groups retain source identities for native-instance matching.
- All annotated `Space` subtypes, including Outdoor spaces, map to the existing generic room class. Localized room labels, enclosure metadata, semantic group paths and unsupported categories are retained for review/future expansion. This does not measure room-type or enclosed-room recognition.
- Coordinates, frame bounds, nonidentity transforms, topology and class completeness are checked. Invalid/out-of-frame references are unavailable, rather than guessed negatives or repaired truth.

Six validation drawings, two per official style, were visually inspected with aligned overlays: [source contact sheet](../.verification/stage5b/source-inspection-v1/contact-sheet.jpg). These include digital, colored and line-drawing conventions; no Guyanese/Caribbean representation is established.

Official partitions remain byte-identical. Duplicate screening is exact bytes plus four-rotation pHash distance ≤6, not a certified building-family matcher. All candidates need review before training. Selected test source `high_quality/1506` has a cross-partition near-duplicate flag. Neither evaluated checkpoint was trained on CubiCasa; future CubiCasa training must quarantine related train families without changing the official lists. Cross-source building-family independence is not proven.

## 4. Real-world benchmark protocol

Freeze the first 64 official test IDs in SHA256(`stage5b-v1:` + source ID) order before reading their annotations. These are original images, separate from synthetic and locally rendered ResPlan diagnostics. They comprise 6 colorful, 13 high_quality and 45 high_quality_architectural drawings. Remaining 336 official test examples received data-quality validation but no model inference in this stage.

Run unchanged production `nn.infer.run` on the original PNG, with existing adaptation, default maximum side 2048, selected input size 256, extraction and reconstruction. Capture exact OpenCV transforms and float32 neural output without changing their calculations. Map predictions to a whole-frame reference raster of at most 1024 pixels on its long edge. Reference resizing is solely for scoring/display. Cropped-away valid reference structures count as missing.

Both model runs use identical frozen IDs, original image hashes, annotation hashes and exact preprocessing transforms. Protocol hash: `50b0c7bed18c6baff4b2a854fe523191b663b30028e46b356fdcf8cef58641b2`. There were **zero execution failures** in 128 model/example evaluations. Failure handling is tested: failed inference counts missing predictions, and invalid reconstruction stays in the denominator.

Native-instance matching uses unmodified grouped source polygons at IoU ≥0.5. Pixel metrics are micro-averaged over eligible references. Wall scoring also requires compatible door/window references; room scoring requires all core classes. Matched position errors apply only to matched objects, in the reference raster, not physical dimensions.

## 5. Model comparisons

Production is the selected October 3 checkpoint. Pilot is the preserved Stage 4B uniform checkpoint, SHA256 `714a2e405a461bf5126fe666b67493bef1da6bc8e1d133b2d9f955e73c3f976a`; no new candidate was trained.

| Class | Scored cases | Production precision | Production recall | Production IoU | Pilot precision | Pilot recall | Pilot IoU |
|---|---:|---:|---:|---:|---:|---:|---:|
| Wall pixels | 57 | 0.3858 | 0.6998 | 0.3310 | 0.3569 | 0.7670 | 0.3220 |
| Door pixels | 64 | 0.1007 | 0.0562 | 0.0374 | 0.1055 | 0.0600 | 0.0398 |
| Window pixels | 63 | 0.2904 | 0.2111 | 0.1393 | 0.3662 | 0.1545 | 0.1219 |
| Generic room pixels | 45 | 0.8583 | 0.7479 | 0.6657 | 0.8555 | 0.7314 | 0.6510 |

| Native objects | Cases | Production precision / recall / F1 | Pilot precision / recall / F1 | Production false positives / misses | Pilot false positives / misses |
|---|---:|---|---|---|---|
| Door | 64 | 0.3659 / 0.0220 / 0.0416 | 0.3478 / 0.0235 / 0.0440 | 26 / 666 | 30 / 665 |
| Window | 63 | 0.1210 / 0.0938 / 0.1057 | 0.2151 / 0.1009 / 0.1373 | 385 / 512 | 208 / 508 |
| Generic room | 51 | 0.1925 / 0.2545 / 0.2192 | 0.1925 / 0.2447 / 0.2155 | 650 / 454 | 625 / 460 |

Production matched door/window centre errors average 2.66/3.92 reference pixels; pilot 2.38/3.04. With only 15/53 and 16/57 matches respectively, these small matched-only errors do not offset the many misses. Generic room instance and pixel coverage differ because instance matching needs only valid room polygons, while occupancy scoring needs compatible wall/opening references too.

| Official style | Cases | Wall IoU production → pilot | Window IoU production → pilot | Room IoU production → pilot | Native room F1 production → pilot |
|---|---:|---|---|---|---|
| colorful | 6 | 0.4646 → 0.4465 | 0.3509 → 0.3240 | 0.7914 → 0.7835 | 0.3478 → 0.4063 |
| high_quality | 13 | 0.3790 → 0.3724 | 0.2674 → 0.2653 | 0.7281 → 0.7175 | 0.2671 → 0.3288 |
| high_quality_architectural | 45 | 0.3029 → 0.2952 | 0.0874 → 0.0623 | 0.6169 → 0.5993 | 0.1882 → 0.1558 |

Coverage per class/style is retained in JSON; counts here are total examples, not a claim every class is scorable in every image. Small slices and one pilot seed do not establish statistical significance. Lower room-instance F1 in architectural drawings is particularly relevant despite gains in other style slices. Do not compare this original-image cohort numerically as a single trend with earlier rendered ResPlan benchmarks.

## 6. Reconstruction and visual failures

| Measurement | Production | Preserved pilot |
|---|---:|---:|
| Structurally valid generated houses | 64/64 | 64/64 |
| Deterministic reconstruction on repeat conversion | 64/64 | 64/64 |
| Mean endpoint-connectivity diagnostic | 0.6385 | 0.6757 |
| Mean closed wall enclosures diagnostic | 7.7031 | 11.3594 |
| Invalid supporting-wall associations among generated houses | 0 | 0 |
| Mean reconstructed wall-occupancy IoU | 0.3282 | 0.3365 |

These validity/connectivity/enclosure numbers describe generated geometry. They do **not** establish correct real wall connections, source room closure or correct opening-to-source-wall association. An illustrative 15 m image-span scale is used for conditional 3D inspection; actual physical scale, measured dimensions, independent building footprint accuracy, true wall-graph connectivity and true room-closure accuracy remain **unavailable/null**. Source polygons do not automatically provide a reviewed exterior footprint or wall adjacency graph.

The identical preprocessing for both checkpoints leaves valid reference pixels outside its observed region, including 371,786 wall, 35,966 door, 95,429 window and 2,693,866 room pixels across their class-eligible references. These are whole-frame reference-raster diagnostics; room eligibility here includes partially compatible references that are unavailable for formal all-class room occupancy scoring. This provides direct evidence of information loss before segmentation. No production crop was changed.

The [offline inspection gallery](../.verification/stage5b/real-evaluation-final/index.html) contains original display images, native truth, predictions, differences, matched/missed objects, confidence sources and actual HouseModel 3D inspection for both checkpoints. Confidence remains uncalibrated; heuristic warnings are not model probabilities. The gallery clearly marks partial references and research restrictions. Use per-class eligibility, not an unqualified colored difference map, when interpreting an example.

Three deliberately selected failures are retained in [failure examples](../.verification/stage5b/evidence-final-v2/failure-examples.jpg), with IDs and metrics in adjacent JSON. They illustrate poor wall overlap, structures lost outside the production input region and missed doors; they are not a representative accuracy estimate. All source images and derivative research overlays stay in gitignored research storage and out of the commercial app package.

| Example | Observed failure |
|---|---|
| `high_quality_architectural/6152` | Wall IoU 0.1320; the upper layout is missed and extra foreground extends beyond the lower layout. |
| `high_quality/6058` | The right-hand layout is outside the model-observed region; 298,702 eligible room pixels are unseen. Wall accuracy is unavailable because its reference has flagged geometry. |
| `high_quality_architectural/5064` | 31 source doors are missed; room accuracy is withheld because room references are flagged. |

## 7. Evidence concerning previous training regressions

| Possible cause | Evidence supporting or limiting the explanation | Conclusion |
|---|---|---|
| Overfitting | Stage 4B rendered mean IoU rose 0.7950→0.8398; its preserved uniform weights now lose wall/window/room IoU on original CubiCasa. Few epochs, one seed and no matched multi-seed learning curves. | Narrow-domain specialization is plausible; classic train/validation overfitting is not uniquely proven. |
| Class imbalance | Stage 4A train-mask shares: background 51.127%, wall 6.195%, door 0.763%, window 0.983%, room 40.932%. Stage 5B's separate 48-image CubiCasa train audit at 256 gives 61.9865%, 5.5237%, 0.6103%, 1.2175%, 30.6620%. | Rare openings warrant source-aware sampling/loss audits. The two different cohorts are not a common population estimate. |
| Label inconsistency | Original CubiCasa SVG coordinates, decorative polygons and Space/Outdoor semantics require explicit mapping. Historical Stage 4B used ResPlan only. | Serious future integration risk; CubiCasa label mismatch cannot explain an old run that never read CubiCasa. |
| Synthetic-to-real domain shift | Original source drawings have symbols/text/scans absent from simplified ResPlan renders. Production and Stage 4B pilot lineage is ResPlan-only; synthetic examples were diagnostics. | Render-to-original domain gap is observed; synthetic training is not the demonstrated historical cause. |
| Catastrophic forgetting | Stage 4B lost native room F1 0.6951→0.6726 and synthetic diagnostic wall/window/room IoU despite rendered improvements. No new-source training occurred. | Capability loss is measurable; optimizer-level catastrophic forgetting is a hypothesis, not established causality. |
| Learning rate/schedule | Stage 4B used 3e-5, bounded short runs, fixed batch-normalization statistics and controlled augmentations. No complete matched learning-rate sweep. | Conservative rate/early stopping merit isolated trials; the rate alone is not proven responsible. |
| Loss weighting | A critical-wall/window CE multiplier of 1.25 did not outperform its matched saved one-epoch reference; the run hit its time bound. | Existing evidence does not justify a larger loss multiplier or causal claims from unequal run lengths. |
| Dataset composition/sampling | ResPlan-only rendered training, scarce door/window pixels, no independent original-image training; image-balanced Stage 4B sampling did not remove wall-precision/room-instance regressions. | Mix reviewed original training images with retained ResPlan examples and evaluate both domains separately. |
| Representation/preprocessing | Whole-frame truth now confirms lost structures; 256-pixel neural input and axis-oriented extraction can merge thin walls/rooms even with valid outputs. | Separate preprocessing, segmentation and extraction studies before attributing every error to model weights. |

Uniform Stage 4B wall precision fell 0.9061→0.8929 on its own rendered cohort. Here wall IoU falls by 0.0091 and window IoU by 0.0174, beyond the proposed 0.005 tolerances. Aggregate reconstruction validity cannot compensate for these regressions. Neither previously tested sampling nor weighting establishes a reliable remedy by itself.

## 8. Prepared research experiment; no training approval yet

See [the versioned proposal](../ai/experiments/stage5b/research-pilot-proposal.json) and [reproduction instructions](../ai/experiments/stage5b/README.md). `trainingAuthorized`, `readyForTraining` and `promotionAllowed` remain false. No optimizer was invoked and no checkpoints were created.

The draft uses 48 reviewed official CubiCasa train images plus 48 hash-verified existing ResPlan train images, with a fixed 50:50 source mixture. Source/style selection is deterministic, not chosen by test performance. Main validation yields a strict candidate pool of 3,192 compatible train examples after class/error/duplicate exclusions; this is a candidate pool, not approved training data. Requiring complete class presence can bias against legitimate plans without those objects; audit that bias before approval.

An additive reservation ledger protects all 800 CubiCasa official validation/test source IDs, groups and image hashes. Existing three ledgers, including `final-test-reservations-v1.json`, remain unchanged. Training-exclusion checks reject held-out source identities. Keep 32 official CubiCasa validation and 32 previously declared ResPlan monitoring examples for early stopping; never use the 64 test examples for optimizer decisions. The remaining 336 test examples require separately reviewed family independence before a confirmation evaluation.

| Factor | Draft proposal |
|---|---|
| Model | Existing five-class U-Net, base 16, input 256; selected checkpoint copied read-only |
| Optimization | AdamW 1e-5, weight decay 1e-4, batch 4, max 12 updates/run, gradient clipping 1, frozen BN statistics |
| Loss | CE + 0.5 foreground Dice; explicit proposed rounded weights `[0.25, 0.70, 2.01, 1.77, 0.27]`, fixed across ablations |
| Data transforms | Whole footprint, aspect-preserving letterbox; paired 90° rotation/mirror, bounded brightness/contrast; no crop/zoom |
| E1 | Mixed-source uniform control |
| E2 versus E1 | Change only rare-class image sampling, clipped 0.5–2.0 |
| E3 versus E1 | Change only freezing encoder stages 0 and 1 |
| Monitoring | Per-class metrics, native instances and geometry by source/style; early-stop patience 1 |
| Resource bounds | CPU, Torch 4/OpenCV 1 thread; seed 42; at most 3×120 s = 360 training seconds; RSS ≤2.5 GiB, free RAM ≥1 GiB |
| Recovery | Unique research-only directories, per-step durable resource logs, immutable completed checkpoints; stop on nonfinite values, resource breach or critical regression; no automatic retries/resume |

A train-only 256/512 input audit found no entire core classes lost from the 48 selected images. That does not establish thin-feature preservation or validate every augmentation. The [partition proposal](../ai/experiments/stage5b/partition-proposal-v1.json) freezes train, monitor and evaluation identities/hashes; the 32 CubiCasa monitors are selected from eligible official validation IDs by a declared source-ID hash, without model metrics. Review the label policy, duplicate families, cross-source overlaps, sampling bias and whole-footprint transform before an explicit experiment approval. Any changed identities/configuration must be versioned before a run. Additional seeds or larger budgets need further review.

Candidate gates require wall/window IoU drop ≤0.005, critical precision/recall and native F1 drop ≤0.01, no new invalid reconstruction, preserved source/style capabilities, no leakage and confirmation across seeds. No aggregate average overrides a critical class regression. CubiCasa-trained outputs remain research-only under current project policy; explicit model-replacement approval would still be required for any otherwise eligible model. No Guyanese/Caribbean accuracy claim is supported.

## 9. Hardware, resources and verification

Execution used the existing Windows CPU environment: Intel Core i5-1335U, 12 logical CPUs and approximately 15.65 GiB physical RAM; PyTorch 2.14.1+cpu and OpenCV 5.0.0. No system Python change, dependency installation, GPU service or paid API was needed. The main four-worker data audit took 1,130.4 seconds; the separate large-image audit took 2.51 seconds and peaked at approximately 410 MiB RSS.

Read-only model evaluation used at most two processes, four Torch threads and one OpenCV thread each. The selected-model worker's stop receipt records peak RSS 752,705,536 bytes and 1,421.59 CPU seconds (including startup and possible beginning of one redundant pilot case). The completed pilot worker records 1,750.42 wall seconds, 1,428.70 measured evaluation CPU seconds and peak RSS 755,187,712 bytes. Mean per-example inference wall times were 20.53/25.50 seconds under concurrent work; this is not a controlled speed comparison. No inference time is represented as training consumption.

Archive plus extraction and converted results require substantially more than the 5.47 GB download; allow at least 20 GB free for data alone and additional space for desktop build dependencies, preserved runtimes and verification archives. Future CPU pilots are estimates bounded by the draft, not measured Stage 5B training. Additional full evaluation adds its own compute budget. The 256-pixel architecture has approximately 1.94 million parameters; the previous ~1.3 GiB pilot RSS is a planning reference, not a guarantee for mixed original images.

| Check | Result / evidence |
|---|---|
| Frontend unit tests | 613 passed, 40 files |
| Frontend typecheck and lint | Passed |
| Backend tests | 22 passed; existing Starlette/httpx warning |
| Safe Python regression selection | 456 passed, 1 skipped; excludes three training-bearing integration modules |
| Final focused Stage 5B/4A/4B/benchmark contracts | 117 passed, including 35 Stage 5B tests; overlaps the full safe selection |
| Offline research viewer | Passed: two checkpoints, 64 identical IDs, four panels, actual 3D orbit, sorting, licenses, no remote requests |
| Debug native build | Passed; 11m59s |
| Release native build | Passed; 8m28s; separate installer result recorded below |
| NSIS installer and current-user installation | Passed; bundler type warning retained, no updater plugin |
| Debug native correction workflow | 11 checks passed |
| Release native correction workflow | 11 checks passed |
| Portable native correction retest | 11 checks passed; original timeout report retained |
| Fresh portable extraction | 11 native checks passed; new path, unchanged artifact |
| Actual installed app | 11 native checks passed; same payload and executable hashes |
| Original data / checkpoints / sources | 17,341 source files rehashed; archive MD5/SHA and splits match; 218 protected files and all 12 original checkpoint hashes unchanged; no new checkpoints |

The native workflows cover offline image recognition, secure private-service access, direct object correction, 2D/3D updates without reinference, undo/redo, invalid-geometry recovery, pointer drawing, exact original image preservation, browser-project migration, pending-edit flush on native close, reopen, materials and backup recovery. They use an existing project-owned smoke image, not a bundled noncommercial CubiCasa example.

New Python contracts cover native CubiCasa coordinates, decorative polygon handling, multipart/group IDs, unsupported categories, invalid/transformed/out-of-frame annotations, matched-only metrics, exact production transform capture/restoration, failure denominators, immutable originals, safe extraction, runtime identities, source comparisons and research-module exclusion.

A late 34-test focused run completed assertions but exited with Windows access denied during global pytest temporary-directory handling. The isolated workspace-temp rerun passed, followed by the final 117-test contract run with a dedicated workspace temp directory. No system temp permissions were changed. An initial research contact-sheet collector used the aggregate metric key for a per-example match record; it was corrected and the full evidence/integrity collector reran successfully. Earlier failed reports/logs remain available.

## 10. Remaining limitations and next steps

No improvement has been deployed: this stage establishes usable original-drawing evidence and a safer desktop package workflow. Prioritize reviewing crop failures and the many missed doors/windows, then validate source semantics and duplicate families before approving a short research-only mixed-source trial. Any production preprocessing change is a separate reviewable change.

The 23 malformed annotations, partial class references, unreviewed near-duplicate families, missing measured scale/native wall graph/independent footprint and lack of permissioned Guyanese/Caribbean examples limit the conclusions. Valid schema output and illustrative 3D do not establish faithful reconstruction. The first portable latency timeout remains documented even after a successful native retest; the 180-second production limit can still be reached under heavy load. Unsigned packaging and the Tauri bundler metadata warning remain distribution limitations; this app has no updater plugin.

Keep the original archive/raw tree, completed conversion and frozen IDs unchanged. Preserve Stage 3 and the old build-tree payload for rollback. Review [the proposed experiment](../ai/experiments/stage5b/research-pilot-proposal.json) only after the listed data reviews; **new explicit training approval is required before running it**. Production model replacement is not part of Stage 5B.
