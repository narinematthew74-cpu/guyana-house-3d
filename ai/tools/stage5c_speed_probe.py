"""Inference-only two-validation-case arc optimization experiment; no deployment."""
from pathlib import Path
import hashlib
import json
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5c_data import ROOT,WORK,assert_protected,dump
from ghai.realworld.stage5c_profile import PhaseProfiler
from ghai.realworld.stage5c_speed import vectorized_door_swing
from ghai.realworld.evaluate import production


def main():
    import cv2,torch
    from ghai.nn import infer,extract
    initial=assert_protected();out=WORK/'arc-speed-v1'
    if out.exists():raise FileExistsError('New speed probe version required')
    out.mkdir();torch.set_num_threads(4);cv2.setNumThreads(1)
    data=json.loads((WORK/'readiness.json').read_text())
    sources=[sorted(r['sourceId'] for r in data['monitoring'] if r['dataset']=='cubicasa' and r['sourceId'].startswith(prefix))[0]
             for prefix in ('colorful/','high_quality_architectural/')]
    base=Path(json.loads((ROOT/'ai/datasets/public/research_only/cubicasa5k/converted-stage5b-v2/validation.json').read_text())['base'])
    original=extract.door_swing;original_small=infer.small_probs;results=[];start=time.monotonic()
    try:
        for index,sid in enumerate(sources):
            control=None
            for variant in ('unchanged','vectorized-arc'):
                if time.monotonic()-start>360:raise RuntimeError('Inference-only arc-probe budget reached')
                hashes=[]
                def small(*args,**kwargs):
                    value=original_small(*args,**kwargs);hashes.append(hashlib.sha256(value.tobytes()).hexdigest());return value
                extract.door_swing=original if variant=='unchanged' else vectorized_door_swing
                infer.small_probs=small
                folder=out/f'{index}-{variant}';folder.mkdir();image=base/sid/'F1_scaled.png'
                with PhaseProfiler() as clock:result,mask,seen,matrix,_,_=production(image,ROOT/'ai/runs'/initial['selected']['runId'],folder,15/max(cv2.imread(str(image),0).shape))
                geometry={key:result['houseModel'][key] for key in ('walls','openings','rooms','defaults','roof')} if result.get('houseModel') else None
                key={'neuralFloat32Sha256':hashes,'maskSha256':hashlib.sha256(mask.tobytes()).hexdigest(),
                     'objects':result['review']['annotation']['objects'],'geometry':geometry,'matrix':matrix.tolist()}
                if control is None:control=key
                results.append({'sourceId':sid,'partition':'validation','variant':variant,'profile':clock.result(),
                    'identicalNeuralOutputObjectsConfidenceGeometryAndTransform':key==control})
                print('ARC PROBE',sid,variant,round(clock.total,3),'seconds','exact',key==control,flush=True)
    finally:extract.door_swing=original;infer.small_probs=original_small
    assert_protected()
    dump(out/'results.json',{'experimentalOnly':True,'productionChanged':False,'trainingPerformed':False,'examples':2,'results':results,
        'rolloutAllowed':False,'limitations':'Two sequential validation examples and randomized arc tests; independent larger accuracy/load regression validation required before any production change.'})


if __name__=='__main__':main()
