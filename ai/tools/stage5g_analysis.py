"""Post-freeze interpretation and artifact summaries; never changes a setting."""
from pathlib import Path
import sys,json
from collections import Counter,defaultdict
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5g_geometry import supports,hard_failures,parent_walls,proposal_geometry

if __name__=='__main__':
    rows=read(WORK/'prepared-v3/evaluation.json')['rows'];by_id={r['sourceId']:r for r in rows}
    diagnosis=read(WORK/'diagnosis-v2/summary.json');evaluation=read(WORK/'evaluation-v2/results.json')
    old=read(PREVIOUS/'evaluation-v1/results.json');profile=read(PREVIOUS/'frozen-calibration.json')['configuration']['geometryProfile']
    transitions=defaultdict(Counter)
    for r in old['rows']:
        for label in ('door','window'):
            case=old['cohorts'][r['cohort']]
            if label not in case['B']['detection']['legacy']['cases'][r['sourceId']]:continue
            matches={stage:case[stage]['detection']['legacy']['cases'][r['sourceId']][label]['matches'] for stage in ('B','C','D')}
            for a,b in [('B','C'),('C','D')]:
                before={m['truth'] for m in matches[a]};after={m['truth'] for m in matches[b]}
                transitions[a+'->'+b]['sourceAperturesLost']+=len(before-after);transitions[a+'->'+b]['sourceAperturesGained']+=len(after-before)
                before_p={m['prediction'] for m in matches[a]};after_p={m['prediction'] for m in matches[b]}
                transitions[a+'->'+b]['trueProposalIdsLost']+=len(before_p-after_p);transitions[a+'->'+b]['trueProposalIdsGained']+=len(after_p-before_p)
    recovered=Counter();class_losses=defaultdict(Counter);rejected_total=0
    with (WORK/'diagnosis-v2/rejected-candidates.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            v=json.loads(line);rejected_total+=1
            class_losses[v['class']+':'+v['rejectionStage']]['rejected']+=1
            class_losses[v['class']+':'+v['rejectionStage']]['trueAtB']+=v['oneToOneTrueAtB'];class_losses[v['class']+':'+v['rejectionStage']]['trueAtC']+=v['oneToOneTrueAtC']
    for loss in diagnosis['legitimateGeometryRejections']:
        r=by_id[loss['sourceId']];p=next(p for p in r['calibrated'] if p['id']==loss['predictionId'])
        a=supports(p,r['predictedWallHouse']['walls'],r['context']);b=supports(p,r['verifiedWallHouse']['walls'],r['context'])
        pa=any(not hard_failures(s,p['label'],profile,r['context']['mpp']) for s in a)
        pb=any(not hard_failures(s,p['label'],profile,r['context']['mpp']) for s in b)
        recovered[f'predictedEligible={pa};verifiedEligible={pb}']+=1
    geometry=diagnosis['wallGeometry'];thickness=[v for r in geometry for v in r['matchedWallThicknessRelativeErrors']]
    valid_ious=[r['wallBandPolygonIoU'] for r in geometry if r['wallBandPolygonIoU'] is not None]
    visibility=read(WORK/'visibility-v2/results.json');resolution={}
    for label in ('door','window'):
        objects=[o for r in visibility['rows'] for o in r['openingResolution'] if o['class']==label]
        visible=[o for o in objects if o['retainedAreaFraction']>=.99]
        resolution[label]={'nativeSourceParts':len(objects),'fullyVisibleParts':len(visible),
            'visibleMedianShortSideInputPx':float(np.median([o['shortSideAtProductionInputPx'] for o in visible])),
            'visiblePartsShorterThanTwoInputPx':sum(o['shortSideAtProductionInputPx']<2 for o in visible)}
    effort=read(WORK/'evaluation-v2/review-operation-simulation.json');effort_summary=[]
    for ordering in ('confidence','geometryRanking'):
        for budget in (5,10,20):
            subset=[r for r in effort['rows'] if r['ordering']==ordering and r['budget']==budget]
            effort_summary.append({'ordering':ordering,'budget':budget,'drawings':len(subset),'shown':sum(r['shown'] for r in subset),
                'referenceMatchedOpenings':sum(s['matched'] for r in subset for s in r['scores'].values()),
                'referenceMissingAdditions':sum(r['simulatedMissingObjectAdditions'] for r in subset),
                'noHumanEffortClaim':True})
    output={'stage5fExactCounts':diagnosis['baselineStageCounts'],'stage5fTransitions':{k:dict(v) for k,v in transitions.items()},
        'rejectionLedgerRows':rejected_total,'perClassStageRejections':{k:dict(v) for k,v in class_losses.items()},
        'trueCalibratedRejectionsSupportingWallEligibility':dict(recovered),'groundTruthOracleResults':evaluation['summary'],
        'representabilityCeiling':read(WORK/'representability-v1/results.json')['summary'],
        'wallGeometry':{'fullValidSourceWallIoUMean':float(np.mean(valid_ious)),'eligibleDrawings':len(valid_ious),
            'predictedWallParts':sum(r['predictedWallParts'] for r in geometry),'sourceMatchedWallParts':sum(r['matchedWallParts'] for r in geometry),
            'medianRelativeThicknessErrorOnIoUMatchedWalls':float(np.median(thickness)),
            'meanEndpointToVerifiedSourceAxisPx':float(np.mean([r['endpointToVerifiedSourceAxisMeanPx'] for r in geometry if r['endpointToVerifiedSourceAxisMeanPx'] is not None])),
            'multiSegmentWindows':sum(len(r['multiSegmentWindowCandidates']) for r in geometry),
            'multiSegmentWindowsCoveredAtLeast95Percent':sum(w['longAxisCoverage']>=.95 for r in geometry for w in r['multiSegmentWindowCandidates']),
            'annotationPartEndpointsAreNotJunctionTruth':True},
        'fieldOfView':visibility['summary'],'openingInputResolution':resolution,'reviewBudgetSimulation':effort_summary,
        'trainingRuns':0,'productionChanged':False,'humanEffortImprovementEstablished':False,
        'physicalScaleAccuracy':None,'doorSwingOrientationAccuracy':None,'completeHouseAccuracy':None,
        'unknownTruthPolicy':'Category absent/unreliable annotations excluded; no absence inference. Source-parent accuracy conditional on matched apertures and uniquely mapped source-wall IDs.'}
    dump(WORK/'analysis-v2.json',output);print('Root-cause evidence summarized without parameter changes')
