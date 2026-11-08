"""Finite loss/assignment check with no gradients, optimizer or state changes."""
from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image
from ghai.realworld.stage5e_data import WORK,read,dump,protected
from ghai.realworld.stage5e_detector import build,train_mode,prepare,targets
if __name__=='__main__':
    import torch,cv2
    torch.set_num_threads(2);torch.manual_seed(42);cv2.setNumThreads(1)
    assert read(WORK/'readiness.json')['passed'];protected()
    pool=read(WORK/'pools.json');record=pool['training'][0];tile=pool['trainingTiles'][record['sourceId']][0]
    with Image.open(record['image']['file']) as source:array,transform=prepare(source.convert('RGB'),tile['bounds'])
    label=targets(tile['objects'],transform)
    model,info=build();train_mode(model)
    before={k:v.clone() for k,v in model.state_dict().items()}
    start=time.perf_counter()
    with torch.no_grad():loss=model(torch.from_numpy(array)[None],torch.from_numpy(label)[None])
    assert all(torch.equal(v,model.state_dict()[k]) for k,v in before.items())
    assert all(torch.isfinite(v).all() for v in loss.values() if isinstance(v,torch.Tensor))
    dump(WORK/'loss-probe.json',{'passed':True,'sourceId':record['sourceId'],'objects':len(label),
        'seconds':time.perf_counter()-start,'losses':{k:float(v) for k,v in loss.items()},
        'optimizerConstructed':False,'gradientsCalculated':False,'allModelTensorsUnchanged':True,'trainingPerformed':False})
    protected();print('Assignment/loss dry check passed; no neural updates')
