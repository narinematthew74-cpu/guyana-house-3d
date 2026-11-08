"""Verify source bands, source ancestry and frozen Stage5F metrics, without NN calls."""
from pathlib import Path
import sys,json,copy,time
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5g_geometry import source_walls,parent_walls
from ghai.realworld.stage5e_metrics import legacy
from ghai.realworld.stage5f import cache
from ghai.realworld.stage5f_calibration import apply

if __name__=='__main__':
    started=time.perf_counter();protected()
    old=read(PREVIOUS/'evaluation-v1/results.json');validation=read(PREVIOUS/'validation-v1/results.json')['rows']
    detector={r['sourceId']:r for r in read(ROOT/'.verification/stage5e/detector-evaluation-v1/results.json')['rows']}
    config=read(PREVIOUS/'frozen-calibration.json')['configuration'];policy=read(ROOT/'ai/experiments/stage5g/protocol-v1.json')
    # Recompute matching from frozen proposals; exact per-case/aggregate comparison.
    reproduced={}
    for cohort in ('legacy','independent'):
        reproduced[cohort]={}
        for label in 'ABCD':
            result=legacy([{**r,'predictions':r['predictions'][label]} for r in old['rows'] if r['cohort']==cohort])
            expected=old['cohorts'][cohort][label]['detection']['legacy']
            for score in result['perClass'].values():score['falsePositivesPerDrawing']=score['falsePositives']/score['cases']
            assert result['perClass']==expected['perClass'],(cohort,label)
            assert result['cases']==expected['cases'],(cohort,label,'cases')
            reproduced[cohort][label]=result['perClass']
    out=fresh(WORK/'prepared-v3')
    wanted={r['sourceId'] for r in old['rows']+validation};examples={}
    with (CONVERTED/'examples.jsonl').open(encoding='utf-8') as f:
        for line in f:
            example=json.loads(line)
            if example['sourceId'] in wanted:examples[example['sourceId']]=example
    assert len(examples)==88
    rows=[];coverage=Counter();reasons=Counter()
    for row in validation+old['rows']:
        sid=row['sourceId'];ex=examples[sid];c=row['context'];geometry=source_walls(ex,c,policy)
        if 'cohort' in row:
            raw=detector[sid]['tiled'];frozen_predictions=row['predictions'];split=row['cohort']
        else:
            raw=cache(Path(row['detectorCache']))['predictions'];frozen_predictions=None;split='validation'
        calibrated,filters=apply(raw,row['size'],config)
        if frozen_predictions:assert calibrated==frozen_predictions['C'],sid
        house=copy.deepcopy(c['house']);house['openings']=[]
        gt_house=copy.deepcopy(house);gt_house['walls']=geometry['walls']
        coverage['sourceWallParts']+=len(geometry['ledger']);coverage['verifiedBandParts']+=len(geometry['walls'])
        for w in geometry['ledger']:
            if not w['verified']:reasons[w['reason']]+=1
        parent_map={}
        for label,objects in row['truth'].items():
            if objects is None:continue
            for o in objects:
                parents=parent_walls(o['id'],geometry['ledger']);parent_map[o['id']]=[p['sourceId'] for p in parents]
                coverage['annotatedOpenings']+=1
                coverage['uniqueSourceParent']+=len(parents)==1
                coverage['uniqueVerifiedParent']+=len(parents)==1 and parents[0]['verified']
        rows.append({**{k:row[k] for k in ('id','sourceId','style','size','image','truth','context')},'split':split,
            'sourceSplit':ex['split'],'raw':raw,'calibrated':calibrated,'calibrationLedger':filters,
            'baselineHouse':c['house'],'predictedWallHouse':house,'verifiedWallHouse':gt_house,
            'groundTruthWalls':geometry,'sourceParentMap':parent_map,'frozenPredictions':frozen_predictions})
        print(sid,len(geometry['walls']),'/',len(geometry['ledger']),'wall bands verified',flush=True)
    dump(out/'cases.json',{'rows':rows,'protocolSha256':sha(ROOT/'ai/experiments/stage5g/protocol-v1.json')})
    for name,subset in [('validation',[r for r in rows if r['split']=='validation']),('evaluation',[r for r in rows if r['split']!='validation'])]:
        dump(out/(name+'.json'),{'rows':subset,'protocolSha256':sha(ROOT/'ai/experiments/stage5g/protocol-v1.json')})
    dump(out/'audit.json',{'baselineReproduced':True,'stage5fMetrics':reproduced,'coverage':dict(coverage),
        'unsupportedWalls':dict(reasons),'maximumCoordinateRoundtripErrorPx':max(r['groundTruthWalls']['maximumCoordinateRoundtripErrorPx'] for r in rows),
        'sourcePartitions':dict(Counter(r['sourceSplit'] for r in rows)),
        'wallOccupancyIoUVerifiedAgainstSealedStage5F':True,
        'wallOccupancyNote':'Stage5F sealed raster outputs verified by immutable artifact hashes; segmentation detections re-matched exactly here. Fresh geometry re-rasterization follows in evaluation.',
        'productionChanged':False,'trainingRuns':0,'seconds':time.perf_counter()-started})
    print('Exact Stage5F proposal metrics reproduced; native ground-truth adapter audited',flush=True)
