"""Reference-compatible reconstruction scores; unknown source association stays null."""
from functools import lru_cache
from pathlib import Path
import numpy as np
from .stage5f import read
from .evaluate import truth_rasters
from ..datasets.example import TrainingExample
from ..benchmark.metrics import reconstructed_wall_mask,occupancy,match_instances
from ..preparation.reconstruction import quality
from .stage5e_fusion import projected_openings
from shapely.geometry import shape


@lru_cache(maxsize=100)
def reference(base):
    ex=TrainingExample.model_validate(read(Path(base)/'ground-truth.json'))
    truth,_=truth_rasters(ex)
    return ex,truth


def reconstruction(house,context,truth_objects):
    import cv2
    ex,truth=reference(context['base']);eligible=ex.metadata['classEligible']
    if 'preparedShape' in context:prepared_shape=context['preparedShape']
    else:
        with np.load(Path(context['base'])/'F1_scaled.replay.npz',allow_pickle=False) as replay:prepared_shape=replay['gray0'].shape
    inverse=np.diag([context['referenceSize'][0]/context['originalSize'][0],context['referenceSize'][1]/context['originalSize'][1],1.])@np.linalg.inv(np.asarray(context['matrix']))
    wall=reconstructed_wall_mask(house,context['origin'],context['mpp'],prepared_shape)
    walls=cv2.warpPerspective(wall.astype(np.uint8),inverse,tuple(context['referenceSize']),flags=cv2.INTER_NEAREST,borderValue=0).astype(bool)
    room=np.zeros(prepared_shape,np.uint8)
    for r in house['rooms']:
        points=(np.asarray(r['polygon'])+np.asarray(context['origin']))/context['mpp']
        cv2.fillPoly(room,[np.rint(points).astype(np.int32)],1)
    rooms=cv2.warpPerspective(room,inverse,tuple(context['referenceSize']),flags=cv2.INTER_NEAREST,borderValue=0).astype(bool)
    diagnostics=quality(house)
    if not diagnostics['valid']:walls[:]=False;rooms[:]=False
    opening=projected_openings(house,np.asarray(context['matrix']),context['mpp'],context['origin']) if diagnostics['valid'] else []
    scores={}
    for label in ('door','window'):
        if truth_objects[label] is not None:
            scores[label]=match_instances([(key,p) for c,key,p in opening if c==label],[(o['id'],shape(o['geometry'])) for o in truth_objects[label]])
    return {'wallOccupancyIoU':occupancy(walls,truth['wall'])['iou'] if all(eligible[c] for c in ('wall','door','window')) else None,
        'roomOccupancyIoU':occupancy(rooms,truth['room'])['iou'] if all(eligible.values()) else None,
        'projectedOpeningScores':scores,'quality':diagnostics,'wallAssociationAccuracy':None,
        'wallAssociationReason':'No independent correspondence from predicted HouseModel wall IDs to source architectural wall IDs',
        'completeHouseAccuracy':None,'physicalDimensionAccuracy':None}
