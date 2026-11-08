"""Evidence-preserving wall union normalization and bounded precision repair.

Inputs are immutable. Changes target explicit automatic wall IDs only; manual
geometry is protected by default. Gaps and near-parallel axes are never merged.
"""
from __future__ import annotations
import copy,hashlib,math
import numpy as np
from shapely.geometry import LineString,Point
from .stage5g_geometry import cross2,band,iou


def precision_repair(house,tolerance=1e-9,*,automatic_opening_ids=()):
    result=copy.deepcopy(house);ledger=[];walls={w['id']:w for w in result['walls']}
    for o in result['openings']:
        if o['id'] not in automatic_opening_ids:continue
        w=walls.get(o['wallId'])
        if w is None:continue
        length=math.dist(w['start'],w['end']);lo=o['offset']-o['width']/2;hi=o['offset']+o['width']/2
        excess=max(-lo,hi-length,0.)
        if not 0<excess<=tolerance:continue
        before=copy.deepcopy(o);inset=min(tolerance/4,length/100)
        low=max(inset,lo);high=min(length-inset,hi)
        if high<=low:continue
        o.update(offset=(low+high)/2,width=high-low)
        ledger.append({'objectId':o['id'],'reason':'floating-point-span-only','maximumOriginalExcessM':excess,
            'before':before,'after':copy.deepcopy(o),'precisionToleranceM':tolerance,'reviewable':True})
    return {'house':result,'ledger':ledger}


