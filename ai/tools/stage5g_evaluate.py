"""Frozen-policy oracle and strategy ablations, never threshold selection."""
from pathlib import Path
import copy,sys,time
from collections import Counter
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5g_geometry import *
from ghai.realworld.stage5g_selection import opening_scores,aggregate
from ghai.realworld.stage5f_quality import reconstruction
from ghai.realworld.stage5f_calibration import fbeta
from stage5g_diagnose import association


def summarize(rows,cohort):
    selected=[r for r in rows if cohort=='pooled' or r['split']==cohort];result={}
    for mode in selected[0]['outputs']:
        outputs=[r['outputs'][mode] for r in selected];metrics=aggregate([o['scores'] for o in outputs])
        qualities=[o['quality'] for o in outputs];valid=sum(q['quality']['valid'] for q in qualities)
        means={k:float(np.mean([q[k] for q in qualities if q[k] is not None])) if any(q[k] is not None for q in qualities) else None for k in ('wallOccupancyIoU','roomOccupancyIoU')}
        assoc=Counter();reasons=Counter()
        for o in outputs:
            assoc.update(o['association'])
            reasons.update(i.get('reason','placed') for i in o['ledger'])
        result[mode]={'perClass':metrics,'drawings':len(selected),'validHouses':valid,**means,
            'wallOccupancyCases':sum(q['wallOccupancyIoU'] is not None for q in qualities),'association':dict(assoc),
            'reasons':dict(reasons),'geometrySecondsMean':float(np.mean([o['seconds'] for o in outputs])),
            'geometrySecondsMax':max(o['seconds'] for o in outputs),
            'completeHouseAccuracy':None,'physicalScaleAccuracy':None}
        for score in metrics.values():score['falsePositivesPerDrawing']=score['falsePositives']/score['cases'] if score['cases'] else None
    return result


if __name__=='__main__':
    start=time.perf_counter();protected();out=fresh(WORK/'evaluation-v2')
    frozen=read(WORK/'selection-v1/frozen.json');policy=read(ROOT/'ai/experiments/stage5g/protocol-v1.json')
    assert frozen['protocolSha256']==sha(ROOT/'ai/experiments/stage5g/protocol-v1.json')
    for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest,name
    rows=read(WORK/'prepared-v3/evaluation.json')['rows'];profile=read(PREVIOUS/'frozen-calibration.json')['configuration']['geometryProfile']
    config=frozen['configuration'];evaluated=[];effort=[]
    for row in rows:
        c=row['context'];sid=row['sourceId'];truth=proposals_from_truth(row['truth']);raw=[p for p in row['raw'] if p['score']>=.1]
        modes={
            'oracle-A':(row['predictedWallHouse'],row['calibrated'],'hard'),
            'oracle-B':(row['verifiedWallHouse'],row['calibrated'],'hard'),
            'oracle-C':(row['predictedWallHouse'],truth,'hard'),
            'oracle-D':(row['verifiedWallHouse'],truth,'hard'),
            'oracle-parent':(row['verifiedWallHouse'],truth,'parent'),
            'production':(row['baselineHouse'],[],'review'),
            'hard':(row['baselineHouse'],raw,'hard'),
            'soft':(row['baselineHouse'],raw,'soft'),
            'ranking':(row['baselineHouse'],raw,'soft'),
            'review':(row['baselineHouse'],raw,'review')}
        outputs={}
        for name,(house,proposals,mode) in modes.items():
            tick=time.perf_counter()
            result=place(house,proposals,c,profile,mode=mode,weights=config['weights'],
                threshold=0. if name=='ranking' else config['threshold'],wall_ledger=row['groundTruthWalls']['ledger'],source_key=sid)
            seconds=time.perf_counter()-tick
            q=reconstruction(result['house'],c,row['truth']);scores=opening_scores(result['house'],c,row['truth'])
            outputs[name]={**result,'scores':scores,'quality':q,'association':association(row,result) if name!='production' and name!='review' else {},'seconds':seconds}
            if name=='review':assert result['house']==row['baselineHouse']
        # Reference-assisted review capacity; oracle acceptance, no claimed human time.
        cache={p['id']:supports(p,row['baselineHouse']['walls'],c) for p in raw}
        def rank(p):
            return max((float(np.dot(features(p,s,c['mpp']),config['weights'])) for s in cache[p['id']]),default=0.)
        confidence=sorted(raw,key=lambda p:(-p['score'],p['id']));ranking=sorted(raw,key=lambda p:(-rank(p),p['id']))
        for ordering,proposals in [('confidence',confidence),('geometryRanking',ranking)]:
            for budget in policy['reviewBudgetPerDrawing']:
                chosen=proposals[:budget];metrics={}
                from ghai.benchmark.metrics import match_instances
                for label,objects in row['truth'].items():
                    if objects is None:continue
                    score=match_instances([(p['id'],proposal_geometry(p)) for p in chosen if p['label']==label],[(o['id'],shape(o['geometry'])) for o in objects])
                    metrics[label]=score
                effort.append({'sourceId':sid,'ordering':ordering,'budget':budget,'shown':len(chosen),'scores':metrics,
                    'simulatedReviewActions':len(chosen),'simulatedMissingObjectAdditions':sum(s['groundTruth']-s['matched'] for s in metrics.values()),
                    'actualHumanSeconds':None,'oracleGroundTruthUsedForAcceptance':True})
        evaluated.append({'sourceId':sid,'split':row['split'],'style':row['style'],'outputs':outputs})
        print('Evaluated all oracles/strategies',sid,flush=True)
    summary={cohort:summarize(evaluated,cohort) for cohort in ('pooled','legacy','independent')}
    # Paired layout bootstrap on final 76 only: descriptive uncertainty, no selection.
    rng=np.random.default_rng(5701);ci={}
    for mode in ('hard','soft','ranking'):
        delta=np.array([(r['outputs'][mode]['quality']['wallOccupancyIoU']-r['outputs']['production']['quality']['wallOccupancyIoU'])
            for r in evaluated if r['outputs']['production']['quality']['wallOccupancyIoU'] is not None])
        boot=np.mean(delta[rng.integers(0,len(delta),(2000,len(delta)))],axis=1)
        ci[mode]={'meanWallOccupancyDelta':float(delta.mean()),'pairedLayoutBootstrap95':np.quantile(boot,[.025,.975]).tolist(),'eligibleLayouts':len(delta),'resamples':2000,'seed':5701}
    dump(out/'results.json',{'rows':evaluated,'summary':summary,'pairedWallOccupancyUncertainty':ci,
        'frozenConfigurationSha256':sha(WORK/'selection-v1/frozen.json'),'protocolSha256':frozen['protocolSha256'],
        'seconds':time.perf_counter()-start,'trainingRuns':0,'productionChanged':False,
        'interpretation':'Oracle A-D replace only isolated automatic opening lists. Hard/soft/ranking retain all production openings and never alter walls/rooms. Confidence scores uncalibrated; reference bands are not full architectural junction/roof/scale truth.'})
    dump(out/'review-operation-simulation.json',{'rows':effort,'actualHumanStudy':False,'actualHumanSeconds':None,
        'warning':'Reference-assisted proposal budget simulation. Reviewing and adding are different actions; no labor or time saving can be inferred from these counts alone.'})
