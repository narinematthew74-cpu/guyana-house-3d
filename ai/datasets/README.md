# Dataset root

Default dataset root (`GHAI_DATA` moves it, e.g. to an encrypted drive). Layout and rules:
[docs/AI_DATASET.md](../../docs/AI_DATASET.md).

| path | contents | in Git |
|---|---|---|
| `registry/sources/SRC-0001.json` | providers and the agreements that cover their plans | yes |
| `registry/houses/HP-000001.json` | one record per unique house: documents, rights, duplicates, quality, annotation state, split | yes |
| `registry/splits.lock.json` | assigned splits (never change) | yes |
| `registry/manifests/` | frozen training (TM-…) and final-evaluation (FE-…) manifests | yes |
| `registry/test-evaluations.json` | log of every evaluation on the test set | yes |
| `registry/external-datasets.json` | licence register of third-party datasets | yes |
| `houses/HP-000001/source/` | byte-for-byte copies of the original files (read-only) | no |
| `houses/HP-000001/processed/` | redacted copies, working images, transform records | no |
| `houses/HP-000001/annotations/` | ghx annotations, CVAT exports, OCR output, NormalizedPlan | no |
| `houses/HP-000001/manifest.json` | file inventory with sha256 | no |
| `reports/` | quality, dataset and robustness reports | no |
| `synthetic/` | the same layout for synthetic SYN- houses | no |
| `external/` | third-party datasets | no |

Real houses registered so far: **0**.
