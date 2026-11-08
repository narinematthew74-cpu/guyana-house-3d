"""Geometry evidence for research opening fusion; preserves corrections by default."""
import copy,hashlib,math
import numpy as np
from shapely.geometry import Polygon,box
from .evaluate import transform_points
from .stage5e_fusion import fuse as previous_fuse
from .stage5f_calibration import overlap
from ..to_house import validate_house,DEFAULT_ASSUMPTIONS


def geometry_filter(house,predictions,context,profile,protected_ids=None):
    locked={p['id'] for p in house['openings']} if protected_ids is None else set(protected_ids)
    kept=[];ledger=[];mpp=context['mpp'];matrix=np.asarray(context['matrix'])
    if validate_house(house) or not mpp or not math.isfinite(mpp) or mpp<=0 or matrix.shape!=(3,3) or not np.isfinite(matrix).all() or abs(np.linalg.det(matrix))<1e-12:
        return [],[{'predictionId':p['id'],'reason':'unresolved-or-invalid-baseline-frame','status':'review'} for p in predictions]
    for p in predictions:
        reason=None
        if p['label'] not in ('door','window') or not math.isfinite(p['score']):
            ledger.append({'predictionId':p['id'],'reason':'unsupported-class-or-nonfinite-score','status':'review'});continue
        if any(q['label']!=p['label'] and overlap(p,q)[0]>=.5 and max(p['score'],q['score'])/max(1e-12,min(p['score'],q['score']))<profile['minimumScoreSeparationRatio'] for q in predictions):
            reason='ambiguous-door-window-classification'
        x,y,X,Y=p['bboxXYXY']
        if not np.isfinite([x,y,X,Y]).all() or X<=x or Y<=y:reason='invalid-box'
        if reason:
            ledger.append({'predictionId':p['id'],'reason':reason,'status':'review'});continue
        points=np.asarray(transform_points([[x,y],[X,y],[X,Y],[x,Y]],matrix))*mpp-np.asarray(context['origin'])
        polygon=Polygon(points)
        if not polygon.is_valid or polygon.area<=0:
            ledger.append({'predictionId':p['id'],'reason':'invalid-transformed-box','status':'review'});continue
        rect=np.asarray(polygon.minimum_rotated_rectangle.exterior.coords)[:4];edges=np.roll(rect,-1,axis=0)-rect
        lengths=np.linalg.norm(edges,axis=1)
        if max(lengths)/max(1e-12,min(lengths))<profile['minimumAspect']:
            ledger.append({'predictionId':p['id'],'reason':'uncertain-orientation','status':'review'});continue
        along=edges[int(np.argmax(lengths))]/max(lengths);centre=np.asarray(polygon.centroid.coords[0]);supports=[]
        for wall in house['walls']:
            a,b=np.asarray(wall['start']),np.asarray(wall['end']);L=np.linalg.norm(b-a)
            if L<=0:continue
            u=(b-a)/L;positions=(points-a)@u;lo,hi=float(min(positions)),float(max(positions));width=hi-lo
            margin=wall['thickness']*profile['endpointMarginThickness']
            distance=abs(float(u[0]*(centre-a)[1]-u[1]*(centre-a)[0]))
            if abs(u@along)<math.cos(math.radians(profile['maximumAngleDegrees'])):continue
            if lo<margin or hi>L-margin or width/L>profile['maximumWallFraction']:continue
            if width/wall['thickness']>profile['maximumSpanThicknessRatio'+p['label'].title()]:continue
            if distance>wall['thickness']/2+profile['wallDistanceExtraPx']*mpp:continue
            supports.append({'wall':wall,'distance':distance,'offset':(lo+hi)/2,'width':width})
        supports.sort(key=lambda s:(s['distance'],s['wall']['id']))
        if not supports:reason='no-supported-aligned-in-span-proportionate-aperture'
        elif len(supports)>1 and supports[1]['distance']-supports[0]['distance']<=2*mpp:reason='ambiguous-supporting-walls'
        else:
            s=supports[0]
            for old in house['openings']:
                if old['wallId']!=s['wall']['id']:continue
                intersect=min(old['offset']+old['width']/2,s['offset']+s['width']/2)-max(old['offset']-old['width']/2,s['offset']-s['width']/2)
                if intersect<=0:continue
                if old['id'] in locked:reason='protected-user-approved-opening'
                elif old['type']!=p['label']:reason='conflicts-with-existing-opening-class'
                elif not .67<=s['width']/old['width']<=1.5:reason='unsupported-existing-span-change'
                if reason:break
        if reason:ledger.append({'predictionId':p['id'],'reason':reason,'status':'review'})
        else:
            kept.append(p);ledger.append({'predictionId':p['id'],'status':'geometry-eligible','wallId':supports[0]['wall']['id'],
                'reason':'alignment-span-proportions-support-and-overlap-checks-passed','scoreUncalibrated':p['score']})
    return kept,ledger


