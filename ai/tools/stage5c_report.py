"""Generate measured reports only after complete paired evaluations exist."""
from pathlib import Path
from collections import Counter
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5c_data import ROOT,WORK,assert_protected,dump,sha


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def fmt(value):return 'unavailable' if value is None else f'{value:.4f}'
def table(columns,rows):return '\n'.join(['| '+' | '.join(columns)+' |','|'+'---|'*len(columns),*['| '+' | '.join(map(str,row))+' |' for row in rows]])
def mean(values):
    v=[x for x in values if x is not None];return float(np.mean(v)) if v else None


def profile(model):
    rows=model['examples'];p=[r['phaseProfile'] for r in rows]
    times=[r['totalProductionSeconds'] for r in p]
    phases=sorted({key for r in p for key in r['phases']})
    return {'cases':len(p),'meanProductionSeconds':mean(times),'p95ProductionSeconds':float(np.percentile(times,95)),
        'maxProductionSeconds':max(times),'over180Seconds':sum(t>180 for t in times),
        'meanRecordedCaseCpuSeconds':mean([r['resourcesAfter']['processCpuSeconds']-r['resourcesBefore']['processCpuSeconds'] for r in p]),
        'meanPhaseSeconds':{key:mean([r['phases'].get(key,{}).get('seconds',0) for r in p]) for key in phases},
        'peakProcessRssBytes':max(r['resourcesAfter']['peakRssBytes'] for r in p),
        'gpuMemoryBytes':None,'gpuReason':'CPU-only PyTorch; no GPU allocation measurement',
        'httpTimeoutFrequency':None,'scope':'Pipeline timing in read-only batch evaluation, not 64 HTTP requests; uncontrolled host load'}


def checks(name,b,c,br,cr):
    failed=[]
    def drop(label,a,z,tol):
        if a is None or z is None or z<a-tol:failed.append(label)
    for label in ('wall','window'):
        for key,tol in [('iou',.005),('precision',.01),('recall',.01)]:drop(label+' '+key,b['pixel'][label][key],c['pixel'][label][key],tol)
    drop('room IoU',b['pixel']['room']['iou'],c['pixel']['room']['iou'],.01)
    for label in ('door','window','room'):
        drop(label+' native F1',b['nativeInstances'][label]['f1'],c['nativeInstances'][label]['f1'],.01)
        if b['nativeInstances'][label]['casesScored']!=c['nativeInstances'][label]['casesScored']:failed.append(label+' coverage differs')
    new_invalid=[a['id'] for a,z in zip(br,cr) if a['houseValid'] and not z['houseValid']]
    if new_invalid:failed.append('new invalid reconstructions: '+', '.join(new_invalid))
    k='meanEndpointConnectivityDiagnostic' if 'meanEndpointConnectivityDiagnostic' in b['reconstruction'] else 'meanEndpointConnectivityFraction'
    drop('endpoint connectivity diagnostic',b['reconstruction'][k],c['reconstruction'][k],.01)
    k='wallOccupancyIoU' if 'wallOccupancyIoU' in b['reconstruction'] else 'reconstructedWallOccupancyIoU'
    drop('reconstructed wall occupancy',b['reconstruction'][k],c['reconstruction'][k],.01)
    return {'cohort':name,'passed':not failed,'failed':failed,'newInvalidHouseIds':new_invalid}


