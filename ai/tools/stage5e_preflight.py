"""Inference-only environment/resource check; no optimizer or weight updates."""
from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5e_data import WORK,dump,protected
if __name__=='__main__':
    import torch,cv2
    from ghai.pilots.runtime import resources
    from ghai.realworld.stage5e_detector import build
    torch.set_num_threads(2);cv2.setNumThreads(1);protected()
    start=time.perf_counter();model,info=build();load=time.perf_counter()-start
    results=[];model.eval()
    for _ in range(3):
        start=time.perf_counter()
        with torch.no_grad():prediction=model(torch.full((1,3,1024,1024),114.))
        results.append(time.perf_counter()-start)
        assert prediction.shape==(1,21504,7) and torch.isfinite(prediction).all()
    snap=resources();passed=max(results)<15 and snap['peakRssBytes']<2.5*1024**3 and snap['availablePhysicalBytes']>1.5*1024**3
    dump(WORK/'preflight.json',{'passed':passed,'model':info,'loadSeconds':load,'forward1024Seconds':results,
        'resources':snap,'torchVersion':torch.__version__,'cudaAvailable':torch.cuda.is_available(),
        'optimizerConstructed':False,'neuralTrainingPerformed':False,'productionChanged':False,
        'caveat':'Forward-only check; backpropagation/monitoring cost is bounded independently during the one pilot.'})
    protected();print('PREFLIGHT',passed,results,flush=True)
