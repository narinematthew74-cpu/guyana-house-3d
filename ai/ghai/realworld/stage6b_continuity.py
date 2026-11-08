"""Reversible source-supported endpoint refinement, protecting apertures and manual walls."""
import copy,math
import numpy as np
from shapely.geometry import Polygon,LineString
from shapely.ops import unary_union
from .stage5g_geometry import band,native,proposal_geometry,cross2
from .stage6a_geometry import normalize_walls
from ..to_house import validate_house

def opening_geometry(house):
    walls={w['id']:w for w in house['walls']};result={}
    for o in house['openings']:
        w=walls[o['wallId']];a=np.array(w['start'],float);u=np.array(w['end'],float)-a;u/=np.linalg.norm(u)
        result[o['id']]={'centre':(a+u*o['offset']).tolist(),'axis':u.tolist(),'width':o['width'],
            'properties':{k:v for k,v in o.items() if k not in ('wallId','offset')}}
    return result

def openings_preserved(before,after,tolerance=1e-8):
    a,b=opening_geometry(before),opening_geometry(after)
    if a.keys()!=b.keys():return False
    return all(a[k]['properties']==b[k]['properties'] and np.linalg.norm(np.array(a[k]['centre'])-b[k]['centre'])<=tolerance
        and abs(abs(np.dot(a[k]['axis'],b[k]['axis']))-1)<=tolerance for k in a)

def support(start,end,thickness,context,gray,probs,apertures,profile,policy):
    """Sample the proposed added strip, with no ground-truth inputs."""
    p,q=native([start,end],context);length=float(np.linalg.norm(q-p));t=thickness/context['mpp']
    if length<1e-9:return {'passed':True,'reason':'no-change','lengthSourcePixels':length}
    axis=(q-p)/length;normal=np.array([-axis[1],axis[0]])
    polygon=Polygon([p+normal*t/2,q+normal*t/2,q-normal*t/2,p-normal*t/2])
    if any(polygon.intersection(a).area>1e-8 for a in apertures):return {'passed':False,'reason':'opening-or-uncertain-proposal-intersection'}
    stations=max(2,int(math.ceil(length))+1);across=max(3,int(math.ceil(t))+1)
    points=p+np.linspace(0,1,stations)[:,None,None]*(q-p)+np.linspace(-.5,.5,across)[None,:,None]*t*normal
    xy=np.rint(points).astype(int);h,w=gray.shape
    if np.any(xy[...,0]<0) or np.any(xy[...,0]>=w) or np.any(xy[...,1]<0) or np.any(xy[...,1]>=h):return {'passed':False,'reason':'outside-original-image'}
    pv=probs[xy[...,1],xy[...,0]];ink=gray[xy[...,1],xy[...,0]]<policy['darkPixelThreshold']
    wall=pv[...,1].mean(1);dark=ink.mean(1);opening=pv[...,[2,3]].sum(-1).mean(1)
    supported=(wall>=profile['minimumWallProbability'])&(dark>=profile['minimumDarkFraction'])&(opening<=policy['maximumOpeningProbability'])
    passed=float(supported.mean())>=policy['minimumSupportedLongitudinalFraction']
    return {'passed':passed,'reason':'source-supported-strip' if passed else 'insufficient-source-wall-evidence',
        'lengthSourcePixels':length,'meanWallProbabilityUncalibrated':float(wall.mean()),'meanDarkFraction':float(dark.mean()),
        'maximumStationOpeningProbabilityUncalibrated':float(opening.max()),'supportedLongitudinalFraction':float(supported.mean())}

