# AI floor-plan dataset & annotation pipeline (`ai/`)

This folder is the infrastructure for teaching GuyanaHouse 3D to read **real** floor-plan
drawings: collecting plans with their rights recorded, annotating them in CVAT, validating
and versioning the labels, converting them into the app's own model, and training /
evaluating models. It is **not** a finished AI. Status on 2026-09-29:

- **Real plans ingested: 0.** The manifest `datasets/manifests/real-plans.json` is empty until
  plans with documented permission are collected (see below).
- **Baseline model:** a pixel classifier + geometric rules, trained and measured on
  **synthetic** drawings only (`evaluation/reports/synthetic-dev-test.md`). Those numbers say
  nothing about real drawings.

```
drawing (PNG/JPG/PDF) ──ingest──▶ raw/ (original, sha256, rights in manifest)
        │ preprocess (crop, grayscale, resize; transform recorded)
        ▼
   CVAT (humans label)  ◀──to-cvat── model predictions (pre-annotation, AI-5+)
        │ export "CVAT for images 1.1"
        ▼ import-cvat
 ghx.annotation/1 per sheet (pixels) ──validate──▶ needs-review list
        │ normalize (all sheets of a plan: levels, stairs, relationships, scale)
        ▼
 NormalizedPlan (ghx.normalized-plan/1)
        │ to-house (deterministic geometry: snap, join, openings, rooms)
        ▼
 HouseModel project file ──▶ opened in the app ──▶ user reviews / edits
```

AI and geometry are kept apart on purpose: models (and people) only produce **labelled
shapes with confidences**; walls, openings and rooms in metres are always built by the
deterministic converter `ghai/to_house.py`, which records every assumption it makes. No LLM
or model writes HouseModel geometry directly.

## Setup

```bat
cd ai
..\backend\.venv\Scripts\python.exe -m pytest            &rem core tests (pydantic only)
..\backend\.venv\Scripts\python.exe -m pip install -r requirements-cv.txt   &rem image side (optional)
..\backend\.venv\Scripts\python.exe -m ghai --help
```

`Run Checks.cmd` runs the `ai` tests with the backend venv. Image/model tests are skipped
there unless `requirements-cv.txt` is installed.

Data lives in `ai/datasets/` (git-ignored except manifests) or wherever `GHAI_DATA` points.

## How to add a real plan (step by step)

1. **Rights first.** Before copying a file anywhere, get **written** permission from whoever
   holds the rights to the drawing (owner, architect/draughtsman). Record what it allows:
   training? commercial use? redistribution? Keep the signed form/email in a private
   permissions folder, *not* in Git. Read `docs/AI_DATA_RIGHTS.md`. A plan found online is
   not usable just because it is downloadable.
2. **Fill in an intake form.** Copy `templates/intake.example.json` to a private place, set a
   new `id` (e.g. `gy-0002`), and describe the plan: source, permission status and evidence,
   licence text, `trainingUseAllowed`, `commercialUseAllowed`, building type, storeys,
   `localFeatures` you can see, and one `sheets` entry per file in order (kind, level L0/L1…,
   PDF page). Leave unknown things `null`/`unknown`.
3. **Ingest:** `python -m ghai ingest --intake path\to\intake.json scan-ground.jpg scan-first.jpg`
   Files are copied byte-for-byte to `datasets/raw/<id>/` with their SHA-256; the originals are
   not changed. New plans always start in split `unassigned`.
4. **Remove personal data.** Look at every sheet. Black out names, addresses, phone numbers,
   signatures and stamps: `python -m ghai redact --plan gy-0002 --sheet gy-0002-L0 --box 1200,2900,2400,3100`
   (repeat `--box`; add `--all-removed` on the last sheet when nothing personal remains).
   If a sheet has no personal data, set `anonymizationStatus` to `none_found` in the manifest.
5. **Validate & split:** `python -m ghai validate-manifest --check-files`, then
   `python -m ghai split`. Only plans with training permission **and** reviewed personal data
   get train/validation/test; the split is derived from the id, so it never changes later.
6. **Preprocess:** `python -m ghai preprocess --plan gy-0002` → `datasets/normalized/…png`
   (+ `.transform.json`). PDFs are rasterized only when permission is recorded. If you know
   the drawing scale, set `metresPerPixel` on the sheet in the manifest (it is carried through
   the resize) — otherwise draw the dimension lines; the scale is then estimated and flagged.
