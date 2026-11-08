"""Full-source experimental inference; no production entry point or model changes."""
from __future__ import annotations
import time
import numpy as np
from .stage5d_contracts import tiles
from ..nn.infer import probs_from_small


def windows(width,height,config,input_size):
    records=tiles(width,height,config['side'],config['overlap']) if config['side'] else tiles(width,height,max(width,height),0)
    for r in records:
        x,y,X,Y=r['bounds'];w,h=X-x,Y-y;s=max(w,h);ox,oy=(s-w)//2,(s-h)//2;f=input_size/s
        r.update(squareSize=s,paddingLeftTop=[ox,oy],networkSize=input_size,
            sourceToTile=[[1,0,-x],[0,1,-y],[0,0,1]],
            tileToNetwork=[[f,0,(ox+.5)*f-.5],[0,f,(oy+.5)*f-.5],[0,0,1]],
            transformConvention='Pixel centres: network=(tile+padding+0.5)*scale-0.5; reverse uses exact square padding and existing probability resampling.',
            sourcePreserved=True)
    return records


def edge_weights(height,width):
    y=np.maximum(.05,np.sin(np.pi*(np.arange(height)+.5)/height))
    x=np.maximum(.05,np.sin(np.pi*(np.arange(width)+.5)/width))
    return (y[:,None]*x[None,:]).astype(np.float32)


def infer_coverage(gray,predict_small,config,input_size,policy,guard=None):
    if gray.ndim!=2 or gray.dtype!=np.uint8:raise ValueError('Original decoded uint8 grayscale required')
    height,width=gray.shape
    if height*width>policy['maximumSourcePixels']:raise ValueError('Source exceeds explicit pixel resource bound; no crop or silent resolution reduction')
    records=windows(width,height,config,input_size)
    if len(records)>policy['maximumTiles']:raise ValueError('Source exceeds explicit tile budget; no partial processing')
    summed=np.zeros((height,width,5),np.float32);weight=np.zeros((height,width),np.float32)
    coverage=np.zeros((height,width),np.uint16);phases={'neuralSeconds':0.,'resamplingAndBlendSeconds':0.}
    started=time.perf_counter()
    for r in records:
        if guard:guard()
        x,y,X,Y=r['bounds'];crop=gray[y:Y,x:X]
        tick=time.perf_counter();small=predict_small(crop);phases['neuralSeconds']+=time.perf_counter()-tick
        if small.shape!=(input_size,input_size,5) or not np.isfinite(small).all():raise ValueError('Unexpected unchanged-model output')
        tick=time.perf_counter();probabilities=probs_from_small(small,*crop.shape)
        w=edge_weights(*crop.shape);summed[y:Y,x:X]+=probabilities*w[...,None];weight[y:Y,x:X]+=w;coverage[y:Y,x:X]+=1
        phases['resamplingAndBlendSeconds']+=time.perf_counter()-tick
    if np.any(coverage==0) or np.any(weight<=0):raise AssertionError('Uncovered source pixel; do not return partial inference')
    summed/=weight[...,None];summed/=np.maximum(1e-12,summed.sum(-1,keepdims=True))
    return {'probabilities':summed,'coverage':coverage,'transforms':records,'phases':phases,
        'seconds':time.perf_counter()-started,'sourceSize':[width,height],
        'sourcePixels':width*height,'coveredPixels':int(np.count_nonzero(coverage)),
        'minimumObservations':int(coverage.min()),'maximumObservations':int(coverage.max()),
        'originalToWorking':[[1,0,0],[0,1,0],[0,0,1]],'scaleChange':1.,'sourceCrop':None,
        'coordinateFrame':'original-source-image-pixels','modelWeightsChanged':False}
