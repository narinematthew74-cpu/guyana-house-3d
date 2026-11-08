"""Isolated original YOLOX-Nano adapter, native image tiles and auditable NMS."""
from pathlib import Path
import sys
import time

import numpy as np
from PIL import Image

from .stage5e_data import WORK, read, sha
from .stage5d_contracts import tiles


def build(pretrained=True):
    import torch
    from torch import nn
    setup=read(WORK/'setup.json')
    root=WORK/'vendor';sys.path.insert(0,str(root))
    from ghai_yolox.yolox import YOLOX
    from ghai_yolox.yolo_pafpn import YOLOPAFPN
    from ghai_yolox.yolo_head import YOLOXHead
    model=YOLOX(YOLOPAFPN(.33,.25,in_channels=[256,512,1024],depthwise=True),
                YOLOXHead(2,.25,in_channels=[256,512,1024],depthwise=True))
    for module in model.modules():
        if isinstance(module,nn.BatchNorm2d):module.eps=1e-3;module.momentum=.03
    model.head.initialize_biases(.01)
    info={'architecture':'official YOLOX-Nano depth=.33 width=.25 depthwise, classes=2',
          'parameters':sum(p.numel() for p in model.parameters()),'sourceCommit':setup['sourceCommit']}
    if pretrained:
        weights=WORK/'assets/yolox_nano.pth'
        assert sha(weights)==setup['weights']['sha256']
        ck=torch.load(weights,map_location='cpu',weights_only=True)
        state=ck['model'];own=model.state_dict()
        loaded={k:v for k,v in state.items() if k in own and v.shape==own[k].shape}
        missing=set(own)-set(loaded)
        expected={f'head.cls_preds.{i}.{suffix}' for i in range(3) for suffix in ('weight','bias')}
        if missing!=expected:raise ValueError('Unexpected Nano checkpoint/state mapping: '+str(missing))
        model.load_state_dict(loaded,strict=False)
        info.update(pretrainedSha256=sha(weights),transferredTensors=len(loaded),freshClassPredictorTensors=sorted(missing))
    return model,info


def train_mode(model):
    from torch import nn
    model.train()
    model.backbone.eval()
    for module in model.modules():
        if isinstance(module,nn.BatchNorm2d):module.eval()


def prepare(image,bounds,side=1024):
    """Whole frame or tile -> BGR 0..255, top-left padding, exact rounded axes."""
    import cv2
    x0,y0,x1,y1=bounds
    crop=np.asarray(image)[y0:y1,x0:x1]
    if crop.ndim!=3 or crop.shape[2]!=3 or min(crop.shape[:2])<=0:raise ValueError('Invalid RGB image/tile')
    h,w=crop.shape[:2];ratio=min(1.,side/w,side/h)
    W,H=round(w*ratio),round(h*ratio)
    bgr=np.ascontiguousarray(crop[:,:,::-1])
    if (W,H)!=(w,h):bgr=cv2.resize(bgr,(W,H),interpolation=cv2.INTER_AREA)
    canvas=np.full((side,side,3),114,np.uint8);canvas[:H,:W]=bgr
    return canvas.transpose(2,0,1).astype(np.float32),{'bounds':list(bounds),'scaleX':W/w,'scaleY':H/h,
        'resizedSize':[W,H],'inputSide':side,'tileToOriginal':[[w/W,0,x0],[0,h/H,y0],[0,0,1]],
        'nativeResolutionPreserved':ratio==1.}


def targets(objects,transform):
    rows=[];x0,y0,_,_=transform['bounds'];sx,sy=transform['scaleX'],transform['scaleY']
    for obj in objects:
        x,y,w,h=obj['bboxXYWH']
        rows.append([{'door':0,'window':1}[obj['label']],(x+w/2-x0)*sx,(y+h/2-y0)*sy,w*sx,h*sy])
    return np.asarray(rows,np.float32).reshape(-1,5)


