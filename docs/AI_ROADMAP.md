# AI roadmap (AI-0 … AI-9)

The goal: a user uploads a real drawing of a house (often a scan or phone photo of a
Guyanese plan) and gets an editable 3D model with every uncertain part marked for review.
The app's `HouseModel` stays the source of truth; AI only proposes labelled shapes.

| Stage | Name | Done when | Status |
|---|---|---|---|
| **AI-0** | Deterministic import | SVG plans with real geometry import without AI (`frontend/src/lib/floorplan`). | ✅ earlier milestones |
| **AI-1** | Data foundation | Taxonomy v1, manifest + rights rules, annotation / NormalizedPlan schemas, CVAT converter, validator, NormalizedPlan → HouseModel bridge, tests. | ✅ this milestone |
| **AI-2** | First real dataset | 20–50 real plans with written permission, redacted, annotated in CVAT, second-person reviewed; splits assigned. | ⏳ **0 plans so far** |
| **AI-3** | Baseline | Simple pixel model + geometric rules, trained on AI-2 data; precision / recall / IoU / geometry error reported on the real test split. | 🟡 skeleton trained on synthetic data only |
| **AI-4** | Learned segmentation | A proper segmentation / detection network (e.g. U-Net or instance segmentation), GPU training, augmentations for scans and photos; must beat AI-3 on the real test split. | — |
| **AI-5** | Assisted annotation | Model predictions pre-fill CVAT; humans correct; measured time saved per plan. Grows the dataset faster. | — (export path exists: `to-cvat`) |
| **AI-6** | Reading text | OCR for room names, dimensions and scale notes; scale from dimensions; room types from names. Still reviewed. | — |
| **AI-7** | In-app review | Upload in the app → prediction → HouseModel with low-confidence walls/openings highlighted; accept/fix in the editor; corrections flow back as new training data (with the user's permission). | — |
| **AI-8** | Multi-storey | Levels, stairs connecting them, and elevations/sections for heights; HouseModel grows beyond one level. | — (NormalizedPlan already multi-level) |
| **AI-9** | Production | Model versioning, commercial-only training set, evaluation gates in CI, monitoring of real-upload accuracy, rollback. | — |

## Current baseline, honestly

- Trained and tested on **synthetic** plans from `ghai/synthetic.py` (axis-aligned walls,
  one door style, one window style, clean rendering, known scale). On that data it is
  nearly perfect for walls and windows and weaker on doors — see
  `ai/evaluation/reports/synthetic-dev-test.md`.
- Drawn at a different resolution than it was trained on, the same model loses most walls
  (the report's resolution-shift table). Real plans differ far more: hatching, hand
  drawing, furniture, text over walls, photos with perspective, stains.
- It **segments pixels**. It does not read text, does not understand rooms, and cannot
  handle diagonal or curved walls. Room names and types, wall types and door/window types
  are always left `unknown` for review.

## Known limitations of the pipeline

- One floor plan per level is converted; multiple sheets for the same level → the first is
  used (with a warning).
- Scale must be stated or measurable from annotated dimensions.
- Stair objects on different sheets aren't matched automatically.
- The HouseModel bridge assumes heights (listed as assumptions) — elevations/sections are
  labelled but not yet used.
- CVAT masks, ellipses, cuboids and skeletons are not part of the taxonomy (reported, skipped).

## Next milestone

**AI-2: collect and annotate the first 20 real plans** — permission forms, redaction,
CVAT annotation with the v1 taxonomy, second-person review, then retrain the baseline on
real data and publish the first honest real-plan numbers. Without that, further model work
would only be tuned to synthetic drawings.
