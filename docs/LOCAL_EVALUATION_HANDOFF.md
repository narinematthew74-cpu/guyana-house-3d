# Local evaluation handoff

This workflow prepares explicitly selected private drawings, checks the local
evaluation environment, and runs the isolated A/B/C experiment. It does not
publish a website, upload drawings, train a model, promote a checkpoint, or
change the production importer. Keep drawings, intake files, and evaluation
outputs in a private directory outside the checkout. A review pack also contains
private derived geometry; removing source images does not make it anonymous.

The checked-in intake remains empty. Genuine permissioned drawings, reviewed
labels, independently confirmed scale anchors, and a compatible local checkpoint
are still required for real recognition evidence. Constructed regression plans
must be explicitly marked `synthetic-regression`; passing them is infrastructure
evidence, not real-plan accuracy. Universal 100% interpretation is not established
by this workflow.

## Windows preparation

Double-click `Local AI Evaluation.cmd` in the project checkout to inspect the
existing model pin and Python environment. The launcher prints the evidence
directory. Start the experiment after selecting drawings and preparing the
manifest below.

Open PowerShell at the repository root. Use the existing approved Python
environment; the example below uses the backend environment documented by this
repository. Set the private paths to locations you control:

```powershell
$repo = (Get-Location).Path
$py = Join-Path $repo 'backend\.venv\Scripts\python.exe'
$env:PYTHONPATH = Join-Path $repo 'ai'
$private = 'C:\GuyanaHouse-private\drawings'
$evidence = 'C:\GuyanaHouse-private\evaluation'
$protocol = Join-Path $repo 'ai\experiments\coverage-isolation-v1\protocol.json'
```

The Python environment needs the existing experiment dependencies declared in
`ai/requirements-experiments.txt`; live model execution also needs its existing
compatible PyTorch runtime. Inspection reports missing dependencies without
installing them. Dependency setup is a separate environment operation. These
commands do not run `Train AI.cmd` or download a model.

## Compare one drawing

Choose a PNG or JPG you have permission to evaluate and run the same model with
three input strategies. This command creates the single-drawing manifest and
an offline review in a fresh, local evidence directory.

```powershell
& $py -m ghai.realworld.coverage_local run --repo-root $repo --protocol $protocol --match-model-input --drawing "$private\house\original.png" --drawing-kind genuine
```

Open the printed `Review:` path to compare detections and processed areas.
In an up-to-date Chrome or Edge browser, use **Original drawing** to select
the same image file. The review verifies the file bytes and aligns the
detections to the oriented source pixels. Use the opacity, class and arm
controls to isolate differences. Zoom in and drag or use arrow keys to pan
the comparisons together. The drawing is held in the browser tab for this
session and stays out of the HTML and the portable review pack.

To add the drawing layer to an earlier run, create a new review from its
saved report. This reads the recorded results without running the model again.

```powershell
& $py -m ghai.realworld.coverage_review --report "$run\execution\report.json" --out "$run\review-with-drawing.html"
```

Here `$run` is the earlier run's evidence directory. The one-drawing shortcut
records unknown reference labels and scale. It can produce a
usable image-coordinate comparison with a `partial` result because the 3D
conversion needs independently confirmed scale. Use the intake below for
labelled, scaled evaluation.

### Score rooms from a saved run

After attaching the original drawing, choose **Trace rooms**. The tracing
view hides saved predictions. Follow the inside corners in order around
each room, then select **Finish room**. Confirm completeness once every
room is traced and choose **Save room reference**. Save that private JSON
file in the run's evidence directory.

```powershell
& $py -m ghai.realworld.coverage_room_reference --report "$run\execution\report.json" --reference "$run\room-reference.json" --out "$run\room-scores.json"
```

The scorer uses the saved A/B/C annotations and registered source coordinates.
It reports matched, missed, extra, merged and split rooms for this drawing,
including IDs for review. A match requires at least 50% polygon overlap by
intersection over union. The original report and model inputs stay intact.
Room scores measure extraction on one traced drawing. Scale, 3D accuracy,
walls, doors and windows are outside this comparison.

### Inspect exterior room candidates

