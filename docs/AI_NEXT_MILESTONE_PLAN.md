# GuyanaHouse 3D — next milestone: isolate recognition failures

Prepared from upstream snapshot `d3c76ec3eaa0b300c2876d354881b3167ab538a6`, the code audit and current AI development plan. This plans the milestone **after** the current room-loss diagnostics and correction-preservation work. It is a proposed engineering specification, not a new accuracy result, training authorization or production deployment.

## Outcome

Deliver one reproducible, research-only experiment harness that identifies whether an unfamiliar drawing loses rooms because of **input coverage/sampling, neural prediction, extraction, scale or conversion**. Pair it with a permissioned diagnostic-data specification. Keep the selected model and production import behavior unchanged.

The first release of this harness can be useful without weights: run oracle masks and independently constructed regression plans through the actual extractor and reconstruction engine. These fixtures test specific contracts. They must never count as genuine-plan coverage, independent real-world accuracy or training examples.

## Entry conditions

- The current diagnostics expose processed bounds, prepared/source coordinate transforms and per-stage candidate dispositions. The correction fixes preserve project identity and manual geometry. Independent adversarial tests pass, and unresolved failures remain in the report.
- Use the current `ghai.recognition-trace/1` contract in `ai/ghai/recognition_trace.py` and `frontend/src/lib/aiReview.ts`, with the shared golden fixture in `ai/tests/fixtures/recognition-trace.v1.json`. The experiment must not introduce a competing production trace schema.
- Reconcile the local reviewed branch with GitHub and open a reviewable PR. Missing remote synchronization must be reported separately from local test success. No merge or experimental model promotion is included.

## Work packages and ownership

| Order | Owner | Deliverable and likely files | Completion evidence |
|---|---|---|---|
| 1 | Evaluation/data agent | New isolated protocol and manifest schema under `ai/experiments/coverage-isolation-v1/`: `README.md`, `protocol.json`, `cohort-manifest.schema.json`, and an empty intake template | Schema accepts explicit rights/unknown labels and rejects missing family IDs, mismatched hashes and conflicting split membership |
| 2 | Recognition agent | New `ai/ghai/realworld/coverage_isolation.py` experiment runner. Reuse `nn.infer.small_probs` / `probs_from_small`, the transform/coverage primitives from `realworld/stage6a_coverage.py`, and current diagnostics | A supplied prediction callback can run without PyTorch; every source pixel processed by a full-source arm is accounted for, and limits cause explicit failure rather than partial output |
| 3 | Geometry agent | New `ai/ghai/realworld/coverage_isolation_replay.py` downstream adapter invoking the unchanged `nn.extract.extract`, `normalize.normalize` and `to_house.to_house` | Identical cached probabilities, grayscale, scale and extractor configuration give identical canonical geometry; no Stage 6A wall repair or opening re-placement is silently enabled |
| 4 | Evaluation agent | New paired-result aggregator, `coverage_isolation_metrics.py`, reusing `benchmark.metrics.match_instances`, `boundary_metrics` and existing room merge/split definitions | Per-drawing tables, eligible denominators, null/unavailable metrics, failures and regressions survive aggregation |
| 5 | Independent review agent | New tests in `ai/tests/test_coverage_isolation.py` plus generated, clearly marked regression fixtures; review runner outputs and selected overlays | Tests detect a deliberately uncovered tile, wrong transform, duplicate room, missing reference class, inconsistent cache and silent failed conversion |
| 6 | Engineering lead | Integrate one CLI entry in `ai/ghai/realworld/coverage_isolation.py` (`python -m ghai.realworld.coverage_isolation …`), finalize protocol/evidence bundle and PR | One documented command verifies inputs and produces a complete reproducible report; no UI/serving flag is enabled |

The filenames above are proposed additions, not claims they already exist. Avoid editing `nn/infer.run` or the production upload route for this milestone. If a reusable function must be extracted, prove unchanged production output separately.

## Controlled experiment design

Use the same checkpoint, channel ordering, confirmed scale anchors and deterministic downstream engine in all paired runs. Record every preprocessing difference instead of calling a combined pipeline change a coverage improvement.

| Arm | Input policy | Extraction/conversion | Question answered |
|---|---|---|---|
| A | Exact current production preparation, crop and network sampling | E0: unchanged production path | What does the current application do? |
| B | Whole prepared sheet, one network pass at the same input size | E0 | What changes when cropped-away content is retained at global resolution? |
| C | Whole prepared sheet, overlapping bounded tiles | E0 | What additional effect comes from detailed sampling, context and blending? |
| D, only after a measured failure | Reuse a frozen A/B/C probability cache | E1: exactly one justified extraction or conversion change | Does that one downstream change help without changing the model input? |
| Oracle controls | Independently labelled five-class masks, plus exact semantic instances where available | E0 and later E1 | What can the downstream representation recover even with correct class evidence? |

Full-source tiling changes sampling/context as well as coverage. **B is necessary** to avoid attributing all of C's differences to cropping. Shared rectification/deskew and grayscale preparation must be recorded; a crop-dependent adaptation that cannot be held constant is a declared factor, not an ignored confound. An oracle five-class mask can itself be insufficient to distinguish adjacent open-plan spaces: record representation insufficiency instead of inventing a separating wall.

