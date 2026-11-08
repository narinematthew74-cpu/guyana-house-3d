"""Write Stage5F measured results; never train, select or deploy anything."""
from pathlib import Path
from datetime import datetime
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,dump,sha


def fmt(v):return 'unavailable' if v is None else f'{v:.4f}'


if __name__=='__main__':
    reproduction=read(WORK/'reproduction.json');frozen=read(WORK/'frozen-calibration.json');grid=read(WORK/'threshold-grid.json')
    geometry=read(WORK/'geometry-grid.json');evaluation=read(WORK/'evaluation-v1/results.json');analysis=read(WORK/'analysis.json')
    perf=read(WORK/'performance-v2/results.json');native=read(WORK/'desktop-native/report.json');desktop=read(WORK/'desktop-verification.json')
    data=read(WORK/'data-verification.json');visual=read(WORK/'visual-review.json');viewer=read(WORK/'evaluation-v1/viewer-test.json')
    rejection_cost=read(WORK/'rejection-cost.json')
    memory=read(WORK/'performance-v2/installed-memory.json')
    assert reproduction['passed'] and native['passed'] and desktop['passed'] and data['passed'] and visual['completed'] and viewer['passed'] and perf['completed']
    assert sha(WORK/'frozen-calibration.json')==evaluation['frozenConfigurationSha256']
    for name,digest in frozen['calibrationCodeHashes'].items():assert sha(ROOT/name)==digest,name
    comparisons=[];reconstruction_rows=[];projection_rows=[];ap_rows=[]
    for cohort,modes in evaluation['cohorts'].items():
        for mode,values in modes.items():
            for label,s in values['detection']['legacy']['perClass'].items():
                comparisons.append(f"| {cohort} | {mode} | {label} | {s['cases']} | {fmt(s['precision'])} | {fmt(s['recall'])} | {fmt(s['f1'])} | {s['matched']} | {s['falsePositives']} | {fmt(s['falsePositivesPerDrawing'])} | {fmt(s['matchedCentreErrorOriginalPx'])} |")
                ap=values['detection']['AP']['perClass'][label]
                ap_rows.append(f"| {cohort} | {mode} | {label} | {fmt(ap['AP50_95'])} | {fmt(ap['AP50'])} |")
            r=values['reconstruction'];reconstruction_rows.append(f"| {cohort} | {mode} | {r['validHouses']}/{r['cases']} | {r['wallOccupancyCases']} | {fmt(r['meanWallOccupancyIoU'])} | {r['roomOccupancyCases']} | {fmt(r['meanRoomOccupancyIoU'])} |")
    for mode,s in analysis['cohorts']['pooled']['reconstruction'].items():
        for label,p in s['projectedOpeningMetrics'].items():
            projection_rows.append(f"| {mode} | {label} | {p['predicted']} | {p['matched']} | {p['predicted']-p['matched']} | {fmt(p['precision'])} | {fmt(p['recall'])} | {fmt(p['f1'])} |")
    threshold_rows=[]
    for label,entry in grid['perClass'].items():
        chosen=entry['selected']['config']
        for trial in entry['grid']:
            cfg=trial['config']
            if {k:v for k,v in cfg.items() if k!='threshold'}!={k:v for k,v in chosen.items() if k!='threshold'}:continue
            s=trial['metrics'];threshold_rows.append(f"| {label} | {cfg['threshold']} | {fmt(s['precision'])} | {fmt(s['recall'])} | {fmt(s['f1'])} | {fmt(trial['f05'])} | {s['falsePositives']} | {'selected' if cfg==chosen else ''} |")
    geometry_rows='\n'.join(f"| {p['profile']['id']} | {p['validHouses']}/{len(read(WORK/'validation-v1/results.json')['rows'])} | {fmt(p['wallOccupancyIoU'])} | {p['wallDelta']:+.5f} | {fmt(p['macroProjectedF05'])} |" for p in geometry['profiles'])
    ci_rows=[]
    for cohort in ('legacy','independent','pooled'):
        r=analysis['cohorts'][cohort]['wallDvsABootstrap'];lo,hi=r['pairedDelta95Interval']
        ci_rows.append(f"| {cohort} | {r['cases']} | {r['meanDelta']:+.5f} | [{lo:+.5f}, {hi:+.5f}] |")
    detector_ci=[]
    for cohort,modes in evaluation['cohorts'].items():
        for label,metrics in modes['D']['pairedDifferenceFromProduction'].items():
            for metric in ('precision','recall','f1','falsePositivesPerDrawing'):
                lo,hi=metrics[metric]['pairedDelta95Interval'];detector_ci.append(f'| {cohort} | {label} | {metric} | [{lo:+.4f}, {hi:+.4f}] |')
    performance={};runtime_rows=[]
    for mode in ('production-installed','research-hybrid'):
        rows=[r for r in perf['rows'] if r['mode']==mode];times=[r['requestSeconds'] for r in rows];previews=[r['automatedImportToPreviewSeconds'] for r in rows if r['automatedImportToPreviewSeconds'] is not None]
        performance[mode]={'requests':len(rows),'timeouts':sum(r['timedOut'] for r in rows),'validReplies':sum(r['validReply'] for r in rows),
            'meanRequestSeconds':float(np.mean(times)),'p95RequestSeconds':float(np.quantile(times,.95)),
            'maximumRequestSeconds':max(times),'meanAutomatedImportToPreviewSeconds':float(np.mean(previews)) if previews else None,
            'previewCases':len(previews)}
        p=performance[mode];runtime_rows.append(f"| {mode} | {len(rows)} | {p['validReplies']} | {p['timeouts']} | {p['meanRequestSeconds']:.3f} | {p['p95RequestSeconds']:.3f} | {p['maximumRequestSeconds']:.3f} | {fmt(p['meanAutomatedImportToPreviewSeconds'])} |")
    profiles=[r['worker']['profile'] for r in perf['rows'] if r.get('worker') and r['worker'].get('profile')]
    phases=[]
    for phase in ('imageDecode','imagePreparation','neuralInference','predictionDecode','predictionMerge'):
        phases.append(f"| Detector {phase} | {np.mean([p['detector']['phases'][phase] for p in profiles]):.4f} |")
    for phase in ('modelInitialization','imageDecode','pageRectification','deskew','imagePreparation','neuralInference','geometryExtraction','houseReconstruction'):
        measured=[p['production']['phases'][phase]['seconds'] for p in profiles if phase in p['production']['phases']]
        phases.append(f"| Structural pipeline {phase} | {np.mean(measured):.4f} |")
    for key in ('filteringSeconds','fusionSeconds'):
        phases.append(f"| {key} | {np.mean([p[key] for p in profiles]):.4f} |")
    performance['experimentalPeakRssBytes']=max(p['resourcesEnd']['peakRssBytes'] for p in profiles)
    performance['meanDetectorLoadingSeconds']=float(np.mean([p['detectorLoading']['seconds'] for p in profiles]))
    performance['installedPythonMemorySubset']=memory
    pooled=analysis['cohorts']['pooled']['reconstruction'];b=pooled['A']['wallOccupancyIoU'];d=pooled['D']['wallOccupancyIoU']
    summary={'schema':'ghx.stage5f-summary/1','reproduction':reproduction,'frozenCalibration':frozen,'cohorts':evaluation['cohorts'],
        'analysis':analysis,'rejectionCost':rejection_cost,'performance':performance,'nativeWindows':native,'desktop':desktop,'data':data,
        'trainingRuns':0,'productionChanged':False,'modelPromoted':False,'deploymentRecommended':False,
        'commercialDeploymentAllowed':False,'recommendation':'Retain production; precision/recall and final-house gates are not satisfied; stop for review.'}
    docs=ROOT/'docs/benchmarks/stage5f-v1';docs.mkdir(parents=True,exist_ok=True);dump(docs/'results-summary.json',summary)
    reasons='\n'.join(f'| {reason} | {count} |' for reason,count in sorted(analysis['geometryReviewReasons'].items(),key=lambda p:-p[1]))
    doc=f'''# Stage 5F: detector calibration and geometry-aware fusion

Date: 2026-10-25 (Guyana). **Completed isolated calibration, frozen held-out evaluation and runtime tests. Zero training runs; no model promotion or production changes.**

**Recommendation: do not deploy.** D reduces accepted-proposal false positives sharply versus Stage 5E, but loses too many real openings, especially windows. Door precision still trails production in both test cohorts. Actual-house false positives persist, and the small pooled wall-occupancy change is not statistically established. Research-only rights independently prohibit commercial integration under this work.

[Measured results](benchmarks/stage5f-v1/results-summary.json), [verification manifest](benchmarks/stage5f-v1/verification.json), [offline visual inspector](../.verification/stage5f/evaluation-v1/index.html).

## 1. Reproduced baseline and immutable inputs

Loaded the saved two-class YOLOX-Nano state strictly, without optimizer or parameter updates. Candidate SHA256 remains `cdf098b933b83868b41dc64fb17e2f28b88363d3b690951d2ee6d2f4a53919fb`. Production remains `R20261003-124349-commercial_compatible-quick`, SHA256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`.

Re-scored all **76 retained detection cases**, re-created all **76 Stage 5E hybrid houses exactly**, and independently re-rasterized the **69** scorable wall comparisons. Stage 5E wall IoU reproduced exactly: **0.3230153338 baseline / 0.3142933275 hybrid**. Legacy door/window F1 reproduced **0.0415512465 / 0.1056829511** for production and **0.1784803672 / 0.3035274815** for tiled YOLOX. Independent 12-case production F1 **0.0291970803 / 0.0707070707** and YOLOX **0.2422535211 / 0.2439024390** also reproduce.

The initial fresh detector pass completed **nine** drawings with bit-identical retained predictions. First cases took 45–59 seconds under the current host load; the rest of that repeated neural pass was stopped deliberately. Partial caches and the original log remain. All-76 metric/house replay uses sealed retained predictions; **it is not claimed as 76 fresh neural runs**. Fresh native inference and all 12 later controlled requests are measured separately. [Reproduction evidence](../.verification/stage5f/reproduction.json).

The Stage 5E revision-3 pools, official split hashes, checkpoint inventory and evaluation configuration remain unchanged: 127 training-pool sources (unused here), 12 monitoring drawings, 64 legacy and 12 additional held-out drawings. Pool membership and official-validation status were checked before selection. Current canonical conversion/export hashes, all official partition files, and **215 source image/SVG pairs** were additionally rehashed without changes. The previous rotated/mirrored duplicate-family screen is inherited against unchanged inputs; unknown building-family relationships are not certified absent. Final-test reservations remain protected; no reserved ResPlan final-test pixels were used. [Data verification](../.verification/stage5f/data-verification.json).

Phase 1 accessed held-out data only to reproduce the previous fixed study, as requested. Calibration then consumed only the 12 validation sources. The final settings were exclusively written and hash-sealed at **{frozen['frozenUtc']}**, before the new held-out A/B/C/D results were read. Selection code accepts validation-only rows and never opens held-out caches; code/configuration hashes are checked after evaluation. These 12 monitoring drawings already selected the Stage 5E checkpoint, so they are not independent calibration-validation evidence.

## 2. Calibration configurations and per-class tradeoffs

[Finite protocol](../ai/experiments/stage5f/protocol-v1.json): eight score thresholds (0.10–0.80), two additional NMS thresholds (0.25/0.50), optional near-duplicate suppression, and three size/aspect profiles: **96 configurations per class**. Search retains original coordinates. It does not crop or resize inference images or alter production preprocessing. Native Stage 5E detections are already NMS-suppressed at 0.5 and capped at 300; additional suppression cannot recover discarded boxes, and **higher upstream NMS thresholds were not evaluated**.

Per-class selection first asks for precision >=0.50, recall >=0.05 and at least three matches; it maximizes F0.5, then F1/precision and fewer false positives. Empty detections cannot win. If no configuration meets the precision target, a declared recall/match-constrained F0.5 fallback is reported. **Doors failed the validation precision target**: selected precision 0.1899. Windows met it at 0.5238. No held-out threshold adjustment followed.

Selected: **door score >=0.15; window score >=0.25; additional NMS 0.50; no extra containment/size/aspect filter**. These are operating thresholds, **not calibrated confidence probabilities**. The search did not establish that stricter shape filters or duplicate removal help on this validation population.

The following threshold comparisons hold all other settings at the selected configuration:

| Class | Threshold | Validation precision | Recall | F1 | F0.5 | FP | Selection |
|---|---:|---:|---:|---:|---:|---:|---|
{chr(10).join(threshold_rows)}

[Complete threshold grid](../.verification/stage5f/threshold-grid.json), [frozen configuration](../.verification/stage5f/frozen-calibration.json). With only 12 monitoring layouts and many settings, validation overfitting remains a limitation.

## 3. Geometry validation and correction safety

The private module `ai/ghai/realworld/stage5f_fusion.py` requires alignment, a reliable box axis, a complete in-wall span, endpoint margins, relative span/thickness and wall-length bounds, an unambiguous supporting wall, and compatible existing openings. Nearness alone is insufficient. Overlapping opposite-class detections with similar uncalibrated scores are queued for review; they are not arbitrarily reclassified. Unsupported categories, invalid frames/scales and nonfinite predictions are rejected safely.

All three fixed profiles were evaluated on validation before the final test. One original validation drawing, `high_quality/4550`, has an out-of-span production opening (`win7` on `w27`) at the benchmark's illustrative scale. It remains in the denominator with zero valid-output occupancy; no wall or valid house was invented. The original harness assumed every production result had a HouseModel; that missing-case error was corrected, preserving completed outputs and the initial failure log. The geometry gate requires **no new invalid houses**, rather than silently excluding this existing failure.

| Validation profile | Valid houses | Wall IoU | Change from baseline | Mean projected-opening F0.5 |
|---|---:|---:|---:|---:|
{geometry_rows}

The selected **conservative** profile has 15° maximum alignment error, axis ratio >=2, wall-distance allowance of half thickness plus one source pixel, aperture <=35% of wall length, span/thickness bounds 12 for doors / 24 for windows, a quarter-thickness endpoint margin and a 1.5 opposing-score separation ratio. These are explicit heuristics, not architectural probabilities.

Existing openings are protected by default. Only known automatic benchmark IDs were unlocked. D blocks reclassification of existing openings and unsupported width changes; same-class updates preserve IDs and configured height/sill properties. Original wall/room/default/roof data and unmatched opening IDs survive. Deleted/rejected source IDs and source-region tombstones prevent reintroduction. Placements rejected by HouseModel validation revert safely. **No walls are created, moved or deleted.** These contracts are tested; the desktop's persistent correction-history adapter is not connected to this research module. Saved user projects were not opened by the research pipeline.

## 4. Held-out A/B/C/D ablation

A = production recognition and house. B = Stage 5E YOLOX at 0.10 without architectural evidence filtering. C = the calibrated class thresholds/suppression. D = C plus the selected geometry checks and fusion. Identical source drawings and category eligibility apply throughout.

B/C require a minimal nearest-wall association and in-span/non-overlap/schema safeguards to produce a representable HouseModel; otherwise there is no valid 3D meaning for a floating detector box. They omit D's alignment, distance, proportions, class-conflict and ambiguity evidence. This negative-control reconstruction differs deliberately from Stage 5E's earlier fusion, while B's detector scores reproduce it exactly.

**D detector scores measure accepted proposals. Actual-house projection scores below separately include preserved original openings.** A proposal rejected as uncertain is a miss for this automatic-detection comparison; it remains in the review ledger rather than being silently discarded.

Native one-to-one polygon matching stays at IoU >=0.5. A class is scored only where source annotations are available (legacy windows: 63 eligible drawings). Localization is the centre error for matched objects in original pixels; it excludes misses and is not a physical-distance claim.

| Cohort | Variant | Class | Cases | Precision | Recall | F1 | TP | FP | FP/drawing | Matched centre error, px |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(comparisons)}

Across eligible test annotations, B has **1,285 door / 571 window FPs**; C has **483 / 64**; D has **85 / 15**. This reduction costs many true detections. D door precision remains below production (0.3113 versus 0.3659 legacy; 0.3333 versus 0.4000 independent). D window recall is only **16/565** legacy and **1/114** independent. A low FP count obtained by missing almost all windows is not success.

## 5. False-positive analysis and visual evidence

Reference-overlap analysis separates likely classification confusion, imperfect same-class extent/duplicate matches, and unresolved unmatched predictions. In B, **102 false door predictions overlap a reference window at IoU >=0.5**; D retains 14 such conflicts. Across D, door FP patterns are 14 opposite-class overlaps, 17 same-class localization/duplicate patterns and 54 unresolved; windows have five localization/duplicate patterns and ten unresolved. These are annotation-overlap diagnostics, not independently verified physical causes. Missing labels can also produce unmatched detections.

| D review reason | Proposals |
|---|---:|
{reasons}

The geometry stage withheld **83 of 139** native-correct C proposals, as well as 447 false proposals. Of the true proposals lost, 61 failed the combined support/alignment/span/proportion check and 12 conflicted with an existing opening class. This locates part of the recall problem in conservative fusion and imperfect production structure, rather than neural scores alone. Among the 56 native-correct proposals accepted by D, only 46 retain the same source-aperture match after 3D projection (31 doors / 15 windows); eight doors and two windows become unmatched. Wall-band thickness, localization and competition with preserved openings can contribute; this is not measured source-wall-ID accuracy. [Rejection/projection diagnostics](../.verification/stage5f/rejection-cost.json).

The [seven-panel inspector](../.verification/stage5f/evaluation-v1/index.html) shows original, source apertures, A/B/C/D proposals and D agreement; it also renders separate baseline/D houses. [Direct visual findings](../.verification/stage5f/visual-review.json) include:

- `colorful/3598`: D removes the prior false openings but accepts **no** proposals, missing every source aperture. Original production openings remain in its house.
- `high_quality_architectural/5760`: a right window matches, but false cuts over solid wall bands remain; this is the largest observed D wall-IoU regression.
- `high_quality_architectural/1778`: some exterior apertures match, while width errors and many interior-door misses persist despite a positive wall-IoU change.
- Independent `high_quality_architectural/6123`: most hatching-related false detections disappear, but most real doors/windows disappear too.

These purposive cases illustrate failures, not unbiased prevalence. All three official styles occur in training; unseen-layout evaluation is **not unseen-style or Guyanese/Caribbean generalization evidence**.

## 6. Reconstruction comparisons and uncertainty

| Cohort | Variant | Valid houses | Wall cases | Wall occupancy IoU | Room cases | Room occupancy IoU |
|---|---|---:|---:|---:|---:|---:|
{chr(10).join(reconstruction_rows)}

Pooled over 69 eligible drawings, A/B/C/D wall IoU is **{fmt(pooled['A']['wallOccupancyIoU'])} / {fmt(pooled['B']['wallOccupancyIoU'])} / {fmt(pooled['C']['wallOccupancyIoU'])} / {fmt(pooled['D']['wallOccupancyIoU'])}**. Stage 5E's actual previous hybrid was 0.3143. D recovers approximately baseline occupancy, but its tiny pooled increase is not statistically established and the independent cohort regresses. All 76 held-out houses remain valid; schema validity is not architectural fidelity. Room occupancy is exactly unchanged between A and D; its pooled value is **{fmt(pooled['D']['roomOccupancyIoU'])}**, not a newly improved room model. The inherited generic-room reference includes annotated outdoor spaces.

Actual 3D wall-aperture bands projected back to the original source references, pooled across the same drawings:

| Variant | Class | Predicted | TP | FP | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|---:|---:|
{chr(10).join(projection_rows)}

**Proposal filtering does not remove false baseline openings.** Final D houses have 102 door / 389 window FPs versus production's 25 / 381 under this projection protocol. Stage 5E's previous hybrid had 334 / 438, so D reduces that earlier noise but still exceeds production. Its projected F1 also trails the previous hybrid's 0.1866 door / 0.1763 window. Maintaining correction safety and unmatched IDs preserves baseline errors; improved proposal precision must not be presented as a completed-house false-positive reduction versus production.

Paired drawing-bootstrap wall-IoU changes, D minus A:

| Cohort | Cases | Mean change | 95% interval |
|---|---:|---:|---|
{chr(10).join(ci_rows)}

Intervals use 1,000 paired image resamples, seed 4242; unknown building-family dependence remains. Small cohorts and very few accepted windows make the estimates exploratory. Undefined precision in an empty bootstrap resample is assigned zero; intervals are descriptive rather than formal model-promotion guarantees.

| Cohort | Class | D minus A metric | Paired 95% interval |
|---|---|---|---|
{chr(10).join(detector_ci)}

[Post-freeze analysis](../.verification/stage5f/analysis.json) additionally records C/D versus B intervals and fixed IoU 0.25/0.75 localization-tolerance diagnostics. Tolerance never changes the official IoU0.5 result or selected settings.

Independent source-wall-ID correspondence, measured physical scale and complete-house 3D truth are unavailable. **Wall association accuracy and complete-house reconstruction accuracy are therefore null**, not invented percentages. Existing wall connectivity and room boundaries are preserved as diagnostics; preservation does not certify that they match a real building.

## 7. Runtime performance and reliability

Intel Core i5-1335U, 12 logical CPUs, ~15.65 GiB RAM, Intel Iris Xe, CPU-only PyTorch. No dependencies, pretrained assets or services were acquired in this stage. The controlled workload uses the fixed first validation source per style, two repetitions, concurrency one, two OMP/MKL/Torch threads and a 180-second request deadline: **{perf['requests']} requests** total. Parameters were already frozen. This is a repeatable small workload, not sustained-load certification; host activity remains uncontrolled.

The installed service/embedded Python files are unmodified. Research responses are intercepted only inside disposable browser contexts and executed by the isolated worker. The research response omits production review overlays/persistent correction stores, so total times are not payload-equivalent and do not prove a deployment speedup. The separate native test retains ordinary desktop startup and its four-thread environment. Both controlled modes use an entered 15m outside width; the accuracy benchmark instead uses an illustrative 15m image-span mapping because true scale is unavailable. Their geometry-failure counts need not agree. Requests run in fixed production-then-hybrid order, and OS caching/host load affect repetition times; these are descriptive timings, not a statistically established speed comparison.

| Pipeline | Requests | Valid replies | Timeouts | Mean request s | P95 s | Max s | Mean automated import-to-preview s |
|---|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(runtime_rows)}

Import-to-preview starts at the Read click and ends after automated approval/apply and two rendering frames in the existing 3D viewer. It excludes file selection, human review, service startup and native-window launch. Failed requests remain in request/timeouts counts and have no preview time. Six requests per mode do not establish population timeout frequency or a reliable tail-latency SLA. Actual native packaged inference on the separate existing licensed ResPlan acceptance fixture took **{native['inferenceSeconds']:.3f} seconds**; its different source/default thread count prevents direct speed comparison with this table.

Experimental fresh-worker mean phase times over {len(profiles)} requests:

| Phase | Mean seconds |
|---|---:|
{chr(10).join(phases)}

Mean detector construction/checkpoint load: **{performance['meanDetectorLoadingSeconds']:.4f} s** per cold worker. Experimental peak process RSS: **{performance['experimentalPeakRssBytes']/1024**2:.1f} MiB**. A passive Windows monitor sampled {len(memory['pythonChildren'])} installed-API Python children during the later part of the controlled run: maximum observed process peak working set **{memory['maximumObservedPythonPeakWorkingSetBytes']/1024**2:.1f} MiB**. It creates no additional inference requests. This subset is not a per-request matched memory comparison, browser memory or tensor-only allocation. GPU memory is unavailable.

Feasible later investigations are model reuse per isolated session, bounded scheduling, avoiding repeated decode work and validating geometry-extraction cost. None was deployed. No speed optimization changes resolution, crops a building, discards rooms or changes production preprocessing here. The current timeout behavior remains unchanged. [Complete timing records](../.verification/stage5f/performance-v2/results.json).

## 8. Verification, failures and preservation

- **134 Python regression tests passed**, including **20 Stage 5F contracts** for class thresholds, validation-only selection, NMS/duplicates, shape checks, supported placement, ambiguous classes/walls, original geometry, corrections/tombstones, deterministic reconstruction and serialization.
- The same **20 Stage 5F contracts also passed in the ordinary backend environment**, without adding research dependencies there.
- **613 frontend tests passed** with one worker. The first parallel run had a five-second storage-test timeout and cleanup race; that seven-test file passed alone at the original timeout, then the full suite passed without product/test-configuration changes. Both logs remain.
- **22 backend tests passed**. Existing Starlette/Vite warnings remain; no dependency changes were made.
- Offline inspector browser checks passed for all 76 examples, seven panels, cohort/style filters, error sorting and separately labelled 3D/orbit views.
- Real installed **Tauri/WebView2** acceptance passed: offline packaged inference, WebGL/material editing, direct corrections, undo/redo, invalid-geometry recovery, original-byte export, close/reopen persistence and backup restoration, using a new explicitly isolated data directory.
- Four existing canonical/build/portable/installed payload identities and three executable hashes remain identical to Stage 5E. Experimental code/weights are not packaged. The installed performance service uses temporary browser storage; original saved projects/backups were not opened.

The initial performance harness encountered a BOM in the existing installed-location JSON before issuing any requests; its reader was corrected and the completed workload uses a separate versioned output directory. Scientific settings were unchanged. Pre-stage and post-stage source checkpoints preserve the full existing dirty workspace without resetting or committing unrelated changes. Checkpoint hashes, frozen source/configuration hashes, test logs and evidence are sealed in the final verification manifest.

## 9. Rights, limitations and next development

CubiCasa5K remains noncommercial research data: [official archive CC BY-NC-SA 4.0](https://zenodo.org/records/2613548), [official repository CC BY-NC 4.0](https://github.com/CubiCasa/CubiCasa5k). Original provenance and Stage 5E asset notices remain unchanged. Permissive detector code does not grant commercial rights to training data or derivatives. No commercial permission, paid computation, new dataset download or model promotion occurred.

The frozen result **does not meet promotion requirements**: door precision trails production; candidate window recall is extremely low; actual-house false positives persist; wall-occupancy gains are uncertain and not consistent across cohorts; only one model seed/12 monitoring layouts are available; regional/unseen-style evidence and complete-house truth are missing. All current weights and production behavior should remain selected as before.

Recommended next work, subject to a new approval: audit aperture label semantics and hard negatives; collect permissioned regional drawings and a larger independent validation population; expose uncertainty through review proposals rather than treating severe rejection as recognition success; and design explicit provenance-aware review of false automatic baseline openings while preserving approved corrections. Any new calibration policy must be frozen before its final evaluation. Any further training, larger experiment, runtime integration, preprocessing change or deployment requires separate approval. **Stop after Stage 5F review.**

Operating-point-retained bbox AP (not the detector's unsuppressed full PR curve):

| Cohort | Variant | Class | COCO AP50:95 | AP50 |
|---|---|---|---:|---:|
{chr(10).join(ap_rows)}
'''
    (ROOT/'docs/AI_STAGE5F_CALIBRATION_REPORT.md').write_text(doc,encoding='utf-8');print('Stage5F measured report generated')