def refine(house,context,gray,probs,proposals,profile,policy,*,automatic_ids=()):
    original=copy.deepcopy(house);result=copy.deepcopy(house);allowed=set(automatic_ids);ledger=[]
    if profile['maximumExtensionThickness']<=0 or not allowed:return {'house':result,'ledger':ledger,'openingsPreserved':True,'roomPolygonsPreserved':True,'changed':False}
    if not np.allclose(context['matrix'],np.eye(3),rtol=0,atol=1e-12):raise ValueError('Refinement requires original-source coordinate frame')
    if probs.shape!=(*gray.shape,5):raise ValueError('Whole-source evidence dimensions differ')
    apertures=[proposal_geometry(p) for p in proposals]
    from .stage5g_geometry import projected
    apertures += [p for _,_,p in projected(house,context)]
    walls={w['id']:w for w in result['walls']};candidates=[];tol=policy['collinearToleranceMetres']
    def offer(w,point,kind,other):
        if w['id'] not in allowed:return
        a,b=np.array(w['start'],float),np.array(w['end'],float);u=b-a;length=np.linalg.norm(u)
        if length<=0:return
        u/=length;position=float((point-a)@u);distance=-position if position<0 else position-length if position>length else 0
        limit=min(w['thickness']*profile['maximumExtensionThickness'],policy['maximumExtensionSourcePixels']*context['mpp'])
        if distance<=tol or distance>limit:return
        endpoint='start' if position<0 else 'end'
        candidates.append((distance,w['id'],endpoint,point.tolist(),kind,other))
    source=sorted(original['walls'],key=lambda w:w['id'])
    for i,w in enumerate(source):
        a,b=np.array(w['start'],float),np.array(w['end'],float);u=b-a;lu=np.linalg.norm(u)
        if lu<=0:continue
        u/=lu
        for v in source[:i]:
            c,d=np.array(v['start'],float),np.array(v['end'],float);axis=d-c;lv=np.linalg.norm(axis)
            if lv<=0:continue
            axis/=lv;den=cross2(u,axis)
            if abs(den)<tol:
                if abs(cross2(u,c-a))>tol or abs(cross2(u,d-a))>tol:continue # never merge a displaced parallel axis
                props=lambda z:{k:x for k,x in z.items() if k not in ('id','start','end')}
                if props(w)!=props(v):continue
                for point in (c,d):offer(w,point,'collinear-source-supported-gap',v['id'])
                for point in (a,b):offer(v,point,'collinear-source-supported-gap',w['id'])
                continue
            if abs(den)<math.sin(math.radians(policy['minimumCrossingAngleDegrees'])):continue
            point=a+u*(cross2(c-a,axis)/den)
            # Support must already lie on the other finite segment. No speculative two-wall extension.
            t=float((point-c)@axis)
            if -tol<=t<=lv+tol:offer(w,point,'endpoint-to-existing-junction',v['id'])
            t=float((point-a)@u)
            if -tol<=t<=lu+tol:offer(v,point,'endpoint-to-existing-junction',w['id'])
    before_union=unary_union([band(w) for w in original['walls']]);used=set();total_added=0.
    for distance,key,endpoint,point,kind,other in sorted(candidates):
        if (key,endpoint) in used:continue
        wall=walls[key];start=wall[endpoint]
        evidence=support(start,point,wall['thickness'],context,gray,probs,apertures,profile,policy)
        entry={'wallId':key,'endpoint':endpoint,'supportingWallId':other,'kind':kind,'beforePoint':copy.deepcopy(start),'proposedPoint':point,'evidence':evidence,'status':'review','reversible':True}
        if not evidence['passed']:ledger.append(entry);continue
        added=distance*wall['thickness']
        if total_added+added>before_union.area*policy['maximumWallVolumeGrowthFraction']:
            entry['reason']='whole-drawing-evidence-growth-budget';ledger.append(entry);continue
        before=copy.deepcopy(wall);wall[endpoint]=point
        if endpoint=='start':
            for opening in result['openings']:
                if opening['wallId']==key:opening['offset']+=distance
        total_added+=added;used.add((key,endpoint));entry.update(status='applied',before=before,after=copy.deepcopy(wall));ledger.append(entry)
    canonical=normalize_walls(result,automatic_ids=allowed);result=canonical['house'];ledger+=canonical['ledger']
    preserve=openings_preserved(original,result);rooms=result['rooms']==original['rooms'];errors=validate_house(result)
    after_union=unary_union([band(w) for w in result['walls']]);removed=before_union.difference(after_union).area
    if not preserve or not rooms or errors or removed>max(1e-9,before_union.area*1e-9):
        ledger.append({'status':'rolled-back','reason':'preservation-or-validation-gate','errors':errors,'openingsPreserved':preserve,'roomsPreserved':rooms,'removedWallArea':removed})
        result=original;preserve=True;rooms=True
        canonical['wallIdMap']={w['id']:[w['id']] for w in original['walls']}
    return {'house':result,'ledger':ledger,'openingsPreserved':preserve,'roomPolygonsPreserved':rooms,
        'changed':result!=original,'wallIdMap':canonical['wallIdMap'],'proposedAddedWallAreaM2':total_added,
        'note':'Only explicit automatic walls may change; source-supported extensions are proposals with reversible history, not calibrated architectural certainty.'}
