"""Explain recall loss and post-projection agreement without tuning any setting."""
from pathlib import Path
from collections import Counter,defaultdict
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5f import WORK,read,dump,sha

if __name__=='__main__':
    result=read(WORK/'evaluation-v1/results.json');assert sha(WORK/'frozen-calibration.json')==result['frozenConfigurationSha256']
    costs=defaultdict(Counter);projection=Counter();examples=[]
    for row in result['rows']:
        modes=result['cohorts'][row['cohort']]
        accepted={p['id'] for p in row['predictions']['D']}
        reviewed={r['predictionId']:r['reason'] for r in row['fusionLedgers']['D'] if r['status']=='review' and 'predictionId' in r}
        placed={r['predictionId']:r['openingId'] for r in row['fusionLedgers']['D'] if r['status'] in ('added','updated-automatic')}
        for label,score in modes['C']['detection']['legacy']['cases'][row['sourceId']].items():
            correct={m['prediction']:m['truth'] for m in score['matches']};wrong=set(score['falsePositiveIds'])
            for pid,reason in reviewed.items():
                if pid in correct:costs[reason]['rejectedTrueProposals']+=1
                elif pid in wrong:costs[reason]['rejectedFalseProposals']+=1
            native=modes['D']['detection']['legacy']['cases'][row['sourceId']][label]
            house={m['prediction']:m['truth'] for m in row['quality']['D']['projectedOpeningScores'][label]['matches']}
            for match in native['matches']:
                opening=placed[match['prediction']];mapped=house.get(opening)
                category='sameSourceApertureRetained' if mapped==match['truth'] else 'differentSourceApertureMatched' if mapped else 'unmatchedAfterProjection'
                projection[label+':'+category]+=1
                if category!='sameSourceApertureRetained':examples.append({'sourceId':row['sourceId'],'label':label,'predictionId':match['prediction'],'openingId':opening,'diagnostic':category})
    output={'reviewCostByReason':{k:dict(v) for k,v in costs.items()},'acceptedNativeTrueProposalsAfterProjection':dict(projection),
        'projectionDisagreements':examples,'postFreezeOnly':True,'parametersChanged':False,'trainingRuns':0,
        'interpretation':'Reference agreement, not source-wall-ID accuracy. Greedy competition with preserved openings, wall-band thickness and localization can affect projection matches.'}
    dump(WORK/'rejection-cost.json',output);print('Rejection cost and conditional aperture-projection agreement saved')
