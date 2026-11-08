# Stage 5A offline architectural reasoning

These modules are isolated from desktop/browser imports, production inference, model discovery and training. No model, crop policy or user project is changed. Do not place staged examples in production prepared-data folders.

From the repository root, use the existing local Python environment:

```powershell
& backend/.venv/Scripts/python.exe ai/tools/stage5a.py ingest --raw C:/permissioned/source --receipt C:/permissioned/receipt.json --output .verification/stage5a/intake/source-v1
& backend/.venv/Scripts/python.exe ai/tools/stage5a.py inspect --house C:/review/house.json --output .verification/stage5a/inspection-v1.json
& backend/.venv/Scripts/python.exe ai/tools/stage5a_benchmark.py --output .verification/stage5a/geometry-new-version
& backend/.venv/Scripts/python.exe ai/tools/stage5a_production_smoke.py --output .verification/stage5a/production-new-version
```

Use a **new output directory/version** for every invocation. The benchmark needs the retained Stage 4B full evaluation artifacts and local frozen development sources. It reads no sealed final-test pixels and runs no optimizer. The production smoke runs the currently pinned model with its unchanged adaptive preprocessing on four previously used development sources; it does not deploy experimental geometry.

`intake-receipt.template.json` is deliberately incomplete and fails permission checks until a reviewer supplies actual source/version rights evidence, its hash, canonical splits, explicit label mappings and globally reconciled building families. `--references .../manifest.json ...` enables cross-source integrity, exact/rotated perceptual duplicate and global building-family checks against other staged versions. All referenced versions must remain available. No automatic independence certification or training authorization follows ingestion. Legacy manifests without global family metadata still need a manual family audit.

CubiCasa supports the existing strict polygon SVG adapter with viewBox/affine transforms and canonical split files. FloorPlanCAD supports only reviewed **pixel COCO exports**, not arbitrary native CAD SVG curves. Unsupported native paths/RLE fail for reviewed conversion. Symbol boxes must not be interpreted as filled-wall truth. Per-class coverage and representation determine provisional metric eligibility; unknown/partial labels are not absent-object negatives.

The pure Python `propose` function takes an immutable HouseModel, optional original grayscale drawing with its exact image-to-house transform, and optional source-detection opening anchors from existing reconstruction bindings. It emits pending structured proposals and warnings, never fabricated features or confidence percentages. `preview` requires explicit proposal IDs, review identity and timestamp; it checks the base hash, object preconditions, stable IDs and geometry relationships. It returns a new in-memory preview plus an audit record. There is intentionally **no command to write previews into production projects**. The existing Stage 3 editor/history remains authoritative.

The benchmark simulates safe selections to measure effects; `automated-benchmark-not-human-approval` is not user approval or reviewed training data. Original predictions, original houses, pending proposals, simulated previews and logs are retained separately. The offline gallery shows real HouseModel geometry, recognition errors and magenta proposal locations. Actual user correction time and compatible independent footprint/association truth remain unavailable.

Recovery: retain `docs/benchmarks/stage5a-v1/verification.json` and its referenced pre/post source checkpoints and experiment evidence archive. Production rollback is unnecessary because no production file is modified. Discarding a preview means using its retained original HouseModel. Never copy a preview or an experimental checkpoint over the active model or a saved project automatically.
