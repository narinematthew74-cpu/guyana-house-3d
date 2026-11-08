"""Experimental hybrid interfaces, never imported by serving or desktop code.

Coordinates use source-image pixels throughout. Proposed detections remain evidence;
only a separately approved adapter may change an editable SheetAnnotation.
"""
from __future__ import annotations
import math
import numpy as np
from shapely.geometry import Polygon, box
from .evaluate import transform_points


def tiles(width, height, side=1024, overlap=256):
    if min(width, height, side) <= 0 or not 0 <= overlap < side:
        raise ValueError('Invalid tile geometry')
    def starts(size):
        if size <= side:
            return [0]
        return sorted(set([*range(0, size-side+1, side-overlap), size-side]))
    return [{'id': f'tile-{x}-{y}', 'bounds': [x, y, min(width,x+side), min(height,y+side)],
             'tileToOriginal': [[1,0,x],[0,1,y],[0,0,1]], 'sourceSize': [width,height]}
            for y in starts(height) for x in starts(width)]


def assign_complete_object(polygon, windows):
    """No truncation of target boxes at seams. Oversize/partial objects need review."""
    candidates = []
    left, top, right, bottom = polygon.bounds
    for tile in windows:
        x0, y0, x1, y1 = tile['bounds']
        if x0 <= left and y0 <= top and x1 >= right and y1 >= bottom:
            margin = min(left-x0, top-y0, x1-right, y1-bottom)
            candidates.append((-margin, tile['id']))
    return min(candidates)[1] if candidates else None


def observation_to_original(observation, tile_to_original, source_size):
    if observation['label'] not in ('door', 'window', 'stair', 'column'):
        raise ValueError('Unsupported experimental observation class')
    matrix = np.asarray(tile_to_original, float)
    if matrix.shape != (3,3) or not np.isfinite(matrix).all() or abs(np.linalg.det(matrix)) < 1e-12:
        raise ValueError('Unresolved coordinate transform')
    points = transform_points(observation['polygon'], matrix)
    if not np.isfinite(points).all():
        raise ValueError('Nonfinite observation')
    polygon = Polygon(points)
    if not polygon.is_valid or polygon.area <= 0 or not box(0,0,*source_size).covers(polygon):
        raise ValueError('Invalid/out-of-frame observation; no repair or clipping')
    score = observation.get('score')
    if score is not None and (not math.isfinite(score) or not 0 <= score <= 1):
        raise ValueError('Invalid model score')
    return {**observation, 'polygon': points, 'score': score, 'scoreCalibrated': False,
            'frame': 'original-image-pixels', 'sourceIds': list(observation['sourceIds']),
            'productionReady': False}


def supporting_walls(observation, walls, tolerance_px=3.):
    """Conservative association proposals; ties/orientation need human review.

    No synthetic wall, suppression of another object, or editing of input geometry.
    """
    if tolerance_px < 0 or not math.isfinite(tolerance_px):
        raise ValueError('Invalid distance tolerance')
    poly = Polygon(observation['polygon'])
    if not poly.is_valid or poly.area <= 0:
        raise ValueError('Invalid observation geometry')
    candidates = []
    for wall in walls:
        band = Polygon(wall['polygon'])
        if not band.is_valid or band.area <= 0:
            continue
        distance = poly.distance(band)
        if distance <= tolerance_px:
            candidates.append({'wallId': wall['id'], 'distancePx': distance})
    candidates.sort(key=lambda c: (c['distancePx'], c['wallId']))
    return {'observationId': observation['id'], 'candidates': candidates,
            'status': 'unsupported' if not candidates else 'ambiguous' if len(candidates)>1 else 'needs-orientation-review',
            'automaticMutationAllowed': False, 'confidence': None}
