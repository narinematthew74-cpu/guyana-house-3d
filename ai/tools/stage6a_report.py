"""Render the final auditable Stage6A report from immutable evaluation artifacts."""
from pathlib import Path
import sys,json
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import ROOT,WORK,PREVIOUS,read,dump,sha,protected

def pct(v):return 'unavailable' if v is None else f'{v*100:.2f}%'
def num(v):return 'unavailable' if v is None else f'{v:.3f}'
def compact(value):return {k:compact(v) for k,v in value.items() if k!='rows'} if isinstance(value,dict) else value

if __name__=='__main__':
    protected();r=read(WORK/'evaluation-report-v1/results.json');a=read(WORK/'analysis.json');q=read(WORK/'quality-metrics.json');o=read(WORK/'opening-diagnostics-v1/results.json');g=read(WORK/'frontend-geometry.json');wd=read(WORK/'wall-diagnostics.json')
    frozen=read(WORK/'frozen.json');perf=read(WORK/'performance-v1/results.json');prod=read(WORK/'production-performance-v1/results.json');native=read(WORK/'desktop-native/report.json');s=r['summary']['pooled'];cmp=a['comparisons']['A-to-C']['pooled'];ps=a['performance']['summary']
    geom={row['sourceId']:row for row in g['rows']};paired=[]
    for row in r['rows']:
        paired.append({'sourceId':row['sourceId'],'cohort':row['cohort'],'style':row['style'],'outputs':{
            mode:{'wallSegmentationIoU':output.get('recognition',{}).get('perClass',{}).get('wall',{}).get('iou') if output.get('recognition') and output['recognition']['perClass']['wall'] else None,
                'wallOccupancyIoU':output['reconstructionMetrics']['wallOccupancyIoU'],'roomOccupancyIoU':output['reconstructionMetrics']['roomOccupancyIoU'],
                'pythonValid':output['reconstructionMetrics']['quality']['valid'],'strictCorrectionValid':geom[row['sourceId']]['outputs'][mode]['correctionValidatorPassed']} for mode,output in row['outputs'].items()}})
    strict={}
    for mode in 'ABCD':
        values=[(row['outputs'][mode]['reconstructionMetrics']['wallOccupancyIoU'] if geom[row['sourceId']]['outputs'][mode]['correctionValidatorPassed'] else 0.) for row in r['rows'] if row['outputs'][mode]['reconstructionMetrics']['wallOccupancyIoU'] is not None]
        strict[mode]={'eligibleMasks':len(values),'wallOccupancyIoUWithStrictBlockedHousesZeroed':float(np.mean(values)),
            'note':'Secondary operational gate: raw original strict correction validator, no optional numeric repair. Not architectural accuracy.'}
    out=ROOT/'docs/benchmarks/stage6a-v1';out.mkdir(parents=True,exist_ok=True)
    summary={'schema':'ghx.stage6a-summary/1','localDate':'2026-10-26','productionChanged':False,'trainingRuns':0,'neuralNetworkTrainingRuns':0,'deploymentRecommended':False,
        'trainingRunDefinition':'Zero research/neural-network experiments. One existing synthetic classical-classifier unit-test fixture fit ran in the additional compatibility suite; disclosed separately, no candidate promotion or production use.',
        'legacyClassicalTestFixtureFits':1,
        'productionModel':read(ROOT/'ai/runs/active-model.json'),'frozenConfigurationSha256':sha(WORK/'frozen.json'),
        'cohorts':r['summary'],'pairedComparisons':compact(a['comparisons']),'byStyle':a['byStyle'],'pixelPrecisionRecall':a['pixelPrecisionRecall'],
        'quality':q['summary'],'wallDiagnostics':wd['summary'],'geometryDiagnostics':a['geometryDiagnostics'],
        'strictFrontend':g['summary'],'strictAdmissibleWallOccupancy':strict,'openingGeometry':o['actualFinalGeometry'],'fixedOpeningControls':o['summary'],
        'workerPerformance':ps,'freshBrowserRequests':[{'sourceId':row['sourceId'],'requestSeconds':row['requestSeconds'],'automatedImportToPreviewSeconds':row['automatedImportToPreviewSeconds'],
            'peakWorkerRssBytes':row['worker']['profile']['resources']['peakRssBytes'],'timedOut':row['timedOut']} for row in perf['rows']],
        'sameSourceInstalledProductionPerformance':prod,'nativeProductionInferenceSeconds':native['inferenceSeconds'],'repeatability':a['repeatability'],'fullCoverageCases':a['fullCoverageCases'],'coveredSourcePixels':a['coveredPixels'],
        'pairedDrawings':paired,'unavailableAccuracyMetrics':['independent building footprint','room closure','junction graph connectivity','complete-house 3D','surveyed dimensions','regional generalization'],
        'tests':{'pythonStageRegression':187,'additionalLegacyCompatibility':101,'pythonTotal':288,'frontend':613,'backend':22,'numericJsContracts':6,'frontendGeometryOutputs':304,'offlineInspector':True,'nativeInstalledAcceptance':True,'typecheck':True,'lint':True}}
    dump(out/'results-summary.json',summary)
    lines=[
        '# Stage 6A — Full-plan preservation and structural reconstruction',
        '',
        'Completed 2026-10-26 (America/Guyana). **Isolated research completed; production integration and deployment are not recommended or enabled.** No research/neural-network training, checkpoint replacement, preprocessing change in production, paid service, dataset acquisition or user-project migration was performed. One legacy classical-classifier unit-test fixture fit ran in disposable test data; the scope exception is disclosed in section 9.',
        '',
        f'Unchanged-weight full-plan processing increased mean wall segmentation IoU from **{pct(s["A"]["segmentation"]["wall"]["meanIoU"])} to {pct(s["C"]["segmentation"]["wall"]["meanIoU"])}**. Experimental C wall-occupancy IoU increased from **{pct(s["A"]["wallOccupancyIoU"])} to {pct(s["C"]["wallOccupancyIoU"])}**. C passed the existing strict correction validator on 76/76 drawings. However, wall-band fragmentation increased, 13/69 wall-occupancy cases regressed versus production, C regressed versus B on 31/69 cases, and window opening recognition remains weak. These are measurable gains in this reused benchmark, not complete-house reconstruction accuracy or deployment readiness.',
        '',
        '## Evidence and scope',
        '',
        '- [Offline six-panel inspector and A/B/C/D 3D views](../.verification/stage6a/evaluation-report-v1/index.html); open locally, no server or network required.',
        '- [Machine-readable summary with all per-drawing results](benchmarks/stage6a-v1/results-summary.json), [full geometry/results](../.verification/stage6a/evaluation-report-v1/results.json), [paired analysis](../.verification/stage6a/analysis.json).',
        '- [Protocol](../ai/experiments/stage6a/protocol-v1.json), [validation-only selection](../.verification/stage6a/frozen.json), [opening controls](../.verification/stage6a/opening-diagnostics-v1/results.json), [wall diagnostics](../.verification/stage6a/wall-diagnostics.json).',
        '- [Boundary/region-support metrics](../.verification/stage6a/quality-metrics.json), [strict frontend validation](../.verification/stage6a/frontend-geometry.json), [native acceptance](../.verification/stage6a/desktop-native/report.json), [runtime integrity](../.verification/stage6a/desktop-verification.json).',
        '- [Pre-change source checkpoint](../.verification/stage6a/initial-state.json), [final integrity seal and post-change checkpoint](benchmarks/stage6a-v1/verification.json). Existing Stage5G evidence is preserved unchanged.',
        '',
        'Production U-Net: `R20261003-124349-commercial_compatible-quick`, SHA-256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. Preserved research YOLOX-Nano SHA-256 `cdf098b933b83868b41dc64fb17e2f28b88363d3b690951d2ee6d2f4a53919fb`; this stage makes **zero detector inference calls** and reuses cached proposals for a separate control. No research checkpoints were created.',
        '',
        'The same 12 official validation drawings select whole-frame versus tiled processing; 64 legacy and 12 additional held-out drawings receive the finalized comparison. Split reservations and existing source/duplicate/leakage evidence remain unchanged. The held-out drawings were examined in earlier stages; they are not a fresh blind generalization sample. CubiCasa5K remains **noncommercial research data** under the archived CC BY-NC-SA 4.0 / repository CC BY-NC 4.0 restrictions. No research outputs were copied into desktop payloads. No permissioned Guyanese/Caribbean cohort is available.',
        '',
        '## 1. Where coverage and structural evidence were lost',
        '',
        'The inspected path is `preprocess.py` → `nn/infer.py` → `nn/extract.py` → `normalize.py` → `to_house.py` → existing frontend HouseModel/correction validators. The reconstruction module is `ai/ghai/to_house.py`; there is no `ai/ghai/nn/to_house.py` in this repository.',
        '',
        '| Stage | Observed risk | Stage6A treatment |',
        '|---|---|---|',
        '| General image preparation | Blank-margin crop and maximum-side fitting alter frame/scale | Research worker starts from hashed original raster; production remains unchanged |',
        '| `infer.load_gray`, `rectify_page`, `deskew` | EXIF transpose, inferred sheet crop/perspective warp, rotated canvas clipping change coordinates | Raw original annotation-aligned raster retained; EXIF orientation recorded, no silent rotation or guessed page boundary |',
        '| `prepare_input` / `building_box` | Content crop followed by largest connected heavy-stroke component; legitimate disconnected rooms/buildings may be excluded | No content/building crop in B/C; `adapt=False` alone would still run cropping/flattening in existing code |',
        '| Background flattening, double-wall filling, thickening, 256-square fit | Domain/line-width changes; small structures lose resolution; restoring coordinates cannot restore excluded content | Raw grayscale plus recorded padding and overlapping local fits; unchanged 256-input network |',
        '| `extract(gray=...)` | Largest predicted wall body, floating-wall removal, swing-based relabeling, rule-generated doorway wall spans | B retains existing rules; C passes `gray=None`, preserving neural structures without those rules |',
        '| `to_house` | Axis snapping, collinear joining, minimum lengths, millimetre rounding and nearest-wall/clamping opening rules | B retains these; C disables these hooks only inside a private worker and restores them in `finally` |',
        '',
        'Stage5G visibility-v2 already measured at least 95% annotation-area exclusion for **323 wall parts, 143 doors, 142 windows and 147 room parts**. Those are source visibility losses, not false-negative counts. B/C covered every source pixel on all 76 drawings, including disconnected regions. Pixel coverage is not proof that every source feature survives the 256-input fit or is correctly recognized.',
        '',
        '## 2. Full-source processing and frozen selection',
        '',
        f'Validation compared whole-source square fitting (mean wall IoU **{pct(frozen["validationComparisons"][0]["meanWallIoU"])}**) against 1024-pixel tiles / 256-pixel overlap (**{pct(frozen["validationComparisons"][1]["meanWallIoU"])}**), using 10 eligible wall masks from 12 drawings. Both configurations completed all 12 drawings. Tiles were selected before opening Stage6A held-out outputs; no held-out thresholds or geometry parameters were tuned.',
        '',
        'Each tile records original bounds, source↔tile mappings, exact square padding and pixel-centre tile↔256-network mapping. The inverse uses existing probability resampling. Positive sine-edge weights blend probabilities, normalize per pixel, and run geometry extraction once globally. This avoids separately emitting duplicate tile boxes; seam tests verify coverage/remapping but cannot guarantee that a learned prediction never breaks at a seam. Original→working is identity; no predictions are emitted outside the source canvas.',
        '',
        f'All **{a["sourcePixels"]:,} held-out source pixels** were covered. Resource limits are explicit: 12 million source pixels, 196 tiles, one worker at a time, 240 seconds, 3 GiB worker RSS, at least 768 MiB available physical memory, two Torch threads and one OpenCV thread. Over-budget images fail explicitly, never return a cropped/partial house. The largest evaluated held-out drawing was {int(ps["sourcePixels"]["maximum"]):,} pixels / {int(ps["tileCount"]["maximum"])} tiles; validation also included an 8,671,320-pixel source. Arbitrarily larger drawings remain outside the verified envelope.',
        '',
        'Confirmed `declaredScale.metresPerPixel` is preserved exactly; an explicit invalid/unconfirmed declaration fails. These dataset drawings do not provide verified physical scale: the benchmark uses the existing illustrative 15 m / full-image longest dimension and labels it unverified. Wall heights, sill heights, roof and floor assignments are assumptions, not measured accuracy. Production import/storage formats were not changed.',
        '',
        '## 3. Experimental extraction and conservative geometry',
        '',
        'C reuses the existing neural extractor and HouseModel conversion. It removes the late largest-body/floating-wall and doorway/swing heuristics, disables implicit snapping/joining/minimum metric length/mm rounding in an isolated worker, then projects the same neural opening proposals with frozen Stage5F hard constraints. This is a bundled extraction/reconstruction experiment, not a single-algorithm causal ablation. Existing mask thresholding, morphological line extraction, polygon approximation and exterior-wall inference still apply; learned/morphological boundaries are not source truth.',
        '',
        'The new normalization library is immutable and opt-in for explicit automatic IDs. It merges only actually overlapping/touching collinear wall intervals with compatible properties, preserves the wall-band union and stepped thickness, assigns stable IDs with a provenance map, and stores reversible before/after ledgers. Separate parallel axes, actual gaps, different exterior/material/height properties, or openings spanning multiple canonical pieces remain unchanged and reviewable. Handed openings on reversed axes are protected rather than guessing swing. Manual objects are protected by default.',
        '',
        'Exact centerline intersections and finite-thickness wall contacts are diagnostic graphs; they do not invent walls or snap across missing evidence. Holed/invalid room annotations are retained for review because the current HouseModel cannot faithfully represent their holes. Room polygons are not forcibly closed against guessed walls. C triggered **zero collinear normalization events** on these predicted outputs; D triggered 26. C gains therefore cannot be attributed to that library alone. The conservative normalization capability is verified by constructed geometry tests.',
        '',
        '## 4. A/B/C/D recognition and reconstruction',
        '',
        'A reuses the exact sealed production float32 recognition counts and Stage5G production houses. B performs fresh full-source recognition with unchanged weights and existing extraction/reconstruction. C uses the **same exact B probabilities**, plus experimental extraction/reconstruction. D is a privileged annotation oracle using representable original-source wall bands, room polygons and source-parent opening associations. D is not recognition and has no segmentation IoU.',
        '',
        '| Metric / eligible drawings | A production | B full-source | C experimental extraction | D annotation oracle |',
        '|---|---:|---:|---:|---:|',
    ]
    for title,key in [('Wall segmentation IoU / 69','wall'),('Door pixel IoU / 76','door'),('Window pixel IoU / 75','window'),('Room pixel IoU / 56','room')]:
        lines.append('| '+title+' | '+' | '.join(pct(s[m]['segmentation'][key]['meanIoU']) for m in 'ABCD')+' |')
    for title,key in [('Wall-occupancy IoU / 69','wallOccupancyIoU'),('Room-occupancy IoU / 56','roomOccupancyIoU')]:lines.append('| '+title+' | '+' | '.join(pct(s[m][key]) for m in 'ABCD')+' |')
    for title,key in [('Wall boundary symmetric distance / reference px','meanBoundaryDistanceReferencePx'),('Wall boundary recall within 2 reference px','meanBoundaryRecallWithin2Px'),('Annotated floor-region support IoU / 56','annotatedFloorRegionSupportIoU')]:
        lines.append('| '+title+' | '+' | '.join(num(q['summary'][m][key]) if 'Distance' in key else pct(q['summary'][m][key]) for m in 'ABCD')+' |')
    lines.extend([
        '',
        'Values are mean per-drawing IoUs; pixel precision/recall counts are in the summary separately. Wall occupancy back-projects actual wall bands with plan-level opening cuts. Only compatible masks are scored: **69 wall, 76 door, 75 window, 56 room**. Missing/incompatible annotations remain unknown. Earlier Stage5G prose said 62 room masks; 62 is room-annotation availability, while the existing scorer actually requires all-class compatibility on 56. This report corrects the denominator description without rewriting Stage5G evidence or numeric results.',
        '',
        'Boundary distances use the unchanged whole-frame ≤1024 reference raster, not metres. B distance is computed on 65/69 cases because four wall-eligible houses fail Python validation; they retain zero boundary recall/occupancy contributions rather than disappearing. A/C/D distance use 69/69. Annotated floor-region support is the union of annotated walls/apertures/rooms, including source outdoor room classes; it is a **proxy**, not a surveyed building footprint. Independent footprint accuracy, room-closure accuracy, junction graph accuracy and complete-house 3D accuracy remain unavailable.',
        '',
        f'A→C wall segmentation improves on {cmp["wallSegmentation"]["improved"]}/69 drawings and regresses on {cmp["wallSegmentation"]["regressed"]}; wall occupancy improves on {cmp["wallOccupancy"]["improved"]}/69 and regresses on {cmp["wallOccupancy"]["regressed"]}; room occupancy improves on {cmp["roomOccupancy"]["improved"]}/56 and regresses on {cmp["roomOccupancy"]["regressed"]}. The paired layout-bootstrap 95% interval for mean A→C wall-occupancy gain is **+12.37 to +19.98 percentage points** (2,000 resamples, seed 6001). This describes the reused layouts; it does not establish population independence or regional generalization.',
        '',
        'C versus B improves wall occupancy on 38/69 and regresses on 31/69; mean +2.48 points (descriptive interval +0.06 to +5.44). On the 12 additional-test drawings, C **regresses** versus B in mean wall occupancy: 51.43% versus 52.00% (6 improve / 6 regress; interval crosses zero). This blocks any claim that C extraction is consistently superior. A→B includes raw grayscale, photometry and field-of-view/resolution changes; its gain cannot be attributed only to eliminating crop.',
        '',
        '| Cohort / wall masks | A segmentation / occupancy | B segmentation / occupancy | C segmentation / occupancy |',
        '|---|---:|---:|---:|',
    ])
    for cohort in ('legacy','independent'):
        group=r['summary'][cohort];lines.append(f'| {cohort} / {group["A"]["wallOccupancyCases"]} | '+' | '.join(pct(group[m]['segmentation']['wall']['meanIoU'])+' / '+pct(group[m]['wallOccupancyIoU']) for m in 'ABC')+' |')
    lines.extend([
        '',
        'Connectivity remains a substantial weakness. Mean finite-thickness connected wall-band components are A **3.43**, B **7.63**, C **13.54**, D **1.92**. C preserves more detached predictions after removing joining/removal; this can retain real evidence and false fragments. The legacy 0.025 m endpoint-to-centerline diagnostic falls from A 64.56% to C 0.93%; annotated wall faces can meet without centerlines intersecting, and physical scale is unverified, so this is not calibrated connectivity accuracy. The separate contact audit identifies 36 C and 694 D finite-band contacts without centerline intersection. None of A/B/C/D passes every legacy structural diagnostic on any drawing. Lower component counts or more polygonized enclosures alone do not establish correct rooms.',
        '',
        '| Positive matched-part wall diagnostics | A | B | C | D |',
        '|---|---:|---:|---:|---:|',
    ])
    lines.append('| Parts with best verified-source IoU ≥0.5 | '+' | '.join(str(wd['summary'][m]['matchedVerifiedParts'])+'/'+str(wd['summary'][m]['wallParts']) for m in 'ABCD')+' |')
    lines.append('| Median relative thickness error on those matches | '+' | '.join(pct(wd['summary'][m]['relativeThicknessErrorPositiveMatchedParts']['median']) for m in 'ABCD')+' |')
    lines.append('| Mean endpoint distance to verified source axes / native px | '+' | '.join(num(wd['summary'][m]['endpointDistanceToVerifiedSourceAxesNativePx']['mean']) for m in 'ABCD')+' |')
    lines.append('| Exterior/interior agreement on matched parts with known role | '+' | '.join(pct(wd['summary'][m]['exteriorInteriorAgreementOnPositiveMatchedParts']['agreement']) for m in 'ABCD')+' |')
    lines.extend([
        '',
        'These are observational conditional diagnostics: fragmented/duplicated predicted parts may share a source match, the reference axis network contains only representable bands, and role/thickness errors exclude unmatched parts. They are not instance precision/recall, junction error or engineering certification. Exterior/interior is still inferred by existing geometry rules rather than a newly trained production class.',
        '',
        '## 5. Validation audit and ground-truth findings',
        '',
        '| Existing validator / cases passed | A | B | C | D |',
        '|---|---:|---:|---:|---:|',
    ])
    for title,key in [('Python schema validation','pythonValidHouses')]:lines.append('| '+title+' | '+' | '.join(str(s[m][key])+'/76' for m in 'ABCD')+' |')
    for title,key in [('Frontend basic HouseModel','basicPassed'),('Frontend strict correction preview','strictPassed'),('Strict preview after optional bounded numeric repair','strictPassedAfterBoundedNumericRepair')]:lines.append('| '+title+' | '+' | '.join(str(g['summary'][m][key])+'/76' for m in 'ABCD')+' |')
    lines.extend([
        '',
        'Production validators were not edited. Two separate research-copy repairs address floating-point-only endpoint excess and adjacency overlap ≤1e-9 m, with before/after ledgers and explicit automatic-object opt-in. A `/1778` opening exceeds its support by 1.11e-16 m; D `/6402` adjacent windows overlap by 8.88e-16 m. Real spans/overlaps are never accepted by these repairs. C required no numeric repairs in the held-out cases.',
        '',
        'B has five genuine opening span failures after existing conversion/rounding (`/4553`, `/4589`, `/2085`, colorful `/11565`, `/1165`), retained as failures. A `/5039` retains a substantive overlap. D retains ten strict overlap cases: source bands with incompatible roles/properties cannot be unioned without discarding semantics, and overlapping supported apertures remain blocked. The optional numeric fixes do not remove those conflicts. The raw D IoUs are therefore diagnostic raster fidelity before strict editing admission, not 76 ready-to-edit approved houses.',
        '',
        'The secondary strict-admission score zeroes blocked houses while retaining eligible wall denominators: '+', '.join(m+' '+pct(strict[m]['wallOccupancyIoUWithStrictBlockedHousesZeroed']) for m in 'ABCD')+'. It is an operational gate rather than a new architecture accuracy metric.',
        '',
        'An audit caught inherited prepared/cropped-frame assumptions in the original D worker control. The authoritative D supplement (`truth-native-v2`) reconstructs the original source frame, source wall roles and compatible room polygons; original worker-D and superseded v1 remain archived. No B/C probability, algorithm or threshold changed after evaluation. Unsupported wall polygons and 18 invalid/holed source-room polygons remain explicit review records; source-parent opening placement uses annotation privileges, not a deployable association algorithm. D achieves 92.38% wall and 98.21% room occupancy, demonstrating remaining recognition/extraction loss, while also exposing HouseModel/strict-validator representational limits.',
        '',
        '## 6. Opening preservation without a new detector',
        '',
        'Actual reconstructed openings are scored against native source polygons with existing one-to-one IoU≥0.5 matching, before strict correction admission. There are 813 source doors / 76 drawings and 679 source windows / 75 drawings; an unavailable class is not a negative.',
        '',
        '| Final geometry | Door precision / recall / F1 | Window precision / recall / F1 | Door / window false positives |',
        '|---|---:|---:|---:|',
    ])
    for mode in 'ABCD':
        sc=o['actualFinalGeometry'][mode];lines.append('| '+mode+' | '+' / '.join(pct(sc['door'][k]) for k in ('precision','recall','f1'))+' | '+' / '.join(pct(sc['window'][k]) for k in ('precision','recall','f1'))+' | '+str(sc['door']['falsePositives'])+' / '+str(sc['window']['falsePositives'])+' |')
    lines.extend([
        '',
        'C improves door recall versus A/B, but window F1 is slightly worse than B (22.34% versus 22.44%). C window false positives remain 546, above A 381. Higher window pixel IoU is therefore not proof of reliable final window placement.',
        '',
        'A separate control empties automatic openings only on private scaffold copies and uses the **same 686 cached calibrated detector proposals** with unchanged Stage5F hard rules on each wall set. A→C projected door recall rises 6.40%→7.26%, while window recall falls 3.39%→2.80%. With exact source apertures but the same hard association rules, A→C door recall rises 22.02%→42.31%, while window recall falls 41.09%→34.32%. Verified walls plus the hard rules still recover only 76.26% of doors and 72.16% of windows. The privileged D source-parent control recovers 99.75% / 97.50%; annotation-assisted performance is not model recognition.',
        '',
        'C retains **1,164 uncertain neural opening proposals** in ledgers: 1,143 fail frozen hard support rules and 21 conflict with another candidate. Original proposal coordinates and uncalibrated scores remain available; they never cause new walls or silent structural changes. No score is presented as a calibrated probability. This is an export/inspector research workflow, not a newly integrated persistent correction UI.',
        '',
        '## 7. Per-drawing and visual inspection',
        '',
        'The offline inspector displays source image, source wall/opening annotations, A segmentation replay, B/C segmentation, C geometry/differences, and actual A and selectable B/C/D HouseModel wall/opening views. Roof is hidden; heights/scale remain assumptions. Production segmentation **display** is replayed from archived float16 probabilities; authoritative A metrics use sealed float32 observations. Original imports are not overwritten.',
        '',
        'Visual review included the largest wall-occupancy regression (`high_quality_architectural/9886`), largest gain (`high_quality/7790`) and the multiregion `/6123` inspector/3D screenshot. `/9886` has visibly thinner/fragmented reconstructed bands and furnishing-derived extra lines; `/7790` retains the large right-hand region missed by production room segmentation, while residual false/misaligned opening cuts remain. `/6123` shows restored regions alongside disconnected/furniture-like fragments. These are qualitative observations, not new accuracy scores.',
        '',
        '- [Largest regression contact sheet](../.verification/stage6a/visual-regression.png), [largest gain contact sheet](../.verification/stage6a/visual-gain.png), [inspector and actual geometry screenshot](../.verification/stage6a/evaluation-report-v1/viewer-test.png), [qualitative review record](../.verification/stage6a/visual-review.json).',
        '',
        'All eligible per-drawing wall-occupancy IoUs and C−A differences follow. “unavailable” keeps incompatible reference masks unscored, not zero. Full segmentation, room, error/proposal and validation detail is in the linked JSON/inspector.',
        '',
        '| Drawing | Cohort | A | B | C | D oracle | C−A points |',
        '|---|---|---:|---:|---:|---:|---:|',
    ])
    for row in r['rows']:
        vals=[row['outputs'][m]['reconstructionMetrics']['wallOccupancyIoU'] for m in 'ABCD'];delta=None if vals[0] is None or vals[2] is None else (vals[2]-vals[0])*100
        lines.append('| '+row['sourceId']+' | '+row['cohort']+' | '+' | '.join(pct(v) for v in vals)+' | '+('unavailable' if delta is None else f'{delta:+.2f}')+' |')
    lines.extend([
        '',
        '## 8. Performance and desktop preservation',
        '',
        'Hardware: Windows CPU, Intel Core i5-1335U, 12 logical processors, approximately 15.65 GiB physical RAM. Research workers use two Torch threads / one OpenCV thread, concurrency one; no GPU inference. No performance change was deployed.',
        '',
        '| Held-out worker phase / 76 cases | Minimum s | Median s | Maximum s |',
        '|---|---:|---:|---:|',
    ])
    for title,key in [('Image decode','imageDecodeSeconds'),('Checkpoint load (after Python/framework imports)','modelLoadingSeconds'),('Tiled neural inference','neuralSeconds'),('Probability resampling/blending','resamplingAndBlendSeconds'),('B existing extraction','BextractionSeconds'),('B conversion','Bseconds'),('C experimental extraction','CextractionSeconds'),('C normalization/fusion/conversion','Cseconds'),('Worker total incl. Python imports, both branches, diagnostic D and artifacts','workerSeconds')]:
        v=ps[key];lines.append('| '+title+' | '+' | '.join(num(v[k]) for k in ('minimum','median','maximum'))+' |')
    lines.extend([
        '',
        f'Worker peak RSS: minimum {ps["peakRssBytes"]["minimum"]/2**20:.1f} MiB, median {ps["peakRssBytes"]["median"]/2**20:.1f} MiB, maximum {ps["peakRssBytes"]["maximum"]/2**20:.1f} MiB. All 76 held-out requests completed; **0/76 timeouts** at a 240-second deadline. These are serial bounded measurements, not simultaneous-load guarantees. Phase sums exclude/import other time and are not a clean standalone-C service profile.',
        '',
        'Three fresh validation-source browser import/apply/3D-preview trials used the unchanged installed HTTP/UI service with intercepted isolated C replies, the same two-thread policy and disposable browser storage. No research code was installed. The worker runs both B/C branches but displays C, omits persistent correction-store/review overlays, and does not include human review or service/native launch time. The inherited `research-hybrid` label in JSON refers to this route harness; **no YOLOX inference occurs**.',
        '',
        '| Validation source | HTTP request s | Automated import-to-preview s | Peak worker MiB |',
        '|---|---:|---:|---:|',
    ])
    for row in perf['rows']:lines.append('| '+row['sourceId']+' | '+num(row['requestSeconds'])+' | '+num(row['automatedImportToPreviewSeconds'])+' | '+f'{row["worker"]["profile"]["resources"]["peakRssBytes"]/2**20:.1f}'+' |')
    lines.extend([
        '',
        'All three experimental trials rendered valid replies with 0 timeouts. A separate [fresh installed-production control](../.verification/stage6a/production-performance-v1/results.json) used the same three source files, same 15 m width text, same disposable browser workflow and inherited two-thread OMP/MKL limits, with the original production API and complete overlay/correction payload. Research C explicitly uses two Torch / one OpenCV thread; installed OpenCV threading remains unchanged. The research worker also computes both B/C branches. Payload sizes, scale interpretation, pipeline work and OpenCV settings differ, so these are **observational timings, not an isolated or guaranteed speedup**.',
        '',
        '| Same-source installed production control | HTTP request s | Automated import-to-preview s | Timeout |',
        '|---|---:|---:|---:|',
    ])
    for row in prod['rows']:lines.append('| '+row['sourceId']+' | '+num(row['requestSeconds'])+' | '+num(row['automatedImportToPreviewSeconds'])+' | '+str(row['timedOut'])+' |')
    lines.extend([
        '',
        f'Production control timeouts: {sum(row["timedOut"] for row in prod["rows"])}/3; valid replies: {sum(row["validReply"] for row in prod["rows"])}/3. Passive sampling observed up to **{prod["memory"]["maximumObservedPythonPeakWorkingSetBytes"]/2**20:.1f} MiB** for Python children of the disposable production service. This excludes Node/browser/whole-system memory; sampling cadence may miss a short-lived child. The unchanged installed application also passed actual native offline acceptance; packaged production inference took **{native["inferenceSeconds"]:.3f} seconds** on a separate rendered acceptance fixture with ordinary four-thread settings. Repeated payload-equivalent trials and controlled simultaneous load are required before deployment.',
        '',
        'Canonical, development build-tree, portable and installed runtime identities, 338 payload files per runtime and three executable hashes match the pre-stage state. Native tests exercised real packaged offline inference, correction synchronization, undo/redo, invalid recovery, save/reopen, exact original-image bytes, correction history, material settings, migration/export and backup recovery under a disposable data override. Existing user project directories were never opened or changed.',
        '',
        '## 9. Verification and reproducibility',
        '',
        '- Python Stage5A–5G, visibility and Stage6A regression suite: **187 passed**, including 32 Stage6A cases. Tests cover source-edge coverage, large/aspect-ratio plans, rotated/seam remapping, thin/thick walls, multiroom corners, intersections, no gap/parallel merge, protected IDs/properties/handedness, deterministic union, declared scale and native oracle frame.',
        '- Additional existing geometry, normalization, multi-storey, annotation, quality, real-evaluation, image-pipeline, model-selection and split compatibility tests: **101 passed**. Combined Python total: **288 passed**. See the fixture exception below.',
        '- Existing frontend suite: **613 passed**; TypeScript check and lint passed. Frontend output includes the existing Vite native-config CommonJS/ESM warning. Existing backend suite: **22 passed**, one existing Starlette/httpx deprecation warning.',
        '- Existing frontend basic + strict validators exercised on **304 A/B/C/D outputs**; six additional opt-in numeric contract checks passed. C 76/76 strict acceptance is distinguished from architectural completeness.',
        '- Offline inspector automation: 76 drawings, six panels, cohort/style filters, error ordering, A/experimental 3D views, orbit, no page errors or remote requests.',
        '- Native installed Tauri/WebView2 acceptance and four runtime integrity checks passed.',
        '- One fresh validation replay reproduced **bit-identical float32 tile probabilities, segmentation PNG and C walls/rooms/openings** with the same selected checkpoint. This is a repeated example, not a claim of multiple full independent benchmark replications.',
        '',
        '**Test scope exception:** the optional additional compatibility batch included `test_cv_pipeline.py`, whose module-scoped `trained` fixture calls `baseline.model.train` once: a scikit-learn HistGradientBoostingClassifier fitted to six synthetic sheets (1,500 sampled pixels per class, no augmentation copies). It completed before the attempted interruption. Its temporary `m.joblib` stays under `.verification/stage6a/pytest-compatibility-v1`; it was not evaluated as a Stage6A candidate, used on held-out drawings, copied into any runtime or selected for inference. This fixture should have been excluded from a blanket no-training test run. **No neural-network training occurred.** Research training-run counts exclude this explicitly disclosed classical test fixture; future no-training checks should omit its two fixture-dependent tests. The original 187-test stage suite has no such fit.',
        '',
        'PowerShell examples (repository root; use the already validated local research environment):',
        '',
        '```powershell',
        "$env:PYTHONPATH='ai'", "$env:PYTHONDONTWRITEBYTECODE='1'",
        '& .verification/stage5e/env/Scripts/python.exe -m pytest ai/tests/test_stage5a.py ai/tests/test_stage5b.py ai/tests/test_stage5c.py ai/tests/test_stage5d.py ai/tests/test_stage5e.py ai/tests/test_stage5f.py ai/tests/test_stage5g.py ai/tests/test_stage5g_visibility.py ai/tests/test_stage6a.py -q --disable-warnings',
        '# Research workers reject existing output folders; use a fresh stage6a-scoped directory.',
        '& .verification/stage5e/env/Scripts/python.exe ai/tools/stage6a_worker.py --split validation --index 0 --coverage tiles1024 --output .verification/stage6a/replay-review-01',
        '& .verification/stage5e/env/Scripts/python.exe tools/stage6a_verify.py',
        '```',
        '',
        'The final verifier is read-only and checks frozen source, source/evidence hashes, retained split reservations, prior sealed Stage5G evidence, source ZIP checkpoints and production inputs. Source ZIPs were taken before significant work and after completion; no unrelated dirty workspace changes were staged or reset. Research files reside in new Stage6A modules/tools and `.verification/stage6a`; no production entry point imports them.',
        '',
        '## 10. Limitations and recommended Stage 6B',
        '',
        'Full-source observation is fixed within the verified resource envelope; reliable structural understanding is still incomplete. C preserves more fragments, exact collinear normalization rarely applies, crossings/real gaps remain unresolved, wall thickness varies, window false positives remain high, and strict D conflicts expose unsupported polygon/semantic overlap representations. Room segmentation gains do not prove wall-bounded closed rooms. Rotation tests verify transforms/coverage, not model rotation robustness. Alpha/transparent images, EXIF-oriented photographs, beyond-budget drawings, verified floor assignments/physical scale and commercial/regional generalization need separate validation before any integration.',
        '',
        'Recommended next sequence, subject to new approval:',
        '',
        '1. **Stage6B structural evidence and junction diagnostics:** preserve full coverage, isolate photometry versus tiling versus extraction changes on validation data, and add permissioned full-frame wall/junction/room-closure references. Investigate evidence-backed endpoint/line-width recovery without guessed gap closure; compare on a new untouched evaluation cohort.',
        '2. **Shared geometry contract:** reconcile basic, correction and reconstruction validators for bounded numerical precision and annotated overlaps/room holes. Protect existing corrections, store proposed changes before application, and require matched frontend/native tests. Do not erase role/material differences to force unions.',
        '3. **Opening association and human review:** validate segment-spanning apertures and ambiguous geometry against known source support; keep unsupported proposals for explicit review. Measure user effort in actual tasks before claiming a reduction. Do not relax hard rules using these test drawings.',
        '4. **Equivalent runtime trial before integration:** repeated paired production/C trials on identical inputs, thread counts and complete correction-store payloads, including native startup and controlled load. Keep research-only data/weights out of commercial builds.',
        '',
        '**Stop point:** Stage6A diagnosis, isolated implementation and evaluation are complete. No Stage6B work, retraining, model promotion or production integration has begun. Await review and new authorization.',
    ])
    (ROOT/'docs/AI_STAGE6A_STRUCTURAL_RECONSTRUCTION_REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('Stage6A report and all-drawing summary written; no research/neural training or deployment; legacy classical test fixture disclosed',flush=True)
