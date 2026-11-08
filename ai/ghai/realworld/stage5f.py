"""Stage 5F read-only model access, scoped evidence and native detector replay.

No training or production integration API is provided here.
"""
from pathlib import Path
import gzip
import json
import time
import numpy as np
from PIL import Image
from .stage5e_data import ROOT,WORK as PREVIOUS,read,dump,sha
from .stage5e_detector import build,prepare,decode,nms
from .stage5d_contracts import tiles

WORK=ROOT/'.verification/stage5f'
NOW='2026-10-25T00:00:00Z'


def protected():
    for name,digest in read(WORK/'initial-state.json')['protected'].items():
        if sha(ROOT/name)!=digest:raise ValueError('Immutable Stage5F input changed: '+name)


def fresh(path):
    path=Path(path).resolve()
    if not path.is_relative_to(WORK.resolve()) or path==WORK.resolve():raise ValueError('Research outputs only')
    path.mkdir(parents=True,exist_ok=False)
    return path


def load_model():
    import torch
    import cv2
    candidate=read(PREVIOUS/'candidate.json');path=Path(candidate['directory'])/'model.pt'
    assert sha(path)==candidate['modelSha256']
    torch.set_num_threads(2);cv2.setNumThreads(1)
    start=time.perf_counter();model,info=build(pretrained=False)
    state=torch.load(path,map_location='cpu',weights_only=True)
    model.load_state_dict(state['state_dict'],strict=True);model.eval()
    return model,{'seconds':time.perf_counter()-start,'sha256':candidate['modelSha256'],**info}


def raw_infer(model,record):
    """Identical native Stage5E image/tile/decode calculations; retain pre-NMS boxes."""
    import torch
    from ..pilots.runtime import resources
    start=time.perf_counter();cpu=time.process_time();before=resources();phases={}
    tick=time.perf_counter()
    with Image.open(record['image']['file']) as source:image=source.convert('RGB')
    phases['imageDecode']=time.perf_counter()-tick
    windows=tiles(image.width,image.height,1024,256);found=[];transforms=[]
    phases.update(imagePreparation=0.,neuralInference=0.,predictionDecode=0.)
    for tile in windows:
        current=resources()
        if current['rssBytes']>3*1024**3 or current['availablePhysicalBytes']<768*1024**2:
            raise RuntimeError('Read-only evaluation resource limit')
        tick=time.perf_counter();array,transform=prepare(image,tile['bounds'],1024)
        tensor=torch.from_numpy(array)[None];phases['imagePreparation']+=time.perf_counter()-tick
        tick=time.perf_counter()
        with torch.inference_mode():prediction=model(tensor)[0].cpu().numpy()
        phases['neuralInference']+=time.perf_counter()-tick
        tick=time.perf_counter();found.extend(decode(prediction,transform,image.size,tile['id']))
        phases['predictionDecode']+=time.perf_counter()-tick;transforms.append(transform)
    tick=time.perf_counter();merged=nms(found);phases['predictionMerge']=time.perf_counter()-tick
    return {'raw':found,'predictions':merged,'transforms':transforms,'size':list(image.size),
        'phases':phases,'seconds':time.perf_counter()-start,'cpuSeconds':time.process_time()-cpu,
        'resourcesBefore':before,'resourcesAfter':resources(),'tileCount':len(windows),'fullFootprintCovered':True}


def save_cache(path,value):
    with gzip.open(path,'xt',encoding='utf-8') as stream:json.dump(value,stream,allow_nan=False)


def cache(path):
    with gzip.open(path,'rt',encoding='utf-8') as stream:return json.load(stream)


def baseline_context(base,row,house=None):
    """Recovered deterministic source -> prepared -> world mapping, never a new scale."""
    from ..schemas import SheetAnnotation
    from ..normalize import normalize
    from ..to_house import to_house
    ann=SheetAnnotation.model_validate(read(base/row['path']/'F1_scaled.prediction.json'))
    converted=to_house(normalize([ann],house_id=ann.houseId),now=NOW)
    result={'house':house if house is not None else row['house'],'matrix':row['originalToPreparedMatrix'],
        'mpp':ann.metresPerPixel,'origin':converted.origin_m,'sourceId':row['sourceId'],
        'originalSize':row['originalSize'],'referenceSize':row['referenceSize'],'base':str(base/row['path'])}
    return result
