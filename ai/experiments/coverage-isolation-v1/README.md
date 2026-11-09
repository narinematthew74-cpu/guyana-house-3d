# Coverage / extraction isolation — research inputs

This is a bounded experiment, not a serving route, model release or training
pipeline. It compares the current crop (A), a whole-sheet single pass (B), and
bounded overlapping tiles (C), using the same five-class model and unchanged
production extractor/converter E0. B is needed because C also changes sampling,
resolution and context. The current source-to-3D trace contract is
`ghai.recognition-trace/1`; do not create a competing trace representation.

The committed `intake-template.json` deliberately has **zero cases**. This is
valid intake metadata and an explicitly **blocked evaluation**, not a hidden
24-plan benchmark. A target of 24 genuine diagnostic building families remains
unfilled until authorized drawings and reviewed labels are supplied. Generated
plans must use `kind: "synthetic-regression"`; they never establish genuine-plan
accuracy or count toward genuine-family coverage.

## Setup and scope

Use the repository's existing isolated Python environment. A reproducible
experiment setup is declared in `ai/requirements-experiments.txt` (core/CV
requirements plus Shapely). Installing it is a separate environment operation;
these input validators use only the standard library and existing benchmark hash
helpers. No code here installs packages, downloads data/models, selects a model,
trains, edits production projects or changes serving flags.

The eventual experiment CLI is `python -m ghai.realworld.coverage_isolation`.
Use that module's `--help` for its integrated mode/options. The input APIs below
are independently callable without neural dependencies:

```python
from ghai.realworld.coverage_isolation_data import load_protocol, load_manifest

protocol = load_protocol("experiments/coverage-isolation-v1/protocol.json")
intake = load_manifest("experiments/coverage-isolation-v1/intake-template.json",
                       private_root="/absolute/private/drawing-root")
assert intake["status"] == "blocked"  # empty is honest, never an accuracy pass
```

## Protocol contract

`protocol.json` is `ghai.coverage-isolation-protocol/1`. Its exact fields define
A/B/C, the channel order `background, wall, door, window, room`, E0, network input
size, adaptation, resize limit, tile side/overlap and resource limits. All three
flags are explicit: `researchOnly: true`, `trainingAllowed: false`, and
`productionChangesAllowed: false`. Unknown fields are rejected.

The checked-in limits are at most **12,000,000 source/prepared pixels and 196
tiles**, matching cache/runner limits. Smaller explicit budgets are allowed.
Tile overlap must be smaller than its side. A resource failure must be recorded;
it must not crop the drawing, skip tiles or call a partial image complete.
Changing a protocol changes its canonical hash and defines another experiment.

No checkpoint path or implicit active-model lookup is stored here. Live
inference requires an explicitly supplied, verified checkpoint through the
runner. Oracle and cache modes must retain their true provenance and must not
present a constructed mask as neural output.

## Cohort and case contract

`cohort-manifest.schema.json` documents the structural schema. The Python
validator additionally checks cross-case identities, safe paths, bytes/hashes,
permissions and ready/blocked status. JSON duplicate keys, unknown fields and
nonfinite values are rejected. A manifest contains exactly:

| Field | Meaning |
|---|---|
| `schema` | `ghai.coverage-isolation-cohort/1` |
| `cohortId` | Stable ASCII experiment/intake identifier |
| `researchOnly` / `trainingAllowed` | Must remain true / false |
| `cases` | Explicit records, possibly empty; no fabricated examples |

Each case contains:

| Field | Contract |
|---|---|
| `caseId`, `familyId`, `sourceGroup` | Stable case, building/design family, and source/drafter group. A case ID is a safe ASCII identifier. |
| `split` | `development`, `validation`, `final`, `training` (prior-exposure record), or `excluded`. Final cases must explicitly have `priorExposure: "unseen"`. |
| `kind` | `genuine` or `synthetic-regression`, independent of the chosen split. |
| `source` | Required `{path, sha256}` with normalized relative POSIX private path and lowercase SHA-256. |
| `annotation`, `oracle`, `cache` | Explicit `{path, sha256}` or null. These are separate immutable artifact identities. |
| `permissions` | Evaluation, annotation, training and redistribution each explicitly `granted`, `denied` or `unknown`. A grant for one purpose never grants another. |
| `labelEligibility` | All four keys `room`, `wall`, `door`, `window` explicitly `complete` or `unknown`. Unknown is unscorable, not absent. Complete requires an annotation asset. |
| `scale` | `{metresPerPixel, coordinateFrame, basis, evidence}` as described below. |
| `sheetId`, `floorId`, `viewId` | Explicit sheet/floor/view identities; do not infer floor equivalence from equal page sizes. |
| `tags` | Distinct capture, region, geometry and complexity tags, as a bounded string list. |
| `priorExposure` | `unseen`, `development`, `training` or `unknown`. This is a declared record, not automatic proof of independence. |

