"""Select per-class detection and geometry policy on validation only, then seal it."""
from pathlib import Path
from datetime import datetime,timezone
import sys,json,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,dump,sha,protected,cache
from ghai.realworld.stage5f_calibration import choose,apply,fbeta
from ghai.realworld.stage5f_fusion import fuse
from ghai.realworld.stage5f_quality import reconstruction
from ghai.realworld.stage5e_metrics import legacy
from ghai.realworld.stage5d import count_scores

if __name__=='__main__':
    assert read(WORK/'reproduction.json')['passed'];protected()
    destination=WORK/'frozen-calibration.json'
    if destination.exists():raise FileExistsError('Calibration is already frozen; no test-driven reselection')
    protocol_path=ROOT/'ai/experiments/stage5f/protocol-v1.json';protocol=read(protocol_path)
    rows=read(WORK/'validation-v1/results.json')['rows']
    assert len(rows)==12 and all(r['split']=='validation' for r in rows)
    for r in rows:r['raw']=cache(r['detectorCache'])['raw']
    begin=time.perf_counter();configuration,grid=choose(rows,protocol)
    dump(WORK/'threshold-grid.json',{'perClass':grid,'protocolSha256':sha(protocol_path),'validationOnly':True})
    baseline=[]
    for row in rows:baseline.append(reconstruction(row['context']['house'],row['context'],row['truth']))
    base_wall=float(np.mean([r['wallOccupancyIoU'] for r in baseline if r['wallOccupancyIoU'] is not None]));profiles=[]
    baseline_valid=[r['quality']['valid'] for r in baseline]
    for profile in protocol['geometryProfiles']:
        quality_rows=[];detection=[];events=[]
        for row in rows:
            detections,_=apply(row['raw'],row['size'],configuration)
            result=fuse(row['context']['house'],detections,row['context'],profile,source_key=row['sourceId']+'#Stage5F',protected_ids=set())
            scored=reconstruction(result['house'],row['context'],row['truth']);quality_rows.append(scored)
            detection.append({**row,'predictions':result['acceptedPredictions']});events.extend(result['ledger'])
        wall=float(np.mean([r['wallOccupancyIoU'] for r in quality_rows if r['wallOccupancyIoU'] is not None]))
        projected={c:count_scores([r['projectedOpeningScores'][c] for r in quality_rows if c in r['projectedOpeningScores']]) for c in ('door','window')}
        scores=legacy(detection)
        profiles.append({'profile':profile,'wallOccupancyIoU':wall,'wallDelta':wall-base_wall,
            'valid':all(not was_valid or now['quality']['valid'] for was_valid,now in zip(baseline_valid,quality_rows)),
            'baselineValidHouses':sum(baseline_valid),'validHouses':sum(r['quality']['valid'] for r in quality_rows),'projectedOpeningMetrics':projected,
            'macroProjectedF05':sum(fbeta(s) for s in projected.values())/2,
            'macroDetectionF05':sum(fbeta(s) for s in scores['perClass'].values())/2,
            'detections':scores,'reviewEvents':sum(e['status']=='review' for e in events)})
        print('GEOMETRY VALIDATION',profile['id'],'wall delta',wall-base_wall,flush=True)
    eligible=[p for p in profiles if p['valid'] and p['wallDelta']>=-.0001]
    best=max(eligible,key=lambda p:(p['macroProjectedF05'],p['macroDetectionF05'],p['wallOccupancyIoU'])) if eligible else None
    dump(WORK/'geometry-grid.json',{'baselineWallOccupancyIoU':base_wall,'profiles':profiles,'validationOnly':True})
    configuration.update(geometryProfile=best['profile'] if best else None,
        geometryFallback='No qualifying profile: preserve baseline geometry' if best is None else None)
    # Exclusive creation is the boundary after which final held-out evaluation may run.
    frozen={'configuration':configuration,'frozenUtc':datetime.now(timezone.utc).isoformat(),'protocolSha256':sha(protocol_path),
        'validationResultsSha256':sha(WORK/'validation-v1/results.json'),'validationSourceIds':sorted(r['sourceId'] for r in rows),
        'thresholdGridSha256':sha(WORK/'threshold-grid.json'),'geometryGridSha256':sha(WORK/'geometry-grid.json'),
        'modelSha256':read(PREVIOUS/'candidate.json')['modelSha256'],'poolSha256':sha(PREVIOUS/'pools.json'),
        'calibrationCodeHashes':{p.relative_to(ROOT).as_posix():sha(p) for p in [
            ROOT/'ai/ghai/realworld/stage5f_calibration.py',ROOT/'ai/ghai/realworld/stage5f_fusion.py',ROOT/'ai/ghai/realworld/stage5f_quality.py',
            ROOT/'ai/tools/stage5f_calibrate.py',ROOT/'ai/tools/stage5f_evaluate.py']},
        'heldOutCachesOpenedBySelection':False,'trainingRuns':0,'productionChanges':False,'seconds':time.perf_counter()-begin}
    with destination.open('x',encoding='utf-8') as stream:json.dump(frozen,stream,indent=2,allow_nan=False)
    dump(WORK/'calibration-seal.json',{'sha256':sha(destination),'frozenUtc':frozen['frozenUtc'],'noFurtherSelection':True,
        'protocolSha256':sha(protocol_path)})
    protected();print('Calibration frozen; selection complete before final held-out evaluation',flush=True)