def normalize_walls(house,*,automatic_ids=(),tolerance=1e-9):
    result=copy.deepcopy(house);allowed=set(automatic_ids);walls=result['walls'];groups=[];ledger=[];mapping={w['id']:[w['id']] for w in walls}
    for w in sorted(walls,key=lambda w:w['id']):
        if w['id'] not in allowed:groups.append([w]);continue
        a,b=np.array(w['start']),np.array(w['end']);length=np.linalg.norm(b-a)
        if length<=0:groups.append([w]);continue
        u=(b-a)/length
        match=None
        for group in groups:
            g=group[0]
            if any(v['id'] not in allowed for v in group):continue
            # Preserve material, height, exterior and arbitrary manual properties.
            props=lambda v:{k:x for k,x in v.items() if k not in ('id','start','end','thickness')}
            if props(g)!=props(w):continue
            c,d=np.array(g['start']),np.array(g['end']);v=d-c;l=np.linalg.norm(v)
            if l<=0 or abs(cross2(u,v/l))>tolerance:continue
            if max(abs(cross2(u,c-a)),abs(cross2(u,d-a)))>tolerance:continue
            # Only intervals connected by actual overlap/touch; never bridge gaps.
            wlo,whi=sorted([float(a@u),float(b@u)])
            if any(min(whi,max(np.array(o['start'])@u,np.array(o['end'])@u))-max(wlo,min(np.array(o['start'])@u,np.array(o['end'])@u))>=0 for o in group):match=group;break
        if match is None:groups.append([w])
        else:match.append(w)
    # A later interval can bridge two groups that were disconnected when seen.
    changed=True
    while changed:
        changed=False
        for i,g in enumerate(groups):
            if any(w['id'] not in allowed for w in g):continue
            a=np.array(g[0]['start'],float);u=np.array(g[0]['end'],float)-a;length=np.linalg.norm(u)
            if length<=0:continue
            u/=length
            props=lambda w:{k:v for k,v in w.items() if k not in ('id','start','end','thickness')}
            for j,h in enumerate(groups[:i]):
                if any(w['id'] not in allowed for w in h) or props(h[0])!=props(g[0]):continue
                if any(abs(cross2(u,np.array(w[key])-a))>tolerance for w in h for key in ('start','end')):continue
                if not any(min(max(np.array(p['start'])@u,np.array(p['end'])@u),max(np.array(q['start'])@u,np.array(q['end'])@u))-max(min(np.array(p['start'])@u,np.array(p['end'])@u),min(np.array(q['start'])@u,np.array(q['end'])@u))>=0 for p in g for q in h):continue
                groups[j]+=g;del groups[i];changed=True;break
            if changed:break
    new=[]
    for group in groups:
        if len(group)==1:new+=group;continue
        ref=group[0];a=np.array(ref['start'],float);u=np.array(ref['end'],float)-a;u/=np.linalg.norm(u)
        spans=[(min((np.array(w['start'])-a)@u,(np.array(w['end'])-a)@u),max((np.array(w['start'])-a)@u,(np.array(w['end'])-a)@u),w) for w in group]
        cuts=sorted(set(float(v) for lo,hi,_ in spans for v in (lo,hi)));atoms=[]
        for lo,hi in zip(cuts,cuts[1:]):
            owners=[w for x,y,w in spans if x<=(lo+hi)/2<=y]
            if not owners or hi<=lo:continue
            thick=max(w['thickness'] for w in owners);ids=sorted(w['id'] for w in owners)
            if atoms and abs(atoms[-1]['hi']-lo)<tolerance and atoms[-1]['thickness']==thick:
                atoms[-1]['hi']=hi;atoms[-1]['sourceIds']=sorted(set(atoms[-1]['sourceIds']+ids))
            else:atoms.append({'lo':lo,'hi':hi,'thickness':thick,'sourceIds':ids})
        replacements=[]
        for atom in atoms:
            w=copy.deepcopy(ref);identity='canonical-'+hashlib.sha256(('|'.join(sorted(v['id'] for v in group))+repr(atom)).encode()).hexdigest()[:14]
            w.update(id=identity,start=(a+u*atom['lo']).tolist(),end=(a+u*atom['hi']).tolist(),thickness=atom['thickness'])
            replacements.append(w)
        # Rebind existing apertures only if one interval fully supports their span.
        openings=copy.deepcopy(result['openings']);valid=True
        for opening in openings:
            old=next((w for w in group if w['id']==opening['wallId']),None)
            if old is None:continue
            p=np.array(old['start'],float);axis=np.array(old['end'],float)-p;axis/=np.linalg.norm(axis)
            if axis@u<0 and any(k in opening for k in ('swing','hinge','side','orientation')):
                valid=False;break # Do not guess handedness when reversing the support axis.
            first=p+axis*(opening['offset']-opening['width']/2);last=p+axis*(opening['offset']+opening['width']/2);lo,hi=sorted([float((first-a)@u),float((last-a)@u)])
            supports=[(w,atom) for w,atom in zip(replacements,atoms) if lo>=atom['lo']-tolerance and hi<=atom['hi']+tolerance]
            if len(supports)!=1:valid=False;break
            w,atom=supports[0];opening.update(wallId=w['id'],offset=(lo+hi)/2-atom['lo'])
        if not valid:
            new+=group;ledger.append({'status':'review','reason':'opening-spans-canonical-segments','sourceIds':[w['id'] for w in group]});continue
        from shapely.ops import unary_union
        before=unary_union([band(w) for w in group]);after=unary_union([band(w) for w in replacements])
        if before.symmetric_difference(after).area>max(tolerance,before.area*1e-9):
            new+=group;ledger.append({'status':'review','reason':'wall-union-change-exceeds-numerical-budget','sourceIds':[w['id'] for w in group]});continue
        new+=replacements;result['openings']=openings
        for old in group:mapping[old['id']]=[w['id'] for w,atom in zip(replacements,atoms) if old['id'] in atom['sourceIds']]
        ledger.append({'status':'normalized','sourceIds':[w['id'] for w in group],'newIds':[w['id'] for w in replacements],
            'wallUnionSymmetricDifferenceM2':before.symmetric_difference(after).area,'before':group,'after':replacements,'reviewable':True,'reversible':True})
    result['walls']=new
    changed_ids={new_id for old,ids in mapping.items() if old in allowed for new_id in ids}
    automatic_openings={o['id'] for o in result['openings'] if o['wallId'] in changed_ids}
    fixed=precision_repair(result,tolerance,automatic_opening_ids=automatic_openings)
    return {'house':fixed['house'],'ledger':ledger+fixed['ledger'],'wallIdMap':mapping}


def topology(house):
    """Intersection graph diagnostic without splitting walls or closing gaps."""
    walls=house['walls'];lines=[LineString([w['start'],w['end']]) for w in walls];junctions=[]
    for i,a in enumerate(lines):
        for j,b in enumerate(lines[:i]):
            intersection=a.intersection(b)
            if intersection.geom_type=='Point':junctions.append({'walls':[walls[j]['id'],walls[i]['id']],'point':list(intersection.coords[0])})
    return {'junctions':junctions,'wallMutationPerformed':False,'connectivityAccuracy':None,
        'interpretation':'Exact centerline intersections only; annotation junction truth unavailable. Nonintersecting endpoints remain review proposals, never snapped across unobserved gaps.'}
