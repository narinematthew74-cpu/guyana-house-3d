"""Publish measured Stage 4B outcomes. Read-only with respect to all checkpoints."""
from pathlib import Path
import json
import sys
import collections
import shutil
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.pilots.data import ROOT,sha


def candidate_checks(base,candidate,policy):
    errors=[]
    for label in ('wall','door','window','room'):
        limit=policy['maxWallWindowIoUDrop'] if label in ('wall','window') else policy['maxDoorRoomIoUDrop']
        a,b=base['pixel'][label]['iou'],candidate['pixel'][label]['iou']
        if a is None or b is None or b<a-limit:errors.append(f'{label} pixel IoU regression/missing metric')
    for label in ('wall','window'):
        for metric in ('precision','recall'):
            a,b=base['pixel'][label][metric],candidate['pixel'][label][metric]
            if a is None or b is None or b<a-policy['maxCriticalPrecisionRecallDrop']:errors.append(f'{label} pixel {metric} regression/missing metric')
    for label in ('door','window','room'):
        a,b=base['nativeInstances'][label],candidate['nativeInstances'][label]
        if a['casesScored']!=b['casesScored'] or a['f1'] is None or b['f1'] is None or b['f1']<a['f1']-policy['maxNativeInstanceF1Drop']:
            errors.append(f'{label} native-instance F1 regression/incomparable coverage')
        if label!='room' and a['matchedCentreErrorPx'] is not None and (b['matchedCentreErrorPx'] is None or b['matchedCentreErrorPx']>a['matchedCentreErrorPx']+policy['maxOpeningCentreErrorIncreasePx']):
            errors.append(f'{label} matched centre-error regression')
    for metric,limit in (('houseValidRate','maxHouseValidityRateDrop'),('meanEndpointConnectivityFraction','maxConnectivityFractionDrop'),('reconstructedWallOccupancyIoU','maxReconstructedWallIoUDrop')):
        a,b=base['reconstruction'][metric],candidate['reconstruction'][metric]
        if a is None or b is None or b<a-policy[limit]:errors.append(f'Reconstruction regression/missing: {metric}')
    return errors


