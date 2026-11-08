"""Measure cached production field-of-view losses; no new preprocessing or NN run."""
from pathlib import Path
import sys,json
from collections import Counter
import numpy as np
from shapely.geometry import Polygon,box
from shapely.ops import unary_union
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.evaluate import transform_points
from ghai.realworld.stage5g_visibility import cached_view

if __name__=='__main__':
    out=fresh(WORK/'visibility-v2');rows=[]
    for r in read(WORK/'prepared-v3/evaluation.json')['rows']:
        c=r['context'];ex=read(Path(c['base'])/'ground-truth.json');sx=c['originalSize'][0]/c['referenceSize'][0];sy=c['originalSize'][1]/c['referenceSize'][1]
        with np.load(Path(c['base'])/'F1_scaled.replay.npz',allow_pickle=False) as z:
            meta=json.loads(str(z['meta']));height,width=z['gray0'].shape;crop_shape=z['model_input'].shape
            frame=cached_view(meta,crop_shape,z['gray'].shape,z['p_small'].shape);fit=frame['nativePreparedToNetworkScale']
        sheet=box(0,0,width,height);crop=box(*frame['crop']);metrics={};res=[]
        for label in ('wall','door','window','room'):
            if not ex['metadata']['classEligible'][label]:metrics[label]=None;continue
            parts=[];invalid=0;missed=0;partial=0
            for obj in ex['objects']:
                if obj['cls']!=label:continue
                geom=obj['geometry'];points=np.asarray(geom['points'])*[sx,sy];holes=[transform_points(np.asarray(h)*[sx,sy],c['matrix']) for h in geom.get('holes',[])]
                p=Polygon(transform_points(points,c['matrix']),holes)
                if not p.is_valid or p.area<=0:invalid+=1;continue
                retained=p.intersection(crop).area/p.area;missed+=retained<.05;partial+=retained<.99
                parts.append(p)
                if label in ('door','window'):
                    rect=np.asarray(p.minimum_rotated_rectangle.exterior.coords)[:4];lengths=np.linalg.norm(np.roll(rect,-1,axis=0)-rect,axis=1)
                    res.append({'class':label,'sourceObjectId':obj['id'],'shortSideAtProductionInputPx':float(min(lengths)*fit),
                        'longSideAtProductionInputPx':float(max(lengths)*fit),'retainedAreaFraction':retained})
            union=unary_union(parts)
            metrics[label]={'validSourceParts':len(parts),'invalidSourceParts':invalid,'partsAtLeast95PercentExcluded':missed,'partsPartlyExcludedOver1Percent':partial,
                'areaExcludedBeforeGray0Fraction':1-union.intersection(sheet).area/union.area if union.area else None,
                'areaExcludedFromModelCropFraction':1-union.intersection(crop).area/union.area if union.area else None}
        rows.append({'sourceId':r['sourceId'],'crop':list(crop.bounds),'productionInputFitScale':fit,'classes':metrics,'openingResolution':res})
    summary={}
    for label in ('wall','door','window','room'):
        values=[r['classes'][label] for r in rows if r['classes'][label] is not None]
        summary[label]={'drawings':len(values),'drawingsWithPartlyExcludedAnnotation':sum(v['partsPartlyExcludedOver1Percent']>0 for v in values),
            'validSourceParts':sum(v['validSourceParts'] for v in values),'partsAtLeast95PercentExcluded':sum(v['partsAtLeast95PercentExcluded'] for v in values),
            'partsPartlyExcludedOver1Percent':sum(v['partsPartlyExcludedOver1Percent'] for v in values),
            'meanAreaExcludedFromModelCropFraction':float(np.mean([v['areaExcludedFromModelCropFraction'] for v in values if v['areaExcludedFromModelCropFraction'] is not None]))}
    dump(out/'results.json',{'rows':rows,'summary':summary,'neuralInferenceCalls':0,'productionChanged':False,
        'interpretation':'Field-of-view coverage from cached production crop, not attribution of every segmentation error. Counts are annotation polygon parts, not door/window native grouped instances. Physical scale unavailable.'})
