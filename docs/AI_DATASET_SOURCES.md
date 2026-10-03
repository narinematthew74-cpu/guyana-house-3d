# Public floor-plan datasets: sources, licences, classification

Machine-readable version: [`ai/datasets/registry/public-datasets.json`](../ai/datasets/registry/public-datasets.json)
(validated by `ghai.datasets.registry`; `python -m ghai datasets list` / `inspect <id>`).
Licences were checked on **2026-10-01** from the sources linked below. They can change, so re-check before any
release. I'm not a lawyer: anything marked *review* needs a person who can give legal advice before a model trained on
it is sold.

**Rule:** "publicly available" ≠ "commercially usable". A dataset is `commercial_compatible` only if its own
licence allows commercial use **and** nothing upstream is known to forbid it. Non-commercial, unclear and
derived-from-restricted data is `research_only`. It is kept in its own folder (`ai/datasets/public/research_only/`),
and a model that saw any of it is marked research-only and fails `python -m ghai release-check`.

## Final classification

| Dataset | Group | Licence | Commercial | Upstream | Ingested | Use |
|---|---|---|---|---|---|---|
| [ResPlan](https://github.com/m-agour/ResPlan) | **commercial_compatible** (review flag) | Data CC BY 4.0, code MIT | allowed (attribution) | Public real-estate listings (not redistributed) | ✅ adapter | **First training set**: 17k residential plans, vector walls/doors/windows/rooms + graphs, canonical split |
| [FloorplanQA Layouts](https://huggingface.co/datasets/OldDelorean/FloorplanQA-Layouts) (bedroom/kitchen/living_room) | **synthetic** | CC BY 4.0 | allowed (attribution) | none (generated) | ✅ adapter | Structured reasoning, geometry/relationship validation (single rooms) |
| FloorplanQA Layouts (hssd) | **research_only** | CC BY 4.0 card, but from HSSD-200 = CC BY-NC 4.0 | not allowed | [HSSD-200](https://huggingface.co/datasets/hssd/hssd-models) | ✅ adapter | Research only |
| [CubiCasa5K](https://github.com/CubiCasa/CubiCasa5k) | **research_only** | CC BY-NC-SA 4.0 ([Zenodo](https://zenodo.org/records/2613548)) | not allowed | none | ✅ adapter | Benchmarking, architecture comparison, taxonomy reference |
| [FloorplanVLM SFT](https://huggingface.co/datasets/BinniesHK-AI/floorplan-vlm-sft-dataset-flat) | **research_only** (review) | Card says CC BY 4.0 | not allowed | **CubiCasa5K** (CC BY-NC-SA 4.0) | ✅ adapter | Image → JSON research; never combined with CubiCasa5K (same drawings) |
| GuyanaHouse synthetic | **synthetic** | own work | allowed | none | ✅ adapter | Self-test, pre-training, pipeline checks |
| [Swiss Dwellings](https://zenodo.org/records/7070952) (Archilyse) | **commercial_compatible** | CC BY 4.0 | allowed (attribution) | Archilyse's own client data | registry only | **Next commercial adapter** (42k apartments, WKT geometry) |
| [Modified Swiss Dwellings](https://data.4tu.nl/datasets/e1d89cb5-6872-48fc-be63-aadd687ee6f9) | research_only | not visible on the page we read | unclear | Swiss Dwellings v3 | registry only | Check the 4TU licence before use |
| [FloorPlanCAD](https://floorplancad.github.io/) | research_only | reported CC BY-NC 4.0 (not re-verified) | not allowed | — | registry only | Symbol-spotting research |
| [MLSTRUCT-FP](https://github.com/MLSTRUCT/MLSTRUCT-FP) | research_only | code MIT; data licence not stated | unclear | — | registry only | Real raster drawings with wall labels: worth asking the authors for a licence |
| RPLAN | research_only | academic use, on request | not allowed | — | registry only | — |

Searched but not added: Roboflow Universe floor-plan sets (licences vary per upload and the image provenance is
usually unknown), Structured3D and Zillow ZInD (non-commercial terms), LIFULL HOME'S (research agreement only),
CVC-FP / R2V / ROBIN (small, research licences).

## Notes per dataset

**ResPlan.** The repository states data CC BY 4.0 and code MIT. Its TAKEDOWN.md says the plans were derived from
publicly accessible real-estate listings. Only abstract geometry is distributed, with no images, URLs, addresses,
prices or agent details. The authors do not claim rights over the original listing drawings. We therefore treat it as
commercial-compatible **with a review flag**. A model trained on it reports the flag, and `release-check` refuses it
until someone has reviewed the question and passes `--acknowledge-flags`.

Other things to know about ResPlan:

- It contains about 6.9% near-duplicates. Our fingerprinting removes validation/test plans that near-match a training
  plan.
- The plans are single-floor and mostly from South Asian markets.
- The data is vectors only, so we render the drawings ourselves. A model trained on ResPlan alone has never seen a
  scan or a phone photo.
- Its README says the coordinates are metric, but the released geometry is in another unit (room areas in the thousands,
  wall depth 3–5). We estimate each plan's scale from its own stated floor area (m²) and its `inner` outline. That
  gives a median wall thickness of about 0.22 m, and the result is labelled as an estimate.
- Attribution: *ResPlan (Abouagour et al., arXiv:2508.14006), CC BY 4.0*.

**FloorplanQA.** The 1,800 synthetic rooms are CC BY 4.0. The 200 HSSD-200 layouts inherit HSSD's CC BY-NC 4.0 and
are split into their own research-only entry. The adapter decides the group from the subset folder.

**CubiCasa5K.** This is the reference real-drawing dataset (5,000 Finnish plans, 80+ categories), but it is
non-commercial. It is downloaded only with `--accept-research-only` and lives under `research_only/`. It is useful for
comparing architectures and for the object taxonomy. Its original training code needs Python 3.6 and PyTorch 1.0, so we
did not reuse it. Our PyTorch pipeline reads its SVGs directly.

**FloorplanVLM.** This dataset is a conversion of CubiCasa5K into image + JSON. The card's CC BY 4.0 cannot remove
CubiCasa's non-commercial restriction. We record `upstreamDataset: CubiCasa5K` on every example. It is never used in
the same run as CubiCasa5K, because they contain the same drawings and that would leak.

## Download policy

`python -m ghai datasets inspect <id>` prints the licence, size and files before anything is downloaded. Downloads are
handled as follows:

- Files are cached in `raw/` and never modified. Each file is hashed (sha256) and logged in `raw/downloads.json`,
  together with the upstream version (the GitHub commit or Hugging Face revision).
- Only the smallest useful subset is downloaded by default. For example, FloorplanVLM gets its validation and test
  parquet files (≈ 280 MB) instead of all 2 GB.
- CubiCasa5K (5.5 GB) needs explicit consent.
- Nothing under `ai/datasets/public/` or `ai/runs/` is committed. `.gitignore` only lets the registry through.
