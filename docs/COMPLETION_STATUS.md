# Completion status — 2026-10-09

User target: a public web app with accounts and cloud saving, trained using public floor-plan data. There are no user-supplied Guyanese training plans and no existing hosting account. Paid resources have not been provisioned.

## Completed in this working session

- Inspected the existing model, public training dataset and six-plan evaluation set. Four of those six images are variants of one generated test plan; the set must not be described as six independent real houses.
- Implemented weight initialization for fine-tuning, inherited dataset licence/provenance, parent checkpoint hashes, configurable learning rate/CPU threads and training parameter validation.
- Pinned the existing serving model and added hash validation and explicit selection. Candidate training cannot replace it.
- Implemented optional Supabase accounts and cloud persistence, owner row-level policies, project validation, atomic revision checks and prepared-image transfer.
- Added synchronous, per-account browser backups, pending-save recovery across reloads and an explicit conflict-resolution path in Settings.
- Added bounded hosted AI inference and account requirements.
- Prepared standalone Docker/HTTPS deployment files and a script to package the selected model.
- Updated obsolete assistant/home copy and the project's current-status documentation.
- Updated Next.js to its patched 16.3.8 release and compatible dependency fixes. The production dependency audit reports zero vulnerabilities. The audit still reports dev-only lint dependency advisories without a compatible automatic fix.
- Added simpler object-area drawing/redrawing and moved annotation JSON into advanced controls.
- Added explicit training consent, private correction intake, withdrawal, owner-bound receipt history and database quotas. Cloud corrections are candidates; uploader labels never receive independent approval automatically.
- Added independent offline curation, frozen source/house splits, full-mask batch preparation, current-withdrawal checks and candidate training mixed with public replay. Sparse user rectangles never become dense training masks. See [AI_FEEDBACK_LEARNING.md](AI_FEEDBACK_LEARNING.md).
- Assigned implementation, architectural review and independent testing agents for the requested AI work. Captured the floor-plan-to-3D scroll homepage concept for the later design stage.

## Training and verification results

- Public ResPlan fine-tuning completed: `R20261009-103214-commercial_compatible-quick`, initialized from the existing checkpoint, 1,500 training plans and 298 validation plans. CPU training reached the 45-minute limit; the best checkpoint was epoch 2. The candidate's 296-example test split remains unused.
- The candidate improved public validation door AP50 from 0.7982 to 0.8730, but did not improve the small prepared-image diagnostic set's usable-house rate. Serving remains pinned to the original model. See [AI_MODEL_COMPARISON.md](AI_MODEL_COMPARISON.md) for the metrics and selection decision.
- Frontend tests, type checking, linting and production build passed; backend and AI tests passed. Detailed counts are recorded in the comparison report.
- Actual AI import, annotation correction, feedback export, local autosave/reload and source-image restoration passed browser checks.
- Accounts, cloud saving/reloading, cross-browser source-image restoration and account isolation passed browser checks through the actual Supabase SDK and application routes against a controlled local service. This does not test a live Supabase instance or its database policies.
- Feedback contribution and withdrawal passed controlled browser checks. Frontend: 550 tests passed. AI: 327 tests passed in the full suite (one skipped), followed by 39 updated batch/training checks, including synthetic candidate training. No real community batch has been trained and no candidate was promoted.

## Required before calling the project complete

- A Supabase project and a Python-capable public host, plus a public HTTPS origin.
- Live signup, confirmation, reset and two-account ownership tests against actual database policies.
- Cross-browser cloud project/source-image restoration and conflict verification against the live service.
- A successfully built and running deployment container; Docker is not installed in this workspace environment.
- A larger independently labelled real-drawing evaluation set. Existing public rendered-plan scores do not establish reliability on real Guyanese drawings.
- Dataset release-flag review, public release verification, operational backups and monitoring.

Not claimed complete: automatic OCR/scale inference, stair recognition in raster plans, arbitrary PDF/DXF/elevation/roof understanding, survey/regulatory checks, furniture/planting, payments or marketplace. Current annotation corrections are not house reconstruction edits and are not automatically approved training data.

Existing uncommitted work was preserved. No Git commit, external deployment, account registration or paid provisioning has been performed.