```powershell
& $py -m ghai.realworld.coverage_review --report "$run\execution\report.json" --room-support --out "$run\review-room-support.html"
```

The optional overlay uses the saved wall bands and their enclosed interiors.
It keeps separate enclosed wings and annexes. A red outline means the room
is outside all bounded interiors and clear of predicted walls and processing
edges. Amber marks an outside candidate near walls or a processing edge.
The overlay abstains when enclosure evidence accounts for less than half of
the detected room area or the saved wall evidence cannot be used. These are
review cues. The saved detections, counts and production importer keep their
original behavior. An open addition or wall the model missed can still
require review.

### Preview corroborated room splits

```powershell
& $py -m ghai.realworld.coverage_review --report "$run\execution\report.json" --room-recovery --out "$run\review-room-splits.html"
```

Green outlines show proposed partitions of a whole-sheet or tiled room.
The preview requires the same source bytes, registration, model and protocol
as the crop. It uses two distinct room detections from the crop and requires
the receiving result's aligned walls to support at least 60% of the shared
separator span. A detected open passage along the proposed cut blocks that
cut. The two pieces must preserve at least 95% of the parent area and each
overlap its crop room at 0.60 IoU or more. Additional area outside the crop
can stay attached to the larger room.

Toggle **Saved annotation geometry** to inspect the green proposal on its
own. The preview reads saved geometry and runs no AI inference. A proposal
represents a testable room boundary using existing wall evidence and requires
independent checking before use.

### Preview with authored sheet annotations

```powershell
& $py -m ghai.realworld.coverage_review --report "$run\execution\report.json" --room-recovery --sheet-notes "$run\sheet-notes.json" --out "$run\review-sheet-notes.html"
```

Use a `ghai.sheet-notes/1` JSON object with `sourceSha256`, `sourceSize`
as `[width, height]`, `coordinateFrame` set to `exif-oriented-source-pixels`,
and a `regions` array. Each region contains a unique `id`, a `kind`
(`dimension`, `title_block`, `legend`, `north_arrow`, `note`, or `sheet_frame`),
and a `geometry` object with a `type` of `polygon` or `box` and `points` in the
original image. Identify the regions from the drawing itself. Include the
separate dimension, legend, or title region where the drawing establishes it.

The preview looks for candidates with at least 60% of their area and an
interior point inside the union of the supplied regions. Both saved runs
need usable wall enclosures. Overlap with a bounded wall interior, proximity
to recorded access, or a processing edge protects a candidate. The checkbox
restores the saved detections for comparison. The experiment uses the
supplied annotations and displays a read-only preview of saved detections.

## Select drawings and fill the intake

Choose explicit paths relative to `$private`. Inside the JSON config and the
`--files` arguments, use forward slashes even on Windows:

```powershell
& $py -m ghai.realworld.coverage_intake --private-root $private --files 'house/original.png' 'house/updated.png' --cohort-id 'own-plans-development-v1' --out "$evidence\intake-template-01"
```

Alternatively, `--directory 'house'` selects supported files immediately inside
that one directory. It never traverses subdirectories. Selection is limited to
100 rasters and a directory to 512 immediate entries; exceeding a limit blocks
instead of truncating the selection. PNG, JPEG, single-frame TIFF, BMP and WebP
are supported. Unsupported entries are listed in `discovery.notSelected`.
PDFs and multi-page images require a separately authorized explicit page export;
this tool neither converts them nor treats them as evaluated drawings.

The first command deliberately exits **2 / blocked** and writes:

| File | Purpose |
|---|---|
| `intake-config.json` | Editable source selection and explicit metadata. Case IDs are assigned technical identifiers; families and facts remain unset. |
| `cohort-manifest.json` | Valid empty draft while any selected case is unfinished. |
| `readiness.json` | Every selected case, pending metadata, input checks, and the existing manifest validator's result. |

No source pixels are opened while evaluation permission is unknown or denied.
Templates do not classify a drawing as genuine, guess independent families, or
grant rights. Copy `intake-config.json` to a working file such as
`$evidence\intake-edited.json`, then edit each case:

