# AI dataset: registry, intake, duplicates, splits, quality

The production dataset requirement is **at least 1,000 unique, permissioned, accepted house
plans**; the internal target is **1,200–1,500**, because some plans will be rejected (bad
scans, duplicates, missing pages, rights problems, unusable annotations). This document
describes how the pipeline holds that many houses without restructuring later. Code:
`ai/ghai/` (registry, intake, dedupe, splits, quality, manifests, report).

## What counts

**A house plan = one unique building / project**, not one image. Its ground floor, first floor,
elevations, sections, roof, site and fence plans are *documents of the same house*: they are
registered together, counted once, and always sit in the same split.

| Split | Share | For 1,200 houses |
|---|---|---|
| train | 75 % | 900 |
| validation | 12.5 % | 150 |
| test (held out) | 12.5 % | 150 |

### Stages

| Stage | Accepted houses | Purpose |
|---|---|---|
| 1 | 20–50 | validate the annotation system |
| 2 | 100–200 | first meaningful real-plan training |
| 3 | 500 | improve the model, find weak categories |
| 4 | **1,000** | **minimum production dataset** |
| 5 | 1,200–1,500 | preferred internal dataset |

`python -m ghai dataset-report` shows where we are.

## Registry

Stable ids, never file names:

- sources `SRC-0001` — who provides plans, under which agreement (`registry/sources/*.json`);
- houses `HP-000001` — one JSON record per house (`registry/houses/*.json`);
- documents `HP-000001-D01`, `-D02`, … inside the house record;
- synthetic houses `SYN-000001` in a separate registry (`<root>/synthetic/`) — never mixed.

House record (`ghx.house/1`, JSON Schema `ai/schemas/house.schema.json`):

