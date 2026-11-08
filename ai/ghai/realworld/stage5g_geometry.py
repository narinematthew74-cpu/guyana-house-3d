"""Diagnostic-only source geometry adapter and deterministic opening placement.

No model imports or application hooks. Source polygons remain authoritative;
rectangular wall bands are accepted only after measuring source agreement.
"""
from __future__ import annotations
import copy, hashlib, math
import numpy as np
from shapely.geometry import Polygon, box, shape, mapping
from .evaluate import transform_points
from .stage5e_fusion import projected_openings
from ..to_house import validate_house, DEFAULT_ASSUMPTIONS


def cross2(a,b):
    return a[0]*b[1]-a[1]*b[0]


def world(points, context):
    return np.asarray(transform_points(points, context['matrix']))*context['mpp']-np.asarray(context['origin'])


def native(points, context):
    return np.asarray(transform_points((np.asarray(points)+np.asarray(context['origin']))/context['mpp'], np.linalg.inv(context['matrix'])))


def band(wall):
    a,b=np.asarray(wall['start']),np.asarray(wall['end']);u=(b-a)/np.linalg.norm(b-a)
    n=np.array([-u[1],u[0]])*wall['thickness']/2
    return Polygon([a+n,b+n,b-n,a-n])


def iou(a,b):
    union=a.union(b).area
    return a.intersection(b).area/union if union else 0.


def source_walls(example,context,policy):
    walls=[];ledger=[];max_roundtrip=0.
    for obj in example['objects']:
        if obj['cls']!='wall':continue
        key=obj['attributes']['sourceGroupKey'];g=obj['geometry'];points=np.asarray(g['points'],float)
        if np.allclose(points[0],points[-1],rtol=0,atol=1e-10):points=points[:-1]
        transformed=world(points,context)
        max_roundtrip=max(max_roundtrip,float(np.max(np.abs(native(transformed,context)-points))))
        source=Polygon(points,g.get('holes',[]));p=Polygon(transformed)
        item={'sourceId':obj['id'],'sourceGroupKey':key,'sourceGeometry':mapping(source),'sourceAreaPx':source.area}
        reason=None
        if g.get('holes') or not p.is_valid or p.area<=0:reason='holes-or-invalid-polygon'
        elif len(points)!=4:reason='non-quadrilateral-no-skeleton-invented'
        elif abs(p.convex_hull.area-p.area)>1e-6*p.area:reason='nonconvex-polygon'
        if reason:ledger.append({**item,'verified':False,'reason':reason});continue
        edges=np.roll(transformed,-1,axis=0)-transformed;lengths=np.linalg.norm(edges,axis=1)
        long=int(np.argmax(lengths));other=(long+2)%4
        u=edges[long]/lengths[long];v=edges[other]/lengths[other]
        if abs(cross2(u,v))>policy['wallFaceParallelSineTolerance']:
            ledger.append({**item,'verified':False,'reason':'nonparallel-long-faces'});continue
        a=(transformed[long]+transformed[(other+1)%4])/2
        b=(transformed[(long+1)%4]+transformed[other])/2
        length=np.linalg.norm(b-a);axis=(b-a)/max(length,1e-12)
        thickness=float((abs(cross2(axis,edges[(long+1)%4]))+abs(cross2(axis,edges[(long+3)%4])))/2)
        wall={'id':'gt-'+obj['id'],'start':a.tolist(),'end':b.tolist(),'thickness':thickness,
              'exterior':obj['attributes'].get('wallRole')=='exterior'}
        agreement=iou(p,band(wall)) if thickness>0 and length>0 else 0.
        reason='ambiguous-wall-axis' if length/max(thickness,1e-12)<policy['wallAxisMinimumAspect'] else 'band-below-source-IoU' if agreement<policy['wallBandMinimumIoU'] else None
        item.update(verified=reason is None,reason=reason,bandIoU=agreement,wallId=wall['id'],wall=wall)
        ledger.append(item)
        if reason is None:walls.append(wall)
    return {'walls':walls,'ledger':ledger,'maximumCoordinateRoundtripErrorPx':max_roundtrip}