def main():
    initial=assert_protected();real=read(WORK/'comparison-real-v1/results.json');ret=read(WORK/'comparison-retention-v1/results.json')
    audit=read(WORK/'training-audit.json');candidate=read(WORK/'candidate.json');run=read(Path(candidate['directory'])/'run.json')
    data=read(WORK/'readiness.json');review=read(WORK/'source-review-v2/rejected-examples.json')
    oracle=read(WORK/'source-review-v2/oracle-extraction.json')['results'];resolution=read(WORK/'source-review-v2/small-object-resolution.json')['summary']
    perf=read(WORK/'performance-v1/results.json');speed=read(WORK/'arc-speed-v1/results.json')
    native_app=read(WORK/'native-installed/report.json');desktop=read(WORK/'desktop-identities.json')
    assert native_app['passed'] and len(native_app['checks'])==11 and desktop['passed']
    B,C=real['models'];RB,RC=ret['models'];bs,cs=B['summary'],C['summary']
    assert len(B['examples'])==len(C['examples'])==64 and len(RB['examples'])==len(RC['examples'])==66
    gates=[checks('CubiCasa originals',bs,cs,B['examples'],C['examples'])]
    for kind in ('real_geometry_rendered','synthetic'):
        gates.append(checks(kind,RB['summary'][kind],RC['summary'][kind],
            [r for r in RB['examples'] if r['kind']==kind],[r for r in RC['examples'] if r['kind']==kind]))
    meaning={label:cs['nativeInstances'][label]['f1']-bs['nativeInstances'][label]['f1']>=.02 for label in ('door','window')}
    profiles={'baseline':profile(B),'candidate':profile(C)}
    result={'schema':'ghx.stage5c-results/1','productionModelChanged':False,'trainingInvocations':1,
        'optimizerUpdates':audit['optimizerUpdatesActuallyCompleted'],'evaluationCheckpointUpdates':audit['evaluationCheckpointUpdates'],
        'baselineModel':{'runId':B['runId'],'sha256':B['sha256']},'candidateModel':{'runId':C['runId'],'sha256':C['sha256']},
        'perCohortGates':gates,'exploratoryMeaningfulOpeningF1Gains':meaning,'profiles':profiles,
        'commercialDeploymentEligible':False,'automaticPromotionAllowed':False,'multiSeedReproducibilityEstablished':False,
        'deploymentRecommendation':'Do not deploy; noncommercial data restrictions, one small seed, and any failed regression gates',
        'realOriginalSummary':{'baseline':bs,'candidate':cs},'retentionSummary':{'baseline':RB['summary'],'candidate':RC['summary']}}
    docs=ROOT/'docs/benchmarks/stage5c-v1';docs.mkdir(parents=True,exist_ok=True)
    dump(docs/'results-summary.json',result)
    dump(docs/'training-audit.json',audit);dump(docs/'dataset-readiness-summary.json',{k:v for k,v in data.items() if k not in ('training','monitoring','evaluation')})
    dump(docs/'rejected-examples.json',review)
    pixel_rows=[[label,bs['pixel'][label]['casesScored'],fmt(bs['pixel'][label]['precision']),fmt(bs['pixel'][label]['recall']),fmt(bs['pixel'][label]['iou']),
                 fmt(cs['pixel'][label]['precision']),fmt(cs['pixel'][label]['recall']),fmt(cs['pixel'][label]['iou'])] for label in ('wall','door','window','room')]
    native_rows=[[label,bs['nativeInstances'][label]['casesScored'],
        ' / '.join(fmt(bs['nativeInstances'][label][k]) for k in ('precision','recall','f1')),
        ' / '.join(fmt(cs['nativeInstances'][label][k]) for k in ('precision','recall','f1')),
        str(bs['nativeInstances'][label]['falsePositives'])+' / '+str(bs['nativeInstances'][label]['missed']),
        str(cs['nativeInstances'][label]['falsePositives'])+' / '+str(cs['nativeInstances'][label]['missed'])] for label in ('door','window','room')]
    styles=[[style,B['categories'][style]['cases'],*[fmt(m['categories'][style]['pixel'][label]['iou']) for label in ('wall','door','window','room') for m in (B,C)],
             fmt(B['categories'][style]['nativeInstances']['room']['f1']),fmt(C['categories'][style]['nativeInstances']['room']['f1'])] for style in B['categories']]
    opening_styles=[[style,B['categories'][style]['cases'],*[fmt(m['categories'][style]['nativeInstances'][label]['f1']) for label in ('door','window') for m in (B,C)]] for style in B['categories']]
    frequencies=[]
    for source in ('cubicasa','resplan'):
        counts=np.sum([r['pixelCounts'] for r in data['training'] if r['dataset']==source],axis=0)
        frequencies.append([source,*[f'{100*v/counts.sum():.3f}%' for v in counts]])
    retention_rows=[[kind,label,fmt(RB['summary'][kind]['pixel'][label]['iou']),fmt(RC['summary'][kind]['pixel'][label]['iou']),
         fmt(RB['summary'][kind]['pixel'][label]['precision']),fmt(RC['summary'][kind]['pixel'][label]['precision'])] for kind in ('real_geometry_rendered','synthetic') for label in ('wall','door','window','room')]
    geometry_rows=[[name,fmt(bs['reconstruction'][key]),fmt(cs['reconstruction'][key])] for name,key in
        [('Valid-house rate','houseValidRate'),('Endpoint-connectivity diagnostic','meanEndpointConnectivityDiagnostic'),
         ('Mean closed wall enclosures (diagnostic)','meanClosedEnclosuresDiagnostic'),('Reconstructed wall occupancy IoU','wallOccupancyIoU')]]
    boundaries=[]
    for label in ('wall','room'):
        k=label+'Boundary';boundaries.append([label,sum(r.get(k) is not None for r in B['examples']),
            fmt(mean([r[k]['meanDistancePx'] for r in B['examples'] if r.get(k)])),fmt(mean([r[k]['meanDistancePx'] for r in C['examples'] if r.get(k)]))])
    checkpoint_rows=[[p['step'],p['file'],p['sha256'],fmt(p['meanMonitorIoU']),'; '.join(p['criticalSelectionRegressions']) or 'passed'] for p in run['checkpoints']]
    phase_rows=[[key,fmt(profiles['baseline']['meanPhaseSeconds'][key]),fmt(profiles['candidate']['meanPhaseSeconds'][key])] for key in profiles['baseline']['meanPhaseSeconds']]
    new_invalid=[]
    for a,z in zip(RB['examples'],RC['examples']):
        if a['houseValid'] and not z['houseValid']:new_invalid.append({'id':z['id'],'errors':z['errors'],'reconstruction':z['reconstruction']})
    dump(docs/'new-invalid-reconstructions.json',new_invalid)
    scope_counts=Counter(r['split'] for r in review)
    first_errors=Counter(r['originalErrors'][0].split('ValueError: ')[-1] for r in review)
    oracle_rows=[]
    for name in ('source-truth-reference','source-truth-256-restored'):
        group=[r for r in oracle if r['control']==name]
        for label in ('door','window','room'):
            native=[r['nativeInstances'][label] for r in group if r['nativeInstances'][label] is not None]
            p,g,t=[sum(r[k] for r in native) for k in ('predicted','groundTruth','matched')]
            oracle_rows.append([name,label,len(native),fmt(2*t/(p+g) if p+g else None)])
    text=f'''# Stage 5C: controlled real-world AI training

Date: 2026-10-25. **One research-only pilot completed; no production model, preprocessing, application or performance-component deployment. Do not recommend this candidate for deployment.**

The production baseline reproduced exactly on all 64 original CubiCasa drawings. One bounded pilot then completed **{run['steps']} updates in {run['trainingWallSeconds']:.3f} seconds**. Early stopping retained the **four-update** validation-safe checkpoint. Its fully evaluated results are below, including real-drawing, rendered and synthetic regressions. Dataset rights and one-seed evidence independently prevent commercial deployment, even if an aggregate score improves.

**No meaningful original-drawing recognition gain was demonstrated.** Door native F1 changed {fmt(bs['nativeInstances']['door']['f1'])}→{fmt(cs['nativeInstances']['door']['f1'])}, window F1 {fmt(bs['nativeInstances']['window']['f1'])}→{fmt(cs['nativeInstances']['window']['f1'])}, and room pixel IoU {fmt(bs['pixel']['room']['iou'])}→{fmt(cs['pixel']['room']['iou'])}. Doors still match 15/681 source objects, with five additional false positives; matched windows fall from 53/565 to 50/565. Rendered valid houses fall from 63/64 to 62/64. Keep the existing production model.

Machine-readable [results/gates](benchmarks/stage5c-v1/results-summary.json), [training audit](benchmarks/stage5c-v1/training-audit.json) and [readiness summary](benchmarks/stage5c-v1/dataset-readiness-summary.json) accompany this report.

## Dataset readiness and leakage checks

Reverified **4,977** converted annotations: the 4,976 main examples plus the separate large-source supplement. Each main example was matched against its original SVG objects, class-eligibility flags, annotation/image SHA256 and official partition. Original files and the 4200/400/400 official lists remain unchanged. The resource-exception large source remains outside training/evaluation.

The **23 rejected sources** all contain malformed direct `Column FreeShape` polygons. Their original failure types are {dict(first_errors)}, across partitions {dict(scope_counts)}. Degenerate closed rings reduce to fewer than three vertices; other coordinate lists are too short. These unsupported-column failures conservatively reject the whole sample. All remain excluded; none were repaired or silently relabelled. Exact source IDs, XML paths and failures: [rejection audit](benchmarks/stage5c-v1/rejected-examples.json). [All-source visual sheet](../.verification/stage5c/source-review-v2/all-23-rejections.jpg).

Preserved the 44 previously flagged duplicate pairs, including 12 cross-partition pairs, and quarantined every implicated source from pilot training/monitoring. Visual review confirmed the concern: some canonical splits contain identical or near-identical drawings, including `high_quality/1506` and training relative `1742`. That relative is not in this pilot. Additional eight-orientation raw-image screening against all 800 official validation/test sources and cross-source reserved layout-fingerprint checks found no pilot overlap. This establishes no **known scoped-pilot leakage**, not certified global building-family independence. Reserved ResPlan final-test pixels were not read.

The frozen pool is **48 CubiCasa train + 48 ResPlan train**, monitoring **32+32**, and the same **64 CubiCasa official test** IDs reserved for evaluation. Actual optimizer exposure was **16+16** unique examples; the retained four-update checkpoint saw **8+8**. Pool size is not a claim that all examples were trained on. Original-drawing, rendered and synthetic cohorts remain separate. No correction exports or unknown-rights drawings entered training.

Licensing/provenance: [official CubiCasa repository](https://github.com/CubiCasa/CubiCasa5k), [official Zenodo archive 2613548](https://zenodo.org/records/2613548). Repository notice: CC BY-NC 4.0; archive metadata: **CC BY-NC-SA 4.0**, retained as noncommercial research-only. Archive SHA256 `a4a3398534d6abb7db7b8c6ca8877a6edf18897dcbd20f4582b3fdd3c46632a5`; acquisition receipt/notices remain local. ResPlan retention data is CC BY 4.0. No new download, paid service or system installation occurred.

## Class and coordinate compatibility

Native SVG coordinates match `F1_scaled.png`; do not resize them from a mismatched viewBox. Source semantic groups, not decorative panel/control polygons, define objects. Whole-frame training letterboxes use actual rounded raster dimensions for exact image/mask transforms; paired augmentation preserves all mask content. Nine training-input/mask alignments were visually inspected.

Classes remain background/wall/door/window/generic room. `Space` subtypes including Outdoor map to generic room; room type and enclosure are not recognized. Stairs, columns, furniture, railings and unrepresented source categories are preserved as original metadata, not invented production outputs. Missing/invalid/out-of-frame categories are unavailable, never verified negatives. Training uses complete-core sources; this selection can bias against plans without annotated objects.

## Baseline and frozen experiment

Production: `{B['runId']}`, SHA256 `{B['sha256']}`. The original 64-example Stage 5B pixel counts, native matches, exact preprocessing matrices and geometry diagnostics reproduced **exactly** before optimizer work. The 64 rendered and two synthetic controls were also rerun before the pilot.

Candidate: `{C['runId']}`, SHA256 `{C['sha256']}`. All new checkpoints remain in its uniquely named research directory; no existing checkpoint is overwritten or selected.

The [frozen policy](../ai/experiments/stage5c/pilot-v1.json) allows one CPU run, seed 42, at most 12 updates or 120 training/monitoring wall seconds, RSS ≤2.5 GiB and free RAM ≥1 GiB. Same five-class U-Net/base 16/input 256; AdamW 1e-5, weight decay 1e-4, batch 4 with exactly two examples per source; fixed CE weights `[0.25,0.70,2.01,1.77,0.27]` + 0.5 foreground Dice; gradient clipping 1. Encoder stages 0/1 and all BN statistics are frozen. Augmentation: paired 90° rotations/mirroring and mild brightness changes; no crops/zoom/structural erasure.

Checkpoints every four updates; strict validation selection protects wall/window/room IoU and precision in each domain (0.005 tolerance), with a 0.02 hard regression stop and patience 1. Eight updates raised mean validation IoU but failed strict wall precision in both domains, so early stopping retained step four. This is one combined pilot, not a causal ablation of mixing/freezing/weighting. No retry, second seed or additional variant ran.

{table(['Updates','Checkpoint','SHA256','Mean monitor IoU','Strict critical selection'],checkpoint_rows)}

Independent tensor inspection verified unchanged early-encoder and BN state, changed trainable tensors, source-balanced batches, frozen input hashes and no held-out optimizer exposure. Every trained checkpoint explicitly carries research-only lineage.

## Original real drawings: per-class results

Same 64 original PNGs, unchanged production adaptation/extraction/reconstruction, max-side 2048 and neural input 256. Exact transforms map predictions to a whole-frame ≤1024 reference raster for scoring/display only. Cropped-away structures count as missing. Pixel metrics are micro-averaged over eligible references; wall scoring needs compatible wall/opening truth and room scoring needs all core classes.

{table(['Class','Scored cases','Baseline P','Baseline R','Baseline IoU','Candidate P','Candidate R','Candidate IoU'],pixel_rows)}

Source-native grouped polygon instances use IoU ≥0.5. Missing annotation is not an absent object.

{table(['Native object','Cases','Baseline P / R / F1','Candidate P / R / F1','Baseline FP / misses','Candidate FP / misses'],native_rows)}

Matched localization errors in reference pixels (matched objects only): door {fmt(bs['nativeInstances']['door']['matchedCentreErrorReferencePx'])} → {fmt(cs['nativeInstances']['door']['matchedCentreErrorReferencePx'])}; window {fmt(bs['nativeInstances']['window']['matchedCentreErrorReferencePx'])} → {fmt(cs['nativeInstances']['window']['matchedCentreErrorReferencePx'])}. These are not errors for missed objects, physical distances or overall localization accuracy. Room instance coverage (51) differs from pixel coverage (45) because its reference prerequisites differ.

{table(['Official style','Cases','Wall B','Wall C','Door B','Door C','Window B','Window C','Room B','Room C','Room native F1 B','Room native F1 C'],styles)}

{table(['Official style','Cases','Door native F1 B','Door native F1 C','Window native F1 B','Window native F1 C'],opening_styles)}

Style counts are total examples; per-class coverage is retained in JSON. Small style slices and one seed cannot establish statistical significance or broad generalization. No permissioned Guyanese/Caribbean originals are available. Existing project-generated CAD fixtures are not regional real drawings.

## Reconstruction and boundaries

{table(['Original-drawing reconstruction measure','Baseline','Candidate'],geometry_rows)}

{table(['Source boundary','Eligible cases','Mean boundary distance B (px)','Mean boundary distance C (px)'],boundaries)}

Boundary distances are symmetric raster distances, not physical measurement or topology correctness. Endpoint connectivity and closed enclosures describe generated geometry, not independently labelled source wall-graph or room-closure accuracy. Openings have valid generated support links, but correct source wall association is unmeasured. Physical scale, absolute dimensions, independently annotated footprint similarity and true wall connectivity remain **unavailable/null**; the 15 m image span and default heights in 3D are illustrative assumptions.

Schema-valid output is not faithful reconstruction. Invalid houses remain in the denominator and receive zero reconstructed-wall fidelity where truth exists. Original-image execution errors: baseline {bs['executionErrors']}, candidate {cs['executionErrors']}.

Connectivity/enclosure diagnostics are averaged over valid generated houses; validity-rate and reconstructed-wall metrics retain invalid cases in their denominators. Their conditional means must not conceal newly invalid outputs.

## Rendered and synthetic regression controls

{table(['Cohort','Class','Baseline IoU','Candidate IoU','Baseline P','Candidate P'],retention_rows)}

Rendered valid-house rate: {fmt(RB['summary']['real_geometry_rendered']['reconstruction']['houseValidRate'])} → {fmt(RC['summary']['real_geometry_rendered']['reconstruction']['houseValidRate'])}; native room F1 {fmt(RB['summary']['real_geometry_rendered']['nativeInstances']['room']['f1'])} → {fmt(RC['summary']['real_geometry_rendered']['nativeInstances']['room']['f1'])}. New invalid reconstructions: {', '.join(r['id'] for r in new_invalid) or 'none'}. [Exact geometry errors](benchmarks/stage5c-v1/new-invalid-reconstructions.json). Native precision/recall/localization and reconstruction diagnostics for both cohorts are in the JSON comparison. No aggregate segmentation average overrides these failures.

## Door/window limitation investigation

On the 48-image CubiCasa training-source audit, **200/436 doors** project to a thinner bounding dimension below 2 px at input 256, including **39 below 1 px**. At 512 these counts fall to 39 and 10. Windows: 42/420 below 2 px at 256, versus 2 at 512. This is projected source geometry, not model accuracy, and it does not guarantee each object survives rasterization. Background/room dominance and rare openings motivate source-balanced batches and fixed class-aware loss, but a tiny pilot does not establish an optimal weighting.

Training-pool pixel shares at the actual 256 input (not test-derived loss weights):

{table(['Training source','Background','Wall','Door','Window','Generic room'],frequencies)}

Six validation-only truth-mask controls isolate resolution/extraction from neural prediction:

{table(['Oracle control','Native object','Validation cases','F1 after existing extraction'],oracle_rows)}

These are explicitly **ground-truth controls, not AI predictions or calibrated confidence**. The existing axis-oriented extractor imposes wall support, size/shape and swing-arc conditions; door predictions without sufficient arc evidence can become plain openings. Even source-truth segmentation does not guarantee perfect native door/window/room instances. Scanned symbols, sliding/cased openings and thin detail can therefore fail at both recognition and extraction layers.

Evidence does not establish that every segmentation architecture is fundamentally unsuitable. A separately approved study should compare higher-resolution whole-footprint recognition and a specialized opening detector against the same baselines, while reconciling source door/opening semantics. Increasing model width alone does not restore lost spatial detail. No detector or new output class was introduced into production.

## Performance, resource use and experimental optimization

Hardware: Intel Core i5-1335U, 12 logical CPUs, ~15.65 GiB RAM, existing Windows/Python environment; PyTorch 2.14.1+cpu/OpenCV 5.0.0. Training/monitoring wall time {run['trainingWallSeconds']:.3f} s, process CPU time {run['trainingProcessCpuSeconds']:.3f} s across four Torch threads, peak process RSS {run['resourceEnd']['peakRssBytes']/1024**2:.1f} MiB. Preparation/initial monitor took {run['preparationAndInitialMonitorSeconds']:.3f} s separately. No GPU training or GPU-memory accuracy number is claimed.

Mean phase wall seconds over the same original drawings:

{table(['Phase','Baseline seconds','Candidate seconds'],phase_rows)}

Baseline mean/p95/max production-call seconds: {fmt(profiles['baseline']['meanProductionSeconds'])} / {fmt(profiles['baseline']['p95ProductionSeconds'])} / {fmt(profiles['baseline']['maxProductionSeconds'])}; candidate {fmt(profiles['candidate']['meanProductionSeconds'])} / {fmt(profiles['candidate']['p95ProductionSeconds'])} / {fmt(profiles['candidate']['maxProductionSeconds'])}. Observed production calls exceeding the desktop's 180-second reference limit: {profiles['baseline']['over180Seconds']}/64 and {profiles['candidate']['over180Seconds']}/64. These batch calls do not enforce the HTTP deadline, so they are **not** 64 measured application timeout requests. Host contention was uncontrolled; case CPU versus wall times show scheduling effects. Do not attribute a wall-time difference entirely to the candidate weights.

Mean recorded per-case process CPU seconds were {fmt(profiles['baseline']['meanRecordedCaseCpuSeconds'])} and {fmt(profiles['candidate']['meanRecordedCaseCpuSeconds'])}; these can differ substantially from wall time under load. The actual installed production application completed its separate HTTP smoke import in **{native_app['inferenceSeconds']:.3f} s**, with **0/1 observed HTTP timeouts** on that project-owned synthetic fixture. This is not a real-world or heavy-load timeout-rate estimate, and the candidate was never served through the production app.

Fresh interpreter import timings: OpenCV {perf['freshInterpreter']['cv2ImportSeconds']:.3f} s, PyTorch {perf['freshInterpreter']['torchImportSeconds']:.3f} s, with normal OS cache. Per-call model loading is comparatively small; caching-only/thread probes preserved exact outputs on one validation source, but the control's cProfile overhead and sequential cache order prevent a causal speed claim.

cProfile found repeated swing-arc sampling a major extraction hotspot (~12 seconds in one control). An isolated vectorized implementation preserves the original sample search and floating-point score operations. Thirty-two randomized score comparisons and two full validation examples preserved **exact float32 neural outputs, confidence, objects, transforms and 3D geometry**. Observed whole-call times were 26.001→16.544 s and 37.079→19.065 s. Timing is exploratory; these two cases are not enough for production validation. The optimization is in `ghai/realworld`, excluded from the desktop payload, and temporarily patched only in its probe process. No cropping, image-resolution reduction, room removal or production timeout change occurred.

## Visual inspection and failures

Offline galleries show original display image, native truth, both checkpoint predictions, differences and both actual 3D HouseModels:

- [Original real drawings](../.verification/stage5c/comparison-real-v1/index.html)
- [Rendered/synthetic controls](../.verification/stage5c/comparison-retention-v1/index.html)
- [Pilot input alignment](../.verification/stage5c/source-review-v2/pilot-input-alignment.jpg)

Confidence values include uncalibrated softmax/rule-derived values; no calibrated architectural probabilities are fabricated. Ground-truth class eligibility and unavailable reasons accompany each example. Research images/overlays remain gitignored and outside commercial assets.

Known failure mechanisms include cropping an entire layout from multi-layout drawings (unchanged input transforms), thin openings, source door symbols rejected by arc rules, imperfect room separation and new invalid reconstructed houses. The frozen structural gates prevent selecting by mean IoU alone. Pilot monitoring used pixel metrics; it did not perform full geometric validation every four updates, so a validation-safe model can still regress in held-out reconstruction.

Development failures retained in logs: one hand-built test fixture lacked required annotation-validation metadata; a first oracle collector passed two-point boxes to polygon matching. Both were corrected without source-image, model or production-code changes. Malformed-column exclusions remain unresolved as source data and stay quarantined.

## Verification, eligibility and next steps

{table(['Cohort','Numerical regression gates','Failures'],[[r['cohort'],'passed' if r['passed'] else 'failed','; '.join(r['failed']) or 'none'] for r in gates])}

Exploratory ≥0.02 native F1 gain achieved: door {meaning['door']}, window {meaning['window']}. These thresholds are diagnostic, not statistical significance. Reproducibility across seeds is **not established** because only one pilot was authorized. Research-only data rights do not permit commercial promotion under project policy. **No deployment recommendation or automatic promotion.**

Regression results: frontend 613 passed, backend 22 passed, frontend typecheck/lint passed, safe Python suite **473 passed / 1 skipped**, including 15 Stage 5C safety/optimization tests. Three existing training-bearing integration modules were intentionally excluded to avoid unauthorized training. Existing Vite configuration and backend dependency warnings remain. Paired gallery browser checks and actual desktop verification are recorded in [final verification](benchmarks/stage5c-v1/verification.json).

All {len(initial['protected'])} protected source/checkpoint/reservation hashes and the selected production model remain unchanged. Source checkpoints preserve the preexisting dirty workspace; experimental weights never enter `ai/runs` or packaged runtime. User project storage is isolated from test data.

The actual installed application passed all **11** offline import/correction/undo/redo/3D/persistence/backup/security checks using its original selected model. Canonical, build-tree, portable and installed payload identities match; each verifies 338 immutable payload files and 84 current-source files. Research weights and experimental code are absent from those payloads. The original default-data snapshot (zero files) is unchanged; functional project/backup preservation is proven using isolated fixtures, not a claim of recovering preexisting user projects.

Recommended next work, requiring separate approval: validate the arc optimization on the complete accuracy/regression cohorts and under controlled native-app load; review door-versus-opening annotation policy; add geometry-validity/native-instance checks to checkpoint monitoring; then consider one isolated higher-resolution or specialized-opening research experiment with a measured resource budget and compatible permissioned data. Obtain suitable Guyanese/Caribbean examples and commercial rights before regional/commercial claims. **No additional training, resume, second seed, model replacement or performance rollout is authorized by this completed pilot.**
'''
    (ROOT/'docs/AI_STAGE5C_REAL_WORLD_TRAINING_REPORT.md').write_text(text,encoding='utf-8')
    print('Measured Stage 5C report generated; candidate not eligible for deployment')


if __name__=='__main__':main()