| Field | Required decision |
|---|---|
| `familyId` | One building/design family. Keep originals, updates, floors and recaptures of the same design together. Unknown relationships need review; different filenames do not prove independence. |
| `sourceGroup` | Explicit source/drafter group. Related groups cannot cross evaluation splits. |
| `kind` | Explicit `genuine` or `synthetic-regression`. No default is supplied. |
| `sheetId`, `floorId`, `viewId` | Explicit sheet, floor and view identities. These are source identities, not inferred equivalence or a promise of combined multi-floor reconstruction. |
| `permissions` | Evaluation, annotation, training and redistribution each independently `granted`, `denied` or `unknown`. Grant only uses already authorized by the owner. This experiment never trains or redistributes inputs. |
| `labelEligibility` | Keep each of `room`, `wall`, `door`, `window` as `unknown` unless the supplied reference completely labels that class, including verified absence. |
| `scale` | Keep null/unknown unless a positive prepared-sheet metres-per-pixel value has an independently confirmed anchor and written evidence. Do not substitute source-image scale through a perspective transform. |
| `split`, `priorExposure` | Default development/unknown is diagnostic evidence. `final` requires explicitly unseen exposure and family/source/hash separation. The showcase house is exposed development evidence. |

Set evaluation permission to `granted` only when authorized. An optional
`annotation` is `{"path":"labels/reference.json","sha256":null}` and also
requires annotation permission. Use existing `ghx.annotation/1` / `SheetAnnotation`
JSON in EXIF-oriented source pixels. The annotation must validate, match
`sheetId`, and contain `image.sha256` matching the selected source plus its
oriented dimensions. Intake never rewrites labels or fills missing source
identity into a reference. Supplying an annotation does not automatically mark
any class complete.

Asset `sha256` may remain null for the first authorized fingerprint. The output
config records the verified hash. A later run with that hash blocks if bytes
change instead of silently updating the expected identity. Sources are limited
to 64 MiB and 12,000,000 pixels; reference JSON is limited to 8 MiB. No drawing is
resized or copied. An explicit excluded record needs predeclared asset hashes;
its bytes are never opened or processed.

To prepare a reference that needs its source hash, first finalize the source
with `annotation: null` and all class labels unknown. Use that verified source
hash when preparing the independent annotation, then submit a copied config
with the annotation path and its authorized use. Do not change labels merely
to make the intake ready.

Finalize into a **new** directory:

```powershell
& $py -m ghai.realworld.coverage_intake --private-root $private --config "$evidence\intake-edited.json" --out "$evidence\intake-ready-01"
$manifest = "$evidence\intake-ready-01\cohort-manifest.json"
```

Use the manifest only when `readiness.json` says `ready`. If any selected row is
unfinished or fails checks, the manifest intentionally contains zero cases and
readiness retains **all** selected rows. This prevents a completed subset from
appearing to be the entire selection. Unknown labels and scale can remain
explicitly unknown in a ready intake: they make their corresponding quality or
metric reconstruction results unavailable, rather than proving correctness.

## Inspect, then run the experiment

Inspection reads only the specified repository's existing
`ai/runs/active-model.json`, its selected run's `model.pt` and `run.json`, the
explicit protocol, and optional supplied manifest/root. It never searches for a
newer run, selects an unrelated checkpoint, or edits the pin. Model metadata,
channel order, network input size and file hashes must agree with the frozen
protocol. Inspection readiness does not prove that PyTorch can load or execute
the checkpoint.

```powershell
& $py -m ghai.realworld.coverage_local inspect --repo-root $repo --protocol $protocol --manifest $manifest --private-root $private --out "$evidence\inspect-01"
& $py -m ghai.realworld.coverage_local run --repo-root $repo --protocol $protocol --manifest $manifest --private-root $private --out "$evidence\run-01"
```

If inspection reports an input size mismatch, add `--match-model-input` to the
model inspection or run command and choose a fresh output directory. The launcher
verifies the selected checkpoint and saves `model-input-protocol.json` with the
model's declared input size. The receipt records both protocol hashes. Use the
saved protocol with `--protocol` to reproduce the experiment. Class order, file
hashes, and all other compatibility checks still apply.

