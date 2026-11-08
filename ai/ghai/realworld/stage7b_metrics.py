"""Declared overlap diagnostics, distinct from verified architectural adjacency."""
import numpy as np
from shapely.geometry import Polygon,shape
from shapely.ops import unary_union
from .stage7a_evaluation import source_rooms,truth_rooms
from ..benchmark.metrics import match_instances,occupancy

def logical_rooms(output):
    items=dict(source_rooms(output))
    if 'roomGroups' not in output:return [(k,Polygon(p)) for k,p in items.items()]
    return [(k,unary_union([Polygon(items[i]) for i in ids])) for k,ids in output['roomGroups'].items()]

def room_metrics(output,example):
    import cv2
    truth,invalid=truth_rooms(example)
    if invalid:raise ValueError('Invalid native room references; do not fabricate negatives')
    pred=logical_rooms(output);bad=[k for k,p in pred if not p.is_valid or p.is_empty];valid=[(k,p) for k,p in pred if k not in bad]
    scores=match_instances(valid,truth)
    # Invalid predictions remain false positives rather than vanishing from the denominator.
    scores['predicted']+=len(bad);scores['falsePositiveIds']+=bad
    t,p,g=scores['matched'],scores['predicted'],scores['groundTruth']
    scores.update(precision=t/p if p else None,recall=t/g if g else None,f1=2*t/(p+g) if p+g else None)
    overlaps=np.array([[a.intersection(b).area for _,b in truth] for _,a in valid],float).reshape(len(valid),len(truth))
    truth_areas=np.array([b.area for _,b in truth]);pred_areas=np.array([a.area for _,a in valid])
    merged=(overlaps/np.maximum(truth_areas,1e-12)>=.25).sum(1)>=2
    fragments=(overlaps/np.maximum(truth_areas,1e-12)>=.10)&(overlaps/np.maximum(pred_areas[:,None],1e-12)>=.50)
    split=fragments.sum(0)>=2
    factor=min(1.,1024/max(example.image.width,example.image.height));size=(round(example.image.height*factor),round(example.image.width*factor))
    def raster(items):
        result=np.zeros(size,np.uint8)
        for _,geom in items:
            for p in ([geom] if geom.geom_type=='Polygon' else list(geom.geoms)):
                mask=np.zeros(size,np.uint8);cv2.fillPoly(mask,[np.rint(np.asarray(p.exterior.coords)*factor).astype(np.int32)],1)
                for ring in p.interiors:cv2.fillPoly(mask,[np.rint(np.asarray(ring.coords)*factor).astype(np.int32)],0)
                result|=mask
        return result.astype(bool)
    return {'instances':scores,'missingRoomRate':1-t/g if g else None,'mergedPredictedRooms':int(merged.sum()),
        'mergedRoomRate':float(merged.sum()/len(valid)) if valid else None,'splitReferenceSpaces':int(split.sum()),
        'splitRoomRate':float(split.mean()) if len(split) else None,'mergedPredictionIds':[valid[i][0] for i in np.flatnonzero(merged)],
        'splitReferenceIds':[truth[i][0] for i in np.flatnonzero(split)],'invalidRoomIds':bad,
        'roomRegionIoU':occupancy(raster(valid),raster(truth))['iou'],
        'mergeDefinition':'One prediction covers >=25% of each of at least two native Space instances.',
        'splitDefinition':'At least two predictions each cover >=10% of one reference, with >=50% of each prediction inside it.',
        'roomAdjacencyAccuracy':None,'wallConnectivityAccuracy':None,
        'unavailableReason':'No independently verified room adjacency or wall-junction correspondence; graph relations and endpoint connectivity are diagnostics only.'}
