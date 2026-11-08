"""Structural diagnostics; reference-dependent accuracy is null without explicit ground truth."""
import hashlib
import json
import math


def quality(house, footprint_truth=None, tolerance=.025):
    from shapely.geometry import LineString, Point, Polygon
    from shapely.ops import polygonize, unary_union
    from ..to_house import validate_house
    walls=house.get('walls',[]);by_id={w['id']:w for w in walls}
    lines=[LineString([w['start'],w['end']]) for w in walls]
    disconnected=[]
    for i,w in enumerate(walls):
        for end in ('start','end'):
            if not any(j!=i and line.distance(Point(w[end]))<=tolerance for j,line in enumerate(lines)):
                disconnected.append({'wall':w['id'],'end':end})
    opening_errors=[]
    for opening in house.get('openings',[]):
        wall=by_id.get(opening['wallId'])
        if wall is None:
            opening_errors.append({'id':opening['id'],'error':'orphan'});continue
        length=math.dist(wall['start'],wall['end'])
        if opening['offset']-opening['width']/2 < -1e-6 or opening['offset']+opening['width']/2>length+1e-6:
            opening_errors.append({'id':opening['id'],'error':'extends beyond support'})
    boundary_distances=[];invalid_rooms=[]
    network=unary_union(lines) if lines else None
    for room in house.get('rooms',[]):
        p=Polygon(room['polygon'])
        if not p.is_valid or p.area<=0:invalid_rooms.append(room['id'])
        if network:
            boundary_distances.extend(network.distance(Point(v)) for v in room['polygon'])
    # Polygonization supplies an enclosure diagnostic, not inferred architectural truth.
    enclosures=list(polygonize(network)) if network else []
    footprint=None
    if footprint_truth is not None:
        truth=Polygon(footprint_truth['points'],footprint_truth.get('holes',[]))
        if not truth.is_valid or truth.area<=0:raise ValueError('Invalid footprint ground truth')
        predicted=unary_union(enclosures)
        union=predicted.union(truth).area
        footprint=predicted.intersection(truth).area/union if union else None
    errors=validate_house(house)
    canonical=json.dumps(house,sort_keys=True,separators=(',',':'),allow_nan=False)
    return {'valid':not errors,'validationErrors':errors,'disconnectedEndpoints':disconnected,
        'endpointConnectivityFraction':1-len(disconnected)/(2*len(walls)) if walls else None,
        'closedWallEnclosures':len(enclosures),'invalidRoomIds':invalid_rooms,
        'roomVertexWallDistanceMeanM':sum(boundary_distances)/len(boundary_distances) if boundary_distances else None,
        'openingSupportErrors':opening_errors,'structuralDiagnosticsPassed':not (opening_errors or invalid_rooms or disconnected),'footprintIoU':footprint,
        'footprintBasis':'explicit independent footprint' if footprint_truth else 'ground truth unavailable',
        'geometrySha256':hashlib.sha256(canonical.encode()).hexdigest(),
        'interpretation':'Endpoint/room checks are diagnostics, not recognition accuracy or structural approval.'}


def correction_effort(review):
    inactive=set(review.get('correction',{}).get('inactive',[]))
    events=[e for e in review.get('examples',[]) if e['exampleId'] not in inactive]
    return {'activeEvents':len(events),'distinctObjects':len({(e.get('sourceHash'),e['objectId']) for e in events}),
        'byType':{t:sum(e.get('correctionType')==t for e in events) for t in sorted({e.get('correctionType','unknown') for e in events})},
        'measuredHumanSeconds':None,'independentlyReviewedUserStudy':False,
        'interpretation':'Audit counts only; undo groups and reclassification are not inferred human labor.'}
