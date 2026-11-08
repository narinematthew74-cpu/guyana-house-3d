"""Use existing eligible reference masks; unavailable architecture truth stays null."""
import numpy as np
from .stage5f_quality import reference,reconstruction
from .evaluate import pixel_scores
from ..benchmark.metrics import boundary_metrics

def recognition(mask,record):
    import cv2
    ex,truth=reference(record['context']['base']);eligible=ex.metadata['classEligible']
    resized=cv2.resize(mask,(ex.image.width,ex.image.height),interpolation=cv2.INTER_NEAREST)
    counts=pixel_scores(resized,truth,eligible);scores={}
    for label,v in counts.items():
        if v is None:scores[label]=None;continue
        t,f,n=v['tp'],v['fp'],v['fn'];scores[label]={**v,'iou':t/(t+f+n) if t+f+n else None,
            'precision':t/(t+f) if t+f else None,'recall':t/(t+n) if t+n else None}
    wall_boundary=boundary_metrics(resized==1,truth['wall']) if scores['wall'] is not None else None
    return {'perClass':scores,'wallBoundary':wall_boundary,'referenceSize':[ex.image.width,ex.image.height],
        'footprintAccuracy':None,'roomClosureAccuracy':None,
        'unavailableReason':'No independent building footprint or room enclosure/junction graph; source room polygons alone do not verify structural closure.'}

def geometry(output,record):
    if output.get('house') is not None:return reconstruction(output['house'],output['context'],record['truth'])
    ex,_=reference(record['context']['base']);eligible=ex.metadata['classEligible']
    return {'wallOccupancyIoU':0. if all(eligible[k] for k in ('wall','door','window')) else None,
        'roomOccupancyIoU':0. if all(eligible.values()) else None,'quality':{'valid':False,'validationErrors':output.get('errors',['No reconstructed house'])},
        'projectedOpeningScores':{},'footprintAccuracy':None,'roomClosureAccuracy':None}