def parent_walls(opening_id, wall_ledger):
    key=opening_id.split('#')[-1]
    candidates=[w for w in wall_ledger if key.startswith(w['sourceGroupKey']+'.')]
    if not candidates:return []
    longest=max(len(w['sourceGroupKey']) for w in candidates)
    return [w for w in candidates if len(w['sourceGroupKey'])==longest]


def proposals_from_truth(truth):
    return [{'id':o['id'],'label':label,'geometry':o['geometry'],'bboxXYXY':list(shape(o['geometry']).bounds),
             'score':None,'referenceInput':True} for label,objects in truth.items() if objects is not None for o in objects]


def proposal_geometry(proposal):
    return shape(proposal['geometry']) if 'geometry' in proposal else box(*proposal['bboxXYXY'])


def supports(proposal,walls,context):
    """All finite wall projections, including failed constraints for diagnostics."""
    p=proposal_geometry(proposal)
    if p.geom_type!='Polygon' or not p.is_valid or p.area<=0:return []
    points=world(np.asarray(p.exterior.coords)[:-1],context);p=Polygon(points)
    rect=np.asarray(p.minimum_rotated_rectangle.exterior.coords)[:4];edges=np.roll(rect,-1,axis=0)-rect
    lengths=np.linalg.norm(edges,axis=1);aspect=float(max(lengths)/max(1e-12,min(lengths)))
    axis=edges[int(np.argmax(lengths))]/max(lengths);centre=np.asarray(p.centroid.coords[0]);result=[]
    for wall in walls:
        a,b=np.asarray(wall['start']),np.asarray(wall['end']);length=float(np.linalg.norm(b-a))
        if length<=0:continue
        u=(b-a)/length;t=float((centre-a)@u);positions=(points-a)@u;lo,hi=float(min(positions)),float(max(positions))
        distance=abs(float(cross2(u,centre-a)));finite=float(np.linalg.norm(centre-(a+np.clip(t,0,length)*u)))
        angle=math.degrees(math.acos(float(np.clip(abs(u@axis),0,1))))
        result.append({'wallId':wall['id'],'offset':(lo+hi)/2,'width':hi-lo,'length':length,'thickness':wall['thickness'],
            'distanceM':distance,'finiteDistanceM':finite,'distancePx':distance/context['mpp'],
            'finiteDistancePx':finite/context['mpp'],'angleDegrees':angle,'aspect':aspect,'lo':lo,'hi':hi,
            'wallStart':wall['start'],'wallEnd':wall['end']})
    return sorted(result,key=lambda s:(s['finiteDistanceM'],s['angleDegrees'],s['wallId']))


def hard_failures(s,label,profile,mpp):
    result=[]
    if s['aspect']<profile['minimumAspect']:result.append('uncertain-orientation')
    if s['angleDegrees']>profile['maximumAngleDegrees']:result.append('orientation-mismatch')
    margin=s['thickness']*profile['endpointMarginThickness']
    if s['lo']<margin or s['hi']>s['length']-margin:result.append('endpoint-or-span')
    if s['width']/s['length']>profile['maximumWallFraction']:result.append('wall-fraction')
    if s['width']/s['thickness']>profile['maximumSpanThicknessRatio'+label.title()]:result.append('span-thickness-ratio')
    if s['distanceM']>s['thickness']/2+profile['wallDistanceExtraPx']*mpp:result.append('distance')
    return result


def features(proposal,s,mpp):
    # Bounded heuristic evidence, explicitly NOT model probabilities. Finite-grid
    # weights/operating threshold must be selected on official validation only.
    confidence=float(proposal['score']) if proposal.get('score') is not None else 0.
    alignment=abs(math.cos(math.radians(s['angleDegrees'])))**2
    proximity=1/(1+s['finiteDistanceM']/max(s['thickness']/2+mpp,1e-12))
    dimension=min(1.,s['aspect']/2)*min(1.,s['length']/max(s['width'],1e-12))
    span=max(0.,min(s['hi'],s['length'])-max(s['lo'],0))/max(s['width'],1e-12)
    return [confidence,alignment*proximity,dimension,span]


