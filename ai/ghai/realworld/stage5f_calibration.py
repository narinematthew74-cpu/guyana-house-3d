"""Finite per-class validation search; no test inputs and no learning."""
import itertools
import math
import numpy as np
from .stage5e_detector import nms
from .stage5e_metrics import legacy


def overlap(a,b):
    a=np.asarray(a['bboxXYXY']);b=np.asarray(b['bboxXYXY'])
    intersection=np.maximum(0,np.minimum(a[2:],b[2:])-np.maximum(a[:2],b[:2])).prod()
    areas=[(v[2:]-v[:2]).prod() for v in (a,b)]
    return float(intersection/max(1e-12,sum(areas)-intersection)),float(intersection/max(1e-12,min(areas)))


def filter_class(raw,size,label,config):
    """Do not alter any box coordinates. Every suppression receives a reason."""
    eligible=[];ledger=[]
    for p in raw:
        if p['label']!=label:continue
        reason=None;coords=np.asarray(p['bboxXYXY'],float);sides=coords[2:]-coords[:2]
        if not np.isfinite(coords).all() or not math.isfinite(p['score']) or min(sides)<=0:reason='invalid-box-or-score'
        elif p['score']<config['threshold']:reason='below-class-threshold'
        elif min(sides)<config['minimumShortPx']:reason='short-side-resolution-review'
        elif config['maximumAspect'] is not None and max(sides)/min(sides)>config['maximumAspect']:reason='aspect-ratio-review'
        elif max(sides)>max(size)*config['maximumLongFraction']:reason='relative-size-review'
        if reason:ledger.append({'predictionId':p['id'],'label':label,'reason':reason,'scoreUncalibrated':p['score'] if math.isfinite(p['score']) else None})
        else:eligible.append(p)
    # Per-class NMS keeps this independent from the other class's threshold.
    merged=nms(eligible,config['nmsIoU'],maximum=300)
    kept_ids={p['id'] for p in merged}
    ledger.extend({'predictionId':p['id'],'label':label,'reason':'same-class-nms-or-cap'} for p in eligible if p['id'] not in kept_ids)
    containment=config['nearDuplicateContainment'];final=[]
    for p in merged:
        # Near-identical overlapping-tile boxes only: retain nested but physically
        # different-sized apertures unless their centres and area also agree.
        duplicate=False
        if containment is not None:
            for old in final:
                _,cover=overlap(p,old)
                a,b=np.asarray(p['bboxXYXY']),np.asarray(old['bboxXYXY']);sa,sb=a[2:]-a[:2],b[2:]-b[:2]
                ratio=min(sa.prod(),sb.prod())/max(sa.prod(),sb.prod())
                centre=np.linalg.norm((a[:2]+a[2:]-b[:2]-b[2:])/2)
                if cover>=containment and ratio>=.5 and centre<=.25*min(max(sa),max(sb)):
                    duplicate=True;break
        if duplicate:ledger.append({'predictionId':p['id'],'label':label,'reason':'overlapping-tile-near-duplicate'})
        else:final.append(p)
    return final,ledger


def apply(raw,size,config):
    final=[];ledger=[]
    for label in ('door','window'):
        kept,removed=filter_class(raw,size,label,config['classes'][label]);final.extend(kept);ledger.extend(removed)
    return sorted(final,key=lambda p:(-p['score'],p['id'])),ledger


def fbeta(score,beta=.5):
    p=score['precision'] or 0.;r=score['recall'] or 0.
    return (1+beta**2)*p*r/(beta**2*p+r) if p+r else 0.


def choose(validation,protocol):
    if not validation or any(c.get('split')!='validation' for c in validation):raise ValueError('Calibration requires official validation data only')
    results={};selected={}
    for label in ('door','window'):
        choices=[]
        for threshold,nms_iou,containment,shape in itertools.product(protocol['scoreThresholds'],protocol['nmsIoU'],protocol['nearDuplicateContainment'],protocol['shapeProfiles']):
            config={'threshold':threshold,'nmsIoU':nms_iou,'nearDuplicateContainment':containment,**shape}
            cases=[{**c,'predictions':filter_class(c['raw'],c['size'],label,config)[0]} for c in validation]
            score=legacy(cases)['perClass'][label]
            choices.append({'config':config,'metrics':score,'f05':fbeta(score),
                'precisionTargetPassed':(score['precision'] or 0)>=.5,
                'minimumRecallAndMatches':(score['recall'] or 0)>=.05 and score['matched']>=3})
        eligible=[c for c in choices if c['minimumRecallAndMatches'] and c['precisionTargetPassed']]
        if not eligible:eligible=[c for c in choices if c['minimumRecallAndMatches']]
        if not eligible:raise ValueError('No nontrivial validation detection configuration for '+label)
        best=max(eligible,key=lambda c:(c['f05'],c['metrics']['f1'] or 0,c['metrics']['precision'] or 0,-c['metrics']['falsePositives']))
        selected[label]=best['config'];results[label]={'selected':best,'grid':choices}
    return {'classes':selected},results
