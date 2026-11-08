"""Select only from validation, then hash all inference/selection code."""
from pathlib import Path
from datetime import datetime,timezone
import sys,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
def mean(values):
    v=[x for x in values if x is not None];return float(np.mean(v)) if v else None
if __name__=='__main__':
    assert not (WORK/'frozen.json').exists();assert (WORK/'unseen-reservation.json').exists()
    policy=read(ROOT/'ai/experiments/stage6b/protocol-v1.json');progress=read(WORK/'validation-v1/progress.json');assert progress['complete']
    rows=[read(Path(r['path'])/'results.json') for r in progress['rows']];scores={}
    for mode in policy['blendCandidates']:
        scores[mode]={label:mean([r['blends'][mode]['recognition']['perClass'][label]['iou'] for r in rows if r['blends'][mode]['recognition']['perClass'][label] is not None]) for label in ['wall','door','window','room']}
    eligible=[m for m in scores if all(scores[m][k]>=scores['sine'][k]-.02 for k in ['window','room'])]
    mode=max(eligible,key=lambda m:(scores[m]['wall'],m=='sine'));continuity=[]
    for profile in policy['continuityCandidates']:
        outputs=[r['variants'][mode+'/'+profile['id']] for r in rows];identity=[r['variants'][mode+'/identity'] for r in rows]
        okay=all(o['continuity']['openingsPreserved'] and o['continuity']['roomPolygonsPreserved'] and (o['reconstructionMetrics']['quality']['valid'] or not b['reconstructionMetrics']['quality']['valid']) for o,b in zip(outputs,identity))
        continuity.append({'profile':profile,'eligible':okay,'meanWallOccupancyIoU':mean([o['reconstructionMetrics']['wallOccupancyIoU'] for o in outputs]),'meanRoomOccupancyIoU':mean([o['reconstructionMetrics']['roomOccupancyIoU'] for o in outputs]),'changedDrawings':sum(o['continuity']['changed'] for o in outputs)})
    base=continuity[0]['meanRoomOccupancyIoU'];best=max((c for c in continuity if c['eligible'] and c['meanRoomOccupancyIoU']>=base),key=lambda c:(c['meanWallOccupancyIoU'],c['profile']['id']=='identity'))
    comparisons=[]
    for rule in policy['fallbackCandidates']:
        values=[];decisions=[]
        for r in rows:
            c=r['variants'][mode+'/'+best['profile']['id']];d=c['fallbackDecisions'][rule];out={'A':r['A'],'B':r['B'],'C':c}[d['selected']]
            values.append(out['reconstructionMetrics']['wallOccupancyIoU']);decisions.append(d['selected'])
        comparisons.append({'rule':rule,'meanWallOccupancyIoU':mean(values),'selections':decisions})
    rule=max(comparisons,key=lambda c:(c['meanWallOccupancyIoU'],c['rule']=='always-refined'))['rule']
    paths=list((ROOT/'ai/ghai/realworld').glob('stage6b*.py'))+[ROOT/'ai/tools/stage6b_worker.py',ROOT/'ai/tools/stage6b_unseen.py',ROOT/'ai/tools/stage6b_freeze.py',ROOT/'ai/experiments/stage6b/protocol-v1.json']
    dump(WORK/'frozen.json',{'blend':mode,'continuity':best['profile'],'fallbackRule':rule,'blendComparisons':scores,'continuityComparisons':continuity,'fallbackComparisons':comparisons,
        'automaticFallbackRecommended':False,'fallbackRecommendation':'User-controlled comparison until independent evidence demonstrates reliability; component count is not accuracy.',
        'validationSourceIds':[r['sourceId'] for r in rows],'unseenReservationSha256':sha(WORK/'unseen-reservation.json'),
        'codeHashes':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},'createdUtc':datetime.now(timezone.utc).isoformat(),'testLabelsUsedForSelection':False})
    print('Frozen',mode,best['profile']['id'],rule,scores,flush=True)
