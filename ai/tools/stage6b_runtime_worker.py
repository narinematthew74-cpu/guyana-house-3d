"""Frozen Stage6B preview in a disposable browser context, without service integration."""
from pathlib import Path
import argparse,sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
from ghai.realworld.stage6a_coverage import infer_coverage
from ghai.realworld.stage6a_reconstruction import annotation,reconstruct
from ghai.realworld.stage6b_continuity import refine
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args();target=fresh(args.output);frozen=read(WORK/'frozen.json')
    for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest
    assert frozen['blend']=='sine';records=read(PREPARED/'validation.json')['rows'];allowed=[next(r['sourceId'] for r in records if r['style']==s) for s in ['colorful','high_quality','high_quality_architectural']];assert args.source in allowed;record=next(r for r in records if r['sourceId']==args.source)
    import numpy as np,torch,cv2
    from PIL import Image
    from ghai.nn.model import load_checkpoint
    from ghai.nn.infer import small_probs
    from ghai.pilots.runtime import resources
    torch.set_num_threads(2);cv2.setNumThreads(1);policy=read(ROOT/'ai/experiments/stage6b/protocol-v1.json');start=time.perf_counter()
    def guard():
        r=resources()
        if time.perf_counter()-start>240 or r['rssBytes']>policy['maximumWorkerRssBytes'] or r['availablePhysicalBytes']<policy['minimumAvailablePhysicalBytes']:raise RuntimeError('Bounded runtime preview stopped')
    source_hash=sha(record['image']['file']);gray=np.asarray(Image.open(record['image']['file']).convert('L'));decode=time.perf_counter()-start;pin=read(ROOT/'ai/runs/active-model.json');path=ROOT/'ai/runs'/pin['runId']/'model.pt';assert sha(path)==pin['sha256'];t=time.perf_counter();model,checkpoint=load_checkpoint(path);loading=time.perf_counter()-t
    result=infer_coverage(gray,lambda crop:small_probs(model,crop,checkpoint['config']['inputSize']),{'side':1024,'overlap':256},checkpoint['config']['inputSize'],{**policy,'maximumTiles':196},guard);probs=result.pop('probabilities');result.pop('coverage')
    ann,extraction=annotation(probs,gray,record,True);output=reconstruct(ann,record,True);t=time.perf_counter();refined=refine(output['house'],output['context'],gray,probs,output['proposals'],frozen['continuity'],policy['continuityPolicy'],automatic_ids=[w['id'] for w in output['house']['walls']]);continuity=time.perf_counter()-t;house=refined['house'];errors=output['errors']
    dump(target/'reply.json',{'ok':not errors,'house':house if not errors else None,'problems':errors,'warnings':['Isolated Stage6B frozen full-plan preview; illustrative scale, no persistent correction-store integration.'],'model':{'run':'Stage6B research preview / unchanged production weights','licenceClass':'research_only'}})
    dump(target/'performance.json',{'sourceId':args.source,'resources':resources(),'imageDecodeSeconds':decode,'modelLoadingSeconds':loading,'inference':result,'extractionSeconds':extraction,'reconstructionSeconds':output['seconds'],'continuitySeconds':continuity,'workerSeconds':time.perf_counter()-start,'trainingRuns':0,'productionChanged':False,'sourceImageSha256':source_hash,'previewHasNoPersistentCorrectionStore':True})
