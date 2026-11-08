# Windows desktop foundation

The desktop app preserves the React/Next.js and React Three Fiber/Three.js interface. Tauri owns the window and manages a private Next.js service bound only to `127.0.0.1` on a per-launch port. The service reuses the existing validated Python import pipeline. It is not a connection to a public website.

This retains working Next server routes instead of converting the app to a static export and rewriting its backend. The packaged app includes Node, relocatable CPython, the installed CPU inference dependencies, and the explicitly selected checkpoint. No Python, Node, Rust, account, internet access, API key, training or model download is required for core use after installation. Map tiles, geocoding and optional surroundings/terrain remain online services. Cloud accounts and saving remain available in the browser edition; desktop projects always save locally.

## Development and packaging

Required build tools: Windows x64, Node, Rust/Cargo with the MSVC target, Microsoft C++ Build Tools and Windows SDK, and WebView2. Python inference dependencies must already be installed in `backend/.venv`; the selected checkpoint must exist in `ai/runs/active-model.json`. Installing system build tools requires the owner's approval. The desktop scripts configure the compiler environment for their own processes and do not change global PATH.

- `Start Desktop.cmd` / `cd frontend; npm run desktop:dev`: Tauri with the existing Next development server and managed repository Python environment.
- `Open App.cmd`: launch the already built desktop application with its bundled runtime, without starting a development server. Keep the release executable and its adjacent runtime folder together.
- `Build Desktop.cmd` / `npm run desktop:build`: build the Next standalone service, package its static assets, Node, Python and the selected model, then build the Windows NSIS installer.
- `Build Portable.cmd` / `npm run desktop:portable`: build without an installer and create a portable ZIP. Extract the whole ZIP and run its `Start App.cmd`. The ZIP includes the same offline runtime; its integrity is checked before a SHA-256 checksum is written. NSIS can be considerably slower on the many Python files.
- `npm run desktop:prepare`: prepare and verify the bundled runtime separately. This copies existing Python dependencies; it does not install packages or train/select a model. The Node licence is downloaded during preparation. Initial dependency/build-tool downloads require internet access.
- `npm run desktop:check`: inspect the build environment.
- `node tools/desktop.mjs cargo check --manifest-path src-tauri/Cargo.toml` from the repository root: check native code using the configured compiler.
- `Start Viewer.cmd`, `npm run dev`, `npm run build`, and `npm start` remain the browser workflows.

Build products and runtime resources are generated under `frontend/src-tauri/target` and `frontend/src-tauri/runtime` and are ignored by Git, ESLint, TypeScript and Next file tracing. The Python runtime deliberately contains inference dependencies, not datasets or candidate checkpoints. Dependency licences/metadata and model lineage accompany the package. Packaging is not a commercial release approval. The bundled service excludes developer `.env` files and disables browser cloud configuration during its build.

## Local data and recovery

Default data directory: `%LOCALAPPDATA%\com.guyanahouse.desktop`. Settings displays the actual path.

- `projects/`: validated versioned project documents. File names are SHA-256 hashes of identities; an imported ID cannot escape the storage directory.
- `images/`: prepared drawing PNG data stored independently of the project JSON and retained across app launches.
- `settings.json`: camera poses, last project and presentation preferences.
- `backups/<project-hash>/`: five previous saves per project, including the version before deletion. Settings lists recoverable projects and lets the user restore a selected version. A restore also backs up the current saved project.
- `service.log`: local startup and inference diagnostics, replaced on each launch. Startup secrets are not placed in URLs or command-line arguments.
- `webview/`: WebView2's application profile.

Writes use temporary files and atomic replacement. Project and settings writes are acknowledged by the service. Closing the window waits for dirty editor data, writes started by pages that have since unmounted, and preferences. A failed save keeps the window open and shows an error. Backups are local recovery copies, not protection against disk loss: close the app and copy its whole data directory to another disk for that purpose. Projects explicitly deleted by the user remain recoverable through the retained local backups; prepared source images are not automatically deleted.

To migrate browser data, export a `.project.json` using the existing browser application, then open desktop Editor → Projects → Import. Existing version checks, validation, and replace/keep-both conflict handling apply. Browser localStorage is origin-specific and is not silently read from another app. An older export that contains only source-image references cannot restore image bytes it did not include; the house, drawing metadata and correction history can still be migrated.

## Service boundary and lifecycle

Each launch creates a 256-bit secret in native memory, passed to the service through its environment. A native initialization script exchanges it through an Authorization header for a same-site HttpOnly cookie. All service routes/assets require that credential, the expected Host, and an allowed Origin/fetch site. Desktop storage routes return 404 outside desktop mode. Webview navigation is restricted to the service's exact origin, and no filesystem or shell plugin is exposed to page JavaScript. The only custom native command completes an already requested close after saving.

A file lock prevents concurrent app instances from writing the same data directory. A Windows Job Object owns the Node process and its descendants, including inference subprocesses; closing/crashing the native host terminates the job. Startup waits for an authenticated health response and reports failures with the local log path.

No AI API credentials are needed for the current local model. Future credential support must use the Windows credential store/native service rather than frontend variables or plain settings. Optional online providers retain their existing server-side configuration boundaries.

## Verification

Unit/integration tests cover disk persistence across storage instances, malformed project rejection, hashed file paths, concurrent saves, backup retention/recovery, source-image and preference persistence, corruption reporting, private-service authentication and cross-origin denial, and the close durability barrier. Browser/native integration checks and exact run results are recorded in `docs/DESKTOP_STAGE1_STATUS.md` when performed.

Run `node tools/web-regression-smoke.mjs` after preparing resources to check browser saving/export. Run `node tools/desktop-smoke.mjs` after building the desktop executable to check the actual WebView2 app, packaged inference, migration, close/reopen and recovery. An optional first argument selects an installed executable. These checks use isolated data folders and block external browser requests during native automation. The image import is a functional integration check, not a recognition benchmark or training run.

`GHAI_DESKTOP_DATA_OVERRIDE` selects an absolute isolated test data directory. `GHAI_DESKTOP_SMOKE=1` hides the native window for automation. Neither is required for normal use. Remote-debugging arguments are only supplied by the test process, never enabled by the normal launcher.

Stage 2 recognition benchmarking and Stage 3 correction-driven reconstruction are separate work. No new training or automatic model promotion is part of Stage 1.
