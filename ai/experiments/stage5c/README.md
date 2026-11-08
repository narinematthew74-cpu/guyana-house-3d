# Stage 5C: one controlled original-drawing research pilot

The user's Stage 5C approval authorized **one** bounded pilot after dataset and baseline gates. That pilot has run. **Do not run another training variant, seed, resume or retry without new approval.** Production remains pinned to the October 3 ResPlan checkpoint.

The run is `C20261025-152506-mixed-frozen-s42-bc6850ac`. It completed eight optimizer updates in 54.922 seconds, then stopped when wall precision failed the strict selection tolerance. The four-update checkpoint was retained using validation metrics only. No candidate selection used the 64 original test drawings.

## Scope and immutable data

- Research-only CubiCasa5K, official archive CC BY-NC-SA 4.0; ResPlan retention data CC BY 4.0. No commercial deployment authorization.
- All 4,977 converted examples rechecked against original annotations; 23 malformed `Column FreeShape` sources remain excluded. No unsupported production output classes added.
- Frozen pilot pool: 48 official CubiCasa training plus 48 existing ResPlan training examples. Monitoring: 32+32; evaluation: same 64 original CubiCasa test drawings, 64 rendered ResPlan cases and two separate synthetic diagnostics.
- Original official partitions and reservation ledgers remain unchanged. Known duplicate families are quarantined; additional mirrored/rotated raw-image and cross-source layout screens found no pilot overlap. This is not certification of global building-family independence.
- At four retained updates the model had actually seen eight examples per source; all eight completed updates saw sixteen per source. The 96-example pool is not a claim that all 96 were consumed.

## Frozen controls and artifacts

[pilot-v1.json](pilot-v1.json) records the one-run policy: CPU, Torch 4/OpenCV 1 thread, seed 42, AdamW 1e-5, batch 4 with two examples from each source, weighted CE + 0.5 foreground Dice, max 12 updates or 120 optimization/monitoring seconds, max RSS 2.5 GiB and free memory ≥1 GiB. Encoder stages 0/1 and all batch-normalization running statistics are frozen. Augmentations are paired rotations/mirrors with mild brightness changes; no crops or zoom.

This combined pilot does not isolate the causal effect of freezing, loss weighting or source mixing. [Evaluation gates](evaluation-gates-v1.json) were frozen before the pilot. An increasing aggregate mean cannot override critical structural regressions, insufficient reproducibility or dataset restrictions.

`ai/tools/stage5c_once.py` waits for successful readiness, an exact 64-drawing baseline replay and rendered/synthetic controls. It invokes the trainer once, then only read-only evaluation. The exclusive `pilot-claim.json` and existing controller prevent a second invocation. A stopped run has no automatic retry path. `stage5c_train.finalize` can recover a **fully saved** checkpoint without optimizer work; `.writing` files are not loaded.

All training writes use a guarded new directory under `ai/experiments/stage5c/`. Only an isolated byte-for-byte copy of the parent checkpoint is loaded for training. The candidate's checkpoints explicitly carry `research_only` lineage. No candidate enters `ai/runs`, the production pin or the desktop payload.

Each completed checkpoint is immutable. The run directory stores the initial copy, step-004, step-008, model selected for evaluation, source/policy hashes, per-step sample identities/loss/gradient/resources, and monitor results. `training-audit.json` independently checks unchanged frozen tensors, balanced actual batches, input hashes, source code and protected production files.

## Reproduction and inspection

Evidence is in `.verification/stage5c/`. Read `readiness.json`, `baseline-gate.json`, `training-audit.json`, `controller.json` and the versioned evaluation directories. Full source review, oracle mask controls and performance probes stay separate from the main test cohort. Permissioned regional originals are unavailable; project-generated CAD images are not regional real-world evidence.

The original-drawing evaluator runs the unchanged production pipeline on original PNGs; whole-frame ≤1024 reference rasters are solely for scoring/display. The training letterbox preserves complete drawings and uses actual rounded image dimensions for coordinate transforms. Unavailable annotations remain null. Actual footprint, wall-graph, source wall-association and physical-scale truth are unavailable; generated-geometry diagnostics are not accuracy claims.

Offline paired galleries:

- `.verification/stage5c/comparison-real-v1/index.html`
- `.verification/stage5c/comparison-retention-v1/index.html`

Each shows original input, source truth, both predictions, differences and both actual HouseModel geometries. Source images/overlays remain in gitignored noncommercial research storage. No new model or experimental extraction/performance code is deployed.

The vectorized arc sampler is an inference-only research experiment. It preserves the original search and is temporarily patched only within a separate probe process. Randomized score checks and two validation drawings are not sufficient to authorize production deployment. Model caching/thread experiments are also diagnostic, with timing/order limitations recorded.

See [the final report](../../../docs/AI_STAGE5C_REAL_WORLD_TRAINING_REPORT.md). Further training and any performance/model deployment need separate review and approval.
