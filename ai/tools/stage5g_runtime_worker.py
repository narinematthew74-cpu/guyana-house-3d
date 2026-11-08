"""Single fresh full-image inference pair; all geometry ablations share its outputs.

Runtime-only restoring instrumentation; never writes production state or weights.
"""
from pathlib import Path
import argparse,json,sys,time
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import ROOT,WORK,read,dump,sha,fresh,protected
from ghai.realworld.stage5f import load_model,raw_infer
from ghai.realworld.stage5g_geometry import place
from ghai.realworld.stage5f_calibration import apply

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    target=fresh(args.output);started=time.perf_counter()
    records=read(ROOT/'.verification/stage5e/pools.json')['monitoring'];record=next(r for r in records if r['sourceId']==args.source)
    allowed=[next(r['sourceId'] for r in records if r['sourceId'].startswith(style+'/')) for style in ('colorful','high_quality','high_quality_architectural')]
    assert args.source in allowed and sha(record['image']['file'])==record['sourceImageSha256']
    frozen=read(WORK/'selection-v1/frozen.json');profile=read(ROOT/'.verification/stage5f/frozen-calibration.json')['configuration']['geometryProfile']
    for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest
    import torch,cv2
    from ghai.nn import infer
    from ghai.realworld.stage5c_profile import PhaseProfiler
    from ghai.schemas import SheetAnnotation
    from ghai.normalize import normalize
    from ghai.to_house import to_house,validate_house
    from ghai.pilots.runtime import resources
    tick=time.perf_counter();model,loading=load_model();torch.set_num_threads(2);cv2.setNumThreads(1)
    events=[];originals=(cv2.warpPerspective,cv2.warpAffine)
    def perspective(src,m,dsize,*a,**kw):
        events.append(('perspective',np.asarray(m)));return originals[0](src,m,dsize,*a,**kw)
    def affine(src,m,dsize,*a,**kw):
        matrix=np.eye(3);matrix[:2]=m;events.append(('affine',matrix));return originals[1](src,m,dsize,*a,**kw)
    cv2.warpPerspective=perspective;cv2.warpAffine=affine
    source=Path(record['image']['file']);pin=read(ROOT/'ai/runs/active-model.json')
    try:
        with PhaseProfiler() as clock:
            result=infer.run(source,ROOT/'ai/runs'/pin['runId'],target,width='15m',house_id='stage5g-preview',log=lambda *_:None)
    finally:cv2.warpPerspective,cv2.warpAffine=originals
    with np.load(target/'F1_scaled.replay.npz',allow_pickle=False) as replay:metadata=json.loads(str(replay['meta']))
    matrix=np.eye(3);rect=metadata.get('rect')
    if rect and rect['action']=='cropped to the sheet':
        x,y,_,_=rect['sheet'];matrix=np.array([[1,0,-x],[0,1,-y],[0,0,1.]])
    if sum(k=='perspective' for k,_ in events)>1 or sum(k=='affine' for k,_ in events)>1:raise ValueError('Unresolved transform sequence')
    for _,m in events:matrix=m@matrix
    ann=SheetAnnotation.model_validate(result['review']['annotation']);converted=to_house(normalize([ann],house_id=ann.houseId),now='2026-10-25T00:00:00Z')
    c={'house':converted.house,'matrix':matrix.tolist(),'mpp':ann.metresPerPixel,'origin':list(converted.origin_m)}
    detection=raw_infer(model,record);raw=[r for r in detection['predictions'] if r['score']>=.1];outputs={};times={};valid={}
    config=frozen['configuration']
    for name,mode,threshold in [('production','review',0.),('hard','hard',0.),('soft','soft',config['threshold']),('ranking','soft',0.),('review','review',0.)]:
        tick=time.perf_counter();output=place(converted.house,raw,c,profile,mode=mode,weights=config['weights'],threshold=threshold,source_key=record['sourceId'])
        times[name]=time.perf_counter()-tick;outputs[name]=output;valid[name]=not validate_house(output['house'])
    for name,output in outputs.items():
        errors=validate_house(output['house']);dump(target/(name+'-reply.json'),{'ok':not errors,'house':output['house'] if not errors else None,'problems':errors,
            'warnings':['Isolated Stage5G diagnostic preview. No persistent correction-store integration.'],'model':{'run':'Stage5G '+name,'licenceClass':'research_only'}})
    dump(target/'reply.json',read(target/'soft-reply.json'))
    dump(target/'performance.json',{'sourceId':args.source,'detectorLoading':loading,'production':clock.result(),
        'detector':{k:v for k,v in detection.items() if k not in ('raw','predictions')},'strategyGeometrySeconds':times,
        'workerSecondsExcludingInterpreterStartup':time.perf_counter()-started,'resourcesEnd':resources(),'validByStrategy':valid,
        'threads':2,'sourceFileUnchanged':sha(source)==record['sourceImageSha256'],'trainingRuns':0,'productionChanged':False,
        'sharedInferenceAcrossStrategies':True,'previewReplyHasNoPersistentCorrectionStore':True})
    dump(target/'strategies.json',outputs);print('Stage5G diagnostic previews complete',flush=True)
