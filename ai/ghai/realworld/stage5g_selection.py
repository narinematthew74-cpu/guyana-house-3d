"""Finite validation-only calibration. No neural-network training or test selection."""
import time
from .stage5g_geometry import place,supports,projected
from ..benchmark.metrics import match_instances
from .stage5d import count_scores
from shapely.geometry import shape
from .stage5f_calibration import fbeta


def opening_scores(house,context,truth):
    projections=projected(house,context)
    return {label:match_instances([(key,p) for c,key,p in projections if c==label],
        [(o['id'],shape(o['geometry'])) for o in objects]) for label,objects in truth.items() if objects is not None}


def aggregate(results):
    return {label:{**count_scores([r[label] for r in results if label in r]),
        'falsePositives':sum(r[label]['predicted']-r[label]['matched'] for r in results if label in r),
        'cases':sum(label in r for r in results)} for label in ('door','window')}


def choose(rows,policy,profile):
    if not rows or any(r['split']!='validation' or r['sourceSplit']!='validation' for r in rows):
        raise ValueError('Official validation rows only; test/train forbidden')
    choices=[];prepared=[]
    for r in rows:
        # Fixed Stage5E score floor .1; soft policy can recover confidence-filter losses.
        proposals=[p for p in r['raw'] if p['score']>=.1]
        cache={p['id']:supports(p,r['predictedWallHouse']['walls'],r['context']) for p in proposals}
        prepared.append((r,proposals,cache))
    for weights in policy['softWeights']:
        for threshold in policy['softThresholds']:
            start=time.perf_counter();scores=[]
            for r,proposals,cache in prepared:
                output=place(r['predictedWallHouse'],proposals,r['context'],profile,mode='soft',weights=weights,
                    threshold=threshold,source_key=r['sourceId'],support_cache=cache)
                scores.append(opening_scores(output['house'],r['context'],r['truth']))
            summary=aggregate(scores)
            choices.append({'weights':weights,'threshold':threshold,'perClass':summary,
                'macroF05':sum(fbeta(v) for v in summary.values())/2,
                'macroF1':sum(v['f1'] or 0 for v in summary.values())/2,
                'qualifies':all(v['matched']>=3 and (v['recall'] or 0)>=.05 for v in summary.values()),
                'seconds':time.perf_counter()-start})
    eligible=[c for c in choices if c['qualifies']]
    pool=eligible or choices
    selected=max(pool,key=lambda c:(c['macroF05'],c['macroF1'],-sum(v['falsePositives'] for v in c['perClass'].values())))
    return {'configuration':{k:selected[k] for k in ('weights','threshold')},'minimumEvidencePassed':bool(eligible),
        'selected':selected,'grid':choices,'validationSourceIds':sorted(r['sourceId'] for r in rows),
        'testDataOpenedBySelection':False,'trainingRuns':0,
        'interpretation':'Validation-selected heuristic evidence, never a calibrated probability. Failure of evidence gates is not deployment eligibility.'}
