"""Bounded inference-only performance experiments; no production changes or training."""
from pathlib import Path
import cProfile
import hashlib
import json
import os
import pstats
import subprocess
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5c_data import ROOT,WORK,assert_protected,dump
from ghai.realworld.evaluate import production
from ghai.realworld.stage5c_profile import PhaseProfiler


def main():
    import cv2,torch
    from ghai.nn import infer,model as module
    initial=assert_protected();out=WORK/'performance-v1'
    if out.exists():raise FileExistsError('New performance version required')
    out.mkdir();torch.set_num_threads(4);cv2.setNumThreads(1)
    script="import time,json; t=time.perf_counter(); import cv2; a=time.perf_counter(); import torch; b=time.perf_counter(); print(json.dumps({'cv2ImportSeconds':a-t,'torchImportSeconds':b-a,'totalSeconds':b-t,'gpuAvailable':torch.cuda.is_available(),'torch':torch.__version__,'opencv':cv2.__version__}))"
    cold=subprocess.run([sys.executable,'-I','-c',script],capture_output=True,text=True,timeout=180,
                        env={**os.environ,'OMP_NUM_THREADS':'4','MKL_NUM_THREADS':'4'})
    if cold.returncode:raise RuntimeError(cold.stderr)
    imports=json.loads(cold.stdout);imports['interpretation']='Fresh interpreter with normal OS file cache; not a reboot-cold measurement'
    data=json.loads((WORK/'readiness.json').read_text())
    sid=sorted(r['sourceId'] for r in data['monitoring'] if r['dataset']=='cubicasa')[0]
    raw=Path(json.loads((ROOT/'ai/datasets/public/research_only/cubicasa5k/converted-stage5b-v2/validation.json').read_text())['base'])
    image=raw/sid/'F1_scaled.png';run=ROOT/'ai/runs'/initial['selected']['runId']
    baseline=None;values=[];cached=None;begin=time.monotonic();original_loader=module.load_checkpoint;original_small=infer.small_probs
    try:
        for name,cache,threads in [('control',False,1),('cached-model',True,1),('cached-model-cv4',True,4)]:
            if time.monotonic()-begin>360:raise RuntimeError('Inference-only profiling bound reached')
            cv2.setNumThreads(threads)
            if cache and cached is None:
                t=time.perf_counter();cached=original_loader(run/'model.pt');setup=time.perf_counter()-t
            if cache:module.load_checkpoint=lambda *_,**__:cached
            hashes=[]
            def captured(*args,**kwargs):
                array=original_small(*args,**kwargs);hashes.append(hashlib.sha256(array.tobytes()).hexdigest());return array
            infer.small_probs=captured;folder=out/name;folder.mkdir();profiler=cProfile.Profile() if name=='control' else None
            try:
                with PhaseProfiler() as clock:
                    if profiler:profiler.enable()
                    result,mask,seen,matrix,shape,metadata=production(image,run,folder,15/max(cv2.imread(str(image),0).shape))
                    if profiler:profiler.disable()
            finally:module.load_checkpoint=original_loader;infer.small_probs=original_small
            key={'float32NeuralOutput':hashes,'semanticMask':hashlib.sha256(mask.tobytes()).hexdigest(),
                 'objects':result['review']['annotation']['objects'],
                 'geometry':{k:result['houseModel'][k] for k in ('walls','openings','rooms','defaults','roof')},
                 'transform':matrix.tolist()}
            if baseline is None:baseline=key
            equivalent=key==baseline
            values.append({'variant':name,'opencvThreads':threads,'modelCached':cache,'profile':clock.result(),
                'identicalFloat32PredictionsObjectsGeometryAndTransform':equivalent,'cacheSetupSeconds':setup if cache else None})
            if profiler:
                profiler.dump_stats(str(out/'control.pstats'))
                stats=pstats.Stats(profiler)
                top=sorted(stats.stats.items(),key=lambda p:p[1][3],reverse=True)[:35]
                dump(out/'hotspots.json',[{'file':k[0],'line':k[1],'function':k[2],'primitiveCalls':v[0],
                    'totalCalls':v[1],'ownSeconds':v[2],'cumulativeSeconds':v[3]} for k,v in top])
            print('PERFORMANCE',name,round(clock.total,3),'s','identical',equivalent,flush=True)
    finally:module.load_checkpoint=original_loader;infer.small_probs=original_small;cv2.setNumThreads(1)
    assert_protected()
    dump(out/'results.json',{'researchOnly':True,'experimentalOnly':True,'productionChanged':False,'trainingPerformed':False,
        'sourceId':sid,'partition':'official-validation','freshInterpreter':imports,'variants':values,
        'scope':'Single fixed validation drawing, sequential order, no statistical performance claim; cProfile overhead applies to control.',
        'productionReady':False,'gpuMemoryBytes':None,'gpuReason':'CPU-only PyTorch environment'})


if __name__=='__main__':main()
