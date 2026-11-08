# Stage 6B: isolated structural refinement

No training, production integration, checkpoint replacement or packaging is authorized here.
The completed run selected **sine blending + identity continuity** on validation: the
other blends did not improve wall IoU and the guarded continuity candidates applied
no changes. This is a negative refinement result, not a new production model.

Inputs are the sealed Stage 6A artifacts, Stage 5G prepared records, the unchanged
selected U-Net, and the already authorized local research-only CubiCasa5K copy.
No command downloads data. Full-source images and original annotations are read-only.
The 12 newly reserved official-test drawings must never be used to tune this run.

From the repository root, verify a completed run without modifying files:

```powershell
backend/.venv/Scripts/python.exe tools/stage6b_verify.py
```

The original execution order was:

```powershell
backend/.venv/Scripts/python.exe ai/tools/stage6b_start.py
backend/.venv/Scripts/python.exe ai/tools/stage6b_reserve.py
backend/.venv/Scripts/python.exe ai/tools/stage6b_run.py --phase validation
backend/.venv/Scripts/python.exe ai/tools/stage6b_freeze.py
backend/.venv/Scripts/python.exe ai/tools/stage6b_run.py --phase evaluation
backend/.venv/Scripts/python.exe ai/tools/stage6b_run_unseen.py
backend/.venv/Scripts/python.exe ai/tools/stage6b_diagnose.py
backend/.venv/Scripts/python.exe ai/tools/stage6b_analyze.py
backend/.venv/Scripts/python.exe ai/tools/stage6b_viewer.py
node tools/stage6b-frontend-geometry.mjs
node tools/stage6b-viewer-smoke.mjs
node tools/stage6b-performance-browser.mjs
node tools/stage6b-production-browser.mjs
```

The launchers resume complete records, preserve partial failures and stop on resource
or execution failures. They do not overwrite completed experiment directories. A new
experiment needs a new versioned workspace and separate approval; do not delete the
sealed run to repeat it. Pure continuity/blending unit tests use constructed arrays,
not model fitting. The regression test list and native compatibility results are in
the report. Do not run all legacy AI tests indiscriminately: some fit classifiers or
train neural networks, which is outside this stage's authorization.

The browser performance harness uses a disposable browser context and intercepts only
that context's research response. Existing installed service files and user profiles
are not modified. Research preview timings omit the full production review/correction
payload and are not a like-for-like speedup claim.

Review `docs/AI_STAGE6B_STRUCTURAL_REFINEMENT_REPORT.md` and its linked local offline
inspector before approving any next stage. No candidate is recommended for deployment.
