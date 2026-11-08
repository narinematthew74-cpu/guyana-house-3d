"""Evidence-gated, review-only HouseModel proposals, with immutable input and stable IDs.

Ink support and distances are heuristic evidence, never calibrated probabilities.
No object is added or deleted. A proposal cannot recover an object lost by segmentation.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points

from ..preparation.reconstruction import quality
from ..to_house import validate_house


POLICY = {'maxEndpointMoveM': .08, 'minInkFraction': .85,
          'connectedToleranceM': .025, 'ambiguityMarginM': .01,
          'maxDirectionChangeDeg': 2., 'openingSearchM': .15}


def canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def _lines(house):
    ids = [o['id'] for k in ('walls', 'openings', 'rooms') for o in house.get(k, [])]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate stable identifiers')
    lines = {}
    for wall in house.get('walls', []):
        points = [wall['start'], wall['end']]
        if any(len(p) != 2 or not all(math.isfinite(v) for v in p) for p in points):
            raise ValueError('Nonfinite or invalid wall coordinates')
        if math.dist(*points) <= 1e-9:
            raise ValueError('Zero-length wall')
        lines[wall['id']] = LineString(points)
    return lines


def diagnostics(house):
    """Relationships requiring review, not structural engineering assessments."""
    lines = _lines(house)
    issues = []
    walls = house.get('walls', [])
    for i, a in enumerate(walls):
        for b in walls[:i]:
            x, y = lines[a['id']], lines[b['id']]
            overlap = x.intersection(y)
            if x.hausdorff_distance(y) <= 1e-6:
                issues.append({'type': 'duplicate-wall', 'objects': [a['id'], b['id']]})
            elif overlap.length > 1e-6:
                issues.append({'type': 'overlapping-walls', 'objects': [a['id'], b['id']]})
            elif x.crosses(y):
                issues.append({'type': 'interior-crossing-review', 'objects': [a['id'], b['id']],
                               'note': 'May be a valid junction; not proof of an invalid building.'})
    for room in house.get('rooms', []):
        p = Polygon(room['polygon'])
        if not p.is_valid or p.area <= 0:
            issues.append({'type': 'invalid-room-boundary', 'objects': [room['id']]})
    q = quality(house)
    for p in q['disconnectedEndpoints']:
        issues.append({'type': 'disconnected-endpoint', 'objects': [p['wall']], 'end': p['end']})
    for p in q['openingSupportErrors']:
        issues.append({'type': 'opening-support', 'objects': [p['id']], 'reason': p['error']})
    if house.get('rooms') and q['roomVertexWallDistanceMeanM'] is not None:
        for room in house['rooms']:
            # A valid polygon can still lack an enclosing wall network. Never fill its gaps.
            network = list(lines.values())
            distances = [min((l.distance(Point(v)) for l in network), default=float('inf'))
                         for v in room['polygon']]
            if any(d > .25 for d in distances):
                issues.append({'type': 'room-wall-boundary-review', 'objects': [room['id']],
                               'maxVertexDistanceM': max(distances)})
    return {'quality': q, 'issues': issues,
            'roomClosureAccuracy': None, 'correctSupportingWallAccuracy': None,
            'interpretation': 'Topology and proximity diagnostics, not ground-truth accuracy.'}


def _ink(a, b, evidence):
    """Sample original-image ink along a proposed displacement, never reference labels."""
    import numpy as np
    if not evidence:
        return None
    g = np.asarray(evidence['gray'])
    mpp, origin = evidence['metresPerPixel'], evidence['originM']
    if g.ndim != 2 or not math.isfinite(mpp) or mpp <= 0:
        raise ValueError('Explicit valid image-to-house transform is required')
    aa, bb = (np.asarray(a) + origin) / mpp, (np.asarray(b) + origin) / mpp
    n = max(5, int(math.dist(aa, bb) * 2) + 1)
    points = np.rint(np.linspace(aa, bb, n)).astype(int)
    if (points < 0).any() or (points[:, 0] >= g.shape[1]).any() or (points[:, 1] >= g.shape[0]).any():
        return None
    return float((g[points[:, 1], points[:, 0]] < 160).mean())


def _anchor(opening, walls):
    w = walls.get(opening['wallId'])
    if not w:
        return None
    length = math.dist(w['start'], w['end'])
    return [w['start'][i] + (w['end'][i] - w['start'][i]) * opening['offset'] / length for i in (0, 1)]


def _updates_for_endpoint(house, wall, end, target):
    moved = copy.deepcopy(wall); moved[end] = target
    line = LineString([moved['start'], moved['end']])
    updates = [{'collection': 'walls', 'id': wall['id'], 'before': wall, 'after': moved}]
    for opening in house.get('openings', []):
        if opening['wallId'] != wall['id']:
            continue
        p = Point(_anchor(opening, {wall['id']: wall}))
        if line.distance(p) > 1e-6:
            return None  # Never move an existing opening off its original world centre.
        changed = {**opening, 'offset': line.project(p)}
        if changed['offset'] - changed['width']/2 < 0 or changed['offset'] + changed['width']/2 > line.length:
            return None
        updates.append({'collection': 'openings', 'id': opening['id'], 'before': opening, 'after': changed})
    return updates


def propose(house, evidence=None, opening_anchors=None, *, scale_status='unknown'):
    """Return pending proposals. Missing scale/evidence prohibits metric endpoint edits.

    opening_anchors maps existing opening IDs to source-detection centres/axes in house
    metres, obtained through exact source bindings. Never use ground truth as evidence.
    Multi-floor inference is deliberately outside this experimental single-floor adapter.
    """
    before = canonical(house); base = diagnostics(house); lines = _lines(house)
    walls = {w['id']: w for w in house.get('walls', [])}
    proposals, withheld = [], []
    if house.get('upperFloors'):
        return {'schema': 'ghx.geometry-proposals/1', 'baseSha256': before, 'proposals': [],
                'diagnostics': base, 'withheld': [{'reason': 'Per-floor transforms required'}],
                'trainingAuthorized': False, 'productionApplied': False}
    # NormalizedPlan uses "known" for supplied mpp; this does not independently
    # verify the physical scale inherited from a dataset or a user's estimate.
    if scale_status not in ('known', 'declared', 'manual', 'estimated'):
        withheld.append({'reason': 'Missing or uncertain scale; no metric corrections proposed'})
    else:
        for wall in sorted(walls.values(), key=lambda w: w['id']):
            for end in ('start', 'end'):
                p, other = wall[end], wall['end' if end == 'start' else 'start']
                if any(wid != wall['id'] and line.distance(Point(p)) <= POLICY['connectedToleranceM']
                       for wid, line in lines.items()):
                    continue
                candidates = []
                for wid, line in lines.items():
                    if wid == wall['id']:
                        continue
                    target = list(nearest_points(Point(p), line)[1].coords[0])
                    distance = math.dist(p, target)
                    reach = min(POLICY['maxEndpointMoveM'], wall.get('thickness', .15)/2)
                    if not POLICY['connectedToleranceM'] < distance <= reach:
                        continue
                    # Extend along the existing direction; do not regularize arbitrary plans.
                    v, delta = [p[i]-other[i] for i in (0, 1)], [target[i]-p[i] for i in (0, 1)]
                    cosine = sum(v[i]*delta[i] for i in (0, 1)) / (math.dist(p, other)*distance)
                    if cosine < math.cos(math.radians(POLICY['maxDirectionChangeDeg'])):
                        continue
                    if any(o['wallId'] == wall['id'] and math.dist(_anchor(o, walls), p) < o['width']/2+.1
                           for o in house.get('openings', [])):
                        continue  # Never bridge a recognized opening.
                    candidates.append((distance, wid, target))
                candidates.sort()
                if not candidates:
                    continue
                if len(candidates)>1 and candidates[1][0]-candidates[0][0] < POLICY['ambiguityMarginM']:
                    withheld.append({'wall': wall['id'], 'end': end, 'reason': 'Ambiguous nearby supports'}); continue
                distance, wid, target = candidates[0]
                ink = _ink(p, target, evidence)
                if ink is None or ink < POLICY['minInkFraction']:
                    withheld.append({'wall': wall['id'], 'end': end, 'reason': 'Insufficient original-image ink evidence'}); continue
                updates = _updates_for_endpoint(house, wall, end, target)
                if updates:
                    proposals.append({'type': 'extend-existing-endpoint', 'objects': [wall['id'], wid],
                                      'updates': updates, 'evidence': {'inkFraction': ink, 'moveM': distance,
                                      'kind': 'heuristic-original-image', 'calibratedProbability': None}})
                    break  # At most one proposal per wall avoids conflicting endpoint edits.
        touched = {u['id'] for p in proposals for u in p['updates']}
        for oid, anchor in sorted((opening_anchors or {}).items()):
            opening = next((o for o in house.get('openings', []) if o['id'] == oid), None)
            if not opening or oid in touched:
                continue
            centre, axis = anchor['centreM'], anchor['axis']
            norm = math.hypot(*axis)
            if not norm or not all(math.isfinite(n) for n in [*centre, *axis]):
                raise ValueError('Invalid source opening anchor')
            candidates = []
            for wid, line in lines.items():
                wall = walls[wid]; direction = [wall['end'][i]-wall['start'][i] for i in (0, 1)]
                alignment = abs(sum(direction[i]*axis[i] for i in (0, 1)))/(line.length*norm)
                distance, offset = line.distance(Point(centre)), line.project(Point(centre))
                if (alignment >= .98 and distance <= POLICY['openingSearchM']
                    and offset-opening['width']/2 >= 0 and offset+opening['width']/2 <= line.length):
                    candidates.append((distance, wid, offset))
            candidates.sort()
            current = lines.get(opening['wallId'])
            current_distance = current.distance(Point(centre)) if current is not None else float('inf')
            if not candidates or (current is not None and current_distance <= .025):
                continue  # Keep already supported relationships.
            if len(candidates)>1 and candidates[1][0]-candidates[0][0] < POLICY['ambiguityMarginM']:
                withheld.append({'opening': oid, 'reason': 'Ambiguous source-anchor association'}); continue
            distance, wid, offset = candidates[0]
            if wid in touched or distance + .025 >= current_distance:
                continue
            changed = {**opening, 'wallId': wid, 'offset': offset}
            proposals.append({'type': 'associate-existing-opening', 'objects': [oid, wid],
                              'updates': [{'collection': 'openings', 'id': oid, 'before': opening, 'after': changed}],
                              'evidence': {'kind': 'source-detection-anchor', 'distanceM': distance,
                                           'sourceObjectId': anchor['sourceObjectId'], 'calibratedProbability': None}})
    for p in proposals:
        p['id'] = 'proposal-'+canonical(p)[:16]; p['status'] = 'pending-review'
    evidence_hash = None
    if evidence:
        import numpy as np
        evidence_hash = canonical({'imageBytesSha256': hashlib.sha256(np.asarray(evidence['gray']).tobytes()).hexdigest(),
                                   'originM': evidence['originM'], 'metresPerPixel': evidence['metresPerPixel']})
    assert before == canonical(house)
    return copy.deepcopy({'schema': 'ghx.geometry-proposals/1', 'baseSha256': before, 'policy': POLICY,
            'evidenceSha256': evidence_hash, 'scaleStatus': scale_status,
            'proposals': proposals, 'withheld': withheld, 'diagnostics': base,
            'trainingAuthorized': False, 'productionApplied': False,
            'confidenceNote': 'Ink fractions and proximity are heuristic evidence, not model confidence.'})


def preview(house, bundle, selected_ids, *, reviewer, timestamp):
    """Pure explicit-selection preview; never writes a project or approves training data."""
    if not reviewer or not timestamp:
        raise ValueError('Review identity and timestamp are required')
    if canonical(house) != bundle['baseSha256']:
        raise ValueError('Stale proposal; original geometry changed')
    selected_ids = list(selected_ids)
    lookup = {p['id']: p for p in bundle['proposals']}
    if len(set(selected_ids)) != len(selected_ids) or set(selected_ids)-lookup.keys():
        raise ValueError('Unknown or duplicate proposal selection')
    result = copy.deepcopy(house); touched = set()
    for pid in selected_ids:
        p = lookup[pid]
        unsigned = {k:v for k,v in p.items() if k not in ('id','status')}
        if pid != 'proposal-'+canonical(unsigned)[:16]:
            raise ValueError('Proposal digest changed')
        for update in p['updates']:
            key = (update['collection'], update['id'])
            if update['collection'] not in ('walls', 'openings') or key in touched:
                raise ValueError('Unsupported or conflicting proposal edits')
            target = next(o for o in result[update['collection']] if o['id']==update['id'])
            if target != update['before'] or update['after']['id'] != target['id']:
                raise ValueError('Changed object precondition or stable identifier')
            touched.add(key); target.clear(); target.update(copy.deepcopy(update['after']))
    # Empty selection remains an exact no-op even for an originally invalid house.
    if selected_ids:
        if validate_house(result):
            raise ValueError('Proposed geometry fails HouseModel validation')
        old, new = diagnostics(house), diagnostics(result)
        types = ('duplicate-wall','overlapping-walls','interior-crossing-review','invalid-room-boundary')
        for kind in types:
            if sum(i['type']==kind for i in new['issues']) > sum(i['type']==kind for i in old['issues']):
                raise ValueError('Proposal introduces a structural diagnostic regression')
        a, b = old['quality'], new['quality']
        if b['endpointConnectivityFraction'] < a['endpointConnectivityFraction'] or len(b['openingSupportErrors'])>len(a['openingSupportErrors']):
            raise ValueError('Proposal worsens existing relationships')
    return result, {'baseSha256': bundle['baseSha256'], 'previewSha256': canonical(result),
                    'selectedProposalIds': selected_ids, 'reviewer': reviewer, 'timestamp': timestamp,
                    'status': 'preview-only', 'trainingAuthorized': False, 'productionApplied': False}
