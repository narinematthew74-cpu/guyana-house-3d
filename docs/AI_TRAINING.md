# Training the floor-plan model on public data (Phase 2.2)

The aim is a competent **general** floor-plan model now, trained on public data whose licence we have recorded. Later
it gets fine-tuned on permissioned Guyanese plans:

```
PUBLIC DATASETS ─► adapters ─► TrainingExample ─► validation + duplicate/leakage control ─► drawings + masks
   ─► U-Net training (selection on validation) ─► evaluation (+ overlays) ─► inference
   ─► extraction (walls / doors / windows / rooms) ─► NormalizedPlan ─► validation ─► HouseModel ─► 3D viewer

GENERAL MODEL + GUYANESE REAL PLANS (annotated, accepted, house-level split) ─► fine-tune ─► Guyana model
```

Sources and licences: [AI_DATASET_SOURCES.md](AI_DATASET_SOURCES.md). Architecture: [AI_ARCHITECTURE.md](AI_ARCHITECTURE.md).

## How to run it (Windows)

Double-click **`Train AI.cmd`** and choose **1 (do everything)**. It runs these steps:

1. installs PyTorch into `backend\.venv` (the CUDA build if `nvidia-smi` finds an NVIDIA GPU, otherwise the CPU build);
2. runs a self-test on generated plans (no downloads);
3. downloads ResPlan (cached);
4. prepares it: on a CPU, a quick subset of 1,500 train / 300 validation / 300 test plans; on a GPU, everything;
5. trains the U-Net. On a CPU this stops after 60 min at most and keeps the best checkpoint;
6. writes the validation report and overlays;
7. writes **one** logged test-set report;
8. runs inference on unseen test plans through NormalizedPlan to a HouseModel project file;
9. writes `SUMMARY.md`.

Everything is logged to `ai\runs\first-run.log`. Each run gets its own folder `ai\runs\R…`.

The same steps from a terminal in `ai/`:

```bat
..\backend\.venv\Scripts\python.exe tools\install_train.py
..\backend\.venv\Scripts\python.exe -m ghai datasets list
..\backend\.venv\Scripts\python.exe -m ghai datasets inspect resplan
..\backend\.venv\Scripts\python.exe -m ghai datasets download resplan
..\backend\.venv\Scripts\python.exe -m ghai datasets prepare resplan [--limit-train 1500 --limit-val 300 --limit-test 300]
..\backend\.venv\Scripts\python.exe -m ghai datasets validate
..\backend\.venv\Scripts\python.exe -m ghai train [--dataset commercial_compatible|all-allowed|research_only] [--preset quick|standard]
..\backend\.venv\Scripts\python.exe -m ghai evaluate [--run R…]                      &rem validation
..\backend\.venv\Scripts\python.exe -m ghai evaluate --split test --final --by MN     &rem once, logged
..\backend\.venv\Scripts\python.exe -m ghai infer --input plan.png [--mpp 0.01]
..\backend\.venv\Scripts\python.exe -m ghai visualize --input plan.png
..\backend\.venv\Scripts\python.exe -m ghai release-check [--run R…]
```

## Training profiles

### Fine-tuning and serving selection

Training can initialize from an existing U-Net checkpoint with `--initialize-from path/to/model.pt` and a lower `--lr`. Architecture width and class ordering must match. Dataset licence lineage and review flags from the parent are retained, and the parent checkpoint hash is recorded. Optimizer and scheduler start fresh; this is weight initialization, not exact training resume.

CPU training uses at most four compute threads by default; `--threads` overrides it. Training does not change the serving checkpoint. Inference uses `ai/runs/active-model.json`, verifying its SHA-256, or an explicit `--run`/`GHAI_MODEL_RUN` override. Evaluation continues to default to the newest run.

After validation and real-plan comparison, select a completed local checkpoint with:

```sh
python -m ghai select-model --run R...
```

Selection is distinct from commercial release approval. The previous model remains in its own run folder for rollback. `ai/tools/package_serving_model.py` packages the selection and its provenance for the deployment image.

| `--dataset` | Reads | Model licence class |
|---|---|---|
| `commercial_compatible` (**default**) | commercial-licence public datasets (ResPlan) | commercial_compatible (+ ResPlan review flag) |
| `all-allowed` | the above + permissively licensed synthetic data (FloorplanQA synthetic, our generator) | commercial_compatible |
| `research_only` | research-only datasets (needs `--accept-research-only`) | research_only: **never ships** |