| requested field | field in the record |
|---|---|
| house_id | `houseId` |
| source_id / source_type / source_owner | `sourceId`, `sourceType`, `sourceOwner` (+ `sourceReference`: the provider's own reference) |
| permission_status / license / commercial_use_allowed | `permissionStatus`, `permissionVerified`, `permissionEvidence`, `license`, `commercialUseAllowed`, `trainingUseAllowed`, `redistributionAllowed` |
| acquisition_date | `acquisitionDate` |
| country / region | `country` (ISO code), `region` (for GY: georgetown, east_coast_demerara, east_bank_demerara, west_demerara, berbice, essequibo, linden, other, unknown) |
| building_type / storeys | `buildingType`, `storeys` |
| document_count / document_types | `documentCount`, `documentTypes` (checked against `documents`) |
| documents | `documents[]`: kind, level, page, original file name, source copy, file type, sha256, size, pixel size, DPI, perceptual hashes, scale, stated dimension unit, redaction, processed image, annotation file + sha256, quality, duplicate status |
| annotation_status / review_status / annotation_version / annotator | `annotation.status` (unannotated → annotating → self_reviewed → expert_reviewed → accepted, or rejected), `annotation.annotators`, `annotation.reviewers`, `annotation.taxonomyVersion`, `annotation.history` |
| quality_score | `annotation.quality` (geometry, objects, text, dimensions, consistency, overall) and each document's `quality` |
| dataset_split | `split` (+ `registry/splits.lock.json`) |
| checksum | `checksum` = sha256 over the documents' sha256s |
| notes | `notes`, plus `intakeStatus` / `intakeIssues`, `features`, `drawingStyle`, `relatedHouses` |

Every record is validated on load and before every save (rights rules, id formats, checksum,
counts, split eligibility, acceptance gate). `python -m ghai verify [--check-files]` adds the
cross-record checks: source exists and allows what the house claims, features exist in the
taxonomy, no file registered in two houses, no provider reference used twice, split lock
consistency, and **no leakage group spread across splits**. With `--check-files` every file is
re-hashed, so an edited original is caught.

On disk, per house (git-ignored):

```
houses/HP-000001/
├── source/        original files, byte-for-byte, read-only
├── processed/     redacted copies, working images (+ transform records)
├── annotations/   ghx annotations, raw CVAT exports, OCR output, NormalizedPlan
├── predictions/   model output awaiting review
└── manifest.json  inventory: every file with its sha256 and size
```

## Intake (`python -m ghai intake`)

Interactive (asks question by question and prints the summary) or `--form intake.json`
(template: `ai/templates/intake.example.json`). It:

1. requires the rights **stated for this plan** — permission, licence, training and commercial
   use, acquisition date — and refuses rights the source's agreement doesn't give;
2. identifies each file by content (PNG/JPEG/TIFF/PDF/SVG magic bytes), decodes it fully
   (corrupted/truncated files are refused), refuses SVGs with DOCTYPE/ENTITY;
3. checks duplicates (below): an exact duplicate is refused, near duplicates are linked;
4. copies each file to `source/` (read-only), verifies the copy's sha256, never touches the original;
5. records redaction status per document (default: not reviewed);
6. runs the automatic quality checks, then marks the house `ready_for_annotation` or
   `blocked` with the reasons.

```
House ID:     HP-000001
Source:       SRC-0001 (user_provided)
Permission:   granted_written; training allowed; commercial allowed
Country:      GY   Region: georgetown
Storeys:      2   Type: detached_house
Documents:    4
  ✓ HP-000001-D01  floor_plan L0  (ground.jpg, redaction: none_found, quality: pass, duplicates: unique)
  ...
Personal information: reviewed on every document
Ready for annotation? YES
```

Follow-ups: `redact HP-… --doc … --box x0,y0,x1,y1 --all-removed --by XX` (or `--none-found`),
`set-scale HP-… --doc … --stated "1:100" --dpi 300` / `--dimension 12'-0" --pixels 480` / `--mpp`,
`quality-check`, `preprocess HP-…`.

## Duplicate detection (`ghai/dedupe.py`)

| layer | catches |
|---|---|
| sha256 of the bytes | renamed or re-sent identical files |
| perceptual hashes (64-bit dHash + pHash of the content, after cropping margins and reducing every page to the same size; pHash also for the 7 other orientations) | resized, recompressed (JPEG), re-saved, blurred, noisy, faded, screenshot-framed, rotated 90/180/270° and mirrored copies |
| metadata | same provider reference; same original file name and size |

Measured on synthetic plans (`tests/test_dedupe.py`): copies of the same drawing under all of
the above stay within 8 bits of pHash; different plans were at least 10 bits apart. So:
≤ 8 (+ dHash agreement for the same orientation) → **near_duplicate**; 9–14 → **suspected**
(a person decides); exact → **refused at intake**. Thresholds will be re-checked on real
drawings once there are enough. Near/suspected matches are never merged automatically — they
link the houses (`relatedHouses`), which keeps them in the same split until a person marks them
`confirmed_distinct` or excludes one.

## Splitting (`python -m ghai split`)

- House level only; related houses (same design, shared or near-duplicate documents) form one
  **leakage group** and the group gets one split.
- Eligible: training permission, personal data reviewed on every document, intake passed, no
  exact duplicate.
- Each new group goes to the split furthest below its target share within its stratum
  (Guyana or not × storeys 1 / 2 / 3+ / unknown); ties broken by a hash of the group id. The
  result is deterministic.
- Every assignment is written to `splits.lock.json` and **never changes**. A late-found
  duplicate of a test house joins the test house; it can't pull it into training. Editing a
  record's split by hand is caught by `verify`.
- The test set is also protected downstream: training manifests don't contain it,
  `train` refuses a final-evaluation manifest, and `evaluate` on it requires `--final` and
  is logged in `registry/test-evaluations.json`.

## Quality

**Automatic document checks** (at intake and `quality-check`; need Pillow + numpy): unreadable or
corrupted file, blank page, resolution (< 600 px short side fails, < 1,200 warns), extreme aspect
ratio, blur, heavy JPEG compression (quality estimated from the quantisation tables), faint scan,
too few pixels per metre at the stated scale.

**House checks**: missing metadata (storeys, building type, country, floor-plan level), fewer
floor plans than storeys, the same sheet twice in a house, scale unknown, no dimensions
annotated, annotation validation errors, redaction not done, duplicates.

**Annotation quality** (0–1, `annotation.quality`):

| part | measures |
|---|---|
| geometry | walls that form proper straight bands; doors/windows that sit in a wall; minus validation errors |
| objects | required attributes known (not `unknown`) |
| text | rooms with a name or a type |
| dimensions | floor plans with a scale; dimension lines with a readable value |
| consistency | each annotated level converts to a valid HouseModel without skipped objects |
| overall | 0.3 geometry + 0.2 objects + 0.15 text + 0.15 dimensions + 0.2 consistency |

**Acceptance gate:** overall ≥ 0.8 and every part ≥ 0.5, reviewed by an expert who is not the
annotator. Only `accepted` houses enter training manifests (`python -m ghai build-manifest`).

Workflow: `python -m ghai status HP-000001 annotating|self_reviewed|expert_reviewed|accepted|rejected --by XX [--note]`
— each step checks what it needs (intake passed; floor plans annotated without errors;
different reviewer; quality gate; a reason for rejection) and is recorded in `history`.

## Training manifests

`build-manifest [--commercial-only] [--min-quality 0.85]` freezes the accepted houses into
`TM-<date>-<hash>.json` (train + validation) and `FE-<date>-<hash>.json` (test only). Each entry
pins the image and annotation sha256, and the model's metadata stores the manifest id and
checksum — so for any model we know exactly which houses and annotation versions it learned from.

## Synthetic data

`python -m ghai --synthetic synth --n 200` registers generated houses in the synthetic
registry. They are for pipeline tests and possibly pre-training; they never count towards the
targets, and results on them are never reported as real-world accuracy.