def place(house,predictions,context,profile,*,mode='hard',weights=None,threshold=0.,
          wall_ledger=(),source_key='',protected_ids=None,rejected_source_ids=(),support_cache=None):
    """No walls changed, no aperture clipping, protected corrections immutable.

    mode parent is a source-hierarchy association oracle, never an inference mode.
    Review-only mode deliberately leaves structure byte-for-byte unchanged.
    """
    result=copy.deepcopy(house);ledger=[];locked={o['id'] for o in house['openings']} if protected_ids is None else set(protected_ids)
    if mode=='review':return {'house':result,'ledger':[{'predictionId':p['id'],'status':'review','reason':'human-review-no-automatic-structure-change'} for p in predictions]}
    if validate_house(house):return {'house':result,'ledger':[{'predictionId':p['id'],'status':'review','reason':'invalid-input-house'} for p in predictions]}
    ranked=[]
    for p in predictions:
        item={'predictionId':p['id'],'label':p['label'],'scoreUncalibrated':p.get('score')}
        if p['id'] in rejected_source_ids:
            ledger.append({**item,'status':'review','reason':'deleted-correction-protected'});continue
        all_supports=support_cache[p['id']] if support_cache is not None else supports(p,house['walls'],context)
        if not all_supports:ledger.append({**item,'status':'review','reason':'no-valid-support'});continue
        if mode=='hard':
            candidates=[s for s in all_supports if not hard_failures(s,p['label'],profile,context['mpp'])]
            if len(candidates)>1 and candidates[1]['distanceM']-candidates[0]['distanceM']<=2*context['mpp']:
                ledger.append({**item,'status':'review','reason':'ambiguous-support'});continue
            priority=p.get('score') or 0.
        elif mode=='parent':
            parents=parent_walls(p['id'],wall_ledger)
            candidates=[s for s in all_supports if len(parents)==1 and parents[0].get('verified') and s['wallId']==parents[0]['wallId']]
            priority=0.
        else:
            candidates=[]
            for s in all_supports:
                evidence=features(p,s,context['mpp']);value=float(np.dot(evidence,weights))
                candidates.append({**s,'heuristicScore':value,'features':evidence})
            candidates.sort(key=lambda s:(-s['heuristicScore'],s['finiteDistanceM'],s['wallId']))
            priority=candidates[0]['heuristicScore']
            if priority<threshold:
                ledger.append({**item,'status':'review','reason':'below-validation-soft-threshold','heuristicScore':priority});continue
        if not candidates:ledger.append({**item,'status':'review','reason':'no-support-passes-'+mode});continue
        s=candidates[0]
        if s['lo']<-1e-9 or s['hi']>s['length']+1e-9 or s['width']<=0:
            ledger.append({**item,'status':'review','reason':'out-of-span-no-clipping','support':s});continue
        ranked.append((priority,p,item,s))
    # Rank changes only admission order for competing candidates; no structural edits.
    ranked.sort(key=lambda x:(-x[0],x[1]['id']))
    for priority,p,item,s in ranked:
        overlap=[o for o in result['openings'] if o['wallId']==s['wallId'] and
            min(s['hi'],o['offset']+o['width']/2)-max(s['lo'],o['offset']-o['width']/2)>1e-9]
        if overlap:
            ledger.append({**item,'status':'review','reason':'protected-correction' if any(o['id'] in locked for o in overlap) else 'overlapping-candidate','support':s});continue
        identity='diag-'+hashlib.sha256((source_key+'#'+p['id']).encode()).hexdigest()[:14]
        opening={'id':identity,'wallId':s['wallId'],'offset':s['offset'],'width':s['width'],'type':p['label'],
            'height':DEFAULT_ASSUMPTIONS['doorHeight' if p['label']=='door' else 'windowHeight'],
            'sillHeight':0. if p['label']=='door' else DEFAULT_ASSUMPTIONS['windowSill']}
        result['openings'].append(opening)
        problems=validate_house(result)
        if problems:
            result['openings'].pop();ledger.append({**item,'status':'review','reason':'schema-validation','problems':problems});continue
        ledger.append({**item,'status':'placed','openingId':identity,'wallId':s['wallId'],'support':s,
            'heuristicScore':priority if mode not in ('hard','parent') else None,'heightAndSillAreAssumptions':True})
    assert all(result[k]==house[k] for k in house if k!='openings')
    assert all(o in result['openings'] for o in house['openings'])
    return {'house':result,'ledger':ledger}


def projected(house,context):
    return projected_openings(house,np.asarray(context['matrix']),context['mpp'],context['origin'])
