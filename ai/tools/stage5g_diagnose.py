"""Trace every retained rejected proposal and isolate source/reconstruction errors."""
from pathlib import Path
import sys,json,time,copy
from collections import Counter,defaultdict
import numpy as np
from shapely.geometry import shape,Polygon,Point,LineString
from shapely.ops import unary_union
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5g_geometry import *
from ghai.realworld.stage5g_selection import opening_scores,aggregate
from ghai.realworld.stage5f_fusion import fuse as old_fuse
from ghai.realworld.stage5f_quality import reconstruction
from ghai.benchmark.metrics import match_instances


def association(row,output):
    mapping_pred={}
    for w in row['predictedWallHouse']['walls']:
        polygon=Polygon(native(np.asarray(band(w).exterior.coords),row['context']))
        ranked=sorted([(iou(polygon,shape(g['sourceGeometry'])),g['sourceId']) for g in row['groundTruthWalls']['ledger'] if shape(g['sourceGeometry']).is_valid],reverse=True)
        if ranked and ranked[0][0]>=.5 and (len(ranked)==1 or ranked[0][0]-ranked[1][0]>=.1):mapping_pred[w['id']]=ranked[0][1]
    scores=opening_scores(output['house'],row['context'],row['truth']);counts=Counter()
    placed={r['openingId']:r for r in output['ledger'] if r['status']=='placed'}
    gt_ids={g['wallId']:g['sourceId'] for g in row['groundTruthWalls']['ledger'] if g['verified']}
    for score in scores.values():
        for match in score['matches']:
            counts['matchedProjectedOpenings']+=1;parents=row['sourceParentMap'].get(match['truth'],[])
            if len(parents)!=1:counts['sourceParentUnavailable']+=1;continue
            record=placed.get(match['prediction'])
            if record is None:counts['preservedProductionOpeningExcludedFromAssociation']+=1;continue
            wid=record['wallId'];source=gt_ids.get(wid) or mapping_pred.get(wid)
            if source is None:counts['predictedWallIdUnmapped']+=1
            else:counts['correctSourceWall' if source==parents[0] else 'incorrectSourceWall']+=1
    return dict(counts)


def source_geometry_diagnostics(row):
    c=row['context'];gt=row['groundTruthWalls']['ledger'];pred=row['predictedWallHouse']['walls']
    valid_gt=[w for w in gt if shape(w['sourceGeometry']).is_valid]
    truth=unary_union([shape(w['sourceGeometry']) for w in valid_gt]);polys=[Polygon(native(np.asarray(band(w).exterior.coords),c)) for w in pred]
    predicted=unary_union(polys);overlap=predicted.intersection(truth).area
    endpoints=[];thickness=[];mapping_coverage=0
    gt_lines=[LineString(native([w['wall']['start'],w['wall']['end']],c)) for w in gt if w['verified']]
    network=unary_union(gt_lines)
    for w,p in zip(pred,polys):
        endpoints.extend(network.distance(Point(v)) for v in native([w['start'],w['end']],c))
        ranked=sorted([(iou(p,shape(g['sourceGeometry'])),g) for g in valid_gt],key=lambda v:-v[0])
        if ranked and ranked[0][0]>=.5 and ranked[0][1]['verified']:
            mapping_coverage+=1;thickness.append(abs(w['thickness']/ranked[0][1]['wall']['thickness']-1))
    multi=[]
    for o in (row['truth'].get('window') or []):
        p={**o,'label':'window','score':None};ss=supports(p,pred,c)
        aligned=[s for s in ss if s['angleDegrees']<=15 and s['distanceM']<=s['thickness']/2+c['mpp']]
        if not aligned:continue
        if any(s['lo']>=0 and s['hi']<=s['length'] for s in aligned):continue
        # Project source opening and aligned segment endpoints on the same axis.
        poly=proposal_geometry(p);pts=world(np.asarray(poly.minimum_rotated_rectangle.exterior.coords)[:4],c)
        edges=np.roll(pts,-1,axis=0)-pts;axis=edges[np.argmax(np.linalg.norm(edges,axis=1))];axis/=np.linalg.norm(axis)
        lo,hi=min(pts@axis),max(pts@axis);intervals=[]
        for s in aligned:
            a,b=np.asarray(s['wallStart'])@axis,np.asarray(s['wallEnd'])@axis
            x,y=max(lo,min(a,b)),min(hi,max(a,b))
            if y>x:intervals.append((x,y,s['wallId']))
        intervals.sort();end=lo;covered=0.
        for a,b,_ in intervals:covered+=max(0,b-max(a,end));end=max(end,b)
        if len(intervals)>=2:multi.append({'openingId':o['id'],'alignedSegments':[i[2] for i in intervals],
            'longAxisCoverage':covered/max(hi-lo,1e-12),'gapFraction':1-covered/max(hi-lo,1e-12)})
    return {'wallBandPolygonIoU':iou(predicted,truth) if len(valid_gt)==len(gt) else None,
        'conditionalValidSourcePartIoU':iou(predicted,truth),'invalidSourceWallParts':len(gt)-len(valid_gt),
        'wallBandAreaPrecision':overlap/predicted.area if predicted.area else None,
        'wallBandAreaRecall':overlap/truth.area if truth.area else None,
        'endpointToVerifiedSourceAxisMeanPx':float(np.mean(endpoints)) if endpoints else None,
        'matchedWallThicknessRelativeErrors':thickness,'matchedWallParts':mapping_coverage,'predictedWallParts':len(pred),
        'multiSegmentWindowCandidates':multi,'sourceBandsAreNotJunctionGroundTruth':True}


