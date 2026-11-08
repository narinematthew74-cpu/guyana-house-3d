# Corrections and learning intake

Users can select a detection, choose its class/type and save a correction. For a missed object, choose **Add object**, drag a rectangle over it, choose its class and save. Existing object areas can be redrawn; JSON geometry and attributes are under **Advanced annotation details**. Original AI predictions remain unchanged as evidence. The reviewed drawing remembers the correction immediately; the 3D house is not rebuilt from these corrections yet.

## Optional contribution

In the editor's **AI feedback and training examples** panel, signed-in users can contribute prepared drawings and correction history. Training permission, drawing rights and removal of personal information must all be confirmed. The project is saved before contribution. Failed uploads preserve project feedback; retries use the same contribution ID for unchanged evidence.

The authenticated server stores the contribution under its owner's account with pending review status, receipt time, original model/source provenance and separate prepared-image SHA256 hashes. Database quotas bound each owner to 50 retained receipts and 64 MiB of active contribution JSON. A contribution is not independently verified ground truth. Users can withdraw it from future training review. Withdrawal removes contributed image bytes while retaining the receipt and correction audit; it does not remove the user's saved project or undo training in a model already released.

Apply both [deploy/supabase.sql](../deploy/supabase.sql) and [deploy/feedback.sql](../deploy/feedback.sql) before enabling cloud contributions. Owner RLS protects records; the application uses publishable credentials. No live Supabase instance is configured in this workspace, so database policies still need live verification.

## Offline review gate

A trusted database operator exports current `ai_feedback_submissions` rows, including current withdrawn records, as a JSON array. Keep this export private. Never use an old export to bypass a later withdrawal. Curator decisions live in a separate file and must bind an independent reviewer to the exact contribution payload hash and sheet identity.

From the repository root:

```powershell
& backend/.venv/Scripts/python.exe ai/tools/feedback_queue.py private-data/feedback/intakes.json --decisions private-data/feedback/decisions.json --ledger private-data/feedback/splits.json --report private-data/feedback/queue.json
```

The gate checks consent, authenticated provenance, PNG decoding/checksums, complete-sheet review, target geometry, latest corrections, class support and frozen house/source splits. Different crops, accounts and drawing variants of one house must remain in one split. Benchmark groups are test-only. Keep the ledger between runs and back it up; deleting it defeats split history.

Outputs are **candidate queue metadata**, with `trainingReady: false`. This tool produces no masks and never changes model weights. Curator decisions must include `ownerId`, `intakeId`, sheet identity (`documentId`, `sourceHash`, `modelVersion`, `pipelineVersion`), `payloadHash`, the queue's `reviewChecksum`, independent `reviewer`, `outcome`, `completeSheetReviewed`, `segmentationGeometryChecked`, `commercialRightsChecked`, verified `houseGroup`, `split` and `benchmark`.

## From approved drawings to a candidate model

Independently annotate a complete pixel mask for each approved drawing: 0 background, 1 wall, 2 door, 3 window, 4 room. The mask must match the prepared drawing dimensions. A sparse rectangle around one corrected door is not a complete training mask. The private mask manifest binds each file and SHA256 to the exact curator-reviewed sheet and prepared-image checksum. Every reviewed event on a sheet must be eligible; uncertain, unsupported and false-positive-only annotations currently block that sheet from this strict batch path.

```powershell
& backend/.venv/Scripts/python.exe ai/tools/prepare_feedback_batch.py --intakes private-data/feedback/intakes.json --decisions private-data/feedback/decisions.json --ledger private-data/feedback/splits.json --masks private-data/feedback/masks.json --output private-data/feedback/batch-001
```

Batch preparation verifies permissions, full-sheet review, image/mask classes and checksums, and train-only split assignment. Image and mask are letterboxed together to 512 pixels. Output is an immutable, private batch with a checksum and source/curator bindings. Keep the split ledger between batches. Re-export the current database state, including withdrawals and newer submissions, before training; an old cached export cannot establish current consent.

From `ai/`, fine-tune a candidate while replaying the public training drawings:

```powershell
& ../backend/.venv/Scripts/python.exe -m ghai train --dataset commercial_compatible --only resplan --preset quick --size 512 --initialize-from runs/R20261003-124349-commercial_compatible-quick/model.pt --lr 0.0003 --threads 4 --feedback-batch ../private-data/feedback/batch-001 --feedback-intakes ../private-data/feedback/intakes.json
```

Training rechecks batch/image/mask checksums, current consent and curator bindings. Input resolution must be at least 512 to preserve the checked targets; this costs more CPU time and memory than the default quick preset. It rejects layout near-duplicates of held-out public validation/test houses using precomputed fingerprints, without reading held-out test pixels. Public validation remains separate from community training; original model/dataset lineage and batch checksums are recorded. Community-trained models carry release-review flags and do not automatically replace the selected checkpoint.

Current segmentation classes are wall, door, window and room. Room and door subtype metadata is retained for future semantic classifiers; the current segmentation model does not learn bedroom/bathroom or hinged/sliding subtype predictions. Other review classes are retained with exclusion reasons for future detectors; selecting stair or roof does not teach the current model to recognize them. Uncertain feedback and false positives require additional annotation before becoming pixel training targets.

Candidate models must be evaluated against the pinned baseline and a frozen independent real-plan benchmark before deliberate promotion. See [AI_LEARNING_RELEASE_GATES.md](AI_LEARNING_RELEASE_GATES.md). There is no unattended retraining or automatic promotion service in this version. No real community training batch exists yet; synthetic smoke tests verify the path, not Guyanese drawing accuracy.

## Design direction

The requested homepage concept is preserved for the next design stage: a floor-plan background progressively becomes a 3D house as the user scrolls, with animated transitions. AI intake and quality review take priority before that redesign. The user will supply the visual references and assets for it.
