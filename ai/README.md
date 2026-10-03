# AI floor-plan dataset, annotation and training pipeline (`ai/`)

Infrastructure for teaching GuyanaHouse 3D to read **real** floor-plan drawings. The production
requirement is **≥ 1,000 unique, permissioned, accepted houses** (target 1,200–1,500), split at
house level into ≈ 900 / 150 / 150. Status on 2026-09-30:

- **Real houses registered: 0.** The registry (`datasets/registry/`) is empty until plans with
  documented permission are collected.
- **Baseline model:** a pixel classifier + geometric rules, trained and measured on
  **synthetic** drawings only (`evaluation/reports/`). Those numbers say nothing about real
  drawings.

Read first: [`docs/AI_DATASET.md`](../docs/AI_DATASET.md) (registry, intake, duplicates, splits,
quality), [`docs/AI_DATA_RIGHTS.md`](../docs/AI_DATA_RIGHTS.md), [`docs/AI_LABEL_TAXONOMY.md`](../docs/AI_LABEL_TAXONOMY.md),
[`docs/AI_ARCHITECTURE.md`](../docs/AI_ARCHITECTURE.md), [`docs/AI_NORMALIZED_PLAN.md`](../docs/AI_NORMALIZED_PLAN.md),
[`docs/AI_ROADMAP.md`](../docs/AI_ROADMAP.md).

```
source agreement ─► intake (rights, integrity, duplicates, QC) ─► HP-000001 in the registry
   redact ─► set scale ─► preprocess ─► CVAT (+ OCR / model pre-annotation) ─► import-cvat
   ─► quality-check ─► status: annotating → self_reviewed → expert_reviewed → accepted
   ─► split (house level, locked) ─► build-manifest (accepted only; test held out)
   ─► train / evaluate (validation) / robustness ─► final test report (logged)
   normalize ─► NormalizedPlan + relationship graph ─► to-house ─► HouseModel ─► 3D
```

## Training on public data (Phase 2.2)

Double-click **`Train AI.cmd`** in the project folder and choose *1 Do everything*. Licences and sources:
[`docs/AI_DATASET_SOURCES.md`](../docs/AI_DATASET_SOURCES.md); pipeline, metrics and limits:
[`docs/AI_TRAINING.md`](../docs/AI_TRAINING.md). Code: `ghai/datasets/` (registry, adapters, preparation) and
`ghai/nn/` (U-Net, training, evaluation, inference). Public data lives in `datasets/public/<group>/<dataset>/` and runs
in `runs/`; neither is committed.

## Setup

Easiest: double-click **`AI Dataset Tools.cmd`** in the project folder. It is a menu for installing the image
tools, registering sources, adding houses, redaction, scale, quality checks, review status, splits, verification
and the dataset report. The commands below do the same from a terminal.

```bat
cd ai
..\backend\.venv\Scripts\python.exe -m pytest            &rem core tests (pydantic only)
..\backend\.venv\Scripts\python.exe -m pip install -r requirements-cv.txt   &rem image side: needed for intake QC, hashing, training
..\backend\.venv\Scripts\python.exe -m ghai --help
```

`Run Checks.cmd` runs the `ai` tests with the backend venv; image/model tests are skipped there
unless `requirements-cv.txt` is installed. OCR needs the separate `tesseract` program (optional).

Data lives in `ai/datasets/` (only `datasets/registry/` is committed) or wherever `GHAI_DATA` points.

## How to add a real house (step by step)

1. **Register the source once.** Whoever provides plans (an owner, a drafting office) signs
   a written agreement stating training / commercial / redistribution use. Keep it in a private
   folder, not in Git. Then `python -m ghai source-add` (interactive) or
   `--form templates/source.example.json` → `SRC-0001`.
2. **Fill in the intake form for the house** (copy `templates/intake.example.json` somewhere
   private): the source, **this plan's** rights (stated explicitly; never assumed), country /
   region, building type, storeys, observable features (veranda_gallery, raised_foundation,
   exterior_stair, bottom_house_open, front_drain, drain_bridge, fence, gate, carport, garage,
   tropical_yard, zinc_roof, concrete/timber construction…), and **every document of the house**
   (ground floor, first floor, elevations, sections, roof, site, fence plans) with its kind and level.
   Or just run `python -m ghai intake` and answer the questions.