def main():
    work=ROOT/'.verification/stage4b';session_dir=ROOT/'ai/experiments/stage4b/pilot-20261025-v1'
    data=json.loads((work/'data-audit/data.json').read_text());session=json.loads((session_dir/'session.json').read_text())
    result=json.loads((work/'evaluation-final/results.json').read_text());baseline=json.loads((work/'baseline-gate.json').read_text())
    policy=json.loads((ROOT/'ai/experiments/stage4b/promotion-policy-v1.json').read_text())
    out=ROOT/'docs/benchmarks/stage4b-v1';out.mkdir(parents=True,exist_ok=True)
    compact={**result,'models':[{k:v for k,v in m.items() if k!='examples'} for m in result['models']]}
    (out/'comparison.json').write_text(json.dumps(compact,indent=2))
    base=result['models'][0]['summary']['real_geometry_rendered'];decisions=[]
    for m in result['models'][1:]:
        errors=candidate_checks(base,m['summary']['real_geometry_rendered'],policy)
        errors.extend('synthetic: '+e for e in candidate_checks(result['models'][0]['summary']['synthetic'],m['summary']['synthetic'],policy))
        for category,reference in result['models'][0]['categories'].items():
            if category not in m['categories']:errors.append(f'Missing category: {category}')
            else:errors.extend(f'{category}: {e}' for e in candidate_checks(reference,m['categories'][category],policy))
        decisions.append({'runId':m['runId'],'developmentChecksPassed':not errors,'developmentFailures':errors,
            'promotionRecommended':False,'promotionAllowed':False,
            'blockedBy':['No independent real-original or Guyanese/Caribbean cohort','Cross-seed reproducibility not established; conditional repeat cancelled after time stop',
                         'Missing independently reviewed footprint/support-wall truth','Explicit replacement approval not provided']})
    (out/'decisions.json').write_text(json.dumps(decisions,indent=2))
    (out/'baseline-reproduction.json').write_text(json.dumps(baseline,indent=2))
    # Retain two concrete visual comparisons alongside the source-controlled report.
    original=result['models'][0];uniform=next(m for m in result['models'] if m['runId']==session['experiments'][0]['id'])
    old_rows={r['id']:r for r in original['examples']};new_rows={r['id']:r for r in uniform['examples']}
    room_cases=[i for i,r in old_rows.items() if r['kind']=='real_geometry_rendered' and r['nativeInstances']['room'] is not None and new_rows[i]['nativeInstances']['room'] is not None]
    room_case=min(room_cases,key=lambda i:new_rows[i]['nativeInstances']['room']['f1']-old_rows[i]['nativeInstances']['room']['f1'])
    def wall_iou(row):
        cm=row['confusion'];tp=cm[1][1];den=sum(cm[1])+sum(x[1] for x in cm)-tp
        return tp/den if den else 0.
    synthetic_case=min([i for i,r in old_rows.items() if r['kind']=='synthetic'],key=lambda i:wall_iou(new_rows[i])-wall_iou(old_rows[i]))
    visual=['# Stage 4B visual regression examples','','Actual model outputs; no illustrative AI images. Real-derived examples are local ResPlan geometry renders (CC BY 4.0, Abouagour et al.); synthetic examples are project-generated. These are not original scans or Guyanese drawings.','']
    for identifier in (room_case,synthetic_case):
        target=out/'examples'/identifier;target.mkdir(parents=True,exist_ok=True)
        a,b=old_rows[identifier],new_rows[identifier]
        for source_row,source_name,name in ((a,'input.png','original.png'),(a,'truth.png','truth.png'),(a,'prediction.png','baseline.png'),(b,'prediction.png','uniform.png'),(b,'difference.png','uniform-errors.png')):
            shutil.copyfile(work/'evaluation-final'/source_row['path']/source_name,target/name)
        visual+=['## '+identifier,'']
        if a['kind']=='real_geometry_rendered':
            visual.append(f"Native room-instance F1: baseline {a['nativeInstances']['room']['f1']:.4f}; uniform pilot {b['nativeInstances']['room']['f1']:.4f}. Inspect boundaries and missed/matched room IDs in the viewer; this metric alone does not establish the cause.")
        else:visual.append(f'Synthetic wall IoU: baseline {wall_iou(a):.4f}; uniform pilot {wall_iou(b):.4f}. This is one generated drawing, not a real-world robustness score.')
        visual+=['','| Original | Ground truth |','|---|---|',f'| ![Original](examples/{identifier}/original.png) | ![Ground truth](examples/{identifier}/truth.png) |',
            '','| Production baseline | Uniform pilot |','|---|---|',f'| ![Baseline](examples/{identifier}/baseline.png) | ![Uniform](examples/{identifier}/uniform.png) |',
            '',f'![Uniform recognition errors](examples/{identifier}/uniform-errors.png)','']
    visual+=['Overlay colors: walls red, doors green, windows blue, rooms yellow. Error colors: correct foreground green, missing cyan, extra red, incorrect class magenta.','',
        'All five evaluated checkpoints and all 66 examples per checkpoint can be inspected in `.verification/stage4b/evaluation-final/index.html`, including generated 3D wall/opening geometry.']
    (out/'visual-examples.md').write_text('\n'.join(visual),encoding='utf-8')
    def f(x):return 'unavailable' if x is None else f'{x:.4f}'
    def short(m):
        if m['selected']:return 'Production baseline'
        if 'epoch1-reference' in m['runId']:return 'Uniform, epoch 1 reference'
        return next(e['variant'] for e in session['experiments'] if e['id']==m['runId'])
    lines=['# Stage 4B — controlled AI training report','','Date: 2026-10-25 (America/Guyana).',
        '', '**No model promotion is recommended.** Two pilots completed; the third hit its fixed 180-second limit during epoch 2. Training stopped immediately and the conditional second-seed run was cancelled. Evaluation used the last complete checkpoint, without resuming training. Production weights, selected-model pin and production preprocessing remain unchanged.',
        '', '## 1. Baseline verification', '',
        f"Selected model: `{baseline['selected']['runId']}`; SHA256 `{baseline['selected']['sha256']}`.",
        '', 'The complete Stage 4A comparison was reproduced across **352 cases with zero execution errors**. Case identities, source identities, every pixel confusion count, preprocessing actions and every originally recorded reconstruction field match exactly. Only execution times and additive diagnostic fields were excluded from equality. Training did not begin until this gate passed.',
        '', 'The production-style replay on two real-derived drawings and their correlated captures reproduced wall/door/window/room IoU **0.5508 / 0.3469 / 0.3456 / 0.5584** and validator success **21/22** for the selected model. Identity preprocessing reproduced **0.8484 / 0.7002 / 0.7672 / 0.9511**, with **22/22** validator success. Across both historical checkpoints all 338 previously valid reconstructions reproduced identically; the same 14 reconstruction failures remain recorded.',
        '', 'The separate pilot evaluation below uses a predeclared 64-drawing cohort and the same existing full-frame `small_probs`/`probs_from_small` functions for every model. It isolates neural recognition from the known adaptive crop failure. Its scores must not be mixed with the smaller Stage 4A aggregate or interpreted as production import results.',
        '', '## 2. Data validation, provenance and separation', '',
        f"Only existing local ResPlan derived-vector renders were used. License recorded locally: **{data['license']}**. No original listing drawings, restricted archives, user corrections or new online datasets were used. Research pilots do not clear existing commercial-release/takedown review flags.",
        '', f"Audited **{data['trainingAudited']}** training candidates; **{data['trainingAvailable']}** passed the conservative audit and **{len(data['excluded'])}** were excluded from the pilot pool. Originals were not altered or deleted. Geometry checks include finite coordinates, valid rings/holes, image bounds, frame/mask agreement, five-class masks and fingerprint consistency. Exact and near duplicates are screened against training peers and all validation/test metadata, including frozen exclusion ledgers.",
        '', 'Of the excluded samples, 626 include invalid ring topology, 80 have out-of-frame geometry without that topology error, and four are duplicate/near-duplicate training drawings. Many defects affect auxiliary source polygons; exclusion does not imply all 706 corresponding raster masks were corrupted. This conservative filter introduces selection bias and needs annotation review before scaling up.',
        '', '**128** verified training drawings were chosen by fixed SHA256 ordering. **32** monitor drawings control epoch selection; a disjoint **64** development-evaluation cohort is never used for gradient updates or epoch selection. Two project-generated synthetic drawings are scored separately and never enter training. All **296 final-test drawings remain sealed**; only reservation/fingerprint metadata is inspected.',
        '', 'These evaluation images come from previously used development-validation data, not a new independent original-drawing cohort. There are zero permissioned Guyanese/Caribbean originals. Source URLs, exact upstream revision, annotation/image hashes, exclusions, warning lists and fixed cohorts are retained in `.verification/stage4b/data-audit/data.json`; the versioned summary records its SHA256.',
        '', '## 3. Experiment configuration', '',
        'All pilots initialize from the selected production weights, use 256 px full-frame inputs, AdamW with constant learning rate **0.00003** and weight decay **0.0001**, batch size **8**, gradient clipping **1.0**, and inverse-square-root class-frequency CE plus **0.5 foreground Dice**. BatchNorm running statistics stay frozen while affine parameters remain trainable. There is no optimizer/schedule resume and no fresh OneCycle warm-up.',
        '', 'Common augmentation: aspect-preserving full-page resize/padding, 90-degree rotations/mirrors, and mild brightness/contrast changes. There is no zoom/content crop, class-erasing resizes fail, and edge-room/destructive-crop regression tests pass. Production preprocessing was preserved byte-for-byte; no experimental preprocessing variant was deployed.',
        '', '| Pilot | Seed | Sampling/loss factor | Saved evaluation epoch | Status |', '|---|---:|---|---:|---|']
    for e in session['experiments']:
        factor={'uniform':'Uniform shuffle; existing loss weights','balanced-sampling':'Clipped rare-class-aware image sampling with replacement; same loss','critical-loss':'Uniform shuffle; wall/window CE weights multiplied by 1.25'}[e['variant']]
        lines.append(f"| {e['variant']} | {e['seed']} | {factor} | {e['bestEpoch']} | {e['status']} |")
    lines+=['', 'Each run is capped at two epochs/32 updates, 180 wall seconds, four CPU threads, 2.5 GiB RSS and at least 768 MiB free physical memory; total session cap is 720 seconds/four runs. Nonfinite loss/gradients and wall/window monitor-IoU drops greater than 0.02 halt the session. Epoch selection uses a stricter 0.005 critical-class tolerance before mean-IoU improvement. Patience is one epoch.','',
        'The sampling pilot reweights images by audited foreground rarity, clipped to 0.5–2.0; it does not guarantee equal class pixels in every batch. The loss-weighting experiment is incomplete, so a saved uniform epoch-1 reference is evaluated to provide a matched-epoch comparison without additional training. A random-initialized scratch model was not appropriate for this tiny budget and was not trained. The unchanged pretrained model supplies the no-fine-tuning control.',
        '', 'Checkpoint architecture config retains legacy parent fields; actual pilot hyperparameters are authoritative in each `run.json.policy` and `session.json.policy`, not legacy parent `config.lr`. Checkpoints remain in unique experiment directories outside `ai/runs`.',
        '', '## 4. Per-class model comparison', '', 'Full-frame pixel IoU on the same 64 development drawings:', '',
        '| Model | Wall | Door | Window | Room | Foreground mean |','|---|---:|---:|---:|---:|---:|']
    for m in result['models']:
        p=m['summary']['real_geometry_rendered']['pixel'];lines.append('| '+short(m)+' | '+' | '.join(f(p[c]['iou']) for c in ('wall','door','window','room','mean'))+' |')
    lines+=['','Critical pixel precision/recall (higher IoU alone does not protect against extra wall predictions):','',
        '| Model | Wall precision | Wall recall | Window precision | Window recall |','|---|---:|---:|---:|---:|']
    for m in result['models']:
        p=m['summary']['real_geometry_rendered']['pixel'];lines.append('| '+short(m)+' | '+' | '.join(f(p[c][k]) for c,k in (('wall','precision'),('wall','recall'),('window','precision'),('window','recall')))+' |')
    lines+=['','Native source-instance matching at IoU ≥ 0.5, independent of ground-truth extraction. Invalid/out-of-frame ground truth makes that class unavailable for that image rather than silently repairing its polygons. Coverage is identical across models. Precision/recall, false positives, misses and matched pixel-position errors are retained in the JSON comparison.','',
        '| Model | Door F1 | Window F1 | Room F1 | Door/window/room cases scored |','|---|---:|---:|---:|---|']
    for m in result['models']:
        n=m['summary']['real_geometry_rendered']['nativeInstances'];lines.append('| '+short(m)+' | '+' | '.join(f(n[c]['f1']) for c in ('door','window','room'))+' | '+' / '.join(str(n[c]['casesScored']) for c in ('door','window','room'))+' |')
    lines+=['','Represented category slices (the same critical thresholds are also checked within each slice):','',
        '| Model | Room-count group | Cases | Wall IoU | Window IoU | Native room F1 |','|---|---|---:|---:|---:|']
    for m in result['models']:
        for name,s in m['categories'].items():lines.append('| '+short(m)+' | '+name+' | '+str(s['cases'])+' | '+f(s['pixel']['wall']['iou'])+' | '+f(s['pixel']['window']['iou'])+' | '+f(s['nativeInstances']['room']['f1'])+' |')
    lines+=['', 'Per-category comparisons are retained for small versus large room-count drawings. Residential, single-floor, locally rendered South Asian source geometry is the only real-derived domain represented; there is no commercial/multistorey/real-scan/regional accuracy claim.',
        '', 'Synthetic cohort (two fixed generated drawings; separate from real-derived scores):','', '| Model | Wall IoU | Door IoU | Window IoU | Room IoU | Valid house rate |','|---|---:|---:|---:|---:|---:|']
    for m in result['models']:
        s=m['summary']['synthetic'];lines.append('| '+short(m)+' | '+' | '.join(f(s['pixel'][c]['iou']) for c in ('wall','door','window','room'))+' | '+f(s['reconstruction']['houseValidRate'])+' |')
    lines+=['','## 5. Reconstruction quality and visual inspection','','| Model | House valid rate | Endpoint connectivity diagnostic | Reconstructed wall occupancy IoU | Mean closed wall enclosures | Opening support errors |','|---|---:|---:|---:|---:|---:|']
    for m in result['models']:
        q=m['summary']['real_geometry_rendered']['reconstruction'];lines.append('| '+short(m)+' | '+' | '.join(f(q[c]) for c in ('houseValidRate','meanEndpointConnectivityFraction','reconstructedWallOccupancyIoU','meanClosedWallEnclosures'))+' | '+str(q['openingSupportErrors'])+' |')
    lines+=['', 'Invalid reconstructions stay in the denominator and receive zero wall-occupancy fidelity when ground-truth walls exist. Endpoint distances, room-polygon validity, closed enclosures and room-to-wall boundary distances are diagnostics; they are not ground-truth connectivity or room-closure accuracy. Absolute scale is inherited/estimated, not recognized by the network.',
        '', '**Building footprint accuracy, correct supporting-wall association accuracy and absolute dimension accuracy are unavailable** without compatible independently reviewed reference annotations. They remain null. Valid supporting-wall intervals and native matched opening centre errors are reported separately; valid attachment alone does not establish correct placement.',
        '', 'The offline viewer at `.verification/stage4b/evaluation-final/index.html` reuses the existing benchmark interface. It provides original images, ground truth, predictions, error colors, per-case metrics and interactive 3D HouseModel wall/opening views for all evaluated models. No server or external service is required. [Retained visual comparisons](benchmarks/stage4b-v1/visual-examples.md) include a room-instance regression and a synthetic wall regression. The reference checkpoint was evaluated in a separate read-only process with the same four-thread numerical protocol, and only complete 66-case model results were merged.',
        '', '## 6. Resource use and bounded stop', '', f"Total recorded training-session wall time: **{session['trainingSeconds']:.3f} seconds** (including the stopped run), below the 720-second session cap. CPU-only PyTorch on a 12-logical-CPU, approximately 16 GiB Windows machine; at most four training threads. No GPU, paid compute or large-scale training was used.",
        '', '| Pilot | Wall seconds | Process CPU seconds | Peak recorded RSS GiB | Notes |','|---|---:|---:|---:|---|']
    for e in session['experiments']:
        samples=[*e['resources'],*([e['resourceEnd']] if 'resourceEnd' in e else [])]
        peak=max(r['peakRssBytes'] for r in samples)/1024**3
        lines.append(f"| {e['variant']} | {e['wallSeconds']:.3f} | {f(e.get('processCpuSeconds'))} | {peak:.3f} | "+('Stopped run: final CPU/RSS unavailable; saved samples only' if e['status']=='stopped' else '32 completed optimizer updates')+' |')
    lines+=['', 'The third run was stopped at 180.25 seconds by the 0.25-second polling watchdog during the second epoch. Only its fully saved first epoch (16 updates) is evaluated. An additional 0–16 second-epoch updates may have occurred but were not durably recorded; no count is invented. There was no recorded nonfinite loss or critical validation failure. The time stop is not evidence that loss weighting is inherently slower or worse.',
        '', 'No further training, automatic retry, larger budget or second-seed repeat was attempted. The complete epoch checksum and format were verified before creating an evaluation copy; `.writing` files are never loaded. Final stopped-run CPU consumption is unavailable rather than inferred from wall time.',
        '', '## 7. Regression analysis and gates', '', 'Predeclared thresholds are in `ai/experiments/stage4b/promotion-policy-v1.json`: maximum wall/window IoU loss 0.005, door/room loss 0.01, critical precision/recall and native F1 loss 0.01, reconstruction/connectivity/wall-fidelity loss 0.01, and matched opening-centre error increase 1 px. These development checks cannot override missing independent real-world evidence.', '']
    for m,d in zip(result['models'][1:],decisions):lines.append('- **'+short(m)+'**: '+('passes the internal development checks.' if d['developmentChecksPassed'] else '; '.join(d['developmentFailures'])+'.'))
    lines+=['', 'The strongest completed render-segmentation result is uniform fine-tuning: mean IoU rises from 0.7950 to 0.8398, but wall precision falls from 0.9061 to 0.8929 and native room F1 falls from 0.6951 to 0.6726. Better pixel-room IoU does not imply better separation of individual rooms. The first-epoch reference already loses room-instance F1; the second epoch improves pixel scores while pushing wall precision beyond the declared tolerance.',
        '', 'Rare-class sampling does not outperform uniform fine-tuning on overall render pixel IoU in this pilot (0.8361 versus 0.8398), though some native-instance measures differ. At the matched first epoch, extra wall/window loss weighting does not improve their render IoU versus the uniform reference (wall 0.8658 versus 0.8673; window 0.7667 versus 0.7719). These are single-seed observations, not reliable causal estimates across runs.',
        '', 'The separate synthetic cohort exposes further regressions: every candidate loses wall and room IoU relative to the original model. Uniform wall IoU falls from 0.7473 to 0.6960; the recovered weighting checkpoint reconstructs only one of the two synthetic drawings. Synthetic windows also worsen from uniform epoch 1 to epoch 2. These two drawings are not a broad robustness study, but their observed regressions cannot be dismissed because rendered-development averages improve. Synthetic and represented room-count slices are included in the internal regression flags.',
        '', 'Comparison with previous fine-tuning remains confounded by the cleaner training subset, much lower constant LR, frozen normalization statistics and safer augmentation. These common safeguards are not isolated causal proof. The observed cross-domain regression warrants replay/domain-coverage experiments only after an approved new scope and reviewed data; it does not by itself prove catastrophic forgetting. No across-seed improvement claim is justified.',
        '', '## 8. Candidate recommendation', '', '**Retain the existing production model. No candidate is recommended for promotion or deployment.** Every evaluated candidate fails internal regression checks, including room-instance and synthetic behavior; completed pilots also lose wall precision. Independent real-original/Guyanese evaluation and cross-seed reproducibility are missing, the weighting pilot is incomplete, and compatible footprint/support-wall truth is unavailable. Any positive development result is a reason for a separately reviewed research experiment, not evidence of broader architectural understanding.',
        '', '## 9. Verification, artifacts and recovery', '', 'Verification results and source/model integrity are retained beside this report in `docs/benchmarks/stage4b-v1/verification.json`. The model pin, all existing production checkpoints, production Python pipeline and frozen reservations are checked against the pre-training snapshot. No existing weights were overwritten.',
        '', 'Artifacts: [comparison JSON](benchmarks/stage4b-v1/comparison.json), [gate decisions](benchmarks/stage4b-v1/decisions.json), [baseline replay receipt](benchmarks/stage4b-v1/baseline-reproduction.json). Pilot weights, immutable epoch checkpoints, configurations and resource logs are under `ai/experiments/stage4b/pilot-20261025-v1/`. Exact masks/images and receipts are hashed; no originals were changed.',
        '', 'Recovery commands and limits are documented in `ai/training/README.md`. Preserve experiment weights separately from source control; they are deliberately ignored by Git. A watchdog-stopped session can export a complete verified epoch for evaluation, but cannot resume automatically. New training requires a new session directory and appropriate approval. Deployment requires separate explicit approval and satisfied evidence gates.',
        '', '## 10. Remaining limitations and next steps', '',
        '1. Review a footprint-preserving preprocessing experiment before more training; the known largest-component crop can remove rooms and remains unchanged in production.',
        '2. Review rejected annotations and the bias of training only on the cleaner subset. Validate common label conventions and repair only through a versioned reviewed dataset.',
        '3. Obtain permissioned independent real originals, including Guyanese/Caribbean, scans/photos, commercial and multistorey drawings. Keep their building families sealed from training.',
        '4. If approved, repeat a promising fixed recipe across seeds using a smaller pilot that fits an agreed budget. Do not infer reproducibility from a single seed or the matched-epoch reference.',
        '5. Improve per-step durable resource logging before another watchdog-bounded run, and establish reviewed footprint, opening-wall and scale references.',
        '6. Do not deploy or enlarge training until the report and any further bounded scope are reviewed. Stage 4B training is stopped; production remains on the original selected checkpoint.','']
    (ROOT/'docs/AI_STAGE4B_TRAINING_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({'modelsCompared':len(result['models']),'decisions':decisions,'report':'docs/AI_STAGE4B_TRAINING_REPORT.md'},indent=2))


if __name__=='__main__':main()