Use existing **`ghx.annotation/1` / `SheetAnnotation` JSON** as the reference
annotation artifact. Its objects and geometry are in the EXIF-oriented source
image's pixels. The replay/metric adapter must validate annotation contents and
map reference geometry using the runner's actual `sourceToPrepared` transform;
the intake validator authenticates asset identity, not architectural correctness
of its contents. No native holes/curves or unknown class is silently fabricated.

Scale is independently confirmed for **`prepared-sheet-pixels`**. Known scale
requires positive finite `metresPerPixel`, `basis: "confirmed"`, and nonempty
anchor evidence. Unknown scale requires null `metresPerPixel` and evidence plus
`basis: "unknown"`. Do not move one global scale through a perspective transform
or treat missing dimensions as a nominal 15 m building. Without confirmed scale,
metric reconstruction may be blocked while pixel evidence remains inspectable.

Evaluation must be granted before source/cache bytes are opened. Supplied
annotation/oracle evidence also requires annotation permission. Excluded cases
remain visible and their bytes are not opened. Training and redistribution
statuses are recorded but neither operation is performed by this experiment.

## Validation, leakage and immutability

`validate_protocol(data)` and `load_protocol(path)` return validated protocol
copies. `validate_manifest(data, private_root, verify_files=True,
required_assets=("source",))` and `load_manifest(path, private_root, ...)` return:

- `status: "ready" | "blocked"`, explicit problems and canonical manifest hash;
- validated case records and per-case status, resolved asset paths/hashes and
  verification flags, exclusions and unscorable classes;
- declared/ready/blocked/excluded case counts, genuine/synthetic counts and
  genuine-family counts. Synthetic fixtures cannot inflate genuine counts.

Malformed metadata, changed file hashes or split leakage raise `ManifestError`.
Absent assets, unavailable private root, disabled file verification or missing
permissions produce blocked intake. Request `required_assets=("source",
"annotation")` or another explicit role list when a mode needs more evidence.
Mixed intake retains every blocked case; it does not silently omit them and
declare the cohort complete. `verify_files=False` is metadata-only and cannot
authorize processing.

Different splits cannot share a family, source/drafter group or declared source,
annotation, oracle or cache hash. Relabelling IDs cannot bypass exact hash
checks. Identical source bytes cannot be counted as different families even
inside one split. Excluded records remain exclusions rather than scored cases.
All recaptures, floors and original/updated plans of one building stay together.
Unknown family relations and near-duplicates still require intake review; this
validator does not certify their absence.

Paths cannot contain traversal, absolute/drive paths, backslashes or ambiguous
normalization; resolved symlinks must remain inside the private root. Regular
assets are bounded to 512 MiB and checked against their declared SHA-256.
Verification authenticates a snapshot: processing must consume verified bytes
or recheck hashes, not assume mutable files remain unchanged afterward.

`reservation_manifest(data)` and `write_reservations(path, data)` produce the
existing **`ghx.benchmark-manifest/1`** exclusion format without opening sealed
pixels. `write_reservations` uses exclusive create and never overwrites an
existing reservation. Genuine rows enter `examples`; constructed cases enter
`syntheticDiagnostics`. The namespace is `dataset: "coverage-isolation-v1"`,
`sourceGroup: familyId`, with provider group recorded separately. Future training
collectors must map that namespace consistently. Existing exclusion logic blocks
exact source bytes across relabelled datasets and known family IDs in that
namespace; unrecorded near-duplicates are not certified absent. No optimizer or
training collector is run here.

Do not send these cohorts through the ResPlan-specific `freeze()`/`verify()`
helpers. Do not put the cohort schema or protocol among
`ai/benchmarks/manifests/*.json`, whose reader expects every file to use the
benchmark exclusion schema. Only a compatible reservation belongs there.
Private drawings, reference labels, caches and generated run outputs stay
outside committed source.

## Tests and interpretation

From the repository root with the existing test environment:

```text
python -m pytest ai/tests/test_coverage_isolation_data.py -q
```

The tests construct independent temporary bytes and identities to exercise hash
tampering, path/symlink escape, source/family relabelling, permission separation,
unknown truth/scale, protocol caps, honest empty/missing intake, final exposure
and immutable compatible reservations. They do not execute neural inference,
train, download a drawing, or measure architectural recognition accuracy.
