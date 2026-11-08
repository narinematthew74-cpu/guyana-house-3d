# Correction learning and release gates

The immediate goal is useful, traceable correction of an imported plan. A user can select a detected object, change its label, or draw a missed object. The project retains that correction and the original prediction. A correction is not a guarantee that a later model will avoid the same mistake.

There are three separate outcomes: saving a project's correction, contributing a permitted dataset candidate, and releasing a model trained on accepted candidates. Private project saving does not authorize training. The current annotation review layer does not rebuild the 3D HouseModel; the existing house editor remains the path for changing building geometry until a reviewed conversion workflow is implemented.

## What the present model can learn

The current segmentation model predicts background, wall, door, window and room pixels. Its checkpoint and training code do not learn stairs, columns, roofs, railings, drains or furniture. The review UI may collect these labels as future candidates without representing them as supported model classes.

Review labels and the training taxonomy have different meanings in some cases. For example, review `balcony` or `verandah` may describe a space or a slab; the taxonomy distinguishes room types and slab types. Review `furniture` does not identify a particular architectural-symbol subtype. Conversion must use explicit, versioned mappings and retain unsupported or ambiguous labels with an exclusion reason. Guessing a mapping creates incorrect ground truth.

The present training loss uses dense class masks. Corrections are normally sparse: a person changes one door while leaving the rest of the drawing unreviewed. Turning that correction into a full mask with background everywhere else would train the network to erase unreviewed walls, rooms and openings. Candidate intake must not create training masks from sparse feedback.

Two valid training paths are possible:

- Independently review the complete sheet and all relevant classes, then certify complete coverage and target geometry before creating a dense mask.
- Implement a partial-label training objective that ignores unknown regions in both cross-entropy and Dice losses, with tests proving that unreviewed pixels produce no training signal. Sparse supervision still requires reviewed target geometry and cannot turn an erased false positive into confirmed background without checking the region.

The first path uses the existing training architecture. The second is a separate model-training change, not an export option.

The initial dense-batch implementation accepts only sheets whose latest feedback items all qualify as approved positive targets. Sheets with uncertain, false-positive, unsupported or sparse-geometry items remain excluded, even if a mask file is supplied. This conservative gate requires a later independently curated target revision/workflow for those cases; they are still retained as valuable review candidates. A full mask must contain each approved class within that object's reviewed region, without treating the whole symbol box as its pixel target.

## Candidate acceptance

A candidate needs its source image, prepared-sheet coordinate frame, dimensions, source hash, original prediction, corrected geometry and label, model/pipeline versions, and a stable correction identity. Keep earlier revisions for audit; use the latest non-superseded correction for any accepted snapshot. Rejected and uncertain examples do not become training targets. Two contradictory corrections require review rather than choosing the more recent contributor automatically.

The owner must explicitly choose whether to contribute the drawing and corrections for model improvement. Consent records must state what is contributed and preserve their version and timestamp. Signing in, cloud saving, or submitting a correction alone is not training consent. Drawing ownership and permission need verification separately from that choice; do not infer drawing-author rights from a user owning the building.

Before acceptance, a curator must verify:

- Source identity, usable image bytes, dimensions and geometry are consistent; no imported filename controls an output path.
- Permission covers the intended training use. Commercial use requires a compatible permission record, not only an unchecked assertion.
- Names, addresses, contact details, signatures and other personal information have been removed from a working copy or confirmed absent. Never alter the original silently.
- A second reviewer checks the labels against the visible drawing, resolves contradictions, and records a decision. The contributor cannot grant their own example trusted status through client JSON.
- The target fits the training task. A door symbol box can include a swing arc; a segmentation target may instead require the wall-opening footprint. A room must follow the appropriate boundary rather than an approximate rectangle around its name. Geometry validity alone does not establish target suitability.
- Complete coverage is certified before a dense mask is produced. An interface checkbox is an assertion to review, not proof that a sheet is fully labelled.

