# AI data rights: what we may train on

*This is an engineering policy, not legal advice. When a case is unclear, the plan stays out
of training until someone qualified has looked at it.*

## Three different questions

| | Question | Example |
|---|---|---|
| **Technically accessible** | Can we get the file? | A floor plan on a real-estate listing, a PDF in a search result, a plan in a Facebook group. |
| **Legally usable** | Do we have the right to copy it and train on it at all? | The owner of a drawing gave written permission to use it for training. |
| **Commercially usable** | May a model trained on it be used in a product we sell or ship? | Permission explicitly covers commercial use, or it is our own work. |

Accessible ≠ usable. Architectural drawings are protected works; the draughtsman or
architect usually holds copyright, and the building owner may not be able to grant training
rights on their own. A licence that allows research use (e.g. "NC", non-commercial) does
not allow training a model that ships in GuyanaHouse 3D.

## Rules enforced by the code

`ghai/schemas.py` (`ManifestEntry`, `Provenance`, `ExternalDataset`) refuses a manifest
that breaks these, and `tests/test_manifest.py` pins them:

1. Every plan has **provenance**: source, rights holder (initials/role only), permission
   status and where the evidence is kept, licence text, date acquired, original file name.
2. `commercialUseAllowed = true` only with **written** permission (`granted_written`) or our
   **own work**. Verbal permission never counts as commercial.
3. `trainingUseAllowed = true` only when permission was **granted** (not merely requested).
4. A plan can only be in `train` / `validation` / `test` when training is allowed **and**
   personal data has been reviewed (`redacted`, `none_found` or `not_applicable`).
5. `license`, `commercialUseAllowed` and `permissionVerified` on the entry must agree with
   the provenance record (no "headline says yes, detail says no").
6. Synthetic plans are marked `synthetic` with `not_needed_synthetic` permission, and their
   metrics are always reported as synthetic.
7. Ingest never assigns a split and never edits the original; `validate-manifest
   --check-files` detects a replaced or edited file by its SHA-256.
8. External datasets are listed in `datasets/manifests/external-datasets.json` with the
   licence as checked, the date and the source of that check. A dataset can only be used for
   `production_training` if its licence allows commercial use, and only then can it be
   `inProductionDataset`.
9. `train --commercial-only` trains only on commercially usable plans; the model's metadata
   records which manifest, source types and filter it was trained with.

## Personal data

Title blocks and stamps often carry names, addresses, phone numbers, lot numbers and
signatures. They add nothing to learning walls and doors.

- Do not transcribe them in annotations (the taxonomy forbids it).
- Redact them on a copy with `python -m ghai redact` before a plan gets a split. The
  original stays in `raw/` unchanged and never leaves the dataset folder.
- Record owners by initials or role, never contact details, in the manifest.
- Keep permission documents in a private folder outside the dataset and outside Git.

## Where data is kept

- Drawings, annotations of private drawings, predictions and models: `ai/datasets/` (git-
  ignored) or `GHAI_DATA`. Nothing large or private is committed.
- Committed: manifests (metadata + rights), the taxonomy, schemas, code, the synthetic
  report, and the hand-made test fixture (not a real building).

## External datasets

| Dataset | Licence (as checked 2026-09-29) | Allowed here |
|---|---|---|
| CubiCasa5K (5,000 Finnish floor plans, 80+ categories) | Creative Commons **non-commercial** — CC BY-NC-SA 4.0 on the Zenodo record; described as CC BY-NC 4.0 in project notes. The stricter reading applies until clarified. | Research, method study and baseline comparison on a separate copy in `datasets/external/`. **Not** in our manifests, **not** used to train a model that ships. |

Before using any other public dataset: record it in `external-datasets.json` with the
licence text you read, where you read it and the date, and what it allows. "It's on GitHub"
or "it's used in papers" is not a licence.

## Checklist before a plan is used for training

- [ ] Written permission on file; scope (training / commercial / redistribution) recorded
- [ ] Rights holder is the right person (drawing author or someone they authorised)
- [ ] Personal data redacted or confirmed absent on every sheet
- [ ] `validate-manifest --check-files` passes
- [ ] Split assigned by `ghai split` (not by hand)
- [ ] Annotation reviewed by a second person