If the pin is unavailable, supply both `--checkpoint 'C:\private-models\run-id'`
and `--checkpoint-sha256 '64-hex-character-model.pt-hash'` to either command. The
directory must contain the completed compatible `run.json` and `model.pt`. Obtain
the checkpoint and expected hash from the model owner; do not create a fake pin
or substitute arbitrary weights. A missing checkpoint/runtime is a recorded
blocker, not permission to download or train one. `--mode oracle` and `--mode cache`
are existing research controls requiring their own explicitly prepared manifest
assets; this raster intake does not manufacture masks, predictions or caches.

Every output directory is new. Retain exit code 2, blocked/partial cases,
conversion failures and unknown metrics in the evidence. A finished process is
not a passing accuracy evaluation. The local wrapper records input fingerprints
before/after; add `--protect-file 'C:\private-projects\house.json'` for each
specific saved project file whose unchanged bytes should also be checked. It
does not discover project directories automatically.

| Output | Review purpose |
|---|---|
| `inspection.json` | Pin/checkpoint, dependency, protocol and supplied intake checks. |
| `local-run.json` | Engine invocation/exit status, input integrity and artifact receipts. |
| `execution/report.json` | Research case results, A/B/C replay evidence, failures and metric denominators. |
| `review.html` | Local interactive report when generated successfully. |
| `review-pack.zip` | Sanitized offline geometry review with integrity hashes; still private derived house geometry. |

Judge paired results only where classes and both arms are eligible. Retain
per-family regressions and failed-case denominators. Unknown reference classes
are never empty negative truth; unknown scale can leave extraction inspectable
while metric reconstruction remains unavailable. Oracle masks establish
downstream control behavior, not neural accuracy.

## Evaluate saved room previews against a complete reference

Trace every room from the private source with the prediction layers hidden, then
export the existing `ghai.local-room-reference/1` JSON. If you also reviewed
dimension strings, title blocks or other sheet markings, supply independently
authored `ghai.sheet-notes/1` regions in the same EXIF-oriented source pixels.
Use the raw `execution/report.json` from the original run and a new output path:

```powershell
& $py -m ghai.realworld.coverage_room_evaluation --report "$evidence\run-01\execution\report.json" --reference "$evidence\run-01\room-reference.json" --sheet-notes "$evidence\run-01\sheet-notes.json" --out "$evidence\room-evaluation-01.json"
```

Omit `--sheet-notes` to compare baseline and room recovery alone. Pass
`--synthetic-regression` for a known generated plan if its saved report carries
a different kind. The output records both the saved kind and the synthetic
override. The command binds the reference and notes to the saved source hash,
dimensions, and registration. The owner reviews the source and attests to
the completeness of the room reference and the contents of any sheet notes.

Arm A is the saved crop control. The command compares the saved detections with
three room-only previews for B and C. Recovery applies corroborated split
proposals. Screening withholds candidates supported by the authored sheet notes
and the paired geometry checks. Combined applies both on the original saved
geometry. If both methods target the same room, the combined preview keeps that
room and records the conflict while applying other nonconflicting changes.
The command reads the saved annotation geometry, reference and optional notes.
The output retains matched, missed, and extra room counts and F1 at IoU 0.50,
the underlying IDs, per-arm decisions, and hashes of the exact input and code
files. These metrics measure room extraction in prepared-sheet pixels.

Use `--batch` to select further drawing/reference pairs. Each `id` identifies a
request in this batch, so independent quick runs may retain their same saved
`caseId`. Relative paths resolve from the batch file's directory. Absolute local
paths also work. Set `sheetNotes` to null when no notes are available:

```json
{
  "schema": "ghai.local-room-evaluation-request/1",
  "cases": [
    {
      "id": "drawing-01",
      "report": "run-01/execution/report.json",
      "reference": "run-01/room-reference.json",
      "sheetNotes": "run-01/sheet-notes.json",
      "syntheticRegression": false
    }
  ]
}
```

```powershell
& $py -m ghai.realworld.coverage_room_evaluation --batch "$evidence\room-evaluation-request.json" --out "$evidence\room-evaluation-batch-01.json"
```