Withdrawn candidates must be excluded from future manifests and training jobs. Preserve only the minimum withdrawal/audit identity needed to prevent accidental reintroduction, according to the eventual retention policy. Track accepted candidates through frozen manifests and checkpoint lineage. Withdrawal cannot promise immediate removal of an example's influence from an already trained checkpoint; assess affected models and replace them through the release process when required.

## Split and provenance isolation

Use one group for a house and all its sheets, floors, photo/scan variants, revisions and corrections. Exact source hashes catch duplicates but do not identify a different photograph or redacted version of the same house. Require a stable house/source group identity and duplicate review; group aliases must not span training, validation and test.

Lock group assignments before model comparison. Corrections of a held-out house remain held out. New model versions or new contributor accounts do not make the same house a new training example. Keep independent evaluation sources separate from accepted training sources, and log every final test-set use. Candidate counts, contributed sheets and unique houses must be reported separately.

## Guyanese reconstruction benchmark

Public rendered-plan accuracy does not establish accuracy on Guyanese drawings. Start by validating the annotation workflow on 20–50 distinct, permissioned local houses, as the existing dataset roadmap proposes. Build a larger independently reviewed benchmark before a general accuracy claim. Report the sample size and uncertainty, and avoid calling several variants of one drawing several houses.

The benchmark should include these strata when drawings actually show them, with class counts and missing strata reported:

- Digital drawings, scanned drawings and phone photographs, including skew, shadows and readable versus unreadable text.
- Single-storey and multi-storey buildings, aligned floor sheets and inconsistent/missing floor information.
- Ground slabs and raised houses with open lower areas and drawn supporting columns.
- Concrete and timber drawings, varied wall thicknesses, diagonal runs and unusual footprints.
- Galleries/verandas, balconies, carports and internal/external stairs, including stair direction and level links.
- Varied door/window conventions, including sliding and louvre/jalousie symbols when verified examples exist.
- Metric and feet/inches dimensions, absent scales, and dimensions inconsistent with a stated scale.

These are coverage targets, not assumptions about an uploaded building. Do not invent structural members, roof heights, opening sizes or materials from a regional stereotype. Unknown information remains unknown or a visibly stated editable assumption.

## Model release decision

A release requires a frozen accepted-data manifest, matching checkpoint lineage and a reproducible evaluation report. Choose candidates on validation data and lock the decision before the final held-out test. Keep the previous model available for rollback.

Measure both detection and reconstruction:

- Wall, door, window and room precision/recall or object F1, pixel overlap, and the frequency of missing and extra objects per house.
- Geometric error against independently labelled geometry, including scale, wall endpoints and room areas. State the units and tolerances chosen for the product before evaluation.
- Door/window attachment to the correct wall, room adjacency, floor assignment and any supported stair/floor connections.
- Invalid model rate, import failure rate, and the amount of human correction needed. A schema-valid house can still be geometrically wrong.
- Results by drawing/house stratum and important classes, not just one average. Confidence must be evaluated before presenting it as calibrated accuracy.

Acceptance thresholds must be written before the comparison and tied to measured product needs. The candidate must demonstrate improvement in the targeted failure categories without an unacceptable regression in another important class or stratum. If the benchmark is too small to distinguish candidates, retain the current model and gather data. No evidence currently supports a claim of best-in-Guyana accuracy or fully automatic architectural reconstruction.

For any later conversion of corrected annotations to 3D, require a preview, validated scale and explicit user application. Preserve the existing house until the reviewed conversion succeeds; do not silently replace manual building edits. Test walls/openings/rooms, multi-floor identity and unsupported-object handling independently of model accuracy.

## Product sequencing

First deliver correction capture, permitted candidate intake, curator review, provenance/split checks and honest model comparison. Then improve training using accepted data and add supported detection classes where evidence warrants them. The planned homepage—floor-plan linework progressively forming a 3D house as the visitor scrolls—is deferred until the AI correction workflow is dependable. Its animation must respect reduced-motion preferences and cannot be presented as a demonstration of measured AI accuracy.
