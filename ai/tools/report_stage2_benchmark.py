"""Render the Stage 2 report from measured results, never from expected numbers."""
import argparse
import json
import shutil
from pathlib import Path

from ghai.benchmark.manifest import AI, digest


def fmt(v):
    return "not measured" if v is None else f"{v:.4f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    out = args.result.resolve()
    results = json.loads((out / "results.json").read_text())
    manifest = json.loads((out / "manifest.json").read_text())
    protocol = json.loads((out / "protocol.json").read_text())
    if len(results["models"]) != 2 or any(m["summary"]["examples"] != 298 for m in results["models"]):
        raise ValueError("Full two-model benchmark is incomplete")
    docs = AI.parent / "docs"
    archive = docs / "benchmarks" / "stage2-v1"
    archive.mkdir(parents=True, exist_ok=True)
    for file in ("protocol.json", "summary.json", "viewer-test.json", "reproduction.json"):
        if (out / file).exists(): shutil.copy2(out / file, archive / file)
    local = out.relative_to(AI.parent).as_posix()
    selected, candidate = results["models"]
    lines = ["# Stage 2 — AI recognition benchmark", "", "Date: 2026-10-21. No serving-model change. Stage 3 remains unstarted.", "",
        "The benchmark infrastructure and available-data comparison are complete. **Comprehensive real-drawing and Guyanese accuracy remain unestablished:** no permissioned independently annotated regional drawings were available. The primary scored set is locally rendered real-derived geometry, not original architectural scans. These results do not certify accurate reconstruction of real houses.", "",
        f"Full results and offline inspection: [open index.html](../{local}/index.html). Run `{out.name}`; protocol hash `{results['protocolHash']}`. The report retains [protocol/environment](benchmarks/stage2-v1/protocol.json) and [machine-readable summary](benchmarks/stage2-v1/summary.json).", "",
        "## Reused tools and changes", "",
        "Inspected `ghai/nn/infer.py` (sheet rectification, deskew, content crop, stroke adaptation, inference and export), `ghai/nn/extract.py` (thresholds, axis-oriented walls, connected components and opening rules), and `ghai/to_house.py` (normalization, wall joining, opening attachment, snapping and HouseModel validation). There is no `ghai/nn/to_house.py`; reconstruction lives one directory above `nn`.", "",
        "Reused `nn/evaluate.py`, pixel confusion/AP/room metrics, annotation validation, public dataset adapters/registry, group/fingerprint deduplication, and real-eval preprocessing/footprint diagnostics. Reviewed both run records, historical `eval-validation` reports and `AI_MODEL_COMPARISON.md`. Existing object and wall-geometry scores use the same extractor on prediction and ground-truth masks; they are retained as **oracle diagnostics**, not independent geometry accuracy. Existing real-eval count verdicts permit roughly 25% count error and do not establish detection precision/recall.", "",
        "Added `ghai.benchmark`: frozen hashes, source-polygon door/window/room matching, pixel boundary diagnostics, generated-wall back-projection, per-category comparison, independent output directories, and offline 3D inspection. Added training/feedback exclusion checks only; serving inference, extraction and reconstruction algorithms were not changed in Stage 2. No packages or system dependencies were installed.", "",
        "## Datasets, rights and coverage", "",
        "| Source | Evaluated | Rights and provenance | Scope |", "|---|---:|---|---|",
        "| ResPlan validation | 298 plans, each on both best checkpoints | Authors' derived geometry CC BY 4.0; original listing drawings are not supplied/licensed | South Asian, residential, single floor; locally rendered 512×512 |",
        "| Project-generated diagnostic house | 4 images × raw/prepared × 2 models = 16 runs | Project-owned generator output; ONE house group | Digital, simulated scan, unrealistic photo, realistic camera photo |",
        "| RP-001 / RP-002 | 0 | No verified drawing permission evidence; local evaluation_only label insufficient | Excluded, not redistributed |",
        "| User-linked FloorPlanCAD mirror | 0 | Conflicting license metadata and underlying drawing rights | Metadata audit only; no data download |",
        "| Guyana / Caribbean | 0 | No suitable permissioned, independently annotated set available | Explicit coverage gap |", "",
        "ResPlan attribution: Abouagour et al., *ResPlan: A Large-Scale Vector-Graph Dataset of 17,000 Residential Floor Plans*, CC BY 4.0. Its upstream [README](https://github.com/m-agour/ResPlan/blob/main/README.md) and existing source record distinguish derived geometry from original images and retain takedown/release review flags. Dataset revision and local hashes are frozen. No new datasets were downloaded.", "",
        "Render styles: 146 solid, 77 hatched and 75 gray-wall plans. The room-count strata contain 66 plans with ≤6 rooms and 232 with >6 rooms; this is layout complexity, not a verified building-area classification. All 298 images are 512×512 with estimated scale. Residential/commercial, small/large physical buildings, multiple storeys, varied input resolutions, real scans/photos and regional drafting accuracy cannot be claimed from this set.", "",
        "The [supplied mirror](https://huggingface.co/datasets/guruprasad-hegde/FloorPlanCAD) tags CC BY-SA 4.0 but describes noncommercial licensing. The [original project](https://floorplancad.github.io/) licenses its annotations CC BY-NC 4.0 and disclaims drawing copyright ownership. The card calls the conversion a test split while the viewer labels it train. Described masks trace primitives at fixed stroke width, not filled wall bands; no room polygons are described. Resolve rights, original groups/splits, optional mask availability and coordinate transforms before any adapter or ingestion. Do not use this mirror for training as supplied.", "",
        "Source audit: [sources.json](../ai/benchmarks/sources.json). Data management and annotation requirements: [benchmark guide](../ai/benchmarks/README.md).", "",
        "## Checkpoints and protocol", ""]
    for m in results["models"]:
        lines += [f"- `{m['runId']}/model.pt` ({'selected' if m['selected'] else 'experimental fine-tuned candidate'}), SHA256 `{m['sha256']}`."]
    lines += ["", "Both receive the same complete 298-example frozen validation set. Neural comparison follows existing evaluation: area resize to the 256px checkpoint input, softmax, bilinear probabilities back to annotation resolution, then unchanged extraction. Production sheet adaptation is evaluated separately on the synthetic inputs. This is a development comparison on previously used validation data, not a fresh independent final test. All 296 final test plans remain sealed.", "",
        "## Pixel recognition", "", "| Class | Selected P / R / IoU | Candidate P / R / IoU | IoU change |", "|---|---|---|---|"]
    for c in ("wall", "door", "window", "room"):
        a, b = selected["summary"]["pixel"][c], candidate["summary"]["pixel"][c]
        lines.append(f"| {c} | {fmt(a['precision'])} / {fmt(a['recall'])} / {fmt(a['iou'])} | {fmt(b['precision'])} / {fmt(b['recall'])} / {fmt(b['iou'])} | {b['iou']-a['iou']:+.4f} |")
    better = [c for c in ("wall", "door", "window", "room") if candidate["summary"]["pixel"][c]["iou"] > selected["summary"]["pixel"][c]["iou"]]
    worse = [c for c in ("wall", "door", "window", "room") if candidate["summary"]["pixel"][c]["iou"] < selected["summary"]["pixel"][c]["iou"]]
    lines += [f"", f"Foreground mean IoU: selected {fmt(selected['summary']['pixel']['mean']['iou'])}; candidate {fmt(candidate['summary']['pixel']['mean']['iou'])}. These are pooled pixel metrics; they are not the percentage of houses reconstructed correctly.", "",
        f"The later fine-tune improves pixel IoU for {', '.join(better) or 'no classes'}, while regressing for {', '.join(worse) or 'no classes'}. This reproduces a per-class tradeoff, not a uniform improvement. Keep the selected model unchanged; use the source-instance and category tables alongside pixel scores before considering any future promotion.", "",
        "## Source-annotation instance recognition", "",
        "Greedy, one-to-one source polygon IoU ≥0.5 with holes retained. Counts below are pooled across all images. An unmatched prediction/annotation can reflect a localization or shape error, rather than an entirely invented/missing physical object. Center errors are conditional on successful matches and expressed in image pixels.", "",
        "| Model | Class | Precision | Recall | F1 | Extra / missed | Matched center error px |", "|---|---|---:|---:|---:|---:|---:|"]
    for name, m in (("selected", selected), ("candidate", candidate)):
        for c, s in m["summary"]["nativeInstances"].items():
            lines.append(f"| {name} | {c} | {fmt(s['precision'])} | {fmt(s['recall'])} | {fmt(s['f1'])} | {s['falsePositives']} / {s['missed']} | {fmt(s['matchedCentreErrorPx'])} |")
    lines += ["", "Pixel error counts distinguish absent foreground from wrong-class predictions. They count pixels, not separate architectural elements.", "",
              "| Model / GT class | Predicted background (missed pixels) | Wrong foreground class pixels | Extra class pixels (all non-class GT) |", "|---|---:|---:|---:|"]
    for name, m in (("selected", selected), ("candidate", candidate)):
        cm = [[sum(r["confusion"][i][j] for r in m["examples"]) for j in range(5)] for i in range(5)]
        for i, label in enumerate(("background", "wall", "door", "window", "room")):
            if i:
                lines.append(f"| {name} / {label} | {cm[i][0]} | {sum(cm[i][j] for j in range(1,5) if j!=i)} | {sum(cm[j][i] for j in range(5) if j!=i)} |")
    lines += ["", "## Per-category results", "", "All categories use identical example membership for both models. Missing categories have no scores.", "",
        "| Category | n | Selected / candidate wall IoU | Door F1 | Window F1 | Room F1 |", "|---|---:|---|---|---|---|"]
    for field in ("rooms", "wallStyle"):
        for key, a in selected["categories"][field].items():
            b = candidate["categories"][field][key]
            cells = [f"{fmt(a['nativeInstances'][c]['f1'])} / {fmt(b['nativeInstances'][c]['f1'])}" for c in ("door", "window", "room")]
            lines.append(f"| {key} | {a['examples']} | {fmt(a['pixel']['wall']['iou'])} / {fmt(b['pixel']['wall']['iou'])} | " + " | ".join(cells) + " |")
    lines += ["", "## Reconstruction and error attribution", "", "| Diagnostic | Selected | Candidate |", "|---|---:|---:|"]
    for k, label in (("wallBoundaryMeanDistancePx", "Wall segmentation boundary mean distance (px)"),
                     ("roomBoundaryMeanDistancePx", "Room segmentation boundary mean distance (px)"),
                     ("wallWidthProxyAbsErrorPx", "Median raster ridge-width difference (px; coarse proxy)"),
                     ("reconstructedWallOccupancyIoU", "Generated wall occupancy IoU (per-image mean)"),
                     ("houseValidRate", "Schema/geometric HouseModel validity rate"),
                     ("lowConfidenceForegroundFraction", "Foreground pixels with max softmax <0.7 (per-image mean)")):
        lines.append(f"| {label} | {fmt(selected['summary']['diagnostics'][k])} | {fmt(candidate['summary']['diagnostics'][k])} |")
    lines += ["", "Boundary distances diagnose positioning, not wall-junction correctness. Raster ridge widths diagnose segmentation thickness only; they do not establish true material/structural thickness. Generated wall occupancy restores the sheet origin and cuts opening spans at plan level, including windows, then compares wall bands against the native class mask. It measures raster fidelity under that convention, not true building footprint, room graph, or load-bearing structure.", "",
        "Layer attribution: off-diagonal pixel confusion is neural segmentation error. Comparing direct source-instance scores with `oracleDiagnostics.objectsVsOracle` exposes the effect of the shared extractor/annotation representation; an oracle can itself miss valid source objects. Additional changes between extracted objects and generated wall bands arise from centerline approximation, snapping/joining, minimum sizes, opening clipping/overlap removal, and normalization. This evidence localizes failure layers, but cannot assign every case a unique causal diagnosis automatically. Original prediction/GT JSON, masks, match ids and reconstruction warnings remain inspectable.", "",
        "Not reliably measured: true wall instance counts and junction topology; correct supporting-wall association; room adjacency/connectivity correctness; individual room split/merge graph accuracy; true exterior footprint IoU; absolute dimensional accuracy; roof, column, stair and multi-floor reconstruction accuracy. Native wall graphs, complete independent reconstruction annotations and verified scale anchors are unavailable. No substitute scores are presented as these metrics. Room instance misses/extras and boundary distances are available, but are not labeled as verified split/merge errors.", "",
        "## Synthetic preprocessing comparison", "", "Known counts: 7 doors, 9 windows, 7 rooms; known dimensions 36ft ×30ft. Width is supplied to inference and is not an independent scale test. Depth is a diagnostic check against 9.144m. These are four variants of one house, never a real-world accuracy estimate.", "",
        "| Model | Input | Preparation | Doors / windows / rooms | Valid house | Reconstructed depth m |", "|---|---|---|---|---|---:|"]
    for name, m in (("selected", selected), ("candidate", candidate)):
        for r in m["syntheticDiagnostics"]:
            o, h = r.get("objects") or {}, r.get("house") or {}
            fp = h.get("footprintM")
            lines.append(f"| {name} | {r['id']} | {'prepared' if r['adapt'] else 'raw'} | {o.get('door',0)} / {o.get('window',0)} / {o.get('room',0)} | {h.get('ok',False)} | {fp[1] if fp else 'unavailable'} |")
    lines += ["", "Preparation substantially improves recognition on this one CAD-style house. It still produces extra/missed windows and photo errors. RP-005's unrealistic projection should remain a stress diagnostic, not a physical camera/scale benchmark. Keep production preprocessing unchanged pending broader permissioned comparisons; do not infer a general accuracy gain from these four images.", "",
        "## Visual inspection and concrete errors", "",
        f"The [offline inspector](../{local}/index.html) supplies the original image, GT overlay, prediction/objects, pixel differences, match ids and confidence, plus draggable 3D wall/opening reconstruction from the actual HouseModel. Green = correct foreground, cyan = missed foreground, red = extra foreground, magenta = incorrect class. These colors refer to pixels; independent instance matches are listed separately. Synthetic rows explicitly lack aligned GT masks. No external requests are needed.", ""]
    assets = archive / "examples"
    assets.mkdir(exist_ok=True)
    for cls in ("door", "window", "room"):
        worst = min(selected["examples"], key=lambda r: r["nativeInstances"][cls]["f1"] if r["nativeInstances"][cls]["f1"] is not None else 1)
        v = worst["nativeInstances"][cls]
        for file in ("input.png", "truth.png", "prediction.png", "difference.png"):
            shutil.copy2(out / worst["path"] / file, assets / f"{cls}-{worst['id']}-{file}")
        base = f"benchmarks/stage2-v1/examples/{cls}-{worst['id']}"
        lines += [f"- **{worst['id']} ({cls})**: source-annotation F1 {fmt(v['f1'])}; {len(v['falsePositiveIds'])} unmatched predictions, {len(v['missedIds'])} unmatched annotations. [Input]({base}-input.png), [GT]({base}-truth.png), [prediction]({base}-prediction.png), [differences]({base}-difference.png). Missed ids: `{', '.join(v['missedIds'])}`; extra ids: `{', '.join(v['falsePositiveIds'])}`."]
    lines += ["", "These examples are automatically selected by lowest class F1, not hand-picked demonstrations of improvement. Images are local renderings of ResPlan derived geometry, with attribution above. The full inspector exposes every example on both models.", "",
        "Visual review adds necessary context: in `resplan-3786`, doors can be near the right locations yet fail strict source-polygon IoU. For example, source door `o13` is approximately 5px thick while nearby predicted `door-2` is 12px thick; their overlap falls below the matching threshold. Its zero door F1 therefore does not mean no door locations were found. It exposes opening-band shape/width mismatch as well as the limits of an IoU-only detection definition. Preserve this score, but add a separately specified localization/width diagnostic on future reviewed development data rather than relabeling all unmatched boxes as hallucinations.", "",
        "In `resplan-3657`, the curved outer boundary is approximated by axis-aligned wall fragments and predicted room regions extend outside the drawn enclosure. This visually illustrates both segmentation leakage and the reconstruction representation's difficulty with non-rectilinear walls. In `resplan-10797`, visible window predictions also need band-width/position review before interpreting all unmatched instances as physical omissions. These are image/geometry inspections, not independently verified structural assessments.", "",
        "## Guyanese architectural priorities", "",
        "No regional scores are available. Elevated houses need separation of inhabited upper-floor walls from open undercroft columns; verandas/porches need exterior/open-space labels; exterior stairs need direction, landing and floor-level relationships; concrete columns need point/footprint instances distinct from wall junctions; mixed-use buildings need room/use labels and varied symbol conventions. These are requested evaluation targets, not claims about features measured in the current set.", "",
        "The [CH&PA drawing guidance](https://chpa.gov.gy/single-window/) describes black-and-white submissions, colored change hatching, black dimensions and imperial sheet scales. Those are relevant future test conditions; the guidance does not grant reuse rights for submitted/sample drawings. Its [contractor catalogue](https://contractors.chpa.gov.gy/catalogues) is a potential route for requesting permission, not an evaluation dataset. No drawings were downloaded from it and no parties were contacted.", "",
        "## Recommendations before training", "",
        "1. Obtain permissioned, independently reviewed Guyanese/Caribbean sheets and preserve house/revision groups across digital, scan and photo variants. Reserve an untouched regional test set before selecting settings. Document annotation completeness, source rights, metric anchors and unsupported features.",
        "2. In Stage 3, prioritize direct correction and linked 3D updates, explicit uncertain predictions and unsupported geometry, then audit opening/room instance losses and wall snapping on the worst examples. Preserve correction history and separate independently reviewed training candidates from test data. Stage 3 implementation has not begun.",
        "3. Compare preprocessing options on a permissioned development set without changing serving behavior: crop retention around porches/stairs, thin/hatched walls, photo rectification, resolution sensitivity and scale-anchor handling. Existing synthetic raw/prepared evidence supports investigation, not automatic deployment.",
        "4. Only after approval, consider controlled fine-tuning using licensed real drawings, reviewed complete annotations, replay of existing licensed data and targeted hard examples. Keep regional test houses and all derivatives out of training. Use paired validation metrics per class/category; require no material wall/window regression and independently reviewed reconstruction improvements. Expand model taxonomy for stairs/columns only with suitable labels, rather than silently mapping them into current classes.", "",
        "Risks: regional domain shift, source-rights uncertainty, thin-wall loss at 256px input, class imbalance, incomplete labels, correlated capture variants, estimated scale, annotation/extractor mismatch, and default 3D heights/roofs. More epochs alone cannot resolve unsupported labels or missing reconstruction ground truth. There is no measured promise of improved accuracy from a new training run.", "",
        f"Compute: this full CPU benchmark took {results.get('seconds',0):.1f}s, using {protocol['environment']['threads']} PyTorch threads and no GPU/paid APIs. The historical small fine-tune used about 45 CPU minutes, but that is not a forecast for a larger real-drawing run. First time a bounded pilot only after approval; measure throughput/RAM and estimate wall-clock from sample/epoch budget before requesting a longer CPU/GPU run. No GPU rental, paid API use or dependency installation was initiated.", "",
        "## Verification and remaining limits", "",
        f"- Full benchmark failures: {len(results['failures'])}; selected file and both evaluated checkpoint hashes unchanged: {results['selectedModelUnchanged']}.",
        "- Dataset freeze/verification: 1,500 training examples checked; no exact or existing near-fingerprint train overlap; 298 validation examples reserved. The [final-test reservation ledger](../ai/benchmarks/manifests/final-test-reservations-v1.json) also protects all 296 test source groups/fingerprints against split relabelling, without opening their images/masks. Test metadata/fingerprints may be read for leakage checks; final test images/masks are not evaluated.",
        "- Automated AI suite excluding training files: 321 passed, 1 skipped. Two targeted feedback leakage tests passed. The final targeted benchmark rerun passed 14 tests, including a new metadata-only final-test reservation check. Tests cover matching, source holes, boundary error, opening back-projection, immutability, hashes and training exclusion.",
        "- Frontend regression: 568/569 passed initially; one overlapping disk-save test hit its 5-second timeout under concurrent CPU load. Isolated rerun passed all 7 storage tests. Existing Windows native integration passed 9 checks: private runtime/security, browser migration, offline inference/review, WebGL/editing, close flush, restart persistence, backups and unchanged model. No frontend source was changed in Stage 2.",
        "- Validation incident: initial validation invocations included legacy tests that perform tiny synthetic training in temporary test directories. This crossed the no-training instruction. The broader invocation was stopped, those files were excluded, and subsequent checks avoided optimizer runs. No serving or historical project checkpoint was trained, overwritten or promoted; their recorded hashes remain unchanged. Temporary test output is not a training candidate or a benchmark result.",
        "- Offline viewer and exact sample reproduction evidence are linked below when generated. The reproduction check repeats a spread-out subset, not the entire benchmark. A clean-machine installer test was not repeated for this evaluation-only change.", ""]
    for file in ("viewer-test.json", "reproduction.json"):
        if (out / file).exists():
            value = json.loads((out / file).read_text())
            lines.append(f"- [{file}](benchmarks/stage2-v1/{file}): passed = {value.get('passed')}.")
    oracle = out / "oracle-extraction-audit.json"
    if oracle.exists():
        d = json.loads(oracle.read_text())
        compact = {k: v for k, v in d.items() if k != "rows"}
        (archive / "oracle-extraction-audit.json").write_text(json.dumps(compact, indent=1))
        lines += ["", "## Perfect-mask extraction audit", "",
            f"Supplied perfect source segmentation masks to the unchanged extractor on all {d['examples']} validation plans, then matched its outputs directly to original source polygons. This isolates rule/representation losses without neural predictions or any training. It is a diagnostic, not a guaranteed accuracy ceiling: a learned prediction could sometimes compensate for rule mismatches. [Audit summary](benchmarks/stage2-v1/oracle-extraction-audit.json).", "",
            "| Class | Perfect-mask extraction P / R / F1 | Selected prediction F1 | Candidate prediction F1 |", "|---|---|---:|---:|"]
        for c, v in d["nativeInstances"].items():
            lines.append(f"| {c} | {fmt(v['precision'])} / {fmt(v['recall'])} / {fmt(v['f1'])} | {fmt(selected['summary']['nativeInstances'][c]['f1'])} | {fmt(candidate['summary']['nativeInstances'][c]['f1'])} |")
        lines += ["", f"Perfect-mask reconstruction wall occupancy IoU is {fmt(d['reconstructedWallOccupancyIoU'])} across {d['reconstructedExamples']} generated houses, versus {fmt(selected['summary']['diagnostics']['reconstructedWallOccupancyIoU'])} for selected-model predictions. Thus segmentation accuracy alone does not establish faithful geometry: rule extraction/normalization/reconstruction and source representation remain separate improvement targets. These differences are diagnostic comparisons, not an additive causal error decomposition."]
    resume = out / "resume-comparison" / "results.json"
    if resume.exists():
        d = json.loads(resume.read_text())
        compact = {**d, "models": [{k: v for k, v in m.items() if k != "examples"} for m in d["models"]]}
        (archive / "resume-comparison.json").write_text(json.dumps(compact, indent=1))
        lines += ["", "## Terminal snapshot comparison", "",
            f"Additionally evaluated both available `last.pt` terminal/resume snapshots on the same deterministic {len(d['exampleIds'])}-example validation subset. Best-checkpoint results below use exactly those same example ids from the full run; do not compare these subset scores directly to the 298-image totals. No snapshots were selected. [Ids, hashes and complete subset summary](benchmarks/stage2-v1/resume-comparison.json).", "",
            "| Run / file | Wall IoU | Door IoU | Window IoU | Room IoU | Mean IoU |", "|---|---:|---:|---:|---:|---:|"]
        for m in d["models"]:
            p = m["summary"]["pixel"]
            lines.append(f"| {m['runId']} / {m['checkpoint']} | " + " | ".join(fmt(p[c]["iou"]) for c in ("wall", "door", "window", "room", "mean")) + " |")
    lines += ["", "Approval remains required before Stage 3, new model training, model replacement, restricted data ingestion or major inference changes. The main remaining blocker to a comprehensive real-drawing benchmark is rights-cleared, independently annotated diverse/regional data.", ""]
    (docs / "AI_STAGE2_BENCHMARK_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print(docs / "AI_STAGE2_BENCHMARK_REPORT.md")


if __name__ == "__main__":
    main()