3. **Intake:** `python -m ghai intake --form intake.json` → `HP-000001`. It checks file type by
   content, decodes every file, refuses exact duplicates and links near-duplicates, copies the
   originals read-only into `houses/HP-000001/source/`, runs quality checks and prints
   *Ready for annotation? YES/NO* with the reasons.
4. **Personal data:** for each document, `python -m ghai redact HP-000001 --doc HP-000001-D01
   --box 1200,2900,2400,3100 --all-removed --by MN`, or `--none-found`.
5. **Scale** (never guessed): `python -m ghai set-scale HP-000001 --doc HP-000001-D01 --stated "1:100" --dpi 300`,
   or `--dimension "12'-0\"" --pixels 480`, and `--unit mm` if the drawing says "all dimensions in mm".
   If there's no scale, annotate the dimension lines — the scale is then estimated and flagged.
6. `python -m ghai quality-check HP-000001` → intake status updated, report in `datasets/reports/`.
7. `python -m ghai preprocess HP-000001` → working images (from the redacted copies).
8. **Annotate in CVAT** (next section) using `houses/HP-000001/processed/*.png`; optionally start
   from OCR (`python -m ghai ocr HP-000001 --doc HP-000001-D01`) or model pre-annotations.
9. `python -m ghai import-cvat export.xml --annotator AB` → annotations attached to the house.
10. **Review:** `status HP-000001 self_reviewed --by AB`, then a different person checks it:
    `status HP-000001 expert_reviewed --by CD`, then `status HP-000001 accepted --by CD`
    (refused unless the quality gate passes: overall ≥ 0.8, every part ≥ 0.5). Or `rejected --note "…"`.
11. **Check in the app:** `python -m ghai normalize HP-000001` and
    `python -m ghai to-house datasets\houses\HP-000001\annotations\HP-000001.normalized-plan.json --out HP-000001.project.json`,
    then Open project in GuyanaHouse 3D.
12. `python -m ghai split` (house level, locked), `python -m ghai verify --check-files`,
    `python -m ghai dataset-report`.
13. **Commit only `datasets/registry/`.** Never commit drawings, private annotations or permission documents.

## CVAT workflow

CVAT Community (MIT) is self-hosted with Docker (`docker compose up -d` in the CVAT repository);
nothing leaves your machine. CVAT is the drawing tool, not the source of truth — our `ghx` files are.

1. Project labels: paste `cvat/labels.json` (Project → Constructor → Raw). Every choice
   attribute defaults to `unknown`.
2. One task per house; upload that house's processed images and keep their file names (the
   importer matches them to documents).
3. Label with `docs/AI_LABEL_TAXONOMY.md`: polygons for walls/rooms/stairs, boxes for
   doors/windows (whole symbol), polylines for dimensions with the text as written
   (`value_text`) and, when readable, `value` + `unit`. Unclear → `unknown` (sent to review).
4. Export "CVAT for images 1.1" → `python -m ghai import-cvat`.
5. Pre-annotations: `python -m ghai to-cvat prediction.ghx.json --out pre.xml` → CVAT *Upload annotations*.

## Commands

| area | commands |
|---|---|
| taxonomy & formats | `taxonomy [--markdown]`, `cvat-labels`, `schemas` |
| registry | `source-add`, `intake`, `list`, `verify [--check-files]`, `redact`, `set-scale`, `quality-check`, `status`, `split`, `build-manifest [--commercial-only]`, `dataset-report` |
| documents & annotations | `preprocess`, `import-cvat`, `to-cvat`, `validate-annotation`, `ocr`, `normalize [--with-ocr]`, `to-house` |
| public datasets | `datasets list / inspect / download / prepare / validate`, `train [--dataset …] [--preset …]`, `evaluate [--run …] [--split test --final]`, `infer --input`, `visualize --input`, `release-check`, `train-selftest`, `first-run` |
| Phase 2 baseline | `--synthetic synth`, `train --manifest TM-…`, `infer --model x.joblib`, `evaluate --manifest TM-…` (validation) / `--manifest FE-… --final` (logged test), `robustness` |

## Baseline model

`ghai/baseline/`: per-pixel gradient boosting on hand-made features → background / wall / door /
window, then deterministic rules (axis-aligned wall bands, door/window components near walls,
enclosed free space → rooms). Input is normalised to 40 px per metre first (`ghai/resolution.py`)
and training adds degraded copies (`ghai/augment.py`). It segments pixels: no text reading, no
room types, no diagonal or curved walls. Output is a `model` annotation with confidences, for review.
