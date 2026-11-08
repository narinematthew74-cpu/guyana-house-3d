"""One fresh research-only full import pipeline for the isolated browser harness.

It returns a preview house, never a production correction-store replacement.
"""
from pathlib import Path
import argparse,json,sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,dump,sha,fresh,load_model,raw_infer
from ghai.realworld.stage5f_calibration import apply
from ghai.realworld.stage5f_fusion import fuse


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    started=time.perf_counter();target=fresh(args.output)
    frozen=read(WORK/'frozen-calibration.json');assert sha(WORK/'frozen-calibration.json')==read(WORK/'calibration-seal.json')['sha256']
    records=read(PREVIOUS/'pools.json')['monitoring'];record=next(r for r in records if r['sourceId']==args.source)
    assert sha(record['image']['file'])==record['sourceImageSha256']
    import torch,cv2
    from ghai.nn import infer
    from ghai.realworld.stage5c_profile import PhaseProfiler
    from ghai.schemas import SheetAnnotation
    from ghai.normalize import normalize
    from ghai.to_house import to_house,validate_house
    from ghai.pilots.runtime import resources
    model,loading=load_model();torch.set_num_threads(2);cv2.setNumThreads(1)
    # Match the frozen controlled-workload thread policy. The separate native
    # acceptance test retains the desktop's ordinary four-thread environment.
    events=[];originals=(cv2.warpPerspective,cv2.warpAffine)
    def perspective(src,m,dsize,*a,**kw):
        events.append(('perspective',np.asarray(m)));return originals[0](src,m,dsize,*a,**kw)
    def affine(src,m,dsize,*a,**kw):
        matrix=np.eye(3);matrix[:2]=m;events.append(('affine',matrix));return originals[1](src,m,dsize,*a,**kw)
    cv2.warpPerspective=perspective;cv2.warpAffine=affine
    source=Path(record['image']['file']);pin=read(ROOT/'ai/runs/active-model.json')
    try:
        with PhaseProfiler() as clock:result=infer.run(source,ROOT/'ai/runs'/pin['runId'],target,width='15m',house_id='stage5f-preview',log=lambda *_:None)
    finally:cv2.warpPerspective,cv2.warpAffine=originals
    with np.load(target/'F1_scaled.replay.npz',allow_pickle=False) as replay:metadata=json.loads(str(replay['meta']))
    matrix=np.eye(3);rect=metadata.get('rect')
    if rect and rect['action']=='cropped to the sheet':
        x,y,_,_=rect['sheet'];matrix=np.array([[1,0,-x],[0,1,-y],[0,0,1.]])
    if sum(k=='perspective' for k,_ in events)>1 or sum(k=='affine' for k,_ in events)>1:raise ValueError('Unresolved transform sequence')
    for _,m in events:matrix=m@matrix
    ann=SheetAnnotation.model_validate(result['review']['annotation']);converted=to_house(normalize([ann],house_id=ann.houseId),now='2026-10-25T00:00:00Z')
    context={'house':converted.house,'matrix':matrix.tolist(),'mpp':ann.metresPerPixel,'origin':list(converted.origin_m)}
    detection=raw_infer(model,record)
    tick=time.perf_counter();selected,filter_ledger=apply(detection['predictions'],detection['size'],frozen['configuration'])
    filtering=time.perf_counter()-tick;tick=time.perf_counter()
    if frozen['configuration']['geometryProfile']:
        fusion=fuse(converted.house,selected,context,frozen['configuration']['geometryProfile'],source_key=record['sourceId']+'#runtime',protected_ids=set())
    else:fusion={'house':converted.house,'ledger':[]}
    fusion_seconds=time.perf_counter()-tick;errors=validate_house(fusion['house'])
    reply={'ok':not errors,'house':fusion['house'] if not errors else None,'problems':errors,
        'warnings':['Isolated Stage5F preview experiment; uncalibrated model scores and assumed heights. Correction-store integration is not deployed.'],
        'model':{'run':'Stage5F isolated research preview','licenceClass':'research_only'}}
    dump(target/'reply.json',reply)
    dump(target/'performance.json',{'sourceId':args.source,'detectorLoading':loading,'production':clock.result(),
        'detector':{k:v for k,v in detection.items() if k not in ('raw','predictions')},'filteringSeconds':filtering,
        'fusionSeconds':fusion_seconds,'workerSecondsExcludingInterpreterStartup':time.perf_counter()-started,
        'resourcesEnd':resources(),'valid':not errors,'validationErrors':errors,'threads':2,
        'sourceFileUnchanged':sha(source)==record['sourceImageSha256'],'trainingRuns':0,'productionChanged':False,
        'previewReplyHasNoPersistentCorrectionStore':True})
    dump(target/'fusion-ledger.json',fusion['ledger']);print('Research preview complete',flush=True)