Do not invoke `stage6a_reconstruction.reconstruct(experimental=True)` as E0: it changes wall handling, removes/reassigns openings and reads other research calibration. Do not invoke its `annotation()` to obtain model provenance: it reads the absent active-model file. Pass provenance explicitly from the verified experiment input.

## Interfaces and records

The runner should accept a verified manifest, protocol and either an explicit checkpoint directory/hash or a cache/oracle input. A missing selected model is a clear blocked inference result; it must never cause automatic selection, download or training.

Each experiment case needs:

- `caseId`, `familyId`, source/drafter group, original/updated/capture relationships, region/drawing tags and prior exposure;
- source and annotation SHA-256 hashes, private relative paths, verified uses for evaluation/annotation/training/redistribution separately, and label eligibility by class;
- sheet/floor/view identities, independently supplied dimensions or unknown scale, and documented original-to-prepared-to-network transforms;
- code/protocol/checkpoint hashes, exact preprocessing/extraction parameters, cache dtype and shapes, explicit coverage mask and random seed when applicable;
- annotation candidates, normalized identities, final geometry, current loss trace, conversion errors, time and peak-memory measurements.

Reuse immutable hashing and exclusion logic from `benchmark/manifest.py`, but do not route new own-plan intake through its ResPlan-specific `freeze()`/`verify()` functions. New manifests belong in the isolated experiment directory; before any future training, write compatible metadata-only reservations through the existing `ghx.benchmark-manifest/1` exclusion contract and test that family/hash relabelling cannot bypass it. Never place incompatible JSON schemas in `ai/benchmarks/manifests`, whose loader currently scans every JSON file for that schema.

Cache full-source probabilities and coverage explicitly, with validated finite arrays and `allow_pickle=False`. Existing `.replay.npz` saves `p_small` as float16, so compare like-for-like replay precision and record it; do not claim byte identity with an earlier float32 live prediction. Canonical geometry comparison may exclude only documented volatile fields (for example timestamps/output paths), not failed entities or warnings.

## Data and measurable gates

Start with **24 independent permissioned diagnostic families**, targeting six each: clean digital residential; Guyanese/Caribbean plans with open/exterior spaces; scans/dimension-heavy drawings; commercial/multi-floor/complex challenge cases. Tag overlapping properties. Record unavailable buckets and narrow claims rather than filling them with generated plans. Group every revision, floor and recapture of one design together. The planned showcase house is exposed development evidence, not a blind final test.

Label wall boundaries/junctions, room instances and open transitions, door/window apertures and supporting walls, adjacency versus traversability, and explicit scale anchors. Have another reviewer adjudicate ambiguous labels. Keep this pilot for diagnosis; reserve separate family/source-disjoint final data before selecting a candidate. The required final sample size should follow pilot variability and intended claims, not a convenient 24-plan total.

**Harness acceptance:** all declared input identities and transforms verified; no silently unprocessed full-source pixels; all cases retained including failures; no unsupported class treated as absent truth; deterministic cached downstream replay; valid ownership/geometry and save/reopen contracts; unchanged production model/default behavior. Missing weights or drawings means infrastructure complete and inference blocked, not a passing accuracy evaluation.

**Candidate acceptance:** freeze one set of thresholds after the diagnostic pilot and before final data. The preceding workstream drafts contain alternative numerical goals; they are not simultaneous agreed gates. Require paired reduction of missing/merged/false-room errors with retained room recall, wall/junction quality, opening precision/recall/support and scale fidelity. Report per-family regressions and uncertainty, not only averages. A geometry-valid house or higher room count is insufficient. Do not promise universal 100% interpretation.

## Available work and blockers

| Can complete now | Requires additional authorized assets/environment |
|---|---|
| Protocol, manifest validation, fixture generator, supplied-callback runner, oracle/cached replay contracts, metric tests, honest empty/partial-data reporting and PR preparation | Existing checkpoint/run metadata with hash and compatible inference dependencies; genuine permissioned drawings and reviewed annotations; actual cached predictions if replaying historical inference; Windows build/runtime for packaged validation |
| Synthetic adversarial tests of missing-room filters, coverage transforms, nested openings and corrections | Real-world recognition gains, reliable Guyanese/general-domain claims, complete-house dimensions/3D fidelity or human correction-time claims |

No new package installation is part of this plan. The existing isolated test environment can run non-neural geometry checks; a reproducible dependency setup must explicitly include Shapely (currently absent from core/CV requirements). Do not create a fake `active-model.json`, substitute unrelated weights, rerun restricted historical datasets without authorization or start training to bypass a missing-asset failure.

## Decision at the end

Produce one evidence-backed choice: **coverage is the limiting factor**, **downstream extraction/conversion is the limiting factor**, **the five-class evidence is insufficient**, or **more than one factor remains unresolved**. Implement the smallest supported change in a separate reviewed PR. Boundary/instance learning is the following proposal only when the oracle and real-data results justify it and training is separately approved.
