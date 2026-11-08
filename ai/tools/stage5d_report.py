"""Publish measured Stage 5D findings only after all required evidence exists."""
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,WORK,read,dump,sha,protected


def log(name):
    data=(WORK/name).read_bytes()
    return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig')


def main():
    n=protected()
    audit=read(WORK/'evaluation-audit-v1/audit.json')
    data=read(WORK/'objects-v1/summary.json')
    viewer=read(WORK/'inspection-v2/summary.json')
    browser=read(WORK/'inspection-v2/viewer-test.json');assert browser['passed']
    annotations=read(WORK/'annotation-review-v1/verification.json');assert annotations['passed']
    profile=read(WORK/'profile-v1/results.json')
    desktop=read(WORK/'desktop-verification.json');assert desktop['passed']
    assert '95 passed' in log('python-regression.log')
    assert '613 passed' in log('frontend-tests.log') and '22 passed' in log('backend-tests.log')
    assert '15 passed' in log('contracts-final.log')
    counts=data['counts'];s=audit['sensitivity'];crop=viewer['cropping'];small=viewer['input256ProjectedThinnerBoxDimension']
    doc=ROOT/'docs/benchmarks/stage5d-v1';doc.mkdir(parents=True,exist_ok=True)
    summary={'schema':'ghx.stage5d-summary/1','evaluation':{k:v for k,v in audit.items() if k!='cases'},
        'dataset':{k:v for k,v in data.items() if k not in ('excludedFromCoco','objectRejections')},
        'excludedCocoSources':len(data['excludedFromCoco']),'invalidObjectGroups':len(data['objectRejections']),
        'cropping':crop,'sizeAt256':small,'annotationVerification':annotations,'performance':profile,
        'desktop':desktop,'protectedFilesUnchanged':n,'trainingPerformed':False,'productionChanged':False,
        'tests':{'pythonRegressionPassed':95,'stage5dContractsIncluded':15,'stage5dContractsFinalRerun':15,
                 'frontendPassed':613,'backendPassed':22,'viewerFilterCombinations':18},
        'deploymentRecommended':False,'newDependenciesInstalled':False,'pretrainedWeightsDownloaded':False}
    dump(doc/'results-summary.json',summary)
    dataset_table='\n'.join(f"| {split} | {counts[split+':sources']} | {counts.get(split+':eligibleSources',0)} | {counts.get(split+':eligible:door',0)} | {counts.get(split+':eligible:window',0)} |" for split in ('train','validation','test'))
    metric_table='\n'.join(f"| {label} | {mode} | {s[label+':'+mode]['matched']} | {s[label+':'+mode]['precision']:.4f} | {s[label+':'+mode]['recall']:.4f} | {s[label+':'+mode]['f1']:.4f} |" for label in ('door','window') for mode in ('polygon:0.5','axis-box:0.5','polygon:0.25','polygon:0.1','maximum-cardinality'))
    phase_table='\n'.join('| '+r['sourceId']+' | '+' | '.join(f"{r['profile']['phases'][p]['seconds']:.3f}" for p in ('modelInitialization','imageDecode','imagePreparation','neuralInference','geometryExtraction','houseReconstruction'))+f" | {r['profile']['totalProductionSeconds']:.3f} |" for r in profile['rows'])
    text=f'''# Stage 5D: architectural recognition redesign

Date: 2026-10-25. **Investigation and isolated research tools completed. No neural training, new model dependency, weight download, model promotion, production preprocessing change or application deployment.**

Keep the selected U-Net `R20261003-124349-commercial_compatible-quick`, SHA256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`.

The weak opening scores reflect genuine recognition loss plus resolution, cropping and extraction limitations. They are not primarily an IoU matcher bug. A hybrid opening detector is a justified **research comparison**, not an established improvement or a deployment-ready replacement. Fix the annotation contract and preserve full-image coverage before testing any new architecture.

[Machine-readable measured results](benchmarks/stage5d-v1/results-summary.json) accompany this report. Licensed images, native exports and galleries remain in `.verification/stage5d`, outside the production payload.

## Evaluation correctness and root causes

Re-scored all **64** frozen original CubiCasa official-test outputs without re-running their network or changing their metric definitions. Pixel IoU is pixel segmentation agreement; native F1 is grouped source-aperture polygon instance matching after geometry extraction, not COCO AP or calibrated model confidence. Door references cover 64 cases/681 objects; windows 63 cases/565 objects. Unavailable annotation classes remain unavailable, never verified negatives.

| Category | Matching diagnostic | Matches | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|
{metric_table}

All existing native match records reproduced exactly. Independent maximum-cardinality matching produces the same 15 door and 53 window matches at IoU 0.5. Ground-truth self-matching passes. Switching polygons to their bounding boxes changes neither headline score. A permissive 0.1 IoU still yields very weak results. These controls establish matching strictness is not the main cause; they do not replace the frozen protocol or justify tuning against this exposed test set.

Production emits only **41 doors** against 681 references. Even perfectly localizing every emitted door would bound F1 at 0.1136 with that count. There are 438 predicted windows against 565 references, only 53 matched. Rendered ResPlan versus original CubiCasa pixel IoU for this unchanged checkpoint differs sharply: door 0.6701 versus 0.0374, window 0.7248 versus 0.1393. This supports a domain/representation mismatch; it does not isolate its causal contribution from preprocessing or annotations.

Coordinate checks retain official `F1_scaled.png` native SVG coordinates. Exact original-to-prepared matrices and rounded per-axis reference resize factors are preserved. Maximum algebraic transform round-trip error is {audit['transformRoundtripMaxPx']:.3g} px. This is a numerical registration check, not proof of physical scale or camera calibration. The export also rehashes original sources and re-parses all converted examples against their original SVGs. Visual source/image overlays provide a complementary check.

The [official loader](https://github.com/CubiCasa/CubiCasa5k/blob/master/floortrans/loaders/svg_utils.py) reads native direct semantic polygons and labels door apertures rather than complete swing artwork. Our source coordinates retain floating-point precision; upstream raster routines round coordinates. Decorative door-panel/control polygons must not be counted as extra instances. Grouped multipart source objects remain one instance. ViewBox resizing is not applied. Partial, invalid, transformed or absent classes require annotation review; the mere presence of some labels does not prove exhaustive annotation of every visible object.

Independent geometric visibility checks on the 64 evaluated frames found **{crop.get('door:fully-unseen',0)}/681 doors** and **{crop.get('window:fully-unseen',0)}/565 windows** completely outside the production content crop. Partly unseen, including fully unseen: {crop.get('door:partly-unseen',0)} doors and {crop.get('window:partly-unseen',0)} windows. Crop intersections use continuous source polygons, not a newly measured detector accuracy. Production cropping remains unchanged; whole-footprint recognition is a required experimental control.

Projected thin bounding dimensions at input 256 fall below 2 px for **{small.get('door:below2px',0)}/681 doors** and **{small.get('window:below2px',0)}/565 windows**; {small.get('door:below1px',0)} doors fall below 1 px. These are geometric projections, not model detections. They support testing higher spatial resolution and tiling, not assuming a larger backbone fixes lost detail.

Current extraction applies argmax, thickness-scaled minimum area/length, wall support and merging rules. Doors additionally need swing-arc evidence >=0.5 or become plain passages. Axis-oriented wall bands can reject oblique geometry. Combined `door + opening` matching gives only {s['door:including-plain-passages']['matched']} matches among {s['door:including-plain-passages']['predicted']} predictions, F1 {s['door:including-plain-passages']['f1']:.4f}; silently renaming passages would add false detections. Source-truth controls from Stage 5C already produced imperfect F1 even without neural error (door 0.4421, window 0.7143 over six validation examples), showing that perfect segmentation does not guarantee faithful extracted objects.

Three new **validation-only** controls use live float32 outputs, not quantized replay probabilities. Before wall/swing gates, simple argmax components match zero source doors in all three cases. Lowering the binary door-channel cutoff to 0.2 still has zero true-positive door pixels in colorful/1261. Other cases trade recall against extra pixels; this is diagnostic evidence of network failure as well as extraction loss, not a tuned production threshold. Confidence filtering at 0.75 on frozen outputs raises window F1 to {s['window:confidence-filter:0.75']['f1']:.4f}, but reduces door F1 to {s['door:confidence-filter:0.75']['f1']:.4f}. No threshold is promoted, and no calibrated percentage is invented. Validation probe detail: [float32 controls](../.verification/stage5d/profile-v1/results.json).

## Visual error inspection

Open the [offline recognition inspector](../.verification/stage5d/inspection-v2/index.html). It reuses the existing HouseModel renderer and shows original RGB drawing, source labels, production predictions, pixel differences, object TP/FP/FN overlays, match/confidence details, final geometry and orbitable 3D walls/openings. Filters cover building style, door/window category and error type. Original image bytes remain unchanged; display rasters are explicit resizes.

Representative [door](../.verification/stage5d/inspection-v2/door-representatives.jpg) and [window](../.verification/stage5d/inspection-v2/window-representatives.jpg) sheets were visually inspected across all three styles. In high_quality_architectural/1590, the same aperture appears as a missed source door and an extra predicted window. Colorful/3598 shows merged/oversized window geometry and a missed narrow window. High_quality/20197 includes an accurately aligned door TP; high_quality/5774 has an unmatched box by the stair/door area. Some unmatched boxes lie on plausible symbols, so a metric false positive can reflect localization, classification or annotation incompleteness rather than a confirmed nonexistent object. No door hinge, subtype, occlusion or physical dimension is inferred from these sheets.

## Dataset integration and annotation quality

Used only the existing authorized noncommercial research dataset. The original 5000-source archive and all official split lists are unchanged. **4976 main converted examples** were rehashed and re-parsed for this export. The separately audited oversized supplement is excluded. The 23 malformed-column rejections remain excluded and unchanged; Stage 5C documents their exact causes. No new source acquisition occurred.

| Official split | Converted source records | Eligible COCO images | Door instances | Window instances |
|---|---:|---:|---:|---:|
{dataset_table}

The [native export summary](../.verification/stage5d/objects-v1/summary.json) records exclusions and review flags. `objects.jsonl` retains original source parts, exact coordinates, semantic group IDs, class eligibility, source/image hashes, label metadata and unknown occlusion. Derived AABB and minimum rotated envelopes are explicitly marked derived. COCO files reference original images, with source-grounded polygons/boxes only. Multipart objects stay grouped. Holes are retained natively; polygon-only COCO withholds hole-bearing cases instead of silently filling them. Invalid/out-of-frame objects are rejected without clipping or repair. Classes lacking trustworthy complete references are withheld from COCO, so unlabelled openings do not silently become negatives. {len(data['excludedFromCoco'])} sources are excluded from COCO for completeness/geometry/duplicate reasons; they remain auditable native records.

The native geometry guards reject {len(data['objectRejections'])} opening groups without repairing their polygons or clipping them into frame. Review flags also identify {data['reviewFlags'].get('loose-axis-box',0)} loose axis-aligned envelopes and {data['reviewFlags'].get('narrow',0)} very narrow native boxes. These are annotation/representation diagnostics, not physical errors or calibrated confidence.

Known duplicate-family sources ({data['knownDuplicateSourcesQuarantinedFromTraining']} members across official partitions) are quarantined from future training eligibility; all 64 previously benchmarked drawings and official held-out partitions stay excluded. Existing reservation ledgers are unchanged. This rules out known scoped overlaps, not unknown building-family leakage. Repeat near-duplicate screening against the **actual future chosen pool**, including rotations and external compatible data, before any optimizer is approved. Do not infer global building independence from canonical split labels.

Full derived consistency verification checked **{annotations['cocoAnnotationsIndependentlyChecked']} COCO annotations**, image links, source partitions, category IDs, exact segmentation vertices, box containment and union area. Visual annotation sheets cover nine deterministic official-training sources across [colorful](../.verification/stage5d/annotation-review-v1/colorful.jpg), [high quality](../.verification/stage5d/annotation-review-v1/high_quality.jpg), and [architectural](../.verification/stage5d/annotation-review-v1/high_quality_architectural.jpg). No unlabelled full swing boxes, hinge locations or occlusion labels were fabricated.

The 1024-pixel / 256-overlap coverage study assigns {annotations['tiling1024Overlap256']['assignedWhole']} complete training objects to a containing tile and flags {annotations['tiling1024Overlap256']['oversizeOrNoCompleteTile']} for whole-frame fallback/review. Coverage and coordinate contracts are implemented; **a detector-specific tile/loss exporter is not yet implemented**. Every overlapping tile must label all complete visible targets, with ignored loss regions or full-tile exclusion for partial targets. Selecting just one primary tile per object and treating the rest as background would be wrong. Stairs/columns and source room subtypes remain preserved metadata, not fabricated production classes.

## Recommended hybrid architecture

Keep semantic segmentation for wall occupancy and room interior/boundary evidence. Preserve exterior/interior wall and building-footprint labels as unknown until supported by validated annotation or explicit reviewed geometry. Instance segmentation may help separating touching rooms or overlapping symbols, at higher mask annotation/inference cost. Start specialized **object detection for source door/window apertures**; stairs and columns need separate class-mapping readiness and evaluation before training. Deterministic algorithms handle coordinate registration, wall graph construction, supported opening spans, topology and reconstruction validation. People resolve ambiguous structures and scale through the existing correction editor.

```mermaid
flowchart LR
 A[Immutable original image] --> B[Whole-image structural evidence]
 A --> C[Experimental full-coverage tiled opening detector]
 B --> D[Registered geometric evidence]
 C --> D
 D --> E[Wall associations and geometry validation]
 E --> F[Human corrections with stable IDs]
 F --> G[Existing SheetAnnotation and NormalizedPlan]
 G --> H[Existing editable HouseModel]
```

The interface prototype lives in `ghai.realworld.stage5d_contracts`: complete-image tile windows; exact tile-to-original projection; source/model IDs and uncalibrated optional scores; conservative supporting-wall candidates. Unsupported and ambiguous associations require review. No wall is invented, no input correction is mutated, and a unique nearby wall is still not proof of correct orientation. Actual hybrid fusion, duplicate suppression and application integration remain next-stage work.

Future fusion must project an opening's oriented span onto a validated wall, check bounds and overlap, preserve uncertain competing evidence, and retain source IDs for reversible edits. Human-reviewed corrections take precedence. Unsupported stairs/columns stay outside the current production output; the existing normalized schema can retain experimental evidence separately. The existing normalization/reconstruction engine and Stage 3 persistence/undo workflow are reused; they are not rebuilt or bypassed.

## Detector feasibility and licensing comparison

This is a source/documentation review, **not a detector benchmark**. No detector weights or package were installed. COCO-pretrained networks have no established architectural-symbol accuracy here; they require correctly labelled adaptation and independent evaluation.

| Candidate | Capability / small-object consideration | Size / Windows options | CPU and GPU evidence | Rights / integration |
|---|---|---|---|---|
| Original YOLOX-Nano / Tiny | Anchor-free boxes; source aperture targets fit the task; thin targets still need high resolution/tiles | 0.91M / 5.06M parameters; about 3.6 / 20.2 MB FP32 parameter storage, excluding graph/metadata | Local latency unmeasured; ONNX/OpenVINO CPU and TensorRT GPU export paths documented | Apache-2.0 original code; smallest proposed research comparison; pinned dependency compatibility with this PyTorch remains unverified |
| Original RT-DETR R18 / v2-S | Set-based detector with global context; sliced inference supported; narrow-symbol localization must be tested | About 20M parameters, about 80 MB FP32 parameter storage; PyTorch/ONNX deployment work needed | Published speed uses T4/TensorRT, not this CPU; no local latency claim | Apache-2.0 original implementation; greater likely memory/integration cost |
| Ultralytics YOLO11n detection / OBB / instance masks | Convenient task variants; rotation and masks available, but no existing architectural skill is implied | Export options documented; separate task-specific weights and annotations | Vendor CPU/GPU benchmarks are not this application's timings | AGPL-3.0 / vendor enterprise terms; review obligations before private integration; no package or paid licence authorized |
| Higher-resolution current segmentation | Direct resolution/control comparison without presuming detection wins | Existing Windows PyTorch stack; feature memory grows roughly with pixel count | New latency/accuracy needs measurement; current weights trained at 256 | Existing model/source rights retained; CubiCasa-derived fine-tuning would still be research-only |
| Instance masks / multi-scale tiled detection | Can separate overlapping objects and retain oriented aperture shape | More annotation, merging and memory complexity | Slicing adds per-tile compute; not automatically faster | Each selected implementation and weight lineage needs its own rights review |

Published parameter sizes/export capabilities: [original YOLOX](https://github.com/Megvii-BaseDetection/YOLOX), [original RT-DETR](https://github.com/lyuwenyu/RT-DETR), [YOLO11 task documentation](https://docs.ultralytics.com/models/yolo11/). These rows summarize source capabilities; small-object suitability and relative CPU burden are engineering hypotheses. FP32 storage is parameter count times four bytes, not downloaded artifact size or RAM measurement. Ultralytics describes its AGPL/enterprise alternatives on its [licensing page](https://www.ultralytics.com/license). A permissive original RT-DETR implementation and an Ultralytics wrapper are not interchangeable licensing choices.

For a later Windows deployment, evaluate CPU PyTorch versus approved ONNX Runtime CPU/OpenVINO, and optionally CUDA/TensorRT for compatible NVIDIA GPUs or DirectML after operator validation. Provider availability does not establish model compatibility or a speedup; see [official execution-provider documentation](https://onnxruntime.ai/docs/execution-providers/). These are proposals only: no runtime dependency was introduced. Slicing is also an established investigation path in [SAHI](https://github.com/obss/sahi); we implemented only our own tested coverage/coordinate contract, without installing it.

## Performance and timeout investigation

Three new validation cases, two Torch threads / one OpenCV thread, same production checkpoint and existing preprocessing/extraction. These experimental process settings were not deployed. Per-call cold interpreter/library import is excluded; model construction/loading is included. Host contention was uncontrolled.

| Validation source | Model load s | Decode s | Preparation s | Neural s | Extraction s | Reconstruction s | Whole call s |
|---|---:|---:|---:|---:|---:|---:|---:|
{phase_table}

Additional rectification, deskew, normalization, serialization and memory readings are retained in the JSON. Colorful/1261 used 24.281 process CPU seconds across 187.332 wall seconds; scheduling/host contention is substantial. One of three calls exceeded the 180-second HTTP **reference**, but these batch probes enforce no HTTP deadline and do not establish an HTTP timeout rate. Peak RSS includes the interpreter and diagnostics. No GPU is present; GPU memory is null rather than an invented zero measurement.

Prior 64-case Stage 5C baseline timings remain relevant cached evidence: mean call 20.111 s, p95 40.030 s; geometry extraction mean 10.210 s versus neural inference 0.251 s. The Stage 5C restoring vectorized swing-arc prototype preserved exact outputs on two validation cases, with exploratory call-time reductions, but remains outside production and needs a full unchanged-output regression and controlled-load study. No cropping, reduced resolution, discarded rooms, service timeout change or cache deployment was used to claim speed gains.

A specialized model **could worsen total performance** through high-resolution/tile count and additional model load. It could improve the pipeline if it replaces expensive swing-search work while preserving validity. Neither is measured yet. Required future measurements: cold/warm sessions, per-tile neural/merge/fusion time, process CPU and peak memory, concurrent request bounds, and real enforced HTTP deadlines on fixed drawings. Do not add detector time to a vendor GPU benchmark and call it this CPU's predicted latency.

## Proposed experiment, resource expectations and promotion gates

The [versioned detector proposal](../ai/experiments/stage5d/detector-proposal-v1.json) is **non-executable and disabled**. Recommend original Apache-2.0 YOLOX-Nano first after a pinned dependency/annotation review, with RT-DETRv2-S as a later separately approved comparison. Neither architecture is proven superior on these plans. Test full-image coverage/higher resolution separately from detector choice so improvement can be attributed.

For future approval only: one seed-42 research pilot; <=256 eligible official-training source drawings, <=64 validation sources; 1024 input/tile side, 256 overlap; microbatch 2, accumulation to effective batch 4; conservative transferred-weight learning-rate ceiling 1e-5; paired right-angle rotations/mirrors and mild photometric changes. No destructive crop, mosaic, mixup or erasure. Checkpoint every 50 updates; stop at 200 updates or 30 minutes, or two non-improving validation checks. Baseline and preprocessing variants use identical held-out cases; threshold selection uses validation only. All detector checkpoints would be unique research paths and cannot replace the selected U-Net.

Planning estimate, **not measured detector resource use**: an 8 GiB CUDA GPU and 16-32 GiB host RAM are a reasonable starting configuration for 1024-input microbatches; actual memory and throughput need a bounded approved setup check. Reserve roughly 10 GiB additional research disk for an isolated GPU environment/checkpoints and a bounded on-demand tile cache, subject to a package-size check. Do not materialize the entire high-resolution tile corpus by default. Do not download pretrained weights or install dependencies under this proposal. The current i5-1335U / ~15.65 GiB CPU-only laptop remains suitable for export, inspection and existing inference; do not launch the GPU proposal unchanged on it. A CPU-only training budget must be separately revised after a bounded throughput check. No paid compute is proposed or used.

Use AP50/AP50:95 and small-object AP for a future detector, plus source-native polygon/oriented localization, precision/recall by class/style/size, full-footprint retention and geometry validity. Preserve existing wall/window tolerances and require no new invalid retention house. Require meaningful independently tested improvement in both openings, not just an aggregate average; one pilot cannot prove reproducibility. Existing exposed test images remain legacy comparisons; freeze additional untouched test examples before development. Do not use test outcomes for architecture or threshold search.

Ground truth does not independently supply correct wall connectivity, complete building footprint, physical dimensions, hinge/orientation, source wall association, user correction effort or all true room closures. Keep these unavailable as accuracy claims. Generated connectivity/closure and HouseModel validity are diagnostics, not architectural fidelity. Plan a separately permissioned timed correction study and labelled structural evaluation for those targets. No Guyanese/Caribbean original cohort was found; generated CAD fixtures are not regional accuracy evidence.

## Rights, tests and next stage

CubiCasa originals, derivatives and this study stay **noncommercial research only**. The retained [official archive record](https://zenodo.org/records/2613548) specifies CC BY-NC-SA 4.0; the [repository notice](https://github.com/CubiCasa/CubiCasa5k) specifies CC BY-NC 4.0. Stage 5B acquisition receipts/notices and hashes remain local; this stage downloaded neither data nor weights. A permissive detector code licence does not grant commercial rights to CubiCasa data or authorize deploying research-derived checkpoints. Obtain appropriate rights-holder authorization and separate deployment approval before commercial inclusion. ResPlan's derived-vector and original-image rights remain distinct as documented previously.

Verification completed: **95 focused Python regression tests**, including 15 Stage 5D contracts and existing recognition/reconstruction/benchmark contracts; **613 frontend tests**, **22 backend tests**; **18 browser filter combinations** and offline 3D inspection passed. A final 15-contract rerun follows the tile-helper refinement. The Python suites used here contain no training runs. An initial guard test found that a checkpoint-suffixed directory could be created within the allowed research output root; the output guard now rejects checkpoint/executable suffixes, and the corrected tests pass. Existing Vite/Starlette warnings are retained in logs; no dependency was changed to silence them.

The first final-seal attempt flagged 15 `.pt` files created by existing runtime/recovery tests. Inspection confirmed they are only 1-37 byte dummy fixtures, not neural checkpoints. The final guard records their hashes and checks that only these tiny pytest fixtures are present; real production and Stage 5C checkpoint hashes are still verified independently.

All {n} protected files remain unchanged, including checkpoints, production preprocessing, service code and reservation ledgers. Four canonical/build/portable/installed payloads each match their 338-file identity and 84 current production source files; all three executables retain the Stage 5C hash. No native package rebuild or UI rerun was necessary for these isolated research-only additions; the exact previously UI-tested payloads were reverified. Existing project files/backups were not edited. Source checkpoints before/after changes are recorded in [final verification](benchmarks/stage5d-v1/verification.json).

Next stage: review these findings and label semantics; approve an isolated detector dependency/weight choice; implement partial-target training losses and deterministic fusion adapters; freeze an untouched evaluation cohort; then explicitly authorize one resource-bounded pilot. Evaluate the complete reconstructed houses and correction burden before any model or performance-component deployment. **Stop here: no training or deployment is authorized by Stage 5D.**
'''
    (ROOT/'docs/AI_STAGE5D_RECOGNITION_REDESIGN_REPORT.md').write_text(text,encoding='utf-8')
    print('Stage 5D measured report generated; no training or deployment')


if __name__=='__main__':main()