def nms(detections,threshold=.5,maximum=300):
    """Classwise NMS in original pixels; stable ties retain source provenance."""
    result=[]
    for label in ('door','window'):
        pool=sorted((d for d in detections if d['label']==label),key=lambda d:(-d['score'],d['id']))
        while pool and len([r for r in result if r['label']==label])<maximum:
            best=pool.pop(0);result.append(best)
            if not pool:break
            a=np.asarray(best['bboxXYXY']);b=np.asarray([p['bboxXYXY'] for p in pool])
            intersect=np.maximum(0,np.minimum(a[2:],b[:,2:])-np.maximum(a[:2],b[:,:2])).prod(1)
            area=(a[2:]-a[:2]).prod();areas=(b[:,2:]-b[:,:2]).prod(1)
            iou=intersect/np.maximum(1e-12,area+areas-intersect)
            pool=[p for p,overlap in zip(pool,iou) if overlap<=threshold]
    return sorted(result,key=lambda d:(-d['score'],d['id']))[:maximum]


def decode(output,transform,size,tile_id,minimum=.0001):
    a=np.asarray(output);labels=a[:,5:].argmax(1);scores=a[:,4]*a[np.arange(len(a)),labels+5]
    valid=np.flatnonzero(np.isfinite(a).all(1)&(scores>=minimum))
    valid=valid[np.argsort(-scores[valid],kind='stable')[:1000]]
    x0,y0,_,_=transform['bounds'];sx,sy=transform['scaleX'],transform['scaleY'];W,H=transform['resizedSize']
    detections=[]
    for i in valid:
        cx,cy,w,h=a[i,:4]
        if not (0<=cx<W and 0<=cy<H and w>0 and h>0):continue
        raw=[float((cx-w/2)/sx+x0),float((cy-h/2)/sy+y0),float((cx+w/2)/sx+x0),float((cy+h/2)/sy+y0)]
        bounded=[max(0.,raw[0]),max(0.,raw[1]),min(float(size[0]),raw[2]),min(float(size[1]),raw[3])]
        if bounded[2]<=bounded[0] or bounded[3]<=bounded[1]:continue
        detections.append({'id':tile_id+':'+str(i),'label':('door','window')[labels[i]],'bboxXYXY':bounded,
            'unclippedBox':raw,'score':float(scores[i]),'scoreCalibrated':False,'tileId':tile_id})
    return detections


def infer(model,record,mode='tiled',side=1024):
    import torch
    start=time.perf_counter();phases={};model.eval()
    tick=time.perf_counter()
    with Image.open(record['image']['file']) as source:image=source.convert('RGB')
    phases['imageDecode']=time.perf_counter()-tick
    windows=tiles(image.width,image.height,side,256) if mode=='tiled' else [{'id':'whole-frame','bounds':[0,0,image.width,image.height]}]
    phases.update(imagePreparation=0.,neuralInference=0.,predictionDecode=0.)
    found=[];transforms=[]
    for tile in windows:
        tick=time.perf_counter();array,transform=prepare(image,tile['bounds'],side)
        tensor=torch.from_numpy(array)[None];phases['imagePreparation']+=time.perf_counter()-tick
        tick=time.perf_counter()
        with torch.no_grad():pred=model(tensor)[0].cpu().numpy()
        phases['neuralInference']+=time.perf_counter()-tick
        tick=time.perf_counter();found.extend(decode(pred,transform,image.size,tile['id']));transforms.append(transform)
        phases['predictionDecode']+=time.perf_counter()-tick
    tick=time.perf_counter();merged=nms(found);phases['predictionMerge']=time.perf_counter()-tick
    return {'predictions':merged,'rawPredictionsBeforeMerge':len(found),'tileCount':len(windows),'transforms':transforms,
            'phases':phases,'seconds':time.perf_counter()-start,'mode':mode,'fullFootprintCovered':True}
