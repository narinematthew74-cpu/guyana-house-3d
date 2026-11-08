"""Separate cached neural pixels, extracted 2D polygons and reconstructed walls."""
from pathlib import Path
import sys
import cv2,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5f_quality import reference
from ghai.benchmark.metrics import occupancy

if __name__=='__main__':
    cv2.setNumThreads(1);rows=[]
    final={r['sourceId']:r['outputs']['production']['quality']['wallOccupancyIoU'] for r in read(WORK/'evaluation-v2/results.json')['rows']}
    for r in read(WORK/'prepared-v3/evaluation.json')['rows']:
        base=Path(r['context']['base']);inspection=read(base/'inspection.json');ex,truth=reference(str(base));counts=inspection['pixel']['wall']
        if counts is None:continue
        prediction=read(base/'prediction.json');masks={label:np.zeros(truth['wall'].shape,np.uint8) for label in ('wall','door','window')}
        for o in prediction['objects']:
            label=o['label']
            if label not in masks:continue
            g=o['geometry'];points=g['points']
            if g['type']=='box':
                (x,y),(X,Y)=points;points=[[x,y],[X,y],[X,Y],[x,Y]]
            cv2.fillPoly(masks[label],[np.rint(points).astype(np.int32)],1)
        walls=masks['wall'].astype(bool);cut=walls&~(masks['door'].astype(bool)|masks['window'].astype(bool))
        total=counts['tp']+counts['fp']+counts['fn']
        rows.append({'sourceId':r['sourceId'],'cachedFloat32NeuralWallIoU':counts['tp']/total if total else None,
            'extractedWallPolygonsIoU':occupancy(walls,truth['wall'])['iou'],
            'extractedWallPolygonsMinusExtractedOpeningsIoU':occupancy(cut,truth['wall'])['iou'],
            'finalReconstructedWallOccupancyIoU':final[r['sourceId']],
            'sourceFrame':'Same whole-frame reference raster <=1024 pixels on longest side; source walls minus source openings',
            'neuralPixelCounts':counts})
    keys=['cachedFloat32NeuralWallIoU','extractedWallPolygonsIoU','extractedWallPolygonsMinusExtractedOpeningsIoU','finalReconstructedWallOccupancyIoU']
    dump(WORK/'structural-stages.json',{'rows':rows,'summary':{key:float(np.mean([r[key] for r in rows if r[key] is not None])) for key in keys},
        'drawings':len(rows),'neuralCalls':0,'productionChanged':False,
        'interpretation':'Archived float32 neural counts are exact prior observations, not float16 replay. Extraction and reconstruction are later representations, not isolated causal interventions; differences cannot be attributed to a single operation without further experiments.'})
    print('Cached neural/extraction/reconstruction wall fidelity compared on',len(rows),'drawings')
