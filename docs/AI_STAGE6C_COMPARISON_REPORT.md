# Stage 6C — Safe reconstruction comparison

Status: private development implementation and native acceptance complete. No model training, promotion, release packaging or deployment is part of this stage.

## Implementation and isolation

`Start Research Desktop.cmd` builds the existing native application in debug mode and explicitly enables the comparison. It uses a separate `%LOCALAPPDATA%\GuyanaHouse3D-Research` profile. Open AI floor-plan import, choose one image, then select the experimental comparison. Confirm the **full image width including margins** in metres. This is a preview scale, not the normal import's building width and not a change to project settings.

The new modal displays the same original image with selectable wall, room, door and window overlays and paired existing Three.js house renderers. Both views share an original-image coordinate system, scale and camera pose; camera movement synchronizes on pointer release. Production-only, experimental-only and paired views reuse the completed response. Closing the modal returns to the existing import with its original file and state preserved. Closing and reopening comparison starts a new session; preview results are not saved in projects.

Neither preview has an Apply action or project mutation callback. Existing corrections remain in the project and its undo/redo history; they are not incorporated into these fresh recognition previews. Geometry checks are exposed for inspection, never used to select a winner. There are no ground-truth scores for uploaded drawings. Roofs are hidden and assumed heights are disclosed.

Optional feedback requires a separate consent checkbox and downloads a JSON file to the user's chosen location. It contains a note, preference, scale, timestamp and source/model hashes, but no source image or project. It is marked research-only and not approved for training. Nothing is uploaded or inserted into a dataset.

## Preserved experiment and compatibility

Stage 6A full-coverage reconstruction C with sine blending, 1024-pixel tiles and 256-pixel overlap is reused unchanged. Stage 6B concluded that its refinement variants offered no improvement over this preserved implementation. Stage 6B was reviewed and its prior seal verified; its experiments were not repeated.