7. **Annotate in CVAT** (next section) using the **preprocessed** images.
8. **Import:** `python -m ghai import-cvat annotations.xml` — validates and writes
   `datasets/annotations/<id>/<sheet>.ghx.json`; lists unknown required values ("needs review").
   Set the plan's `annotationStatus` to `annotated` and `annotationVersion` to `1.0.0`.
9. **Check it in the app:** `python -m ghai normalize --plan gy-0002` then
   `python -m ghai to-house datasets\annotations\gy-0002\gy-0002.normalized-plan.json --out gy-0002.project.json`
   and open the project file in GuyanaHouse 3D. Wrong walls or openings usually mean wrong
   annotations — fix them in CVAT and re-import. When happy, set `annotationStatus: reviewed`.
10. **Commit only the manifest change** (`datasets/manifests/real-plans.json`). Never commit
   the drawings, annotations of private drawings, or permission documents.

Target for AI-2: 20–50 plans, mixing CAD prints, hand drawings and scans, single- and
two-storey, with verandas/galleries, exterior stairs and raised houses represented.

## CVAT workflow

CVAT Community (MIT licence) is self-hosted with Docker (`docker compose up -d` from the
CVAT repository); nothing leaves your machine. CVAT is the drawing tool, not the source of
truth — our `ghx` files are.

1. `python -m ghai cvat-labels` (already committed as `cvat/labels.json`).
2. In CVAT: *Projects → +* → name `guyanahouse-floorplans-v1` → *Constructor → Raw* → paste
   `cvat/labels.json` → Done. Every choice attribute defaults to `unknown`.
3. Create a task per plan, upload the plan's preprocessed images (`datasets/normalized/<id>/*.png`).
   Keep the file names — the importer matches them to manifest sheets.
4. Label with the rules in `docs/AI_LABEL_TAXONOMY.md`: polygons for walls/rooms/stairs,
   boxes for doors/windows (whole symbol), polylines for dimensions. Leave anything unclear
   as `unknown` — it is flagged for review instead of becoming a wrong label.
5. *Actions → Export task dataset → "CVAT for images 1.1"* → `python -m ghai import-cvat`.
6. Review loop: a second person checks the task in CVAT (or the overlay from
   `ghai.visualize`), corrections are exported and re-imported; objects can carry
   `reviewStatus` (`accepted`, `corrected`, `rejected`). Model predictions go back into CVAT
   with `python -m ghai to-cvat pred.ghx.json --out pre.xml` (*Upload annotations*), are
   corrected by a person, and only then count as training data.

## Commands

| command | what it does |
|---|---|
| `taxonomy [--markdown F]` | check/list labels; regenerate `docs/AI_LABEL_TAXONOMY.md` |
| `cvat-labels`, `schemas` | write `cvat/labels.json`, `schemas/*.schema.json` |
| `ingest`, `redact`, `split`, `validate-manifest`, `export-split` | dataset management with rights checks |
| `preprocess` | working images + transform records |
| `import-cvat`, `to-cvat`, `validate-annotation` | annotation exchange and checks |
| `normalize`, `to-house` | NormalizedPlan and HouseModel project file |
| `synth` | synthetic plans with exact labels (pipeline testing only) |
| `train`, `infer`, `evaluate`, `demo` | baseline model: train on a manifest's train split (`--commercial-only` to exclude non-commercial data), run, measure, overlay |

## Formats

- `ghai/schemas.py` (JSON Schemas in `schemas/`): manifest + provenance (`ghx.manifest/1`),
  sheet annotation (`ghx.annotation/1`), NormalizedPlan (`ghx.normalized-plan/1`), external
  dataset register. Details: `docs/AI_NORMALIZED_PLAN.md`.
- Label taxonomy: `taxonomy/labels.v1.json` (versioned; doc generated from it).

## Baseline model (AI-3 skeleton)

`ghai/baseline/`: per-pixel gradient boosting on hand-made features (ink, blurs, line
openings, thickness) → classes background/wall/door/window, then deterministic rules:
axis-aligned wall bands, door/window components near walls, enclosed free space → rooms.
It does **not** read text, cannot tell room types, and misses diagonal or curved walls; it
segments pixels. Output is a `model` annotation with confidences for review.
`python -m ghai demo` regenerates the synthetic report, including a resolution-shift table
that shows how quickly it breaks outside its training distribution.
