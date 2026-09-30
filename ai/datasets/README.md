# Dataset root (contents not in Git)

This folder is the default dataset root (`GHAI_DATA` overrides it — e.g. an encrypted drive).
Only `manifests/*.json` and these READMEs are committed; everything else is git-ignored.

| folder | contents |
|---|---|
| `raw/<planId>/` | original sheet files exactly as received (never edited), plus `*.redacted.png` copies |
| `normalized/<planId>/` | preprocessed working images + `*.transform.json` (how pixels map to the original) |
| `annotations/<planId>/` | reviewed `*.ghx.json` annotations (source of truth), `*.normalized-plan.json`, raw CVAT exports |
| `predictions/<model>/` | model output awaiting review |
| `previews/` | overlay PNGs |
| `train/`, `validation/`, `test/` | `index.json` written by `python -m ghai export-split` (lists only; the manifest decides splits) |
| `external/` | third-party datasets (e.g. CubiCasa5K) for non-commercial research only — never mixed into our manifests |
| `manifests/` | `real-plans.json` (real drawings + rights), `external-datasets.json` (licence register), `synthetic-dev.json` is generated |

See `ai/README.md` for how to add a plan.
