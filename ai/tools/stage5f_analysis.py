"""Post-freeze explanatory analyses only; never select or alter parameters."""
from pathlib import Path
from collections import Counter
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from shapely.geometry import shape
from ghai.realworld.stage5f import WORK,read,dump,sha
from ghai.realworld.stage5e_metrics import prediction_shape
from ghai.benchmark.metrics import match_instances
from ghai.realworld.stage5d import count_scores
from stage5f_evaluate import intervals

if __name__=='__main__':
    result=read(WORK/'evaluation-v1/results.json');assert sha(WORK/'frozen-calibration.json')==result['frozenConfigurationSha256']
    analysis={'cohorts':{},'postFreezeOnly':True,'parametersChanged':False,'trainingRuns':0}
    for cohort in ('legacy','independent','pooled'):
        rows=[r for r in result['rows'] if cohort=='pooled' or r['cohort']==cohort];summaries={}
        for mode in 'ABCD':
            q=[r['quality'][mode] for r in rows]
            walls=[r['wallOccupancyIoU'] for r in q if r['wallOccupancyIoU'] is not None]
            rooms=[r['roomOccupancyIoU'] for r in q if r['roomOccupancyIoU'] is not None]
            summaries[mode]={'cases':len(rows),'validHouses':sum(r['quality']['valid'] for r in q),'wallCases':len(walls),'roomCases':len(rooms),
                'wallOccupancyIoU':float(np.mean(walls)) if walls else None,'roomOccupancyIoU':float(np.mean(rooms)) if rooms else None,
                'projectedOpeningMetrics':{c:count_scores([r['projectedOpeningScores'][c] for r in q if c in r['projectedOpeningScores']]) for c in ('door','window')}}
        pairs=[r for r in rows if r['quality']['A']['wallOccupancyIoU'] is not None and r['quality']['D']['wallOccupancyIoU'] is not None]
        differences=np.asarray([r['quality']['D']['wallOccupancyIoU']-r['quality']['A']['wallOccupancyIoU'] for r in pairs]);rng=np.random.default_rng(4242)
        bootstrap=[float(rng.choice(differences,len(differences),replace=True).mean()) for _ in range(1000)]
        precision_changes={}
        if cohort!='pooled':
            modes=result['cohorts'][cohort]
            for mode in ('C','D'):precision_changes[mode+'vsB']={c:intervals(modes['B']['detection'],modes[mode]['detection'],c) for c in ('door','window')}
        tolerance={}
        for threshold in (.25,.5,.75):
            tolerance[str(threshold)]={}
            for mode in 'ABCD':
                byclass={}
                for label in ('door','window'):
                    scores=[]
                    for row in rows:
                        if row['truth'][label] is None:continue
                        scores.append(match_instances([(p['id'],prediction_shape(p)) for p in row['predictions'][mode] if p['label']==label],
                            [(o['id'],shape(o['geometry'])) for o in row['truth'][label]],threshold))
                    byclass[label]=count_scores(scores)
                tolerance[str(threshold)][mode]=byclass
        analysis['cohorts'][cohort]={'reconstruction':summaries,'wallDvsABootstrap':{'cases':len(pairs),'meanDelta':float(differences.mean()),
            'pairedDelta95Interval':np.quantile(bootstrap,[.025,.975]).tolist(),'resamples':1000,'seed':4242,
            'limitations':'Image-level paired resamples, not independent building families; small cohorts are exploratory'},
            'detectionChangesVersusStage5E':precision_changes,'diagnosticMatchingTolerance':tolerance}
    errors={};reasons=Counter()
    for mode in ('B','C','D'):
        groups={label:Counter() for label in ('door','window')}
        for row in result['rows']:
            scored=result['cohorts'][row['cohort']][mode]['detection']['legacy']['cases'][row['sourceId']]
            for label,metrics in scored.items():
                false=set(metrics['falsePositiveIds']);other='window' if label=='door' else 'door'
                gt=[shape(o['geometry']) for o in row['truth'][label] or []];opposite=[shape(o['geometry']) for o in row['truth'][other] or []]
                for p in row['predictions'][mode]:
                    if p['id'] not in false or p['label']!=label:continue
                    polygon=prediction_shape(p)
                    def iou(g):return polygon.intersection(g).area/max(1e-12,polygon.union(g).area)
                    same=max((iou(g) for g in gt),default=0);wrong=max((iou(g) for g in opposite),default=0)
                    category='opposite-class-reference-overlap' if wrong>=.5 else 'same-class-localization-or-duplicate' if same>=.1 else 'unmatched-unresolved'
                    groups[label][category]+=1
            if mode=='D':reasons.update(e.get('reason','unspecified') for e in row['fusionLedgers']['D'] if e['status']=='review')
        errors[mode]={label:dict(counts) for label,counts in groups.items()}
    assert all(row['quality']['A']['roomOccupancyIoU']==row['quality']['D']['roomOccupancyIoU'] for row in result['rows'])
    analysis.update(falsePositiveReferencePatterns=errors,geometryReviewReasons=dict(reasons),
        falsePositiveInterpretation='Annotation-overlap patterns, not independently verified physical causes. Missing labels and duplicate predictions can remain unresolved.',
        roomsUnchangedExactly=True,wallsPropertiesUnchangedExactly=True,originalOpeningIdsRetained=True)
    dump(WORK/'analysis.json',analysis);print('Post-freeze reconstruction, tolerance and false-positive analyses complete')