A profile can be narrowed with `--only`, but never widened. Asking for CubiCasa5K under a commercial profile is an
error, not a silent addition. Datasets that contain the same drawings (CubiCasa5K / FloorplanVLM) are never combined.
The Guyanese fine-tune profile will be added once accepted Guyanese houses exist in the house registry
([AI_DATASET.md](AI_DATASET.md)).

## Unified representation

`TrainingExample` ([schema](../ai/schemas/training-example.schema.json), `ghai/datasets/example.py`) holds one floor
(or one room layout for FloorplanQA):

- **objects:** `cls` from our taxonomy (wall, opening, column, beam, slab, room, door, window, stair, railing,
  dimension, text, room_label). Each object also keeps its `sourceLabel`, `sourceDataset`, `sourceId`, attributes,
  and an optional confidence.
- **relationships:** from the dataset, or derived (door *connects* room↔room/exterior, window *via_window*).
- **metadata, units, scale.** Units are set to metres only when the dataset's own numbers are plausible in metres.

A source category with no equivalent class keeps `cls = null` and its original label (for example furniture,
ResPlan's `inner` outline, CubiCasa's `FixedFurniture Toilet`). Raw files are never modified.

The segmentation masks have five classes: background, wall, **door (the opening in the wall, not the swing arc)**,
window and room. These definitions are the same in every dataset.

## Leakage control

- Canonical splits are kept: ResPlan's split.json (its "augmented" plans are excluded), CubiCasa5K's
  train/val/test lists, and FloorplanVLM's splits.
- Every prepared plan gets a fingerprint: perceptual hashes of its wall layout in 8 orientations, plus its room count,
  room share, aspect ratio and room-area fractions.
- A validation or test plan that near-matches a training plan is moved to `excluded`, and so is a test plan that
  near-matches a validation plan. The count is recorded in `prepared.json`.
- Datasets without published splits get a **duplicate-aware group split**: near-duplicates form one group, and the
  whole group goes to a single split.
- The model is selected on **validation only**. The test split is read only by `evaluate --split test --final`, which
  is logged in `run.json`.

## Model

`ghai/nn/model.py` is a U-Net with 4 down-sampling stages, conv-BN-ReLU blocks and transposed-conv up-sampling. The
quick preset uses base width 16 (≈ 1.9 M parameters) at 256 px. The standard preset uses width 24 at 384 px. It is
built on current PyTorch, not the 2019 CubiCasa environment.

| Setting | Value |
|---|---|
| Loss | class-weighted cross-entropy + ½ soft Dice |
| Optimiser | AdamW with a one-cycle learning rate |
| Mixed precision | on GPU |
| Augmentation | rotations/mirrors, zoom-crop, ink weight, contrast, blur, noise, down-sampling |

Every run folder records the data versions, git commit, config, seed, counts, hardware, time, history and metrics
([ai/runs/README.md](../ai/runs/README.md)).

Extraction (`ghai/nn/extract.py`, no learning) turns the probabilities into a reviewable `ghx.annotation/1`:

- it measures the wall thickness and scales every size rule from it;
- walls become axis-aligned wall bands;
- doors and windows become components touching a wall;
- rooms become regions of the room class.

The same rules run on the ground-truth mask (the "oracle"), so the evaluation separates network errors from the limits
of the rules.

## Metrics

| Kind | What is reported |
|---|---|
| Pixels | IoU, Dice/F1, precision, recall per class + mean |
| Objects | precision / recall / F1 at IoU ≥ 0.5 vs the oracle; AP@0.5 for doors and windows; door/window centre error (px and m) |
| Geometry | walls within 0.3 m (recall, precision, mean endpoint error) through the HouseModel; room-area ratio; best IoU of each dataset room |
| Structured | annotation schema-valid rate, NormalizedPlan built, HouseModel built/valid, doors connecting two spaces |
| Not measured yet (stated in every report) | scale error (the model does not estimate scale), relationship accuracy against ground-truth graphs, room-type accuracy |

Scores on rendered public data are **not** accuracy on Guyanese drawings. Every report says so.

Overlays (`<run>/visualizations/<split>/*.png`) show four panels:

1. input;
2. ground truth;
3. prediction with the extracted objects;
4. errors (magenta = wrong class, cyan = missed).