def fuse(house,predictions,context,profile,*,source_key,protected_ids=None,rejected_source_ids=(),rejected_regions=()):
    kept,ledger=geometry_filter(house,predictions,context,profile,protected_ids)
    result=previous_fuse(house,kept,original_to_prepared=np.asarray(context['matrix']),metres_per_pixel=context['mpp'],
        origin_m=context['origin'],source_key=source_key,protected_ids=protected_ids,score_cutoff=0.,
        rejected_source_ids=rejected_source_ids,rejected_regions=rejected_regions)
    accepted_ids={r['predictionId'] for r in result['ledger'] if r['status'] in ('added','updated-automatic')}
    result['acceptedPredictions']=[p for p in kept if p['id'] in accepted_ids]
    result['ledger']=ledger+result['ledger'];return result


def minimal_projection(house,predictions,context,*,source_key,protected_ids=None):
    """B/C control: nearest-wall association only, with irreducible schema safeguards.

    No orientation, distance, size, class-evidence or architectural filters. No wall
    is created, no original opening removed and no box/span silently clipped.
    """
    result=copy.deepcopy(house);ledger=[]
    locked={o['id'] for o in house['openings']} if protected_ids is None else set(protected_ids)
    if validate_house(house):return {'house':result,'ledger':[{'status':'baseline-invalid'}]}
    mpp=context['mpp']
    if not mpp or not math.isfinite(mpp) or mpp<=0:return {'house':result,'ledger':[{'status':'scale-unavailable'}]}
    for p in sorted(predictions,key=lambda q:(-q['score'],q['id'])):
        x,y,X,Y=p['bboxXYXY'];points=np.asarray(transform_points([[x,y],[X,y],[X,Y],[x,Y]],context['matrix']))*mpp-np.asarray(context['origin'])
        centre=points.mean(0);supports=[]
        for wall in house['walls']:
            a,b=np.asarray(wall['start']),np.asarray(wall['end']);L=np.linalg.norm(b-a)
            if L<=0:continue
            u=(b-a)/L;t=float((centre-a)@u);positions=(points-a)@u
            distance=np.linalg.norm(centre-(a+np.clip(t,0,L)*u))
            supports.append((distance,wall['id'],float(min(positions)),float(max(positions)),L))
        if not supports:ledger.append({'predictionId':p['id'],'status':'review','reason':'no-wall'});continue
        _,wid,lo,hi,L=min(supports);width=round(hi-lo,3);offset=round((lo+hi)/2,3)
        if lo<0 or hi>L or width<=0:ledger.append({'predictionId':p['id'],'status':'review','reason':'out-of-span-no-clipping'});continue
        overlapping=[o for o in result['openings'] if o['wallId']==wid and min(hi,o['offset']+o['width']/2)>max(lo,o['offset']-o['width']/2)]
        strong=[o for o in overlapping if (min(hi,o['offset']+o['width']/2)-max(lo,o['offset']-o['width']/2))/min(width,o['width'])>=.5]
        if any(o['id'] in locked for o in overlapping) or (overlapping and (len(overlapping)!=1 or len(strong)!=1)):
            ledger.append({'predictionId':p['id'],'status':'review','reason':'existing-opening-preserved'});continue
        old=strong[0] if strong else None
        opening={'id':old['id'] if old else 'control-'+hashlib.sha256((source_key+'#'+p['id']).encode()).hexdigest()[:12],'wallId':wid,'type':p['label'],
            'offset':offset,'width':width,'height':DEFAULT_ASSUMPTIONS['doorHeight' if p['label']=='door' else 'windowHeight'],
            'sillHeight':0. if p['label']=='door' else DEFAULT_ASSUMPTIONS['windowSill']}
        if old:
            index=next(i for i,o in enumerate(result['openings']) if o['id']==old['id'])
            if old['type']==p['label']:opening={**old,'offset':offset,'width':width}
            else:opening={**old,**opening}
            result['openings'][index]=opening
        else:result['openings'].append(opening)
        if validate_house(result):
            if old:result['openings'][index]=old
            else:result['openings'].pop()
            ledger.append({'predictionId':p['id'],'status':'review','reason':'schema-rejection'})
        else:ledger.append({'predictionId':p['id'],'status':'updated-automatic' if old else 'added','openingId':opening['id'],'wallId':wid})
    assert all(result[k]==house[k] for k in house if k!='openings')
    return {'house':result,'ledger':ledger}
