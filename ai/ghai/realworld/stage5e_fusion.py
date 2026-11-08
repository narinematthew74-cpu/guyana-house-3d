"""Conservative experimental opening fusion into the existing editable HouseModel.

All existing openings are protected by default. Benchmark callers can explicitly
identify automatic outputs as replaceable; saved user projects are never read here.
"""
from __future__ import annotations
import copy
import hashlib
import math
import numpy as np
from shapely.geometry import Polygon,box,mapping

from .evaluate import transform_points
from ..to_house import validate_house,DEFAULT_ASSUMPTIONS


def fuse(house,predictions,*,original_to_prepared,metres_per_pixel,origin_m,source_key,
         protected_ids=None,score_cutoff=.1,rejected_source_ids=(),rejected_regions=()):
    result=copy.deepcopy(house);ledger=[]
    locked={o['id'] for o in house['openings']} if protected_ids is None else set(protected_ids)
    original_ids={o['id'] for o in house['openings']}
    if validate_house(house):
        return {'house':result,'ledger':[{'status':'baseline-invalid','reason':'Review original geometry before fusion'}]}
    if metres_per_pixel is None or not math.isfinite(metres_per_pixel) or metres_per_pixel<=0:
        return {'house':result,'ledger':[{'status':'scale-unavailable','reason':'No coordinate-to-house scale; geometry left unchanged'}]}
    matrix=np.asarray(original_to_prepared,float)
    if matrix.shape!=(3,3) or not np.isfinite(matrix).all() or abs(np.linalg.det(matrix))<1e-12:
        return {'house':result,'ledger':[{'status':'frame-unavailable','reason':'Unresolved source coordinate frame; geometry left unchanged'}]}
    tombstones=set(rejected_source_ids)
    for prediction in sorted(predictions,key=lambda p:(-p['score'],p['id'])):
        if prediction['score']<score_cutoff:continue
        item={'predictionId':prediction['id'],'label':prediction['label'],
              'scoreUncalibrated':prediction['score'] if math.isfinite(prediction['score']) else None}
        if prediction['label'] not in ('door','window') or not math.isfinite(prediction['score']):
            ledger.append({**item,'status':'review','reason':'Unsupported class or nonfinite score'});continue
        x,y,X,Y=prediction['bboxXYXY']
        if not np.isfinite([x,y,X,Y]).all() or X<=x or Y<=y:
            ledger.append({**item,'status':'review','reason':'Invalid prediction box'});continue
        source_polygon=box(x,y,X,Y)
        blocked=prediction['id'] in tombstones
        for region in rejected_regions:
            rejected=Polygon(region)
            if rejected.is_valid and rejected.area>0 and source_polygon.intersection(rejected).area/max(1e-12,min(source_polygon.area,rejected.area))>=.5:
                blocked=True
        if blocked:
            ledger.append({**item,'status':'review','reason':'Rejected/deleted source correction retained; prediction not reintroduced'});continue
        points=np.asarray(transform_points([[x,y],[X,y],[X,Y],[x,Y]],original_to_prepared))*metres_per_pixel-np.asarray(origin_m)
        polygon=Polygon(points)
        if not polygon.is_valid or polygon.area<=0:
            ledger.append({**item,'status':'review','reason':'Invalid transformed prediction'});continue
        rect=np.asarray(polygon.minimum_rotated_rectangle.exterior.coords)[:4];edges=np.roll(rect,-1,axis=0)-rect
        lengths=np.linalg.norm(edges,axis=1);along=edges[int(np.argmax(lengths))]/max(lengths.max(),1e-12)
        if lengths.max()/max(lengths.min(),1e-12)<1.4:
            ledger.append({**item,'status':'review','reason':'Opening orientation ambiguous (near-square box)'});continue
        centre=np.asarray(polygon.centroid.coords[0]);supports=[]
        for wall in house['walls']:
            a,b=np.asarray(wall['start']),np.asarray(wall['end']);L=float(np.linalg.norm(b-a))
            if L<=0:continue
            unit=(b-a)/L
            if abs(float(unit@along))<math.cos(math.radians(30)):continue
            positions=(points-a)@unit;lo,hi=float(positions.min()),float(positions.max())
            delta=centre-a;distance=abs(float(unit[0]*delta[1]-unit[1]*delta[0]))
            tolerance=wall['thickness']/2+2*metres_per_pixel
            if lo<0 or hi>L or distance>tolerance:continue
            supports.append({'wallId':wall['id'],'offset':(lo+hi)/2,'width':hi-lo,'distance':distance})
        supports.sort(key=lambda s:(s['distance'],s['wallId']))
        if not supports:
            ledger.append({**item,'status':'review','reason':'No valid existing supporting wall; no wall invented'});continue
        if len(supports)>1 and supports[1]['distance']-supports[0]['distance']<=2*metres_per_pixel:
            ledger.append({**item,'status':'review','reason':'Multiple ambiguous supporting walls','wallCandidates':[s['wallId'] for s in supports]});continue
        support=supports[0];offset=round(support['offset'],3);width=round(support['width'],3)
        if width<=0:
            ledger.append({**item,'status':'review','reason':'Unsupported sub-resolution opening width'});continue
        overlapping=[]
        for old in result['openings']:
            if old['wallId']!=support['wallId']:continue
            overlap=max(0,min(offset+width/2,old['offset']+old['width']/2)-max(offset-width/2,old['offset']-old['width']/2))
            if overlap>0:overlapping.append((overlap/max(1e-12,min(width,old['width'])),old))
        strong=[old for fraction,old in overlapping if fraction>=.5]
        if any(old['id'] in locked for _,old in overlapping):
            ledger.append({**item,'status':'review','reason':'Protected existing correction/opening retained'});continue
        if overlapping and (len(strong)!=1 or len(overlapping)!=1):
            ledger.append({**item,'status':'review','reason':'Overlapping predictions require review; no silent trimming'});continue
        old=strong[0] if strong else None
        identity=old['id'] if old else 'exp-'+prediction['label']+'-'+hashlib.sha256((source_key+'#'+prediction['id']).encode()).hexdigest()[:12]
        proposed=copy.deepcopy(old) if old else {'id':identity,'wallId':support['wallId']}
        previous_type=proposed.get('type')
        proposed.update(type=prediction['label'],offset=offset,width=width)
        if old is None or previous_type!=prediction['label']:
            proposed['height']=DEFAULT_ASSUMPTIONS['doorHeight' if prediction['label']=='door' else 'windowHeight']
            proposed['sillHeight']=0. if prediction['label']=='door' else DEFAULT_ASSUMPTIONS['windowSill']
        if old:
            index=next(i for i,o in enumerate(result['openings']) if o['id']==old['id']);result['openings'][index]=proposed
        else:result['openings'].append(proposed)
        errors=validate_house(result)
        if errors:
            if old:result['openings'][index]=old
            else:result['openings'].pop()
            ledger.append({**item,'status':'review','reason':'Candidate placement rejected by existing HouseModel validation','errors':errors});continue
        ledger.append({**item,'status':'updated-automatic' if old else 'added','openingId':identity,'wallId':support['wallId'],
            'supportDistanceM':support['distance'],'heightAndSillAreAssumptions':old is None or previous_type!=prediction['label']})
    # Objects not explicitly matched/replaced are always retained, including manual properties.
    assert original_ids<={o['id'] for o in result['openings']}
    for key in house:
        if key!='openings':assert result[key]==house[key]
    assert all(next(o for o in result['openings'] if o['id']==key)==next(o for o in house['openings'] if o['id']==key) for key in locked)
    return {'house':result,'ledger':ledger}


def projected_openings(house,original_to_prepared,mpp,origin_m):
    """Actual 3D wall-aperture bands back into original pixels for reference scoring."""
    walls={w['id']:w for w in house['walls']};result=[]
    for opening in house['openings']:
        if opening['type'] not in ('door','window'):continue
        wall=walls[opening['wallId']];a,b=np.asarray(wall['start']),np.asarray(wall['end']);length=np.linalg.norm(b-a)
        unit=(b-a)/length;normal=np.asarray([-unit[1],unit[0]])*wall['thickness']/2
        first=a+unit*(opening['offset']-opening['width']/2);last=a+unit*(opening['offset']+opening['width']/2)
        points=(np.asarray([first+normal,last+normal,last-normal,first-normal])+np.asarray(origin_m))/mpp
        polygon=Polygon(transform_points(points,np.linalg.inv(original_to_prepared)))
        result.append((opening['type'],opening['id'],polygon))
    return result
