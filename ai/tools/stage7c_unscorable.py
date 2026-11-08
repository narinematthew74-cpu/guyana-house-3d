"""Retain room diagnostics for invalid-reference cases, with no accuracy scores."""
from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump,sha
from ghai.realworld.stage7b_scene import ArchitecturalScene
from ghai.realworld.stage7b_topology import build_scene
from ghai.realworld.stage7c_instances import reconstruct_instances
from ghai.realworld.stage6b_blend import blend
from ghai.schemas import SheetAnnotation
from ghai.pilots.runtime import resources
import numpy as np,cv2
from PIL import Image
W=ROOT/'.verification/stage7c'
if __name__=='__main__':
    policy=read(W/'development-selection.json')['selected'];elig={r['sourceId']:r for r in read(W/'reference-eligibility.json')['rows']};cv2.setNumThreads(1)
    for i,obj in enumerate(read(W/'final.json')['rows']):
        if elig[obj['sourceId']]['eligible']:continue
        begin=time.perf_counter();base=W/'final'/f'{i:03}';target=W/'final-instances'/f'{i:03}';target.mkdir(exist_ok=False)
        r=read(base/'results.json');assert sha(Path(obj['image']['file']))==obj['sourceImageSha256']
        def guard():
            s=resources()
            if time.perf_counter()-begin>240 or s['rssBytes']>3*1024**3 or s['availablePhysicalBytes']<768*1024**2:raise RuntimeError('Diagnostic resource cap')
        if (base/'scene.json').exists():scene=ArchitecturalScene.model_validate(read(base/'scene.json'))
        else:
            probs,_=blend(base/'neural-tiles.npz',r['performance']['fullPlanInference'],'sine',guard)
            gray=np.asarray(Image.open(obj['image']['file']).convert('L'));ann=SheetAnnotation.model_validate(read(base/'full-coverage-annotation.json'))
            record={**obj,'size':r['size']}
            scene=build_scene(probs,gray,ann,r['outputs']['B'],record,read(ROOT/'ai/runs/active-model.json')['sha256'],guard)
            dump(base/'scene.json',scene.model_dump(mode='json'))
        document=reconstruct_instances(scene,r['outputs']['B'],**{k:v for k,v in policy.items() if k!='name'});guard()
        dump(target/'identity.json',document.model_dump(mode='json'))
        dump(target/'unscorable.json',{'sourceId':obj['sourceId'],'reference':elig[obj['sourceId']],'roomMetrics':None,'seconds':time.perf_counter()-begin,'resources':resources(),'newModelCalls':0})
        print('Retained unscorable diagnostics',obj['sourceId'],flush=True)
