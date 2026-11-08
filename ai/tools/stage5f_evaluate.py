"""One final held-out A/B/C/D evaluation after exclusive validation freeze."""
from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,dump,sha,protected,fresh,baseline_context
from ghai.realworld.stage5e_metrics import baseline_cases,metrics
from ghai.realworld.stage5f_calibration import apply
from ghai.realworld.stage5f_fusion import fuse,minimal_projection
from ghai.realworld.stage5f_quality import reconstruction
from ghai.realworld.stage5d import count_scores


def intervals(baseline,candidate,label):
    base=baseline['legacy']['cases'];other=candidate['legacy']['cases'];ids=[s for s in base if label in base[s] and label in other[s]]
    rng=np.random.default_rng(4242);draws={k:[] for k in ('precision','recall','f1','falsePositivesPerDrawing')}
    for _ in range(1000):
        chosen=rng.choice(ids,len(ids),replace=True)
        def score(rows):
            p=sum(rows[s][label]['predicted'] for s in chosen);g=sum(rows[s][label]['groundTruth'] for s in chosen);t=sum(rows[s][label]['matched'] for s in chosen)
            return {'precision':t/p if p else 0.,'recall':t/g if g else 0.,'f1':2*t/(p+g) if p+g else 0.,'falsePositivesPerDrawing':(p-t)/len(chosen)}
        b,c=score(base),score(other)
        for k in draws:draws[k].append(c[k]-b[k])
    return {k:{'pairedDelta95Interval':np.quantile(values,[.025,.975]).tolist(),'resamples':1000,'seed':4242,
        'unit':'drawing; unknown building-family dependence remains'} for k,values in draws.items()}


