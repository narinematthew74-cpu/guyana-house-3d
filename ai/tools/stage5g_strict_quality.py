"""Keep strict UI acceptance separate from Python-schema reconstruction scores."""
from pathlib import Path
import sys
import numpy as np
from shapely.geometry import shape
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5g_selection import aggregate
from ghai.benchmark.metrics import match_instances

if __name__=='__main__':
    rows=read(WORK/'evaluation-v2/results.json')['rows'];front={r['sourceId']:r for r in read(WORK/'frontend-geometry.json')['rows']}
    inputs={r['sourceId']:r for r in read(WORK/'prepared-v3/evaluation.json')['rows']};summary={}
    for mode in rows[0]['outputs']:
        scores=[];wall=[];room=[]
        for r in rows:
            o=r['outputs'][mode];valid=front[r['sourceId']]['outputs'][mode]['correctionValidatorPassed']
            scores.append(o['scores'] if valid else {label:match_instances([],[(v['id'],shape(v['geometry'])) for v in objects])
                for label,objects in inputs[r['sourceId']]['truth'].items() if objects is not None})
            for key,values in [('wallOccupancyIoU',wall),('roomOccupancyIoU',room)]:
                if o['quality'][key] is not None:values.append(o['quality'][key] if valid else 0.)
        summary[mode]={'perClass':aggregate(scores),'wallOccupancyIoU':float(np.mean(wall)),'wallCases':len(wall),
            'roomOccupancyIoU':float(np.mean(room)),'roomCases':len(room),
            **read(WORK/'frontend-geometry.json')['summary'][mode]}
    dump(WORK/'strict-editing-quality.json',{'summary':summary,
        'interpretation':'Conservative editing-admissible scoring: failed existing frontend correction validation contributes zero matches and zero occupancy IoU, with every eligible ground-truth denominator retained. Separate from pre-validation polygon fidelity and from actual human reconstruction quality.','productionChanged':False})
