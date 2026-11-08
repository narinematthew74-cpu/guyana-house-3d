"""Publish measured Stage 5A findings without training or promotion."""
from pathlib import Path
import collections
import json
import shutil
import statistics
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.architecture.benchmark import ROOT, dump


def read(path):
    data=Path(path).read_bytes()
    return data.decode('utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')


def main():
    work=ROOT/'.verification/stage5a';out=ROOT/'docs/benchmarks/stage5a-v1';out.mkdir(parents=True,exist_ok=True)
    result=json.loads((work/'geometry-v2/results.json').read_text())
    prod=json.loads((work/'production-v2/results.json').read_text())
    fixtures=json.loads((work/'intake-fixtures-v1/results.json').read_text())
    contracts=json.loads((work/'geometry-contracts-v1/results.json').read_text())
    desktop=json.loads((work/'desktop-stage3/report.json').read_text())
    viewer=json.loads((work/'geometry-v2/viewer-test.json').read_text())
    assert desktop['passed'] and viewer['passed'] and fixtures['passed'] and contracts['passed']
    assert '613 passed' in read(work/'frontend-tests.log') and '22 passed' in read(work/'backend.log')
    oracle={}
    for kind in ('real_geometry_rendered','synthetic'):
        rows=[r for r in result['oracleDiagnostics'] if r['kind']==kind]
        native={}
        for label in ('door','window','room'):
            scored=[r['nativeInstances'][label] for r in rows if r['nativeInstances'][label] is not None]
            p,g,t=[sum(r[k] for r in scored) for k in ('predicted','groundTruth','matched')]
            native[label]={'casesScored':len(scored),'predicted':p,'groundTruth':g,'matched':t,'f1':2*t/(p+g) if p+g else None}
        oracle[kind]={'cases':len(rows),'validHouses':sum(r['quality']['valid'] for r in rows),
                      'meanWallOccupancyIoU':statistics.mean(r['wallOccupancy']['iou'] for r in rows),
                      'nativeInstances':native}
    issue_counts=dict(collections.Counter(i['type'] for r in result['cases'] if r['proposalDiagnostics'] for i in r['proposalDiagnostics']['issues']))
    from shapely.geometry import LineString, Point
    from ghai.architecture.reasoning import POLICY
    reach_counts=collections.Counter()
    for row in result['cases']:
        if not row['proposalDiagnostics']:
            continue
        house=json.loads((work/'geometry-v2/cases'/row['id']/'baseline-house.json').read_text())
        walls={w['id']:w for w in house['walls']}
        segments={wid:LineString([w['start'],w['end']]) for wid,w in walls.items()}
        for endpoint in row['proposalDiagnostics']['quality']['disconnectedEndpoints']:
            wall=walls[endpoint['wall']];point=Point(wall[endpoint['end']])
            distance=min((s.distance(point) for wid,s in segments.items() if wid!=wall['id']),default=float('inf'))
            reach=min(POLICY['maxEndpointMoveM'],wall.get('thickness',.15)/2)
            reach_counts['total']+=1
            reach_counts['withinReach' if distance<=reach else 'outsideReach']+=1
    latencies=[r['reasoningSeconds'] for r in result['cases']]
    total_proposals=sum(r['proposalCount'] for r in result['cases'])
    total_selected=sum(r['simulatedAccepted'] for r in result['cases'])
    compact={k:v for k,v in result.items() if k not in ('cases','oracleDiagnostics','sourceHashes')}
    compact.update(caseCount=len(result['cases']),pendingProposals=total_proposals,
                   simulatedAccepted=total_selected,actualHumanReviewed=0,diagnosticIssueCounts=issue_counts,
                   oracleControl=oracle,meanReasoningSeconds=statistics.mean(latencies),maxReasoningSeconds=max(latencies),
                   metricUnavailable={'trueFootprintAccuracy':None,'trueSupportingWallAccuracy':None,
                                      'trueRoomClosureAccuracy':None,'humanCorrectionSeconds':None},
                   independentOriginalDrawingCount=0,endpointReachDiagnostics=dict(reach_counts))
    dump(out/'summary.json',compact)
    dump(out/'source-hashes.json',result['sourceHashes'])
    dump(out/'production-smoke.json',prod)
    dump(out/'fixture-intake.json',fixtures)
    dump(out/'geometry-contracts.json',contracts)
    dump(out/'oracle-diagnostics.json',result['oracleDiagnostics'])
    dump(out/'desktop-build-tree-failure.json',json.loads((work/'desktop/report.json').read_text()))
    dump(out/'desktop-stage3.json',desktop)
    visuals=out/'examples';visuals.mkdir(exist_ok=True)
    example='resplan-6717'
    for file in ('input.png','truth.png','prediction.png','difference.png'):
        shutil.copyfile(work/'geometry-v2/cases'/example/file,visuals/(example+'-'+file))
    shutil.copyfile(work/'geometry-contracts-v1/original-owned-fixture.png',visuals/'owned-geometry-fixture.png')
    dump(visuals/(example+'-inspection.json'),json.loads((work/'geometry-v2/cases'/example/'inspection.json').read_text()))
    base=result['comparison']['baseline'];candidate=result['comparison']['reviewPreview']
    lines=['# Stage 5A architectural intelligence preparation','',
           'Date: 2026-10-25. **No training, checkpoint replacement, production preprocessing change or user-project mutation.**', '',
           '## Outcome', '',
           'Built a stricter offline original-drawing intake, an isolated evidence-gated geometry proposal engine, regression comparisons, controlled geometry contracts and an offline inspection gallery. The selected model remains `R20261003-124349-commercial_compatible-quick`, SHA256 `'+result['selectedModelSha256']+'`.', '',
           f'**No recognition improvement or production deployment is recommended.** The 66 cached development cases produced {total_proposals} proposals and {total_selected} simulated edits; geometry and segmentation metrics are unchanged. Four full production-inference smoke cases also produced no proposals. The guardrails deliberately withhold unsupported edits. There are still **zero permissioned independent original drawings**, including zero Guyanese/Caribbean originals.', '',
           'A pre-change source ZIP preserved the existing dirty working tree. New work is under `ai/ghai/architecture`, `ai/experiments/stage5a`, Stage 5A tools/tests and these docs. Production modules, models, frontend source, correction persistence and reservation ledgers are checked against that snapshot. See [verification and recovery archives](benchmarks/stage5a-v1/verification.json).', '',
           '## 1. Evidence-based limitation diagnosis', '',
           '| Layer | Observed evidence | What this establishes |',
           '|---|---|---|',
           '| Preprocessing | Stage 4A largest-component crop removes valid rooms in ResPlan 10060; identity versus production-style replay wall IoU 0.8484 versus 0.5508 on the correlated real-derived cohort | Lost input cannot be recovered by a new segmentation checkpoint; do not deploy a new crop from this small cohort |',
           '| Segmentation | Stage 2 identical-input October 9 comparison loses wall/window IoU while improving door/room; Stage 4B uniform wall precision falls 0.9061 to 0.8929 despite mean IoU rising 0.7950 to 0.8398 | Per-class tradeoffs are real; their optimizer-level cause is not uniquely established |',
           '| Room extraction | Stage 4B native room F1 falls 0.6951 to 0.6726 while room pixel IoU rises 0.9437 to 0.9502 | Occupancy can improve while individual rooms remain poorly separated; a pixel average is insufficient |',
           '| Extraction representation | Existing extractor uses axis-aligned wall bands and connected regions; the one-hot truth control below still loses source instances | Rule/representation limitations persist with perfect input segmentation; thin/diagonal symbols and label policies need separate assessment |',
           '| Reconstruction | Current `_snap_axes`, `_join_walls`, inferred exterior roles, minimum wall lengths and opening clipping alter extracted geometry; 63/64 valid rendered houses have only 0.7654 endpoint connectivity diagnostic | Schema validity does not establish architectural correctness; exact causal attribution of each object still needs case review |', '',
           'Historical evidence: [Stage 2](AI_STAGE2_BENCHMARK_REPORT.md), [Stage 4A](AI_STAGE4A_PREPARATION_REPORT.md), [Stage 4B](AI_STAGE4B_TRAINING_REPORT.md). Their differently sampled/preprocessed cohorts must not be compared as a single accuracy trend. Rare-class sampling and extra wall/window loss weighting did not resolve Stage 4B regressions in the matched single-seed controls. Domain forgetting, resolution limits and loss tradeoffs remain hypotheses, not proven causes.', '',
           '### Perfect-segmentation diagnostic', '',
           'The existing extractor and HouseModel converter were run on one-hot ground-truth masks for 10 SHA-selected existing development renders and two frozen synthetic drawings. This is an oracle-input diagnostic, **not new AI inference or a fair cross-domain accuracy ranking**. Invalid/out-of-frame source labels make that class unavailable rather than being silently repaired.', '',
           '| Source cohort | Cases | Valid houses | Wall occupancy IoU | Door / window / room source-instance F1 |',
           '|---|---:|---:|---:|---|']
    for kind,values in oracle.items():
        f1=' / '.join(f'{values["nativeInstances"][c]["f1"]:.4f}' for c in ('door','window','room'))
        lines.append(f'| {kind} | {values["cases"]} | {values["validHouses"]} | {values["meanWallOccupancyIoU"]:.4f} | {f1} |')
    lines.extend(['',
        'With perfect segmentation, reconstructed wall fidelity remains below 1.0 and native room/other instance losses remain. This localizes a material downstream limit but does not isolate extraction from normalization numerically; they are still coupled in this control. All 12 controls reconstruct valid houses. Sources and native match IDs are retained in [oracle diagnostics](benchmarks/stage5a-v1/oracle-diagnostics.json).', '',
        '## 2. Dataset readiness, provenance and licensing', '',
        '| Source | Local readiness | Rights and format status |',
        '|---|---|---|',
        '| ResPlan | Existing derived geometry renders only; 64 previously used development examples reused | CC BY 4.0 derived vector data; original listing drawings excluded, attribution/takedown and release-review flags preserved |',
        '| CubiCasa5K | No local official original archive ingested | Repository license is CC BY-NC 4.0; older registry records NC-SA for the Zenodo archive, whose exact receipt remains unresolved. Conditional polygon-SVG adapter only |',
        '| FloorPlanCAD | No local official original archive ingested | Upstream annotations/site CC BY-NC 4.0 and underlying drawing ownership disclaimed. Only reviewed image-pixel COCO exports are supported, not native arbitrary SVG CAD curves |',
        '| User-linked FloorPlanCAD mirror | Not downloaded; quarantined | Prior review recorded license and test-origin split conflicts. Mirror card and Zenodo record could not be rechecked via the browser today; no relaxation or training use inferred |',
        '| Other permissioned originals | Receipt template and local COCO adapter ready for reviewed exports | Owner/source rights, intended benchmark use, annotation semantics and cross-source family grouping required |',
        '| Owned SVG/COCO fixtures and synthetic diagnostics | Both ingestion contracts pass; two generated geometry-source evaluations separate | Project-owned, explicitly marked synthetic; never substitute for original drawings |',
        '| Guyanese/Caribbean originals, scans/photos, commercial and multistorey original plans | Zero available independent examples | No recognition/generalization metrics or permission claims invented |', '',
        'Primary sources rechecked on 2026-10-25: [ResPlan](https://github.com/m-agour/ResPlan), [CubiCasa LICENSE](https://raw.githubusercontent.com/CubiCasa/CubiCasa5k/master/LICENSE), [FloorPlanCAD license and annotation format](https://floorplancad.github.io/). These records do not grant rights to unlicensed underlying drawings or authorize any download.', '',
        '`architecture.intake.ingest` wraps the existing Stage 4A staging/adapters and duplicate audit rather than duplicating conversion. It adds explicit original/derived/synthetic classification; intended benchmark uses and commercial restrictions; per-label coverage/representation; reviewed global building-family IDs across source namespaces; decode, image-dimension and EXIF orientation validation; unique object/relationship checks; metric-eligibility metadata; and atomic publication into a new versioned directory. Failed staging publishes no dataset. No masks are generated and every partition remains `trainingAuthorized:false`.', '',
        'Original files are byte-hashed before/after staging and remain untouched. Canonical partitions, exact/rotated perceptual duplicate checks and frozen benchmark exclusions are reused. `--references` checks other versioned manifests and globally reconciled family identities; legacy manifests without family metadata still require review. Bounding boxes and partial/unknown coverage cannot authorize pixel metrics or absent-object negatives. Perceptual matching is a screen, not proof that distinct plans are independent.', '',
        'The two successful persisted fixture ingestions exercise supported COCO polygons and CubiCasa polygon SVG with official-style split files. They are authored fixtures, not a validation of either full official archive. Unsupported native paths, RLE, coordinates and labels fail for reviewed conversion. No new files enter the prepared training collections. The 296 reserved final-test images/masks remain sealed; the reservation ledger is unchanged.', '',
        'Reproduction and receipt template: [offline workflow](../ai/experiments/stage5a/README.md), [template](../ai/experiments/stage5a/intake-receipt.template.json), [fixture intake receipts](benchmarks/stage5a-v1/fixture-intake.json).', '',
        '## 3. Isolated deterministic geometry reasoning', '',
        'The prototype operates on a copy of the existing HouseModel, preserving stable IDs, attributes, manual materials, dimensions, original annotations and project history. Its pending structured proposal bundle records base/evidence hashes, exact before/after object fields, heuristic reasons, and review status. The pure preview function requires selected proposal IDs, reviewer identity and timestamp; it verifies stale-data preconditions, proposal digests, stable IDs and geometry validity. Nothing writes to the editor, project repository or training queue.', '',
        '| Capability | Implemented behavior | Limitation |',
        '|---|---|---|',
        '| Endpoint connection | Extend an existing endpoint at most min(0.08 m, half wall thickness), along its current direction within 2 degrees, onto a unique nearby supporting segment; require at least 85% original-image ink sampling | Heuristic ink can be text/furniture; mandatory review. Estimated/supplied scale is not independently verified. No long gap filling, wall insertion or shape regularization |',
        '| Openings | Use exact existing source-to-3D bindings and source detection centre/axis; propose only a clearly better, unique valid wall with sufficient span | No new detection. Valid proximity is not true wall-association accuracy; ambiguous supports are withheld |',
        '| World position | Recompute bound offsets when a wall start moves so existing opening centres stay fixed; reject off-line, clipped, overlapping or invalid results | No automatic rescaling or inference rerun |',
        '| Structural checks | Duplicate/overlapping walls, interior crossings, disconnected endpoints, orphan/out-of-span openings, invalid room rings and room vertices far from walls | Crossings and open boundaries are review warnings; some represent valid T-junctions, open passages or verandas |',
        '| Room boundary repair | Detect invalid/inconsistent boundaries and retain original polygons | Do not close a room or invent enclosing walls without evidence |',
        '| Review and history | Original/pending/simulated preview stored separately with audit records; no mutation on empty selection | Benchmark approval is explicitly automated, not human approval or reviewed training data; production Stage 3 UI integration is deferred |',
        '| Multiple storeys | Existing application support retained; experimental edits withheld without per-floor transforms | No floor, stair, column, material or roof inferred from an absent class |', '',
        'Bundles label ink fractions/distances as heuristic evidence and leave calibrated probability null. Existing model softmax confidence is preserved in the original prediction files; it is not recalibrated or relabeled as architectural certainty.', '',
        'Controlled, owned geometry fixtures verify a 6 cm endpoint gap with visible support, a source-anchored orphan opening, missing image evidence and ambiguous walls. Expected proposal counts are 1/1/0/0 for those respective conditions. The supported rectangle fixture changes its explicit reference footprint IoU from 0 to 1 because its previously open wall network closes; this is **only a deterministic geometry contract**, not measured recognition accuracy on real houses. [Complete contracts](benchmarks/stage5a-v1/geometry-contracts.json).', '',
        '## 4. Development benchmark comparisons', '',
        'The main comparison reuses all 64 frozen Stage 4B selected-model development renders plus the same two generated sources. Original source pixels and cached prediction/GT artifacts are hashed; every cached HouseModel is reproduced from its saved annotation with a fixed timestamp. The two viewer choices share exactly the same segmentation, annotations and source-instance metrics. This intentionally isolates geometry; it is **full-frame cached Stage 4B input**, not an exact adaptive-production-preprocessing replay or fresh independent evaluation.', '',
        '| Cohort / variant | Cases | House valid rate | Endpoint connectivity diagnostic | Wall occupancy IoU | Mean closed enclosures |',
        '|---|---:|---:|---:|---:|---:|'])
    for label,values in (('Baseline',base),('Review preview',candidate)):
        for kind,s in values.items():
            q=s['reconstruction']
            lines.append(f'| {kind} / {label} | {s["cases"]} | {q["houseValidRate"]:.4f} | {q["meanEndpointConnectivityFraction"]:.4f} | {q["reconstructedWallOccupancyIoU"]:.4f} | {q["meanClosedWallEnclosures"]:.4f} |')
    lines.extend(['',
        '| Cohort, both variants | Wall IoU | Door IoU | Window IoU | Room IoU | Native door / window / room F1 |',
        '|---|---:|---:|---:|---:|---|'])
    for kind,s in base.items():
        pix=s['pixel']; native=s['nativeInstances']
        # Existing metric dictionary is keyed by class name, not class ordinal.
        scores=[pix[c]['iou'] for c in ('wall','door','window','room')]
        lines.append('| '+kind+' | '+' | '.join(f'{v:.4f}' for v in scores)+' | '+' / '.join(f'{native[c]["f1"]:.4f}' for c in ('door','window','room'))+' |')
    lines.extend(['',
        f'**{total_proposals} pending proposals, {total_selected} simulated edits; {len(result["regressions"])} new regression flags.** This is no demonstrated benefit. Diagnostic review finds {issue_counts.get("disconnected-endpoint",0)} disconnected endpoints, {issue_counts.get("room-wall-boundary-review",0)} room-boundary review flags and {issue_counts.get("interior-crossing-review",0)} interior crossings across all cases. Of the {reach_counts["total"]} disconnected endpoints, {reach_counts["outsideReach"]} have their nearest other segment outside the conservative reach; the remaining {reach_counts["withinReach"]} fail other direction/context requirements. Do not relax evidence thresholds merely to obtain positive benchmark numbers.', '',
        'The one existing invalid rendered house (ResPlan 15067, opening d10 past wall w20) is retained and remains invalid. Its unchanged failure is not labeled a new regression. All-case diagnostics include its support error; valid-only opening-support summaries remain zero. A first exploratory run exposed an adapter mismatch (`known` supplied-scale status), and a report condition mislabeled the pre-existing invalid case as a regression; both were corrected, tested and rerun as `geometry-v2`. The earlier version is retained as exploratory evidence.', '',
        'Regression checks cover new invalid houses, per-case wall occupancy loss greater than 0.005, connectivity loss, extra support errors, changed matched-opening coverage and matched centre-error increases above 1 px. Generation also rejects invalid/conflicting edits before simulation. Existing critical segmentation gates are unaffected because pixel outputs are identical. Passing these narrow checks is not permission to ship.', '',
        '**Unavailable accuracy:** independently reviewed complete footprint IoU, correct supporting-wall accuracy, room-closure/adjacency accuracy, absolute scale accuracy and measured human correction time remain null. Enclosure counts, vertex distances, warning counts and endpoint connectivity are diagnostics. Matched 3D opening centre errors are conditional on existing native instance matches, not true association or all-opening accuracy. No reduction in user labor is claimed.', '',
        '### Full production pipeline smoke', '',
        'Separately ran the unchanged selected checkpoint through `nn.infer.run` with default adaptive preprocessing on ResPlan 10060/10047 and synthetic 400001/400002. All four produced valid HouseModels; all original source hashes are unchanged. Proposals use the returned **prepared-sheet image and exact reconstruction frame**, preserving rectification/crop registration. No ground-truth segmentation score is invented for transformed outputs. All four produce zero proposals. [Results and preprocessing diagnostics](benchmarks/stage5a-v1/production-smoke.json).', '',
        '### Visual inspection', '',
        '[Offline interactive gallery](../.verification/stage5a/geometry-v2/index.html) contains two variants and all 66 cases, original/GT/prediction/error/proposal panels, per-case diagnostics, downloadable pending proposals and original/preview HouseModels, and actual HouseModel 3D orbit. No remote services are used. No magenta edits appear on this cohort because no supported changes were proposed.', '',
        'Retained example ResPlan 6717: derived vector geometry rendered locally, CC BY 4.0, Abouagour et al.; not a Guyanese original. Original input, truth, prediction and differences:', '',
        '![Derived drawing](benchmarks/stage5a-v1/examples/resplan-6717-input.png)',
        '![Ground truth](benchmarks/stage5a-v1/examples/resplan-6717-truth.png)',
        '![Existing prediction](benchmarks/stage5a-v1/examples/resplan-6717-prediction.png)',
        '![Recognition differences](benchmarks/stage5a-v1/examples/resplan-6717-difference.png)', '',
        '## 5. Hybrid recognition architecture feasibility', '',
        'Recommended direction: **retain the current U-Net as the structural baseline and add reviewed geometry proposals first**. Investigate an object specialist only after permissioned independent originals and consistent object labels exist. Separate models have not been run head-to-head here, so none is claimed to outperform this application.', '',
        '```mermaid', 'flowchart LR', '  A[Immutable original drawing] --> B[Versioned coordinate transform]',
        '  B --> C[Existing structural segmentation]', '  B --> D[Future approved object specialist]',
        '  C --> E[Common object and relationship representation]', '  D --> E',
        '  E --> F[Evidence and geometry checks]', '  F --> G[Pending review proposals]',
        '  G --> H[Existing correction history and 3D preview]', '```', '',
        'The future object branch is a design only; no new head, classes or weights were loaded. Exterior/interior wall role and footprint must remain unknown until supported, rather than automatically applying a convex hull to an open veranda.', '',
        '| Option | Compute and Windows compatibility | Maintainability/data needs | Assessment |',
        '|---|---|---|---|',
        '| Improve existing U-Net | Current 1.94 M parameter CPU model and packaged runtime already work; 256 px can omit thin detail | Least migration; original masks, label-policy audit and held-out styles required | Retain baseline; do not train again on the same narrow renders without a new approved scope |',
        '| Specialized object detector | Extra inference pass and image/tiling memory; latency/RAM unmeasured locally | Instance boxes/masks, orientation and wall-binding labels; separate calibration/versioning | Plausible door/window/stair/column research, not a demonstrated accuracy gain |',
        '| Segmentation plus deterministic geometry | Reuses local Python, Shapely and existing review/HouseModel contracts; measured prototype cost below | Clear provenance and reversible edits; meaningful topology references still needed | Best incremental architecture to investigate; this prototype is review-only and yielded no cohort improvement |',
        '| Larger vision model | No model chosen/profiled; desktop CPU/RAM/weights and offline packaging unmeasured | More version/licensing/testing complexity and still needs explicit geometry/review | Defer; no download, paid service or deployment recommended |', '',
        'Research precedent, not application validation: [CubiCasa5K multi-task floor-plan analysis](https://arxiv.org/abs/1904.01920) separates rich floor-plan targets; [FloorPlanCAD](https://openaccess.thecvf.com/content/ICCV2021/papers/Fan_FloorPlanCAD_A_Large-Scale_CAD_Drawing_Dataset_for_Panoptic_Symbol_Spotting_ICCV_2021_paper.pdf) combines raster and vector-graph reasoning; [SymPoint](https://arxiv.org/abs/2401.10556) processes CAD primitives. Their reported results on their own data do not establish superiority on this raster desktop workflow, and a vector-only specialist cannot be assumed to work on photographs.', '',
        '## 6. Guyanese and Caribbean readiness', '',
        'Regional requirements are supported by specific examples, not a measured prevalence claim: Guyana government descriptions include houses raised on columns and elevated two-storey options; the National Trust documents an open verandah at New Amsterdam State House. Caribbean flood-warning guidance also discusses raised houses and open underfloor spaces. These references guide annotation priorities; **no drawings or photos from them were used as AI data**. [Guyana housing project](https://dpi.gov.gy/40-houses-slated-for-construction-at-onderneeming/), [Ministry of Housing options](https://housing.gov.gy/2022/09/29/government-of-guyana-gog-ministry-of-housing-and-water-central-housing-planning-authority-chpa-expression-of-interest/), [National Trust example](https://ntg.gov.gy/monument/state-house-government-house-new-amsterdam/), [Trinidad and Tobago flood project](https://floodwarnings.gov.tt/faqs/).', '',
        '| Feature | Existing representation/reconstruction | Needed next |',
        '|---|---|---|',
        '| Elevated houses / open ground floor | HouseModel upper-floor elevation, columns and multi-level viewer exist; base ground is fixed at zero | Explicit level/surface elevations, section/height references and reviewed column/support mapping; never invent enclosing ground walls |',
        '| Exterior stairs | Existing straight Stair model and multi-sheet conversion when flight direction, floors and rise are known | Plan footprint, exterior/interior role, ascent direction, landing and floor relationships; unsupported/missing flight stays flagged |',
        '| Verandas/galleries | Space subtype metadata and room/slab representations available | Exterior-space/slab/railing relationships; open boundary policy distinct from enclosed rooms |',
        '| Concrete columns | Annotation/NormalizedPlan column geometry and HouseModel square posts supported | Current `to_house` does not emit columns from normalized shapes; reviewed conversion is a future separate change. Material cannot be inferred from the column label |',
        '| Mixed residential/commercial | Room/object metadata can preserve supplied use labels | Independent examples and explicit occupancy/function annotations; production network does not recognize building use |',
        '| Multistorey layouts | Existing registered level conversion and viewer retained | Building-family grouped sheets, measured elevations and registration truth; experimental geometry currently withholds multi-floor edits |', '',
        'The production classes remain background/wall/door/window/room. Stairs, columns, veranda identity, elevations and structural role have no new model predictions. Collect owner-permission receipts for entire building families, source style/capture metadata, label-coverage declarations, unknown attributes and versioned review status. Reserve original regional evaluation families before any future training. Existing room-count or synthetic slices are not regional substitutes.', '',
        '## 7. Performance and verification', '',
        f'The geometry-only run took {result["seconds"]:.2f} s including 12 oracle extractions, repeated reconstruction, source verification and disk/visual output. Mean proposal/preview processing per case was {statistics.mean(latencies):.3f} s, maximum {max(latencies):.3f} s. This is not neural inference latency; pairwise wall checks are quadratic and large commercial plans remain unprofiled.', '',
        f'The separate four-source production smoke took {prod["seconds"]:.2f} s wall and {prod["processCpuSeconds"]:.2f} process CPU s on this 12-logical-CPU Windows machine, PyTorch CPU limited to four threads/OpenCV one. Process peak working set was {prod["resourcesAtEnd"]["peakRssBytes"]/1024**2:.1f} MiB. These are diagnostic timings from this machine, not guaranteed interactive latency or a controlled before/after production performance claim. No GPU, optimizer, paid compute or new model was used.', '',
        '| Verification | Result |', '|---|---|',
        '| New intake/reasoning plus reused Stage 4A contracts | 83 passed (31 new Stage 5A cases, 52 reused); includes known-scale mapping and detached proposal-snapshot regressions |',
        '| Full safe Python regression | 422 passed, one skipped (optional Tesseract absent); optimizer-containing test files excluded |',
        '| Frontend | 613 passed in 40 files, typecheck and lint pass |',
        '| Backend | 22 passed; existing Starlette/httpx deprecation warning |',
        '| Owned persisted intake and geometry fixtures | Both adapters and four geometry contracts pass; zero original external drawings |',
        '| Actual unchanged production inference | Four valid HouseModels, original image hashes/pin unchanged |',
        '| Offline gallery | Nine browser checks pass: all 66 cases/two variants, images, proposal links, cohort labeling and actual 3D orbit |',
        '| Preserved Stage 3 Windows package | All 11 checks pass: local-service security, offline inference, correction/reclassification/3D, undo/redo, invalid recovery, original-image export, native close/restart persistence and backup |',
        '| Default build-tree package probe | Failed correction-frame assertion after basic import/3D checks; see below. Not represented as passing |', '',
        'Desktop packaging finding: the default smoke executable resolves its adjacent `frontend/src-tauri/target/release/runtime`, whose frontend build ID is `H35Nok6MXvIFeBp5_1hqV` and Python inference/conversion hashes differ from current source. Its imported project lacks the exact correction frame. The preserved `desktop-runtime/stage3` package uses build `lJPN9zKWKdMyMn0EjJC4O` and its inference/conversion files match current source; all 11 checks pass there. No package was rebuilt/replaced and the old build-tree artifact remains a known packaging limitation. The launcher chooses available runtime build timestamps, so do not infer that every copy beside an executable is current. Reconcile/version desktop artifacts in a separately reviewed packaging step.', '',
        'An initial test invocation also hit a pre-existing Windows temporary-directory `pytest-current` access error during cleanup. Workspace-owned `--basetemp` paths avoid it. The first new contract run found an incomplete multi-floor test fixture; it was corrected to a valid floor object, then the source-scale adapter regression was added and all contracts rerun. A final snapshot-isolation regression also verifies that mutating a returned proposal cannot change its original house or future policy; the final 83-case focused suite covers this last change, and all 66 saved proposal/HouseModel outputs replay identically. These failed probes remain in `.verification/stage5a`.', '',
        'Training-bearing test files excluded: `test_fine_tuning.py`, `test_feedback_training.py`, `test_cv_pipeline.py`. No dependency installation, system Python change, model import into production, selected-model update or final-test inference occurred. Final source/model/pin/frontend/reservation integrity and archives are recorded in [verification](benchmarks/stage5a-v1/verification.json).', '',
        '## 8. Recommendations and remaining limitations', '',
        '1. Obtain and review independent permissioned original building families, prioritizing Guyanese/Caribbean elevated/open-ground-floor, veranda, commercial and multistorey drawings. Reconcile archive-specific CubiCasa/FloorPlanCAD rights and native label semantics before any ingestion. Do not release sealed final-test data for routine development.',
        '2. Audit annotation policy: structural wall bands versus CAD lines, missing labels versus negatives, room instance separation, source scale and source-to-3D object relationships. Review the rejected Stage 4B samples rather than silently repairing their rings.',
        '3. Compare whole-footprint-preserving preprocessing independently on originals. The known crop problem remains unresolved in production; neither an identity switch nor aggressive cropping is approved by this report.',
        '4. Before production geometry integration, obtain independently reviewed wall graphs, opening-wall links, room boundaries and exterior footprints; measure human acceptance/rejection and correction time. The present conservative heuristic yielded no benefit on available recognition cases.',
        '5. If approved, integrate a user-controlled proposal review through existing Stage 3 correction/history transactions with per-floor transforms. Resolve the stale build-tree runtime separately. Preserve all original predictions and manual properties.',
        '6. Only after those prerequisites, review a bounded specialized-detector or multi-task-head research proposal with explicit data, CPU/RAM budgets, seeds and no-regression gates. Separate model superiority and larger-model feasibility are untested; no new training is authorized by Stage 5A.', '',
        '**Review required before any major model architecture change, neural training, preprocessing deployment or production model replacement.** Current production remains on its original checkpoint.'])
    # Correct source ordering description in the final text, independent of table layout.
    text='\n'.join(lines).replace('10 SHA-selected existing development renders','10 deterministically source-ID-selected existing development renders')+'\n'
    (ROOT/'docs/AI_STAGE5A_ARCHITECTURE_REPORT.md').write_text(text,encoding='utf-8')
    print('Stage 5A report and retained evidence written')


if __name__=='__main__':
    main()
