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

`ghai/schemas.py` (`Source`, `HousePlan`, `ExternalDataset`), the registry checks
(`python -m ghai verify`) and intake refuse data that breaks these; `tests/test_registry.py`,
`tests/test_intake.py` and `tests/test_splits.py` pin them.

1. Every house records its **rights explicitly**: source, rights holder (initials/role only),
   permission status and where the evidence is kept, licence text, training / commercial /
   redistribution use, acquisition date, original file names. Intake refuses a form that leaves
   any of them out — **permission is never inferred**, not even from the source.
2. A house's rights may not exceed its source's agreement (`SRC-…`): a house can't be
   commercially usable if the provider's agreement isn't.
3. `commercialUseAllowed = true` only with **written** permission (`granted_written`) or our
   **own work**. Verbal permission never counts as commercial.
4. `trainingUseAllowed = true` only when permission was **granted** (not merely requested).
5. A house can only be in `train` / `validation` / `test` when training is allowed, personal
   data has been reviewed on **every** document (`redacted`, `none_found`, `not_applicable`) and
   intake passed.
6. `permissionVerified` must match the permission status (written, own work or synthetic only).
7. Synthetic houses have `SYN-` ids, live in a separate registry, and their metrics are always
   reported as synthetic.
8. Intake never assigns a split and never edits an original: files are copied byte-for-byte
   (read-only), and `verify --check-files` detects a replaced or edited file by its SHA-256.
9. External datasets are listed in `datasets/registry/external-datasets.json` with the licence
   as checked, the date and the source of that check. A dataset can only be used for
   `production_training` if its licence allows commercial use, and only then can it be
   `inProductionDataset`.
10. `build-manifest --commercial-only` keeps only commercially usable houses; every model's
    metadata records the manifest id and checksum it was trained on.

## Personal data

Title blocks and stamps often carry names, addresses, phone numbers, lot numbers and
signatures. They add nothing to learning walls and doors.

- Do not transcribe them in annotations (the taxonomy forbids it).
- Redact them on a copy with `python -m ghai redact` before a house gets a split (working
  images are only made from the redacted copy). The original stays in `houses/<id>/source/`
  unchanged and never leaves the dataset folder.
- Record owners by initials or role, never contact details, in the registry.
- Keep permission documents in a private folder outside the dataset and outside Git.

## Where data is kept

- Drawings, annotations of private drawings, predictions and models: `ai/datasets/` (git-
  ignored) or `GHAI_DATA`. Nothing large or private is committed.
- Committed: the registry (metadata + rights + statuses + splits + manifests — no drawings),
  the taxonomy, schemas, code, the synthetic reports, and the hand-made test fixture (not a
  real building).

## External datasets

| Dataset | Licence (as checked 2026-09-29) | Allowed here |
|---|---|---|
| CubiCasa5K (5,000 Finnish floor plans, 80+ categories) | Creative Commons **non-commercial** — CC BY-NC-SA 4.0 on the Zenodo record; described as CC BY-NC 4.0 in project notes. The stricter reading applies until clarified. | Research, method study and baseline comparison on a separate copy in `datasets/external/`. **Not** registered as houses, **not** in our manifests, **not** used to train a model that ships. |

Before using any other public dataset: record it in `external-datasets.json` with the
licence text you read, where you read it and the date, and what it allows. "It's on GitHub"
or "it's used in papers" is not a licence.

## Checklist before a plan is used for training

- [ ] Written permission on file; scope (training / commercial / redistribution) recorded
- [ ] Rights holder is the right person (drawing author or someone they authorised)
- [ ] Personal data redacted or confirmed absent on every sheet
- [ ] `python -m ghai verify --check-files` passes
- [ ] Split assigned by `ghai split` (not by hand)
- [ ] Annotation reviewed by a second person