Exit 2 indicates blocked or partial work. A valid request still produces the
available comparison rows and the reasons for failed or unavailable variants.
`unchanged` means no eligible change was applied. `not-requested` identifies an
omitted notes input and has no score. Reading a malformed or mismatched evidence
file blocks the relevant comparison. The summary lists repeated source hashes
and observed family IDs alongside the individual results. Review each drawing's
gains and losses before comparing results across independent, permissioned
designs.

## Export an editable house from a saved drawing

Use a raw local coverage report and a dimension you can verify on the original
drawing. Save an anchors JSON file with the case ID, source hash and source size
from the saved report. Mark the dimension's two endpoints on the oriented
original image. Choose endpoints on the drawing that represent the stated
physical distance. The first example is 36 ft between points 1,800 pixels apart
and the perpendicular measurement is 30 ft over 1,500 pixels:

```json
{
  "schema": "ghai.coverage-house-anchors/1",
  "caseId": "local-0001",
  "sourceSha256": "replace-with-the-64-character-saved-source-hash",
  "sourceSize": [2500, 2260],
  "coordinateFrame": "exif-oriented-source-pixels",
  "geometryBasis": "undistorted-sheet",
  "dimensions": [
    {"length": "36ft", "endpoints": [[330, 300], [2130, 300]]},
    {"length": "30ft", "endpoints": [[330, 300], [330, 1800]]}
  ]
}
```

Supply an explicit unit. The exporter supports one to eight dimensions, with
two nonparallel dimensions providing a useful cross-check. The dimensions must
agree within 2% in the prepared sheet. This workflow accepts an undistorted
plan with translation, rotation, or uniform scaling in its saved registration.
For a photo with perspective or uneven scaling, produce a square scan or a
digital drawing and evaluate that source first. The geometry basis is a fact
declared by the reviewer. The exporter checks it against the saved registration.

```powershell
& $py -m ghai.realworld.coverage_house_export --report "$evidence\run-01\execution\report.json" --anchors "$evidence\anchors.json" --name "House draft" --out "$evidence\house-draft.project.json"
```

The default uses A, the saved crop result. Choose `--arm B` or `--arm C` only
when you want that specific raw result. Pass `--synthetic-regression` for a
known generated source if an earlier run recorded a different kind. The output
contains editable walls, rooms, doors and windows where the saved recognition
and converter could recover them. The project records the chosen arm, scale
anchors, input fingerprints, conversion warnings, and any assumed roof or
heights under `project.coverageExport`. A blocked export exits with code 2 and
reports the reason. Use a fresh `.project.json` output path for each export.

Open **Editor → Projects → Import** and choose the result. Use the editor to
review the geometry and check its dimensions, then save your edits as a local
project.

## Return a review pack without source drawings

Do not send `intake-config.json`, the local manifest/readiness, raw execution
caches, source drawings, or original annotation files as a routine review pack.
The dedicated pack retains allowlisted geometry/status/metric evidence and an
offline viewer. It strips source rasters, original source names and filesystem
paths, but house geometry itself remains private and may identify a property.
Share the pack only with authorized reviewers through an approved private
channel. Nothing in these commands uploads or publishes it.

Verify a returned pack before unpacking to a new directory:

```powershell
& $py -m ghai.realworld.coverage_review_bundle --verify "$evidence\run-01\review-pack.zip"
& $py -m ghai.realworld.coverage_review_bundle --unpack "$evidence\run-01\review-pack.zip" --directory "$evidence\review-unpacked-01"
```

Verification checks this bounded pack format, entry hashes, JSON policy and the
supported offline renderer. It detects accidental modification; hashes alone do
not authenticate the sender. Open the verified `review.html` locally. Preserve
the pack receipt and the run status with any review feedback.

## Local regression checks

```powershell
& $py -m pytest ai/tests/test_coverage_intake.py ai/tests/test_coverage_local.py ai/tests/test_coverage_review_bundle.py -q
```

These tests use constructed local fixtures to check authorization, bounds,
immutability and evidence handling. They do not supply missing genuine drawings,
train a model, or establish a recognition accuracy percentage. Real local
checkpoint execution and Windows runtime verification remain separate evidence.
