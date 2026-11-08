"""Frozen full-source inference on newly reserved official test drawings; no fitting."""
from pathlib import Path
import argparse,sys,time,json,gc
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
from ghai.realworld.stage6b_blend import blend
from ghai.realworld.stage6b_continuity import refine,openings_preserved
from ghai.realworld.stage6b_selection import choose
from ghai.realworld.stage6a_coverage import infer_coverage
from ghai.realworld.stage6a_reconstruction import annotation,reconstruct
from ghai.realworld.stage6a_metrics import recognition,geometry
from ghai.realworld.stage6a_validation import band_contacts
from ghai.realworld.stage5e_data import CONVERTED
from ghai.realworld.stage5e_metrics import record_truth
from ghai.realworld.evaluate import production,transform_points
from ghai.realworld.stage5c_profile import PhaseProfiler
from ghai.datasets.example import TrainingExample,Geom,ImageInfo
from ghai.schemas import SheetAnnotation
from ghai.normalize import normalize
from ghai.to_house import to_house
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--index',type=int,required=True);args=p.parse_args();target=fresh(WORK/'unseen-v1'/str(args.index).zfill(3))
    frozen=read(WORK/'frozen.json')
    for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest,name
    assert sha(WORK/'unseen-reservation.json')==frozen['unseenReservationSha256']
    obj=read(WORK/'unseen-reservation.json')['rows'][args.index];assert sha(obj['image']['file'])==obj['sourceImageSha256']
    import numpy as np,torch,cv2
    from PIL import Image
    from ghai.nn.model import load_checkpoint
    from ghai.nn.infer import small_probs
    from ghai.pilots.runtime import resources
    torch.set_num_threads(2);cv2.setNumThreads(1);start=time.perf_counter();policy=read(ROOT/'ai/experiments/stage6b/protocol-v1.json')
    def guard():
        state=resources()
        if time.perf_counter()-start>240 or state['rssBytes']>policy['maximumWorkerRssBytes'] or state['availablePhysicalBytes']<policy['minimumAvailablePhysicalBytes']:raise RuntimeError('Explicit unseen inference resource bound')
    ex=next(TrainingExample.model_validate_json(line) for line in (CONVERTED/'examples.jsonl').open(encoding='utf8') if json.loads(line)['sourceId']==obj['sourceId'])
    W,H=obj['image']['width'],obj['image']['height'];pin=read(ROOT/'ai/runs/active-model.json');modeldir=ROOT/'ai/runs'/pin['runId'];assert sha(modeldir/'model.pt')==pin['sha256']
    with PhaseProfiler() as profiler:result,predicted,visible,matrix,prepared_shape,meta=production(Path(obj['image']['file']),modeldir,target,15/max(W,H))
    ann=SheetAnnotation.model_validate(result['review']['annotation']);converted=to_house(normalize([ann],house_id=ann.houseId),now='2026-10-26T00:00:00Z')
    f=min(1.,1024/max(W,H));w,h=round(W*f),round(H*f);scale=np.diag([w/W,h/H,1.])
    reference=ex.model_copy(update={'objects':[o.model_copy(update={'geometry':Geom(kind='polygon',points=transform_points(o.geometry.points,scale),holes=[transform_points(p,scale) for p in o.geometry.holes])}) for o in ex.objects], 'image':ImageInfo(file=obj['image']['file'],width=w,height=h,rendered=False)})
    dump(target/'ground-truth.json',reference.model_dump(by_alias=True,exclude_none=True))
    context={'house':converted.house,'matrix':matrix.tolist(),'origin':list(converted.origin_m),'mpp':ann.metresPerPixel,'originalSize':[W,H],'referenceSize':[w,h],'preparedShape':list(prepared_shape),'base':str(target)}
    record={'id':obj['id'],'sourceId':obj['sourceId'],'style':obj['sourceId'].split('/')[0],'split':'unseen','image':obj['image'],'size':[W,H],'truth':record_truth(obj),'context':context,'baselineHouse':converted.house}
    dump(target/'record.json',record)
    native_mask=cv2.warpPerspective(predicted,np.linalg.inv(matrix),(W,H),flags=cv2.INTER_NEAREST,borderValue=0)
    a={'house':converted.house,'context':context,'recognition':recognition(native_mask,record),'performance':profiler.result()};a['reconstructionMetrics']=geometry(a,record);a['bandContacts']=band_contacts(a['house']);Image.fromarray(native_mask).save(target/'A-segmentation.png')
    gray=np.asarray(Image.open(obj['image']['file']).convert('L'));loadstart=time.perf_counter();model,checkpoint=load_checkpoint(modeldir/'model.pt');loadseconds=time.perf_counter()-loadstart;tiles=[]
    def predict(crop):
        p=small_probs(model,crop,checkpoint['config']['inputSize']);tiles.append(p.copy());return p
    inference=infer_coverage(gray,predict,{'side':1024,'overlap':256},checkpoint['config']['inputSize'],{**policy,'maximumTiles':196},guard)
    probs=inference.pop('probabilities');inference.pop('coverage');np.savez_compressed(target/'neural-tiles.npz',**{f'tile{i}':v for i,v in enumerate(tiles)})
    del model;gc.collect();ann,extraction=annotation(probs,gray,record,True);b=reconstruct(ann,record,True);b['recognition']=recognition(probs.argmax(-1).astype(np.uint8),record);b['reconstructionMetrics']=geometry(b,record);b['bandContacts']=band_contacts(b['house']);Image.fromarray(probs.argmax(-1).astype(np.uint8)).save(target/'B-segmentation.png')
    if frozen['blend']=='sine':base=b;coverage=inference
    else:
        del probs;probs,coverage=blend(target/'neural-tiles.npz',inference,frozen['blend'],guard);ann,extraction=annotation(probs,gray,record,True);base=reconstruct(ann,record,True)
    ct=time.perf_counter();r=refine(base['house'],base['context'],gray,probs,base['proposals'],frozen['continuity'],policy['continuityPolicy'],automatic_ids=[w['id'] for w in base['house']['walls']]);c={**base,'house':r.pop('house'),'continuity':r,'continuitySeconds':time.perf_counter()-ct}
    decisions={rule:choose(a,b,c,rule,preserved=r['openingsPreserved']) for rule in policy['fallbackCandidates']};c['fallbackDecisions']=decisions;c['recognition']=recognition(probs.argmax(-1).astype(np.uint8),record);c['reconstructionMetrics']=geometry(c,record);c['bandContacts']=band_contacts(c['house']);c['openingsPreservedFromStage6A']=openings_preserved(b['house'],c['house']);Image.fromarray(probs.argmax(-1).astype(np.uint8)).save(target/'C-segmentation.png')
    assert sha(modeldir/'model.pt')==pin['sha256'];guard();dump(target/'results.json',{'sourceId':record['sourceId'],'style':record['style'],'size':record['size'],'cohort':'unseen','outputs':{'A':a,'B':b,'C':c,'F':{'A':a,'B':b,'C':c}[decisions[frozen['fallbackRule']]['selected']]},'fallback':decisions[frozen['fallbackRule']],
        'recordPath':str(target/'record.json'),'path':str(target),'seconds':time.perf_counter()-start,'performance':{'production':profiler.result(),'modelLoadingSeconds':loadseconds,'fullPlanInference':inference,'extractionSeconds':extraction,'continuitySeconds':c['continuitySeconds']},'resources':resources(),'trainingRuns':0})
    print('Unseen',record['sourceId'],'complete',round(time.perf_counter()-start,2),flush=True)
