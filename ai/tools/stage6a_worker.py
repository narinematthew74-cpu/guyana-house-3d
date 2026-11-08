"""One bounded original-image full-coverage inference and isolated reconstruction."""
from pathlib import Path
import sys,argparse,time,json,traceback
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import *
from ghai.realworld.stage6a_coverage import infer_coverage
from ghai.realworld.stage6a_reconstruction import annotation,reconstruct,ground_truth
from ghai.realworld.stage6a_metrics import recognition,geometry

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--split',choices=['validation','evaluation'],required=True);p.add_argument('--index',type=int,required=True)
    p.add_argument('--coverage',required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    target=fresh(args.output);started=time.perf_counter();cpu=time.process_time()
    policy=read(ROOT/'ai/experiments/stage6a/protocol-v1.json');record=read(PREVIOUS/('prepared-v3/'+args.split+'.json'))['rows'][args.index]
    if args.split=='validation':assert record['split']=='validation'
    else:
        frozen=read(WORK/'frozen.json');assert args.coverage==frozen['selectedCoverage']['id']
        for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest,name
    config=next(v for v in policy['coverageCandidates'] if v['id']==args.coverage)
    assert sha(record['image']['file'])==read(Path(record['context']['base'])/'ground-truth.json')['metadata']['sourceImageSha256']
    import numpy as np,torch,cv2
    from PIL import Image
    from ghai.nn.model import load_checkpoint
    from ghai.nn.infer import small_probs
    from ghai.pilots.runtime import resources
    torch.set_num_threads(policy['torchThreads']);cv2.setNumThreads(policy['opencvThreads'])
    def guard():
        state=resources()
        if time.perf_counter()-started>policy['maximumWorkerSeconds'] or state['rssBytes']>policy['maximumWorkerRssBytes'] or state['availablePhysicalBytes']<policy['minimumAvailablePhysicalBytes']:
            raise RuntimeError('Stage6A explicit time/memory bound; do not return cropped or partial predictions')
    tick=time.perf_counter();source_hash=sha(record['image']['file'])
    with Image.open(record['image']['file']) as image:gray=np.asarray(image.convert('L'));orientation=image.getexif().get(274,1)
    assert list(reversed(gray.shape))==record['size'];decode=time.perf_counter()-tick
    pin=read(ROOT/'ai/runs/active-model.json');model_path=ROOT/'ai/runs'/pin['runId']/'model.pt';assert sha(model_path)==pin['sha256']
    tick=time.perf_counter();model,checkpoint=load_checkpoint(model_path);loading=time.perf_counter()-tick;small=[]
    def predict(crop):
        result=small_probs(model,crop,checkpoint['config']['inputSize']);small.append(result.copy());return result
    result=infer_coverage(gray,predict,config,checkpoint['config']['inputSize'],policy,guard=guard)
    probabilities=result.pop('probabilities');coverage=result.pop('coverage');mask=probabilities.argmax(-1).astype(np.uint8)
    np.savez_compressed(target/'neural-tiles.npz',**{f'tile{i}':v for i,v in enumerate(small)});Image.fromarray(mask).save(target/'segmentation.png')
    Image.fromarray(coverage.astype(np.uint8)).save(target/'coverage.png');score=recognition(mask,record);outputs={}
    for label,experimental in [('B',False),('C',True)]:
        guard()
        try:
            ann,extract_seconds=annotation(probabilities,gray,record,experimental);dump(target/(label+'-annotation.json'),ann.model_dump(mode='json',by_alias=True,exclude_none=True))
            output=reconstruct(ann,record,experimental);output['extractionSeconds']=extract_seconds
        except Exception as exc:
            output={'house':None,'errors':[str(exc)],'traceback':traceback.format_exc(),'extractionSeconds':None,'seconds':None}
        output['reconstructionMetrics']=geometry(output,record);outputs[label]=output
    tick=time.perf_counter()
    if args.split=='evaluation':
        output=ground_truth(record);output['seconds']=time.perf_counter()-tick;output['reconstructionMetrics']=geometry(output,record);outputs['D']=output
    assert sha(record['image']['file'])==source_hash and sha(model_path)==pin['sha256']
    dump(target/'results.json',{'sourceId':record['sourceId'],'split':record['split'],'style':record['style'],'coverage':config,
        'sourceImageSha256':source_hash,'sourceSize':record['size'],'exifOrientation':orientation,'exifAction':'Raw raster coordinates retained; no automatic rotation or image crop',
        'modelSha256':pin['sha256'],'recognition':score,'coverageEvidence':result,'outputs':outputs,
        'seconds':time.perf_counter()-started,'cpuSeconds':time.process_time()-cpu,'imageDecodeSeconds':decode,'modelLoadingSeconds':loading,
        'resources':resources(),'trainingRuns':0,'productionChanged':False})
    print('Full-plan',record['sourceId'],args.coverage,'complete',flush=True)
