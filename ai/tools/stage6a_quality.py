"""Reference-compatible boundary and annotated-region metrics; no invented footprint."""
from pathlib import Path
import sys,copy
import numpy as np,cv2
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import *
from ghai.realworld.stage5f_quality import reference
from ghai.benchmark.metrics import reconstructed_wall_mask,boundary_metrics,occupancy

if __name__=='__main__':
    cv2.setNumThreads(1);report=read(WORK/'evaluation-report-v1/results.json');rows=[]
    for case in report['rows']:
        outputs={}
        for mode,o in case['outputs'].items():
            if not o.get('house'):continue
            c=o['context'];ex,truth=reference(c['base']);eligible=ex.metadata['classEligible'];raster=(ex.image.width,ex.image.height)
            if 'preparedShape' in c:prepared_shape=c['preparedShape']
            else:
                with np.load(Path(c['base'])/'F1_scaled.replay.npz',allow_pickle=False) as z:prepared_shape=z['gray0'].shape
            inverse=np.diag([c['referenceSize'][0]/c['originalSize'][0],c['referenceSize'][1]/c['originalSize'][1],1.])@np.linalg.inv(c['matrix'])
            def warp(mask):return cv2.warpPerspective(mask.astype(np.uint8),inverse,raster,flags=cv2.INTER_NEAREST,borderValue=0).astype(bool)
            wall=warp(reconstructed_wall_mask(o['house'],c['origin'],c['mpp'],prepared_shape))
            valid=o['reconstructionMetrics']['quality']['valid']
            if not valid:wall[:]=False
            boundary=boundary_metrics(wall,truth['wall']) if all(eligible[k] for k in ('wall','door','window')) else None
            support=None
            if all(eligible.values()):
                h=copy.deepcopy(o['house']);h['openings']=[];pred=reconstructed_wall_mask(h,c['origin'],c['mpp'],prepared_shape)
                room=np.zeros(prepared_shape,np.uint8)
                for r in h['rooms']:cv2.fillPoly(room,[np.rint((np.asarray(r['polygon'])+c['origin'])/c['mpp']).astype(np.int32)],1)
                pred=warp(pred|room.astype(bool))
                if not valid:pred[:]=False
                target=truth['wall']|truth['door']|truth['window']|truth['room'];support=occupancy(pred,target)
            outputs[mode]={'wallBoundary':boundary,'annotatedFloorRegionSupport':support,
                'buildingFootprintAccuracy':None,'roomClosureAccuracy':None,'pythonValid':valid}
        rows.append({'sourceId':case['sourceId'],'outputs':outputs});print('Boundary/support metrics',case['sourceId'],flush=True)
    summary={}
    for mode in 'ABCD':
        b=[r['outputs'][mode]['wallBoundary'] for r in rows if mode in r['outputs'] and r['outputs'][mode]['wallBoundary'] is not None]
        support=[r['outputs'][mode]['annotatedFloorRegionSupport'] for r in rows if mode in r['outputs'] and r['outputs'][mode]['annotatedFloorRegionSupport'] is not None]
        distances=[v['meanDistancePx'] for v in b if v['meanDistancePx'] is not None]
        summary[mode]={'wallBoundaryCases':len(b),'meanBoundaryDistanceReferencePx':float(np.mean(distances)) if distances else None,
            'boundaryDistanceComputedCases':len(distances),'meanBoundaryRecallWithin2Px':float(np.mean([v['recallWithin2Px'] for v in b if v['recallWithin2Px'] is not None])),
            'annotatedRegionCases':len(support),'annotatedFloorRegionSupportIoU':float(np.mean([v['iou'] for v in support if v['iou'] is not None]))}
    dump(WORK/'quality-metrics.json',{'rows':rows,'summary':summary,'productionChanged':False,
        'interpretation':'Boundary error uses the fixed whole-frame <=1024 reference raster. Invalid outputs contribute zero recall/support; distance is undefined for no predicted boundary and its computed-case count is explicit. Region support is union of annotated wall/aperture/room regions, including source outdoor classes. It is a proxy, not an independently surveyed building footprint or room-closure graph.'})
