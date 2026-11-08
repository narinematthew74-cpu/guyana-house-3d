"""Whole-source blending of immutable float32 tile outputs; no new model or crop."""
import time
from pathlib import Path
import numpy as np
from .stage6a_coverage import edge_weights
from ..nn.infer import probs_from_small

def blend(cache,coverage,mode,guard=None):
    if mode not in ('sine','uniform','centre-owner'):raise ValueError('Unknown blend')
    width,height=coverage['sourceSize'];out=np.zeros((height,width,5),np.float32);weight=np.zeros((height,width),np.float32)
    counts=np.zeros((height,width),np.uint16);first=np.zeros((height,width),np.uint8);different=np.zeros((height,width),bool);started=time.perf_counter()
    with np.load(Path(cache),allow_pickle=False) as archive:
        assert len(archive.files)==len(coverage['transforms'])
        for i,transform in enumerate(coverage['transforms']):
            if guard:guard()
            x,y,X,Y=transform['bounds'];small=archive[f'tile{i}'];assert small.dtype==np.float32 and np.isfinite(small).all()
            p=probs_from_small(small,Y-y,X-x);label=p.argmax(-1).astype(np.uint8);seen=counts[y:Y,x:X]>0
            different[y:Y,x:X]|=seen&(first[y:Y,x:X]!=label);first[y:Y,x:X][~seen]=label[~seen]
            w=np.ones((Y-y,X-x),np.float32) if mode=='uniform' else edge_weights(Y-y,X-x)
            if mode=='centre-owner':
                choose=w>weight[y:Y,x:X];out[y:Y,x:X][choose]=p[choose];weight[y:Y,x:X][choose]=w[choose]
            else:out[y:Y,x:X]+=p*w[...,None];weight[y:Y,x:X]+=w
            counts[y:Y,x:X]+=1
    if np.any(counts==0) or np.any(weight<=0):raise AssertionError('Uncovered source pixels')
    if mode!='centre-owner':out/=weight[...,None]
    out/=np.maximum(1e-12,out.sum(-1,keepdims=True))
    overlap=counts>1
    return out,{'mode':mode,'seconds':time.perf_counter()-started,'sourcePixels':width*height,'coveredPixels':int(np.count_nonzero(counts)),
        'minimumObservations':int(counts.min()),'maximumObservations':int(counts.max()),'overlapPixels':int(overlap.sum()),
        'overlapLabelDisagreementPixels':int((different&overlap).sum()),'overlapLabelDisagreementFraction':float(different[overlap].mean()) if overlap.any() else 0.,
        'transforms':coverage['transforms'],'sourceSize':[width,height],'cropped':False,'modelCalls':0,
        'note':'Tile disagreement is an inference-time diagnostic, not calibrated uncertainty or error accuracy.'}
