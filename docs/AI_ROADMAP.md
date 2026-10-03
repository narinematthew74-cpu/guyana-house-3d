# AI roadmap (AI-0 … AI-9)

The goal: a user uploads a real drawing of a house — often a scan or a phone photo of a
Guyanese plan — and gets an editable 3D model with every uncertain part marked for review.
`HouseModel` stays the source of truth; models only propose labelled shapes and text.

**Hard dataset requirement:** production training needs **≥ 1,000 unique, permissioned,
accepted house plans** (target 1,200–1,500 before QC losses), split at house level into
≈ 900 / 150 / 150 (train / validation / held-out test). A house is one building with all its
sheets. Details: [AI_DATASET.md](AI_DATASET.md). Architecture: [AI_ARCHITECTURE.md](AI_ARCHITECTURE.md).

| Stage | Name | Done when | Status |
|---|---|---|---|
| **AI-0** | Deterministic import | SVG plans with real geometry import without AI. | ✅ |
| **AI-1** | Data foundation | Taxonomy, schemas, CVAT converter, validator, NormalizedPlan → HouseModel bridge. | ✅ Phase 2 |
| **AI-1.1** | Scale-ready dataset system | House registry (HP ids, sources, rights), intake, duplicate detection, house-level locked splits with leakage groups, QC + annotation workflow + acceptance gate, frozen training manifests, dataset report, dimension/OCR foundation, relationship graph, resolution normalisation + robustness suite. | ✅ Phase 2.1 |
| **AI-1.2** | Public-data training | Licence/provenance registry, adapters (ResPlan, FloorplanQA, CubiCasa5K research, FloorplanVLM research), unified TrainingExample, duplicate-aware splits, PyTorch U-Net, metrics, overlays, inference → NormalizedPlan → HouseModel, Train AI menu. | 🟡 Phase 2.2: pipeline built; first ResPlan run is executed on the user's PC (see `ai/runs/`) |
| **AI-2** | Real data, stage 1–2 | 20–50 accepted houses (validate the annotation system), then 100–200 (first real training). Permission forms, redaction, CVAT, second-person review. | ⏳ **0 real houses so far** |
| **AI-3** | Real baseline | The baseline retrained on stage-2 data; first honest real-plan numbers on the validation split; weak categories identified. | 🟡 skeleton on synthetic data |
| **AI-4** | Learned vision model (Model A) | Segmentation/detection network with GPU training and the augmentation suite; beats AI-3 on real validation data and on the robustness suite. | 🟡 U-Net trained on public data (Phase 2.2); real-data comparison waits for AI-2 |
| **AI-5** | OCR in the loop (Model B) | OCR pre-fills room names, dimension text and scales; measured text accuracy; dimension-derived scales checked against stated ones. Moved earlier than before: dimensions give the geometry engine a real scale. | 🟡 foundation (parsers, schema, optional tesseract) |
| **AI-6** | Assisted annotation | Model + OCR pre-annotations corrected in CVAT; annotation time per house measured; dataset grows to stage 3 (500). | — (export path exists) |
| **AI-7** | In-app review | Upload → prediction → HouseModel with low-confidence walls/openings highlighted; corrections flow back (with permission). | — |
| **AI-8** | Multi-storey + reasoning | Levels assembled via stairs, elevations/sections for heights, cross-sheet matching; HouseModel beyond one level. | — (NormalizedPlan + graph already multi-level) |
| **AI-9** | Production | Stage 4–5 data (≥ 1,000 accepted, commercial-only manifest), model versioning, CI evaluation gates, one final test-set report per release, monitoring, rollback. | — |

## Current models, honestly

- **Phase 2.2 U-Net** (`ghai/nn/`): trained on ResPlan plans that we render as drawings. Its scores describe that
  data only. It has never seen a scan, a photo or a Guyanese plan; fine-tuning on accepted real plans is the next step
  once they exist. Details and limitations: [AI_TRAINING.md](AI_TRAINING.md).

### Phase 2 baseline

- Trained and evaluated on **synthetic** plans only (clean rendering, axis-aligned walls, one
  door and one window style). Its numbers (`ai/evaluation/reports/`) say nothing about real
  drawings.
- Phase 2 showed it lost most walls when the resolution changed. Phase 2.1 adds resolution
  normalisation and training augmentation; the robustness report shows what that fixes and
  what it doesn't (`ai/evaluation/reports/robustness-synthetic.md`).
- It segments pixels. It does not read text, understand rooms, or handle diagonal/curved
  walls; room names/types, wall/door/window types stay `unknown` for review.

## Known limitations

- One floor plan per level is converted to a HouseModel (the app's HouseModel is single-storey).
- Scale must be stated or measurable from dimensions; stroke-width estimation is only used to
  resize model input, never written into the dataset.
- Duplicate thresholds were measured on synthetic drawings; re-check on the first 100 real ones.
- The same stair on two sheets is not matched automatically yet.
- The relationship engine assumes room polygons follow wall faces (as the taxonomy asks).

## Next milestone

**AI-2 stage 1:** register the first sources, collect and intake 20–50 real houses (with a
good share of Guyanese plans obtained legally), redact, annotate in CVAT, expert-review,
accept, split, build the first manifest, and check that the annotation system and quality
gate work on real drawings before scaling to 100–200.
