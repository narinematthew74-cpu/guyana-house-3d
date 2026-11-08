"""Geometry audit without forcing centerlines to meet or weakening validators."""
import math
import copy
from .stage5g_geometry import band
from shapely.geometry import LineString

def repair_adjacent_roundoff(house,*,automatic_opening_ids=(),tolerance=1e-9):
    result=copy.deepcopy(house);allowed=set(automatic_opening_ids);ledger=[]
    for wall in result['walls']:
        openings=sorted((o for o in result['openings'] if o['wallId']==wall['id']),key=lambda o:o['offset'])
        for a,b in zip(openings,openings[1:]):
            end=a['offset']+a['width']/2;start=b['offset']-b['width']/2;overlap=end-start
            if not (0<overlap<=tolerance and a['id'] in allowed and b['id'] in allowed):continue
            before=[copy.deepcopy(a),copy.deepcopy(b)];edge=(end+start)/2;lo=a['offset']-a['width']/2;hi=b['offset']+b['width']/2
            left=edge-tolerance/4;right=edge+tolerance/4
            if left<=lo or right>=hi:continue
            a.update(offset=(lo+left)/2,width=left-lo);b.update(offset=(right+hi)/2,width=hi-right)
            ledger.append({'reason':'adjacent-opening-floating-point-only','maximumOriginalOverlapM':overlap,'before':before,
                'after':[copy.deepcopy(a),copy.deepcopy(b)],'precisionToleranceM':tolerance,'requiresExplicitAutomaticObjectIds':True})
    return {'house':result,'ledger':ledger}

def band_contacts(house):
    walls=house['walls'];bands=[band(w) for w in walls];lines=[LineString([w['start'],w['end']]) for w in walls]
    parent=list(range(len(walls)));contacts=[]
    def root(i):
        while parent[i]!=i:i=parent[i]
        return i
    for i,a in enumerate(bands):
        for j,b in enumerate(bands[:i]):
            distance=a.distance(b)
            if distance>1e-9:continue
            parent[root(i)]=root(j)
            contacts.append({'wallIds':[walls[j]['id'],walls[i]['id']],
                'kind':'centerline-intersection' if lines[i].intersects(lines[j]) else 'finite-thickness-band-contact',
                'bandDistanceMetres':distance,'geometryChanged':False})
    return {'connectedBandComponents':len({root(i) for i in range(len(walls))}),'contacts':contacts,
        'volumeContactsWithoutCenterlineIntersection':sum(c['kind']!='centerline-intersection' for c in contacts),
        'connectivityAccuracy':None,'wallMutationPerformed':False,
        'interpretation':'Physical wall-band contact diagnostic with numerical tolerance only. It does not certify load paths, junction truth, floor assignment or room closure.'}
