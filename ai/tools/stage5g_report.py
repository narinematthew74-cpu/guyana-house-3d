"""Publish diagnosis, including negative results and strict application validation."""
from pathlib import Path
from datetime import datetime,timezone
import sys,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *

def pct(v):return 'unavailable' if v is None else f'{100*v:.2f}%'
def table(summary,modes):
    lines=['| Input / strategy | Door P / R / F1 | Window P / R / F1 | Wall occupancy IoU |',
           '|---|---|---|---|']
    for mode,title in modes:
        s=summary[mode];d=s['perClass']['door'];w=s['perClass']['window']
        lines.append('| '+title+' | '+' / '.join(pct(d[k]) for k in ('precision','recall','f1'))+' | '+' / '.join(pct(w[k]) for k in ('precision','recall','f1'))+' | '+pct(s['wallOccupancyIoU'])+' |')
    return '\n'.join(lines)

if __name__=='__main__':
    protected();out=ROOT/'docs/benchmarks/stage5g-v1';out.mkdir(exist_ok=False)
    audit=read(WORK/'prepared-v3/audit.json');analysis=read(WORK/'analysis-v2.json');evaluation=read(WORK/'evaluation-v2/results.json')
    front=read(WORK/'frontend-geometry.json');strict=read(WORK/'strict-editing-quality.json');stages=read(WORK/'structural-stages.json')
    frozen=read(WORK/'selection-v1/frozen.json');perf=read(WORK/'performance-v1/results.json');interaction=read(WORK/'interaction-analysis.json')
    production=read(ROOT/'ai/runs/active-model.json');candidate=read(ROOT/'.verification/stage5e/candidate.json')
    initial=read(WORK/'initial-state.json');native=read(WORK/'desktop-native/report.json')
    assert perf['requests']==3 and perf['completed'] and native['passed']
    runtime=[]
    for r in perf['rows']:
        w=r['worker']['profile'];runtime.append({'sourceId':r['sourceId'],'requestSeconds':r['requestSeconds'],
            'automatedImportToPreviewSeconds':r['automatedImportToPreviewSeconds'],'timedOut':r['timedOut'],
            'strategyGeometrySeconds':w['strategyGeometrySeconds'],'detectorLoadingSeconds':w['detectorLoading']['seconds'],
            'productionPhases':w['production']['phases'],'detectorPhases':w['detector']['phases'],
            'peakWorkerMiB':w['resourcesEnd']['peakRssBytes']/1024**2,'validByStrategy':w['validByStrategy']})
    summary={'schema':'ghx.stage5g-root-cause/1','createdUtc':datetime.now(timezone.utc).isoformat(),
        'productionSha256':production['sha256'],'detectorSha256':candidate['modelSha256'],
        'coverage':audit['coverage'],'unsupportedWallParts':audit['unsupportedWalls'],
        'data':{'validation':12,'legacyTest':64,'additionalTest':12,'doorCases':76,'windowCases':75,'wallRasterCases':69,'roomRasterCases':62,
            'license':'CubiCasa5K noncommercial research only','newDatasetsAcquired':False,'regionalDrawingCohort':None},
        'analysis':analysis,'strictApplicationValidation':front['summary'],'strictEditingQuality':strict['summary'],
        'cachedStructuralStages':stages['summary'],'runtime':runtime,'interactionTasks':interaction,
        'fixedConfigurationSha256':sha(WORK/'selection-v1/frozen.json'),'trainingRuns':0,'productionChanged':False,
        'deploymentRecommended':False,'recommendation':'E: preserve the field of view and improve walls first; establish a common geometry/validation contract; then improve opening precision and test human review on complete tasks.'}
    dump(out/'results-summary.json',summary)
    pooled=evaluation['summary']['pooled'];coverage=audit['coverage'];oracle=table(pooled,[('oracle-A','A: detector / predicted walls'),('oracle-B','B: same detector / verified bands'),('oracle-C','C: true openings / predicted walls'),('oracle-D','D: true openings / verified bands'),('oracle-parent','Source-parent association oracle')])
    strategies=table(pooled,[('production','Production'),('hard','Stage5G hard constraints'),('soft','Validation-selected soft scoring'),('ranking','Geometry ranking, no soft threshold'),('review','Review only; no structural changes')])
    runtime_table='\n'.join('| '+r['sourceId']+f" | {r['requestSeconds']:.2f} s | {r['automatedImportToPreviewSeconds']:.2f} s | {r['strategyGeometrySeconds']['soft']:.3f} s | {r['peakWorkerMiB']:.1f} MiB |" for r in runtime)
    loss=read(WORK/'diagnosis-v2/summary.json')['recallLossAttribution']
    loss_table='\n'.join('| '+reason.split(':',1)[1]+' | '+str(v['trueAtC'])+' | '+str(v['allRejected']-v['trueAtC'])+' |' for reason,v in loss.items() if reason.startswith('geometry-fusion:'))
    strict_table='\n'.join('| '+title+f" | {front['summary'][mode]['basicHouseModelPassed']}/76 | {front['summary'][mode]['correctionValidatorPassed']}/76 | {pct(strict['summary'][mode]['wallOccupancyIoU'])} |" for mode,title in [('production','Production'),('hard','Hard'),('soft','Soft'),('oracle-A','Oracle A'),('oracle-B','Oracle B'),('oracle-C','Oracle C'),('oracle-D','Oracle D'),('oracle-parent','Source-parent oracle')])
    text=f'''# Stage 5G — Ground-truth geometry and recognition diagnostics

Generated {summary['createdUtc']}. **Diagnosis complete; no training, model promotion, production preprocessing changes or deployment.**

The evidence supports **E: a prioritized combination**. Preserve the complete drawing and improve structural recognition first; establish consistent geometry and validation rules next; then improve opening precision and evaluate a human-assisted workflow. Threshold tuning alone cannot recover structures outside the model's field of view or supply missing supporting walls. None of the experimental fusion strategies qualifies for deployment.

## Evidence and isolation

- [Machine-readable results](benchmarks/stage5g-v1/results-summary.json), [offline nine-panel inspector](../.verification/stage5g/evaluation-v2/index.html), [full experiment results](../.verification/stage5g/evaluation-v2/results.json).
- [Every rejected saved candidate](../.verification/stage5g/diagnosis-v2/rejected-candidates.jsonl), [recall-loss analysis](../.verification/stage5g/diagnosis-v2/summary.json), [source geometry coverage](../.verification/stage5g/prepared-v3/audit.json).
- [Frozen validation selection](../.verification/stage5g/selection-v1/frozen.json), [protocol](../ai/experiments/stage5g/protocol-v1.json), [strict frontend validation](../.verification/stage5g/frontend-geometry.json), [editing-admissible scores](../.verification/stage5g/strict-editing-quality.json).
- [Fresh runtime measurements](../.verification/stage5g/performance-v1/results.json), [actual browser action evidence](../.verification/stage5g/interaction-analysis.json), [native acceptance](../.verification/stage5g/desktop-native/report.json), [desktop payload verification](../.verification/stage5g/desktop-verification.json).

Production checkpoint `{production['runId']}`: `{production['sha256']}`. Preserved experimental YOLOX-Nano: `{candidate['modelSha256']}`. Both remain unchanged. The pre-stage source checkpoint is recorded in [initial state](../.verification/stage5g/initial-state.json); final evidence and the post-stage source checkpoint are recorded in [verification](benchmarks/stage5g-v1/verification.json).

The existing 12 official validation drawings select soft-policy parameters; the same 64 legacy and 12 additional held-out drawings receive final diagnostic comparisons. These test drawings have been examined in previous stages: they are held out from training, not a new blind generalization sample. Existing split/leakage reservations and immutable dataset evidence were retained; no training data, weights, official partitions or annotations were rewritten. No new dataset was acquired. No permissioned Guyanese/Caribbean cohort is available.

CubiCasa5K retains its archived CC BY-NC-SA 4.0 / repository CC BY-NC 4.0 restrictions and is treated as **noncommercial research data**. Research weights and outputs remain outside commercial runtime payloads. No commercial authorization is inferred.

## 1. Reproduced Stage 5F and recall-loss attribution

Re-scoring frozen prediction caches and replaying geometry on all 76 cases reproduced exact native proposal matching, accepted detector IDs, actual opening geometry, and wall/room raster IoUs. This is not a claim of 76 fresh neural-inference requests; three fresh validation-source neural requests are profiled separately below. The baseline gate passed before diagnostic conclusions. The quoted **1,856 → 100 counts false positives, not total proposals**:

| Frozen stage | Scored proposals | True positives | False positives |
|---|---:|---:|---:|
| B: YOLOX, score ≥ 0.1 | 2,289 | 433 | 1,856 |
| C: class-calibrated | 686 | 139 | 547 |
| D: geometry fusion | 156 | 56 | 100 |

Confidence calibration loses 294 previously matched source apertures. In proposal-ID terms, 295 prior true proposals are removed and one alternate true proposal gains the match through greedy reassignment. Geometry loses a further 83 matched source apertures with no compensating new true aperture. Fewer proposals alone is not evidence of improvement.

The geometry step rejects 530 calibrated proposals: **83 true and 447 false**. Attribution uses the frozen one-to-one C matches:

| Geometry rejection reason | True proposals lost | Other rejected proposals |
|---|---:|---:|
{loss_table}

The ledger contains **{analysis['rejectionLedgerRows']:,} rejected candidates** across all saved Stage5E retained scores, including 20,315 below the original operating point. Each row includes class, uncalibrated detector score, untouched box, nearest predicted and verified source band, perpendicular/finite-segment distances, angular mismatch, span/proportion checks, rejection stage/reason, best source overlap and one-to-one B/C status. Unknown reference classes remain unknown. Overlap with a true aperture is distinguished from a one-to-one true detection; duplicates cannot all receive credit. Pre-NMS proposals discarded before Stage5E caching cannot be reconstructed for every drawing and are outside this audit.

Of the 83 legitimate calibrated rejections, 46 have no eligible predicted wall but gain one with verified bands under the same per-wall hard rules. Sixteen still have no eligible band, 20 have eligible support in both wall sets but fail other fusion restrictions, and one has eligible predicted support only. Nearest-wall constraint failures are nonexclusive: distance 36, endpoint/span 26, angle 21 and wall fraction 15. These are diagnostic constraints, not calibrated probabilities. Stage5F also loses ten of its 56 native true proposals after 3D projection (eight doors, two windows); only 46 retain the same source aperture match.

## 2. Ground-truth wall/opening controls

Native source polygons are authoritative. The adapter accepts convex straight quadrilateral wall bands only when long faces are approximately parallel, the axis is unambiguous and projected source-polygon IoU is at least 0.90. Across validation plus test, **{coverage['verifiedBandParts']:,}/{coverage['sourceWallParts']:,} parts** pass. Unsupported parts: 88 below band-IoU tolerance, 81 ambiguous axes, 16 nonparallel faces and eight holes/invalid polygons. They are recorded without repair and remain represented in applicable source denominators. This verifies annotation-to-band compatibility; it is not independent architectural or engineering certification.

All {coverage['annotatedOpenings']:,} annotated openings have a unique source-hierarchy parent; {coverage['uniqueVerifiedParent']:,} have a representable parent band. Actual physical heights, roofs and building scale are not annotated sufficiently for accuracy claims. The existing illustrative scale is retained in A–D; new heights/sills use stated display assumptions. No source bands are claimed to provide a verified architectural junction graph.

A–D start with isolated copies whose automatic openings are empty, keeping predicted rooms/defaults fixed. A/B use identical frozen Stage5F calibrated proposals. C/D use exact source aperture polygons with **null model confidence**, never invented confidence=1. The same deterministic hard placement rules apply. Source-parent is an additional privileged control that bypasses heuristic association/architectural cutoffs while retaining finite-span, overlap and schema safeguards. Stable IDs and deterministic ordering make each run reproducible. Original project data is never edited.

The following are **projected 3D aperture matches**, not raw detector F1, and are measured before strict editing validation:

{oracle}

Door scoring covers 76 drawings / 813 source doors; window scoring covers 75 / 679. Wall occupancy uses 69 compatible reference masks; room occupancy uses 62. Unavailable annotations are not negative objects. Room occupancy is unchanged at {pct(pooled['production']['roomOccupancyIoU'])} because these controls deliberately preserve predicted rooms; this is not evidence that complete buildings were reconstructed correctly.

The separate [answer-guided representability experiment](../.verification/stage5g/representability-v1/results.json) selects an existing wall using the true aperture polygon, requiring actual projected IoU ≥ 0.5 and nonoverlapping valid spans. Predicted walls can represent **215/813 doors (26.45%) and 354/679 windows (52.14%)**. Verified bands represent **810/813 (99.63%) and 662/679 (97.50%)**. Precision=100% there is by construction and is not recognition performance. Ordered greedy admission is an achievable conditional diagnostic, not a mathematical global optimum. No new walls are invented. This isolates a large structural/representation bottleneck even when opening detection and association are privileged with the answer.

## 3. Neural, extraction, coordinate and geometry failures

[Cached structural-stage comparisons](../.verification/stage5g/structural-stages.json) use the same 69 whole-frame reference masks. Mean wall IoU is **{pct(stages['summary']['cachedFloat32NeuralWallIoU'])} for archived float32 neural predictions**, {pct(stages['summary']['extractedWallPolygonsIoU'])} for extracted 2D wall polygons, {pct(stages['summary']['extractedWallPolygonsMinusExtractedOpeningsIoU'])} after subtracting their extracted openings, and {pct(stages['summary']['finalReconstructedWallOccupancyIoU'])} for final 3D wall occupancy. The neural wall signal is already weak; the entire failure cannot be attributed to the final fusion algorithm. These successive representations are observational comparisons, not isolated causal interventions.

[Corrected field-of-view measurements](../.verification/stage5g/visibility-v2/results.json) distinguish the full prepared crop from the intermediate 2048-pixel resize and the final 256-square network fit. At least 95% of the annotated area is excluded for **323 wall parts, 143 doors, 142 windows and 147 room parts**. Some annotation area is lost on 24/69 wall-eligible drawings and 23/62 room-eligible drawings. These counts measure visibility, not proof that every retained object would otherwise be recognized. An earlier diagnostic mistakenly used the capped intermediate image as a crop; it remains archived as v1 and is superseded by v2 plus three regression tests.

Among fully visible source apertures, the approximate median thickness at network input is **2.42 pixels for doors and 4.37 for windows**; 237/669 doors and 21/529 windows are below two pixels. This supports a resolution constraint, without proving that a larger network or input will improve recognition. No input resolution or production crop was changed.

Positive source-band diagnostics map 371 of 2,759 predicted wall parts to a source polygon at IoU ≥ 0.5; fragmentation prevents treating the remainder as a simple count of wrong walls. Median relative thickness error on those matched positive parts is 17.89%. Mean predicted-endpoint distance to the verified source axis network is 40.21 native pixels; source part endpoints are not junction ground truth, and these are not metre-scale errors. Seven source windows lack a single aligned in-span predicted support but overlap multiple aligned segments; three have at least 95% combined longitudinal coverage. Their gaps and wall IDs are recorded; no automatic merging occurs.

Native→world→native numerical round-trip error is at most **{audit['maximumCoordinateRoundtripErrorPx']:.3g} px**. This verifies internal coordinate algebra, not measured building scale or independently correct preprocessing registration. A separate concrete cross-language tolerance issue appears in `high_quality_architectural/1778`: window `win2` ends at 0.686 m on wall `w32`, whose computed length is 0.6859999999999999 m. Python accepts its 1.11e-16 m excess within tolerance; the frontend basic validator rejects it. No validator or saved geometry was changed.

Source-parent agreement is reported only for matched projected apertures with usable correspondence. For oracle C, 348 map to the correct source wall, three to an incorrect wall, and 107 lack an unambiguous predicted→source wall mapping. In the soft strategy, 102 newly placed matched apertures map correctly and 30 remain unmapped; preserved production openings are excluded from this association subscore. This is conditional annotation-parent agreement, not global wall-association accuracy. Door hinge/swing orientation, engineer-approved connectivity, measured dimensional accuracy and complete-house accuracy remain unavailable.

## 4. Hard, soft, ranking and review comparisons

The 20 finite validation configurations use frozen feature weights over detector score, alignment/proximity, relative dimensions and finite-span coverage. Selection uses official validation data only, minimum per-class match/recall gates and macro F0.5. Selected weights are **0.50 / 0.20 / 0.15 / 0.15**, threshold **0.50**. The validation set yields door P/R/F1 36.00/17.65/23.68% and window 38.89/26.58/31.58%. The evidence scores are heuristics, not calibrated model probabilities. No weights are learned and no neural optimizer is invoked.

These Stage5G controls share the Stage5E ≥0.1 proposal pool, predicted walls and all protected production openings. Hard uses the frozen per-wall constraints; soft uses the validation-selected score; ranking removes only the soft threshold, retaining schema/nonoverlap guards. Selection used the diagnostic validation copies with automatic openings cleared, whereas these final production-preserving controls retain existing openings. That difference in admission conditions limits optimality of the selected policy; it was not retuned after viewing test results. A future experiment should preregister identical validation/evaluation preservation rules. These controls are not identical implementations of Stage5F's automatic-opening replacement and class-conflict logic. Stage5F reproduction is reported separately. All preserve walls, rooms, original openings and manual properties; rejected/deleted-source IDs are protected. Review-only preserves all proposals for inspection without altering 3D structure.

{strategies}

The final soft strategy produces 182 false door openings and 495 false window openings, compared with production's 25 and 381. It increases recall but does **not** improve door precision or structural fidelity. The paired mean wall-occupancy change is −0.00782; the descriptive 95% paired layout bootstrap interval is [−0.01318, −0.00292] (69 eligible layouts, 2,000 resamples, seed 5701). Hard is −0.00361 [−0.00843, +0.00082]; ranking is −0.02049 [−0.02840, −0.01338]. Known family correlation and previous examination of these drawings limit generalization of these intervals. No test metric was used to revise parameters.

**Python schema validity is insufficient for desktop editing validity.** The existing frontend validators were run read-only on all 760 outputs. Source-derived bands overlap in 15/76 cases and are blocked by the correction validator; this is not a successful import. The second browser scaffold (`high_quality_architectural/3195`) is also explicitly blocked for overlapping `gt-g57` and `gt-g63`.

| Geometry | Basic frontend schema | Strict correction validation | Editing-admissible wall IoU |
|---|---:|---:|---:|
{strict_table}

Editing-admissible metrics assign zero matches/occupancy to blocked outputs while retaining reference denominators; full per-class results are linked above. The production overlap case is `high_quality_architectural/5039`; the other production failure is the floating-point boundary case described above. No problematic wall or correction is silently discarded to pass a gate. Straight-band normalization and shared validation tolerances are future work.

## 5. Visual inspection and correction effort

The inspector contains nine full-frame panels per drawing: original image, source walls/openings and adapter coverage, production aperture differences, calibrated detections, C/D controls, source-parent oracle, soft reconstruction differences and rejected genuine proposals. Green means matched projected aperture, cyan missed annotation, red unmatched projection; unsupported source wall bands are orange. Actual production and selectable diagnostic HouseModels render separately with opening cuts and orbit controls. No internet requests are needed. [A difficult digital-plan contact sheet](../.verification/stage5g/evaluation-v2/visual-review-contact.png) and [a difficult scanned multistorey sheet](../.verification/stage5g/evaluation-v2/case-046/rejected-true.png) support individual inspection. They show improved source-parent localization alongside persistent soft-strategy errors; source images remain unchanged. Screenshots and browser checks cover every cohort/style filter and all diagnostic selections.

The [review-budget simulation](../.verification/stage5g/evaluation-v2/review-operation-simulation.json) uses source truth only to score a fixed proposal list. At five proposals per drawing, geometry ranking exposes 138 matched openings versus confidence ranking's 117 across 76 drawings. At ten: 214 versus 199; at twenty: 311 versus 297. These are proposal-review capacities, not user-time or labor savings. Missing additions remain numerous; screening and correction costs are not interchangeable.

Actual public-UI tasks reproduce **11 manual-add actions versus 5 proposal-review actions** for the same true window in `colorful/14935`, twice. Browser-exported 3D apertures match the source at IoU ≥0.5, and walls/original detections are preserved. Tasks provide verified walls, the correct supporting wall and a preselected true proposal. There are **zero human participants**, no human-time measurement, and no search, false-positive screening, wall repair or whole-building task. A second drawing's two tasks are blocked by overlapping source-derived walls and are retained as failures. Early harness attempts also failed on research-fixture provenance, pointer visibility and browser waits. **No whole-building user-effort improvement is established.**

## 6. CPU performance and reliability

Three fresh research requests use the predetermined first validation drawing per style, one repetition, concurrency one, two Torch threads and a 180-second deadline. Each runs unchanged production U-Net preprocessing/inference plus the saved tiled YOLOX, then shares those exact predictions across all geometry strategies. No full-frame information is removed for performance. Measurements are CPU-only on this 12-logical-CPU, approximately 16 GB host. Process peak memory excludes the browser, OS and other processes; GPU memory is not claimed.

| Validation drawing | Fresh request | Automated click→preview | Soft geometry overhead | Peak worker memory |
|---|---:|---:|---:|---:|
{runtime_table}

All three requests finish before the deadline; **0/3 timeouts**, with valid schema/UI preview replies. Mean request time is {np.mean([r['requestSeconds'] for r in runtime]):.2f} s; mean automated import-to-preview is {np.mean([r['automatedImportToPreviewSeconds'] for r in runtime]):.2f} s. This excludes human review, file-selection time, service startup and native window launch, and includes diagnostic worker output/serialization. It is not a timed human import study or proof of heavy-load reliability.

U-Net model initialization is 0.19–0.33 s and neural prediction 0.55–1.03 s; production geometry extraction is 6.95–19.33 s. YOLOX loading is 1.15–1.77 s, tiled neural inference 4.82–15.99 s and prediction merging 1.02–5.43 s. Soft geometry adds 0.022–0.670 s. Serialization, preprocessing, interpreter imports and diagnostics account for further time; phase totals must not be interpreted as a complete mutually exclusive allocation. Full per-source profiles are linked above. Geometry extraction, tiled inference and merging deserve controlled profiling before inference accuracy is traded for speed.

The unchanged installed Tauri runtime passes a fresh packaged offline import/correction/save/reopen test; its separate permissioned ResPlan inference takes **{native['inferenceSeconds']:.3f} s** with its ordinary four-thread policy. Stage5F's archived same-runtime six installed-service controls averaged 41.52 s on these validation sources. This stage's three hybrid controls are not paired current production requests: warmup, host load, browser versions, diagnostic payloads and thread policies differ. No speedup/regression percentage is inferred. Native WebView2, the offline inspector and headless Chromium preview tests are distinct checks; isolated harness timeouts are recorded separately from the three neural-request deadlines.

## 7. Verification and remaining limits

- **152 Python regression tests passed**, including 17 Stage5G geometry/selection contracts; **three additional cached-frame regression tests passed**. The initial shared pytest temporary-directory cleanup hit Windows access denial; the isolated-basetemp run passed.
- **613 frontend tests passed** with one worker; frontend type checking and lint passed. **22 backend tests passed** with an existing Starlette deprecation warning.
- Native installed Tauri/WebView2 checks passed packaged offline inference, structured correction-to-3D updates, undo/redo, invalid-geometry recovery, saving/reopening, browser-project migration, original-image bytes and backup recovery. Test projects use disposable storage.
- Offline inspector checks passed 76 cases, nine panels, style/cohort filters, strategy selection, orbit and no remote requests. Existing frontend geometry code separately evaluated all 76×10 houses and recorded failures.
- All four runtime payloads and all three executable hashes match Stage5F. Production checkpoints, selected-model settings, preprocessing and earlier sealed results are unchanged. No new experiment checkpoint exists; temporary model-file fixtures made by regression tests remain confined to their pytest directories. No user projects or backups were opened by diagnostic tools.

Limits: partial straight-band annotation coverage; no verified architectural junction graph, dimensional scale, roof/height/sill/swing labels or complete-house truth; generic room labels combine differing source categories; scanned multi-floor sheets are not equivalent to verified separated levels; imperfect test-family knowledge; reused held-out data; three latency observations; only one completed restricted UI task drawing and no human study. Strict UI failures prevent claiming all schema-valid outputs are editable. No regional accuracy or commercial eligibility is established.

## 8. Recommended next stage — require a new approval

1. **Preserve full drawing coverage and improve walls first.** Design isolated full-footprint preprocessing and higher-resolution/tiled structural-inference controls against the existing crop and cached float32 wall masks. Keep edge rooms and multiple floor-plan regions visible. Compare wall segmentation, connectivity, thickness and editable reconstruction using identical validation/test partitions. Do not assume a larger input or architecture helps; bound runtime and retain production behavior until evidence supports a separately approved change.
2. **Establish a common geometry contract.** Reconcile Python/frontend endpoint tolerances, detect overlapping/fragmented source bands and design provenance-preserving wall-network normalization. Preserve stable IDs, opening associations and approved corrections. Validate source-parent controls against the strict correction editor; do not invent walls or silently merge uncertain structures.
3. **Improve opening precision with structural uncertainty exposed.** Investigate annotation/symbol and localization failures using the rejection ledger. A detector upgrade or further training needs separate approval, rights checks and independent regression gates. Confidence thresholds alone discarded 294 true apertures and did not solve reconstruction.
4. **Run a real human-assisted study.** Compare confidence/ranked review with manual editing on complete buildings, including false detections and missing structures, using repeated timed tasks or verified action counts. Preserve uncertain proposals without automatic structural changes until they are reviewed. The restricted window task justifies testing this workflow, not claiming broad effort savings.

Stop here for review. **No training, production change, model promotion or deployment is authorized by these findings.**
'''
    (ROOT/'docs/AI_STAGE5G_ROOT_CAUSE_REPORT.md').write_text(text,encoding='utf-8')
    print('Stage5G root-cause report and machine-readable summary written',flush=True)
