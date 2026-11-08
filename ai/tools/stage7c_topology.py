"""Frozen comparison worker copied from stage7b_topology_case.py; only evidence destination changes."""
from pathlib import Path
import sys,json,argparse,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read,dump,sha
WORK=ROOT/'.verification/stage7c'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--cohort',choices=['development','final','historical'],required=True);p.add_argument('--index',type=int,required=True);args=p.parse_args()
    assert read(WORK/'baseline-reproduction.json')['passed']
    if args.cohort=='final':
        frozen=read(WORK/'frozen.json')
        for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest,name
        assert sha(WORK/'final.json')==frozen['reservationSha256']
    base=WORK/args.cohort/str(args.index).zfill(3);assert not (base/'topology.json').exists()
    obj=read(WORK/(args.cohort+'.json'))['rows'][args.index];r=read(base/'results.json');assert r['sourceId']==obj['sourceId'] and sha(obj['image']['file'])==obj['sourceImageSha256']
    import cv2,numpy as np,torch
    from PIL import Image
    from ghai.schemas import SheetAnnotation
    from ghai.datasets.example import TrainingExample
    from ghai.realworld.stage6b_blend import blend
    from ghai.realworld.stage7b_topology import build_scene,project_scene
    from ghai.realworld.stage7b_metrics import room_metrics
    from ghai.realworld.stage6a_metrics import geometry
    from ghai.pilots.runtime import resources
    torch.set_num_threads(2);cv2.setNumThreads(1);started=time.perf_counter()
    def guard():
        state=resources()
        if time.perf_counter()-started>240 or state['rssBytes']>3*1024**3 or state['availablePhysicalBytes']<768*1024**2:raise RuntimeError('Topology resource guard; no partial output')
    probs,coverage=blend(base/'neural-tiles.npz',r['performance']['fullPlanInference'],'sine',guard)
    gray=np.asarray(Image.open(obj['image']['file']).convert('L'));ann=SheetAnnotation.model_validate(read(base/'full-coverage-annotation.json'))
    record={'sourceId':obj['sourceId'],'sourceImageSha256':obj['sourceImageSha256'],'image':obj['image'],'size':r['size'],'license':obj['license']}
    pin=read(ROOT/'ai/runs/active-model.json');tick=time.perf_counter();scene=build_scene(probs,gray,ann,r['outputs']['B'],record,pin['sha256'],guard);graph_seconds=time.perf_counter()-tick
    dump(base/'scene.json',scene.model_dump(mode='json'));tick=time.perf_counter()
    projected=project_scene(scene,r['outputs']['B']['house'],r['outputs']['B']['context'],disposable=True);projection_seconds=time.perf_counter()-tick
    output={**projected,'context':r['outputs']['B']['context']};full_record=read(base/'record.json');output['reconstructionMetrics']=geometry(output,full_record)
    ex=next(TrainingExample.model_validate_json(s) for s in (CONVERTED/'examples.jsonl').open(encoding='utf8') if json.loads(s)['sourceId']==obj['sourceId'])
    metrics={k:room_metrics(o,ex) for k,o in {**r['outputs'],'T':output}.items()}
    assert sha(ROOT/'ai/runs'/pin['runId']/'model.pt')==pin['sha256'];guard()
    dump(base/'topology.json',{'sourceId':obj['sourceId'],'style':r['style'],'output':output,'metrics':metrics,
        'sceneDiagnostics':scene.diagnostics,'graphSeconds':graph_seconds,'projectionSeconds':projection_seconds,'totalSeconds':time.perf_counter()-started,
        'resources':resources(),'reblendingSeconds':coverage['seconds'],'newModelCalls':0,'trainingRuns':0})
    print(obj['sourceId'],'room F1', {k:round(v['instances']['f1'],4) for k,v in metrics.items()},flush=True)