`ai/experiments/stage6c/assets.json` pins the existing inference, extraction, experimental reconstruction and calibration dependencies. The selected production model must match SHA-256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`; missing or changed assets refuse comparison. No detector checkpoint or CubiCasa dataset is loaded. Research provenance restrictions remain in force; no commercial rights are inferred from a successful preview.

The authenticated `/api/research-comparison` endpoint requires all of: development mode, desktop mode, both explicit research flags, a valid native session, and the native origin. Production imports continue through the existing endpoint. The experimental worker runs in a separate process and temporary directory. The original source bytes are hashed, never rewritten. A display copy of production geometry is transformed back into original-image coordinates, including wall thickness and opening offsets/widths. Production inference and preprocessing are unchanged.

Only uniform scale/rotation/translation transforms are accepted. Perspective, nonuniform and reflected transforms are rejected rather than displayed at a misleading scale. EXIF-rotated images require an independently prepared copy. Inputs are limited to one flat floor plan, 12 million pixels and the existing 15 MiB upload limit. The request has a four-minute deadline, worker resource checks, and cancellation cleanup. No partial result is accepted after a resource failure.

The research launcher uses the existing source development runtime and an isolated `.next-research` cache. The packaged application remains unchanged. Release preparation explicitly disables both research flags; production-mode requests are refused even if flags are accidentally set. Existing runtime packaging excludes experimental Python modules. No public distributable was created.

To disable comparison, close the research application and use the normal desktop launcher. The explicit launcher uses `setlocal`, so its opt-in environment does not persist in the shell. Both research flags default off; research data and settings stay in the separate profile. No installation or system Python change is required. The existing development venv, Node, Rust/Cargo and Windows C++ tools must already be available. The launcher compiles a private debug executable with locked, offline Cargo dependencies; it does not invoke release packaging.

## Verification and measurements

Evidence is retained under `.verification/stage6c/`. A source checkpoint and protected asset inventory were created before changes.

- Initial real worker acceptance: RP-003, 2500 × 2260 pixels, confirmed full-image width 15 m. Complete coverage, both outputs passed Python geometry validation.
- Worker measured 29.77 seconds: production path 20.31 seconds and experimental model loading 0.28 seconds. Peak process memory was 651,984,896 bytes (622 MiB). This is one drawing, not a throughput or generalization claim; startup and native UI latency are reported separately after native acceptance.
- Targeted coordinate and full-coverage tests: 41 passed. Uniform rotations, source-coordinate alignment, opening placement/size, nonmutation and unsafe-transform rejection are covered.
- Full non-training Python regression: 304 passed, one COCO dependency skip; the skipped test passed separately in the existing COCO environment (305 distinct passing tests). No neural or classical fitting tests were invoked.
- Frontend: all 627 tests passed, including 14 new coverage/provenance, feedback-consent and endpoint-gating cases. TypeScript checking completed without errors. Backend: 22 passed, with an existing Starlette/httpx deprecation warning.
- Research native Windows/WebView2 acceptance passed with external browser requests blocked. It exercised real local inference, paired cameras including an actual drag, preview switching with exactly one comparison request, consented separate download, unchanged complete project exports, preserved imported-file selection, correction editing, undo/redo, invalid-geometry recovery, original-image export, pending-edit native close, reopen and backup recovery. No uncaught page errors were reported.
- Native comparison worker time: 20.69 seconds, 652,140,544 bytes peak process memory (622 MiB). Cold development request-to-rendered-preview: 79.48 seconds, including request startup, module compilation and rendering. This is not installed-release latency. The two successful executions of the same drawing had no comparison timeouts; that is not a stress-test result. Browser/WebView and service memory were not independently profiled.
- Default-mode native acceptance also passed the complete offline import, correction, undo/redo, native close/reopen and recovery workflow. The comparison control was absent and its endpoint returned 404.
- Locked, offline Rust test build succeeded; the crate contains zero Rust unit tests. Native behavioral verification is supplied by the two Windows/WebView2 acceptance runs, not by claiming Rust unit coverage.
- Integrity verification passed: 172 protected files, 1,165 prior evidence files, four unchanged runtime payload identities and three unchanged release/portable/installed executable hashes. Release flags are explicitly disabled and the experimental Python package remains excluded. `tools/stage6c_verify.py` reproduces these checks without changing production.
- Final full frontend lint passed after the tooling fixes.

The native screenshot `.verification/stage6c/native-research-v1/research-comparison.png` was inspected. Original drawing alignment and the shared viewing angle are visible. Production and experiment differ substantially: the experiment shows spurious structures around annotations and irregular room boundaries. Both can be schema-valid while only one looks architecturally plausible. This is inspection evidence, not ground-truth accuracy measurement, and no automatic preference is recorded.

During development, two overly exact floating-point test assertions were corrected to numerical tolerances; the final alignment tests pass. TypeScript optional-thickness handling and an effect-based state update were corrected before native acceptance. The new generated research cache was added to ESLint exclusions after an initial lint run scanned it. The comparison renderer uses the same narrow imperative Three.js lint exception as the existing viewer; its camera/DOM instrumentation is deliberately imperative. An integrity-script assertion was corrected to tolerate whitespace in the already-disabled release flags. Logs of these intermediate failures are retained.

## Limitations and next steps

This is a development-only inspection tool, not a new recognition default. Stage 6A's documented structural regressions remain. Fewer validation warnings do not establish higher accuracy. The tool does not merge corrections, resolve multi-storey sheets or infer reliable dimensions from arbitrary drawings. Ambiguous experimental opening proposals remain separate from reconstructed geometry; they are not automatically turned into openings.

Single-drawing timing does not establish performance under sustained imports or on other machines. The source workspace must retain the pinned experimental assets and compatible development Python environment. Commercial packaging and promotion require separate review and authorization.

Recommended next work: use consented comparison observations to identify structural failure cases, validate full-image extraction and room continuity on independent permissioned examples, then design a separate correction-preserving application workflow only if evidence supports it. Any future model training or production processing change requires new approval.

`tools/stage6c_finish.py` records source/evidence hashes and the post-stage source archive in `.verification/stage6c/completion.json`. The pre-stage archive and inventory are retained in `.verification/stage6c/initial-state.json`; archives reside in the sibling removed-files checkpoint directory. Existing unrelated workspace changes were preserved, with no blanket Git commit or reset.