## AI as one more input to NormalizedPlan

```
SVGImporter        → PlanDrawing → HouseModel        (deterministic, Milestone 8)
AIInference        → ghx.annotation/1 → NormalizedPlan → validation → HouseModel   (ghai/nn/infer.py)
FuturePDFPipeline  → … → NormalizedPlan
FutureCADPipeline  → … → NormalizedPlan
```

`python -m ghai infer --input plan.png` writes the following, all in the run's `inference/` folder:

- the prediction;
- the NormalizedPlan with its relationship graph;
- a `.project.json` the app opens (when the scale is known — give `--mpp`);
- an overlay.

The model never invents a scale. Instead of `--mpp` you can give the house's overall width, outside wall to outside
wall (`--width 40ft` or `--width 12.2m`). It is measured on the predicted walls and recorded as the scale basis.

Before predicting, an upload is **prepared** so it looks like the training drawings. Everything done is listed under
`inputPreparation` in `<name>.result.json`, and the overlay's middle panel shows exactly what the model saw:

1. the paper is flattened, so grey or textured paper, shadows and scan tone become white;
2. the image is cropped to the drawing;
3. if the heavy strokes would be much thinner than training walls once the plan is fitted to the model input
   (line-drawn plans), only those heavy strokes are thickened.

Phone photos are handled before these steps. When a bright sheet sits on darker surroundings (a table), the sheet is
found and its perspective corrected: it is flattened and straightened. Screenshots and scans are left alone.
The sheet's true proportions come from the camera geometry (Zhang & He): using the edge lengths alone squashes
the far side of a tilted sheet by 10–30%, which went straight into the house's depth. When a photo's corners do not
allow this, the result carries a warning to check the depth.
Scans and photos tilted 0.15–8° are then straightened (dominant wall angle), since the extraction works along
the image axes. When double-line (CAD) walls are filled solid, windows are kept open: thin glass lines running
along an exterior wall (the side facing the outside, with only the window frame between) are not filled; hatching,
interior walls, outlines and furniture drawn against a wall are (a wall's own outline runs on past a window; glass
lines stop at the frame). Glass lines are looked for before pale grey is whitened, so blurred photo lines survive.
Thin filled walls (usually interior ones) are thickened towards the training wall width: at the model's input they
would otherwise be ~1 px and get missed, which let rooms leak into each other. Only shapes containing long straight
strokes count as walls, so bold room names are never filled.

**Doors and open passages.** A doorway counts as a door only when its swing arc is drawn (a quarter arc from either
jamb; two half arcs for double doors; the hinge position and radius are searched around the model's door box, and
the arc must be a thin line with paper either side, so a label next to a passage does not count). Without one it is an open passage: it still separates the rooms, and the wall
is removed over it so the 3D house has a real opening. Gaps of up to 12 wall thicknesses between wall ends count
as doorways; model door pieces shorter than 2 wall thicknesses are fragments and pieces of one doorway are merged.
Short wall pieces that touch no other wall are dropped: on photos, bold room names were predicted as walls and the
doorway rule then sliced rooms up between them and the room's walls.

**Replay.** Every inference also saves the model's own output (`<plan>.replay.npz`, a few hundred KB). Rule changes
can then be measured without torch on exactly what the model said for each real plan:
`python -m ghai realplan eval --replay ai/runs/<run>/real-eval/<stamp>` (results go to `real-eval-replay/` and
`real-eval-replay-history.json`, never into the real history).

`--no-adapt` turns all of this off for comparison.

After segmentation, uploads also get **doorway rules** in extraction, using the prepared drawing.

- **Finding gaps:** from each end of a wall, the rule looks along the wall for the next wall. A gap of 2.5–8 wall
  thicknesses (about 0.5–1.6 m) is a doorway.
- **Door or opening:** if swing or leaf ink is next to the gap, it becomes a **door** hung in a short piece of wall
  across the gap. Otherwise it becomes an **opening** (a passage).
- **Rooms:** each doorway closes off its rooms, so rooms joined by an open doorway are no longer merged.
- **Lines outside the building:** small wall-like pieces with no rooms in them, separate from the main building
  (dimension lines, frames, notes), are ignored. The number ignored is reported in the warnings.