if __name__=='__main__':
    assert read(WORK/'reproduction.json')['passed'];protected()
    frozen=read(WORK/'frozen-calibration.json');sealed=read(WORK/'calibration-seal.json')
    assert sha(WORK/'frozen-calibration.json')==sealed['sha256']
    assert sha(ROOT/'ai/experiments/stage5f/protocol-v1.json')==frozen['protocolSha256']
    target=fresh(WORK/'evaluation-v1');configuration=frozen['configuration'];old=read(PREVIOUS/'detector-evaluation-v1/results.json')
    expected={r['sourceId']:r for r in old['rows']};all_rows=[];cohorts={};start=time.perf_counter()
    for cohort,folder in [('legacy','baseline-real-v1'),('independent','baseline-independent-v1')]:
        base=PREVIOUS/folder;cases=baseline_cases(base);source_rows={r['sourceId']:r for r in read(base/'results.json')['models'][0]['examples']}
        ablations={mode:[] for mode in ('A','B','C','D')};quality_rows={mode:[] for mode in ablations}
        assert not {c['sourceId'] for c in cases}&set(frozen['validationSourceIds'])
        for i,case in enumerate(cases):
            prior=expected[case['sourceId']];context=baseline_context(base,source_rows[case['sourceId']],case['baselineHouse'])
            assert sha(case['image']['file'])==source_rows[case['sourceId']]['sourceImageSha256']
            uncalibrated=[p for p in prior['tiled'] if p['score']>=.1]
            calibrated,filter_ledger=apply(prior['tiled'],case['size'],configuration)
            results={'A':{'house':case['baselineHouse'],'ledger':[]}}
            for mode,pred in [('B',uncalibrated),('C',calibrated)]:
                results[mode]=minimal_projection(case['baselineHouse'],pred,context,source_key=case['sourceId']+'#'+mode,protected_ids=set())
            if configuration['geometryProfile']:
                tick=time.perf_counter();results['D']=fuse(case['baselineHouse'],calibrated,context,configuration['geometryProfile'],source_key=case['sourceId']+'#D',protected_ids=set())
                fusion_seconds=time.perf_counter()-tick
                repeated=fuse(case['baselineHouse'],calibrated,context,configuration['geometryProfile'],source_key=case['sourceId']+'#D',protected_ids=set())
                assert results['D']['house']==repeated['house']
            else:
                results['D']={'house':case['baselineHouse'],'ledger':[{'status':'review','reason':'No validation-qualified geometry policy'}],'acceptedPredictions':[]};fusion_seconds=0.
            predictions={'A':case['predictions'],'B':uncalibrated,'C':calibrated,'D':results['D']['acceptedPredictions']}
            row={'id':case['id'],'sourceId':case['sourceId'],'style':case['style'],'cohort':cohort,
                'path':cohort+'/'+case['id'],'image':case['image'],'size':case['size'],'truth':case['truth'],
                'context':context,'predictions':predictions,'filterLedger':filter_ledger,
                'fusionSeconds':fusion_seconds,'houses':{},'quality':{},'fusionLedgers':{}}
            for mode in ablations:
                house=results[mode]['house']
                assert all(house[k]==case['baselineHouse'][k] for k in house if k!='openings')
                assert {o['id'] for o in case['baselineHouse']['openings']}<={o['id'] for o in house['openings']}
                scored=reconstruction(house,context,case['truth']);quality_rows[mode].append(scored)
                if mode=='A':assert scored['wallOccupancyIoU']==source_rows[case['sourceId']]['reconstructedWallIoU']
                ablations[mode].append({**case,'predictions':predictions[mode]});row['houses'][mode]=house;row['quality'][mode]=scored;row['fusionLedgers'][mode]=results[mode]['ledger']
            directory=target/row['path'];directory.mkdir(parents=True);dump(directory/'inspection.json',row);all_rows.append(row)
            print('FINAL ABLATION',cohort,i+1,'/',len(cases),flush=True)
        measured={}
        for mode,rows in ablations.items():
            detected=metrics(rows);detected['legacy']['perClass']={c:{**s,'falsePositivesPerDrawing':s['falsePositives']/s['cases'] if s['cases'] else None} for c,s in detected['legacy']['perClass'].items()}
            q=quality_rows[mode];wall=[r['wallOccupancyIoU'] for r in q if r['wallOccupancyIoU'] is not None];room=[r['roomOccupancyIoU'] for r in q if r['roomOccupancyIoU'] is not None]
            measured[mode]={'detection':detected,'reconstruction':{
                'validHouses':sum(r['quality']['valid'] for r in q),'cases':len(q),'wallOccupancyCases':len(wall),
                'meanWallOccupancyIoU':float(np.mean(wall)) if wall else None,'roomOccupancyCases':len(room),
                'meanRoomOccupancyIoU':float(np.mean(room)) if room else None,
                'projectedOpeningMetrics':{c:count_scores([r['projectedOpeningScores'][c] for r in q if c in r['projectedOpeningScores']]) for c in ('door','window')},
                'wallAssociationAccuracy':None,'completeHouseAccuracy':None,'originalWallsRoomsPropertiesPreserved':True}}
        for mode in ('B','C','D'):
            measured[mode]['pairedDifferenceFromProduction']={c:intervals(measured['A']['detection'],measured[mode]['detection'],c) for c in ('door','window')}
        cohorts[cohort]=measured
    assert sha(WORK/'frozen-calibration.json')==sealed['sha256']
    dump(target/'results.json',{'schema':'ghx.stage5f-evaluation/1','cohorts':cohorts,'rows':all_rows,
        'modelSha256':frozen['modelSha256'],'frozenConfigurationSha256':sealed['sha256'],'seconds':time.perf_counter()-start,
        'parametersChangedAfterTest':False,'trainingRuns':0,'productionChanged':False,'commercialDeploymentAllowed':False,
        'ablationDefinitions':{'A':'Production detections and existing HouseModel',
            'B':'Stage5E retained YOLOX at0.1; no architectural evidence filter. 3D nearest-wall projection still requires schema-safe in-span non-overlapping placement.',
            'C':'Validation-calibrated class-specific detection and suppression; same mechanical projection as B.',
            'D':'C plus selected geometry evidence and conservative fusion. Reported detector metrics use accepted proposals, while actual-house metrics separately include preserved original openings.'},
        'limitations':['No new training, regional drawings, independent calibration-validation set, or unseen drawing styles.',
            'Additional suppression only; Stage5E discarded pre-NMS candidates are not recoverable.',
            'Wall association and complete-house ground truth unavailable; support validity is not association accuracy.',
            'AP is on each ablation retained operating-point predictions, not the full original detector PR curve.']})
    protected();print('Final frozen held-out ablation complete',flush=True)
