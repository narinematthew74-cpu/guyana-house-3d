# Stage 1 desktop status ? implemented and verified

Current target: Windows desktop, local architectural recognition and editable reconstruction. Stage 2 benchmarking and Stage 3 correction-driven reconstruction have not begun. No new model training, paid APIs, model promotion, public deployment or cloud provisioning is part of this work.

## Launch

Run `Open App.cmd` in the repository to open the built app, or use `frontend/src-tauri/target/release/bundle/nsis/GuyanaHouse 3D_0.1.0_x64-setup.exe`. Keep the portable release executable and its adjacent runtime folder together.

Installer SHA-256: `c3442a23565fc4192d774da793bc8caeb34039bd3868b8fffeaa75816d7e0122`. Machine-readable artifact details are in `.verification/desktop/artifacts.json`.

## Implemented

- Existing Next.js/React/Three.js interface retained inside Tauri.
- Private loopback service with launch-specific authentication, Host/Origin checks, restricted webview navigation and a Windows process job for cleanup.
- Bundled Node and relocatable CPython/CPU PyTorch environment, including the existing explicitly selected model and its metadata/licences.
- Local disk projects, prepared drawing images and preferences, atomic replacement, five previous saves per project, and backup recovery in Settings.
- Existing project import/export and browser-export migration with validation/conflict handling.
- Close durability barrier covering pending editor changes, writes started by unmounted pages and settings; failures keep the window open.
- Existing browser commands preserved. Desktop-only storage endpoints return 404 in browser mode.

## Verification so far

- Frontend: 569 tests passed; TypeScript and ESLint passed.
- Backend: 22 tests passed (one upstream Starlette/httpx deprecation warning).
- Native Rust compilation passed. Approved Rust/MSVC/Windows SDK build tools were installed.
- Packaged Python imported its inference dependencies and completed a real `plan-to-house` import using the selected checkpoint.
- Production browser regression checks passed: project creation, 3D canvas, editing, autosave/reload, export and desktop-API isolation.
- Native WebView2 checks passed through launch, service isolation, browser-project migration, real offline image inference, reviewed house application, WebGL and material editing.
- Native shutdown, reopening, persisted source-image decoding and Settings recovery passed in the full integration run. The close test deliberately delayed autosave and confirmed the edit was still pending on disk before WM_CLOSE; it survived reopening. The NSIS installer was generated from the verified runtime (329,037,503 bytes / 313.79 MiB). Its Windows executable header and SHA-256 checksum were verified.

## Issues found during implementation

- A new transport import initially introduced a cycle into project loading. Splitting transport from repository serialization fixed it; the full frontend suite subsequently passed.
- Initial native compilation ran before the Windows SDK installation completed; compilation succeeded once the approved tooling was ready and its process-local compiler environment was configured.
- Lint initially scanned generated native resources. Generated directories are now excluded from lint, TypeScript, Git and Next file tracing.
- A first packaged-Python import exceeded a 120-second verification limit while native tools were compiling. Dependency imports and actual packaged inference subsequently succeeded. Verification allows a bounded longer first-run DLL scan and caches copied dependencies for later builds.
- The native close integration test caught an ACL denial for `finish_close`. The pending project edit was saved, and the application stayed open. The capability now grants only that command; native WM_CLOSE, shutdown and reopening subsequently passed.
- Initial browser automation timed out during first 3D initialization under the concurrent build workload. Longer bounded waits produced a successful browser regression run.

- The extended desktop proxy initially refreshed browser accounts for static assets. The browser path now retains its original account-sensitive routes; three regression tests verify static-asset behavior, account refresh and desktop asset protection.
- A corrupt latest backup could prevent older valid recovery versions from being listed. Recovery now skips damaged snapshots while retaining them on disk; the regression test passed.

## Remaining limits

Recognition accuracy is unchanged by desktop packaging. A valid house draft is not evidence that all drawing objects were reconstructed correctly. The generated RP-003 fixture completed inference; its output still needs review, and no benchmark improvement is claimed.

Source images absent from an old browser export cannot be recovered from references alone. Cloud account/project features remain in the browser edition; the desktop edition always saves locally. Map tiles/search and optional online geographic services require internet access. Core image/SVG import, local inference, editing, saving and 3D viewing use local resources.

The CPU runtime occupies about 1 GB before installer compression. Initial tool/dependency packaging requires downloads. WebView2 must be installed; the installer can provision it online if it is absent. No clean Windows virtual-machine certification, installer-installation test, or code signing is claimed. The actual native executable and bundled runtime were exercised on this Windows machine.

The pre-development source checkpoint is `C:\Users\Matthew Narine\Projects\guyana-house-3d-removed-files\checkpoints\pre-desktop-20261021-181546.zip`. Existing uncommitted work was preserved, without committing unrelated changes.

See [desktop setup and architecture](DESKTOP.md). Machine-readable browser/native results and screenshots are stored locally under `.verification/desktop/`; build logs are under `.verification/`.

Verified-source checkpoint: `C:\Users\Matthew Narine\Projects\guyana-house-3d-removed-files\checkpoints\desktop-foundation-verified-20261021-191856.zip`.

Portable ZIP: `.verification/desktop/GuyanaHouse-3D-Windows-x64-portable.zip` (369,753,672 bytes). Every entry passed CRC validation; the archived application and selected-model hashes match the tested executable and pinned checkpoint. Extract the entire folder and run its `Start App.cmd`.

Final source checkpoint: `C:\Users\Matthew Narine\Projects\guyana-house-3d-removed-files\checkpoints\desktop-stage1-complete-20261021-193655.zip`.