- **Confidence and scope:** these objects carry confidence 0.4–0.5 for review. Rendered-data evaluation does not use
  the rule, so its scores stay comparable.

## In the website: "Import plan with AI"

The **Import plan with AI** button is in the project workspace and on the new-project page ("Add plan picture (AI)…").

1. Choose a photo, scan or screenshot of the plan (PNG, JPEG or WebP, up to 15 MB). For a PDF plan, take a screenshot
   or export the page as an image first.
2. Type the house's overall width, outside wall to outside wall (`40ft`, `40ft 6in`, `12.2m`).
3. Click **Read plan**. The dialog then shows:
   - what the AI found;
   - the overlay (your plan | what the AI saw | walls, doors, windows and rooms);
   - notes and any problems.
4. After review, **Apply to house** goes through the same validated path as the SVG importer, and the house opens in
   3D, ready to edit.

How it works: `frontend/src/app/api/ai-plan/route.ts` runs `python -m ghai plan-to-house` on the computer serving the
site.

- It uses `backend/.venv`, or the Python named in `GHAI_PYTHON`.
- It uses the newest model in `ai/runs/`.
- The image goes into a temporary folder that is deleted afterwards. Nothing is uploaded elsewhere.
- The app re-validates the proposed HouseModel before offering it.

This is meant for local use. A hosted site needs a real inference service; `GHAI_AI_IMPORT=off` disables the route.

## Real-plan evaluation set (the product metric)

`ai/datasets/real-eval/` is git-ignored, **evaluation only and never trained on**. It holds `plans.json` plus copies of
real drawings. Each plan records:

- its category: clean_digital, screenshot, scan, photo, hand_drawn or other;
- whether it is a Guyanese plan;
- its rights: own, permission or evaluation_only;
- its overall width;
- optionally, the expected numbers of doors, windows and rooms.

Commands (also in `Train AI.cmd`: **A** adds a plan, **E** evaluates):

- `python -m ghai realplan add` (interactive) adds a plan;
- `python -m ghai realplan eval` evaluates.

Every plan runs through the full chain twice, with and without input preparation. Each stage gets its own verdict:

- A preprocessing · B walls · C doors · D windows · E rooms · F OCR/text · G scale
- H geometry · I NormalizedPlan · J HouseModel · K valid 3D

The headline numbers are **real_plan_to_valid_3d_house_rate** (the HouseModel passes validation) and
**real_plan_to_usable_3d_house_rate** (valid *and* matching what is known about the real house: footprint within 5%
of the stated width and depth — stage L — and door/window/room counts within tolerance). "Valid" alone also counts
junk, so trust the usable rate. Fill in what you know about a plan with
`python -m ghai realplan set --id RP-003 --depth 30ft --windows 9`. Results are appended to `ai/runs/real-eval-history.json`,
and each report lists what changed since the previous one. A model or pipeline change is accepted only if this rate
and the ResPlan regression set do not get worse.

## Community correction batches

Private, consented correction intake and independent curation now have a verified full-mask training path. Use [AI_FEEDBACK_LEARNING.md](AI_FEEDBACK_LEARNING.md) for operator commands and release gates. `--feedback-batch` requires `--feedback-intakes` for current permission/withdrawal checks, and `--size 512` or larger to preserve checked pixel targets. Community data joins the public replay training split; public validation/test data stay separate. No feedback is trained or checkpoint promoted automatically.

## Multi-document plans

`TrainingExample.documentKind` already covers these document kinds: floor_plan, elevation, section, roof_plan,
site_plan, fence_plan, drainage_plan, room_layout and other. The house registry from Phase 2.1 groups a house's
documents. Only floor plans are trained on now.

## Privacy

- Public research datasets: we follow their own privacy terms. ResPlan distributes no listing data, and CubiCasa5K
  images are floor plans without client details.
- Real plans go through the Phase 2.1 intake. That means a redaction check (title blocks, names, addresses,
  signatures) before any working image is made, and the training images are the redacted copies.

## Known limitations of the first model

- **Trained on ResPlan only:** clean vector plans rendered by us. It has not learned scans, photos, hand drafting,
  Guyanese drafting conventions or text.
- Walls are extracted as axis-aligned bands, so diagonal and curved walls are reported, not reconstructed.
- No room types, no OCR, no scale estimation, single floor.
- The quick CPU preset trains on a subset for at most an hour. A GPU run on all 13k plans should do better.
