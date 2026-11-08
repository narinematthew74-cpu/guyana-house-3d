# Stage 5D recognition redesign preparation

This directory contains a **non-executable proposal**. Stage 5D authorizes neither
training nor detector dependencies/weights or deployment. No optimizer is constructed
by these tools. The selected model and current preprocessing remain unchanged.

Use the existing development venv from the repository root:

```powershell
& backend/.venv/Scripts/python.exe ai/tools/stage5d.py audit --output .verification/stage5d/evaluation-audit-NEW
& backend/.venv/Scripts/python.exe ai/tools/stage5d.py export --output .verification/stage5d/objects-NEW
```

Both commands refuse existing output versions and destinations outside the Stage 5D
verification tree. The export rehashes original images/SVGs and checks converted
annotations against native SVG parsing before producing derived COCO and native JSONL.
Expect minutes on this CPU, longer during competing work. Original drawings stay in
their existing research-only source directory; exports reference them without copying
or changing them. All official partitions remain intact. Complete classes, reservations
and duplicate-family exclusions are additional eligibility filters, not new splits.

The completed reports use `objects-v1`, `inspection-v2`, `profile-v1` and
`annotation-review-v1`. Viewer/annotation scripts intentionally create fresh versions;
do not overwrite completed evidence. To use a newly exported version, update a copied
inspection configuration/tool under a fresh version and verify its input hashes.

`ghai.realworld.stage5d_contracts` contains experimental coordinate, coverage and wall
association proposals only. It does not mutate `SheetAnnotation`, change corrections,
or add predictions to production. The existing runtime builder excludes `realworld`.

COCO masks represent source aperture polygons. They do not label a full swing arc,
hinge, occlusion, correct supporting wall, staircase direction or physical scale.
Native records retain all original category metadata and multipart source coordinates.
Classes with unavailable references are withheld, never treated as verified negatives.
Hole-bearing examples are withheld from polygon-only COCO rather than filling holes.

The tiling contract guarantees image coverage, not correct partial-target training.
Before training, implement and test ignored loss regions or skip an entire affected tile;
copying only one target into one overlap tile would create false background elsewhere.
The proposed detector adapter, loss policy, ONNX export and Windows inference require
separate implementation and approval. No advertised COCO detector score establishes
architectural-symbol recognition.