if __name__=='__main__':
    started=time.perf_counter();protected();out=fresh(WORK/'diagnosis-v2')
    old=read(PREVIOUS/'evaluation-v1/results.json');rows=read(WORK/'prepared-v3/evaluation.json')['rows']
    by_id={r['sourceId']:r for r in old['rows']};profile=read(PREVIOUS/'frozen-calibration.json')['configuration']['geometryProfile']
    baseline_counts=defaultdict(Counter);loss=defaultdict(Counter);native_losses=Counter();details=[];geometry=[];replayed=[]
    with (out/'rejected-candidates.jsonl').open('x',encoding='utf-8') as stream:
        for row in rows:
            sid=row['sourceId'];previous=by_id[sid];c=row['context'];bids={p['id'] for p in previous['predictions']['B']};cids={p['id'] for p in row['calibrated']};dids={p['id'] for p in previous['predictions']['D']}
            costs={r['predictionId']:r['reason'] for r in previous['fusionLedgers']['D'] if r['status']=='review' and 'predictionId' in r}
            filters={r['predictionId']:r['reason'] for r in row['calibrationLedger']}
            original=old_fuse(row['baselineHouse'],row['calibrated'],c,profile,source_key=sid,protected_ids=set())
            # IDs depend on source_key in prior evidence. Compare actual opening geometry,
            # not a fresh source-key naming convention; retained native IDs must match.
            assert {p['id'] for p in original['acceptedPredictions']}==dids,sid
            assert [{k:v for k,v in o.items() if k!='id'} for o in original['house']['openings']]==[{k:v for k,v in o.items() if k!='id'} for o in previous['houses']['D']['openings']],sid
            for mode in ('A','D'):
                q=reconstruction(previous['houses'][mode],c,row['truth'])
                for metric in ('wallOccupancyIoU','roomOccupancyIoU'):
                    expected=previous['quality'][mode][metric]
                    assert q[metric]==expected,(sid,mode,metric,q[metric],expected)
            replayed.append(sid)
            cohort=old['cohorts'][row['split']]
            stages={}
            for stage in ('B','C','D'):
                stages[stage]={}
                for label,score in cohort[stage]['detection']['legacy']['cases'][sid].items():
                    stages[stage][label]={m['prediction']:m['truth'] for m in score['matches']}
                    baseline_counts[stage]['TP']+=score['matched'];baseline_counts[stage]['FP']+=len(score['falsePositiveIds']);baseline_counts[stage]['proposals']+=score['predicted']
            for p in row['raw']:
                if p['id'] in dids:continue
                label=p['label'];truth=row['truth'][label]
                if truth is None:best_id=None;best=None
                else:
                    polygon=proposal_geometry(p);overlaps=[(iou(polygon,shape(o['geometry'])),o['id']) for o in truth]
                    best,best_id=max(overlaps,default=(0.,None))
                stage='below-Stage5E-operating-score' if p['id'] not in bids else 'confidence-calibration' if p['id'] not in cids else 'geometry-fusion'
                reason=costs.get(p['id'],'unreported-geometry-reason') if stage=='geometry-fusion' else filters.get(p['id'],'below-original-score-floor')
                ps=supports(p,row['predictedWallHouse']['walls'],c);gs=supports(p,row['verifiedWallHouse']['walls'],c)
                nearest_pred=ps[0] if ps else None;nearest_gt=gs[0] if gs else None
                item={'sourceId':sid,'predictionId':p['id'],'class':label,'scoreUncalibrated':p['score'],'bboxXYXY':p['bboxXYXY'],
                    'rejectionStage':stage,'rejectionReason':reason,'nearestPredictedWall':nearest_pred,'nearestVerifiedGroundTruthWall':nearest_gt,
                    'nearestPredictedWallFailedConstraints':hard_failures(nearest_pred,label,profile,c['mpp']) if nearest_pred else ['no-wall'],
                    'nearestGroundTruthWallFailedConstraints':hard_failures(nearest_gt,label,profile,c['mpp']) if nearest_gt else ['no-representable-source-wall'],
                    'referenceAvailable':truth is not None,'bestSameClassSourceIoU':best,'bestSourceOpeningId':best_id,
                    'overlapsRealOpeningAtIoU05':best>=.5 if best is not None else None,
                    'oneToOneTrueAtB':p['id'] in stages['B'].get(label,{}),'oneToOneTrueAtC':p['id'] in stages['C'].get(label,{}),
                    'nearestIsNotVerifiedAssociation':True}
                stream.write(json.dumps(item,allow_nan=False)+'\n')
                loss[stage+':'+reason]['allRejected']+=1
                loss[stage+':'+reason]['referenceOverlapping']+=best is not None and best>=.5
                loss[stage+':'+reason]['trueAtB']+=item['oneToOneTrueAtB'];loss[stage+':'+reason]['trueAtC']+=item['oneToOneTrueAtC']
                if item['oneToOneTrueAtC'] and stage=='geometry-fusion':
                    for key in item['nearestPredictedWallFailedConstraints']:native_losses[key]+=1
                    details.append(item)
            geometry.append({'sourceId':sid,**source_geometry_diagnostics(row)})
            print('Diagnosed',sid,flush=True)
    dump(out/'summary.json',{'baselineStageCounts':{k:dict(v) for k,v in baseline_counts.items()},'recallLossAttribution':{k:dict(v) for k,v in loss.items()},
        'trueCalibratedRejectionsNearestWallConstraintsNonexclusive':dict(native_losses),'legitimateGeometryRejections':details,
        'wallGeometry':geometry,'exactReplayedStage5FHouseGeometry':replayed,
        'stage5fWallAndRoomRasterIoUReproduced':True,'seconds':time.perf_counter()-started,
        'universe':'All saved Stage5E post-NMS/cap retained detections; unrecoverable pre-NMS candidates excluded explicitly.',
        'trainingRuns':0,'productionChanged':False})
