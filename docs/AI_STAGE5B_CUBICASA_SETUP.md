# Official CubiCasa5K research acquisition

Stage 5B authorizes acquisition and evaluation, **not neural training or model replacement**.

1. Inspect the official [repository](https://github.com/CubiCasa/CubiCasa5k), its [license](https://raw.githubusercontent.com/CubiCasa/CubiCasa5k/master/LICENSE), and [Zenodo record 2613548](https://zenodo.org/records/2613548). The official Zenodo API is `https://zenodo.org/api/records/2613548`.
2. The repository notice says CC BY-NC 4.0; the archive's own Zenodo metadata specifies **CC BY-NC-SA 4.0**. Keep the archive restriction, source notices and attribution. Treat all data/derivatives as noncommercial research-only unless the rights holder grants separate commercial permission. No production-distribution permission is inferred.
3. The published `cubicasa5k.zip` is 5,469,495,706 bytes, checksum `md5:0ce0b203d1e3c125b51087b219bd23b9`. The acquisition tool rechecks this live metadata before downloading. Use sufficient disk for the ZIP, extraction and converted results; do not create the upstream 105 GB LMDB.
4. Run from the repository root using its existing local Python:

```powershell
& backend/.venv/Scripts/python.exe ai/tools/stage5b_acquire.py --accept-noncommercial-research
```

The tool stores the original archive, official license and API metadata under `ai/datasets/public/research_only/cubicasa5k/acquisition-stage5b-v1/`, verifies MD5 and records SHA256, then safely extracts into a separate `raw-stage5b-v1/` directory. A partial download is resumable with the same command. It never overwrites an existing complete raw source and never invokes training. Interruptions leave a `.part` download or owned extraction staging directory, not a falsely complete receipt.

5. Validate/convert original annotations with the Stage 5B validation tool into a new separate converted version. Preserve all official train/validation/test lists byte-for-byte. Invalid samples stay recorded under their original partition and are ineligible until reviewed, rather than silently moved into another split. Model evaluation uses only the explicitly frozen compatible subset; validation exposure is recorded and must not later be called a fresh final test.

Manual fallback: download the exact archive using the official Zenodo page, verify its published checksum, retain the license metadata, and place it in the acquisition directory before rerunning the tool. Do not substitute an unverified mirror or remove noncommercial/share-alike restrictions. Do not run upstream `train.py` or download upstream model weights as part of integration.
