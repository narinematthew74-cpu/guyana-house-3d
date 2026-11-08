"""One bounded replay of sealed tiles; inference-only selection precedes scoring."""
from pathlib import Path
import sys,argparse,time,copy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
from ghai.realworld.stage6b_blend import blend
from ghai.realworld.stage6b_continuity import refine,openings_preserved
from ghai.realworld.stage6b_selection import choose
from ghai.realworld.stage6a_reconstruction import annotation,reconstruct
from ghai.realworld.stage6a_metrics import recognition,geometry
from ghai.realworld.stage6a_validation import band_contacts

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--phase',choices=['validation','evaluation'],required=True);p.add_argument('--index',type=int,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    target=fresh(args.output);tick=time.perf_counter();policy=read(ROOT/'ai/experiments/stage6b/protocol-v1.json')
    record=read(PREPARED/(args.phase+'.json'))['rows'][args.index]
    oldpath=PREVIOUS/(args.phase+'-v1')/(str(args.index).zfill(3)+'-tiles1024');old=read(oldpath/'results.json')
    frozen=read(WORK/'frozen.json') if args.phase=='evaluation' else None
    if frozen:
        for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest,name
    import numpy as np,cv2
    from PIL import Image
    from ghai.pilots.runtime import resources
    cv2.setNumThreads(1)
    def guard():
        r=resources()
        if time.perf_counter()-tick>policy['maximumWorkerSeconds'] or r['rssBytes']>policy['maximumWorkerRssBytes'] or r['availablePhysicalBytes']<policy['minimumAvailablePhysicalBytes']:raise RuntimeError('Explicit Stage6B resource bound')
    assert sha(record['image']['file'])==old['sourceImageSha256']
    gray=np.asarray(Image.open(record['image']['file']).convert('L'));a={'house':record['baselineHouse'],'context':record['context']}
    a['reconstructionMetrics']=geometry(a,record);b=old['outputs']['C'];b['recognition']=old['recognition'];b['bandContacts']=band_contacts(b['house'])
    variants={};blends={};modes=[frozen['blend']] if frozen else policy['blendCandidates']
    profiles=[frozen['continuity']] if frozen else policy['continuityCandidates']
    for mode in modes:
        guard();probs,coverage=blend(oldpath/'neural-tiles.npz',old['coverageEvidence'],mode,guard)
        mask=probs.argmax(-1).astype(np.uint8);Image.fromarray(mask).save(target/(mode+'-segmentation.png'))
        if mode=='sine':
            assert np.array_equal(mask,np.asarray(Image.open(oldpath/'segmentation.png'))),'Sealed sine baseline does not reproduce'
        ann,extraction=annotation(probs,gray,record,True);base=reconstruct(ann,record,True)
        if mode=='sine':
            for key in ('walls','openings','rooms'):assert base['house'][key]==b['house'][key],key
        recognition_score=recognition(mask,record);blends[mode]={'recognition':recognition_score,'coverage':coverage,'extractionSeconds':extraction,'reconstructionSeconds':base['seconds']}
        for profile in profiles:
            guard();start=time.perf_counter();r=refine(base['house'],base['context'],gray,probs,base['proposals'],profile,policy['continuityPolicy'],automatic_ids=[w['id'] for w in base['house']['walls']])
            c={**base,'house':r['house'],'continuity':r,'continuitySeconds':time.perf_counter()-start,'recognition':recognition_score};c['continuity'].pop('house')
            preserved=openings_preserved(base['house'],c['house']);c['bandContacts']=band_contacts(c['house'])
            decisions={rule:choose(a,b,c,rule,preserved=preserved) for rule in policy['fallbackCandidates']}
            c['reconstructionMetrics']=geometry(c,record);c['fallbackDecisions']=decisions;c['openingsPreservedFromStage6A']=openings_preserved(b['house'],c['house'])
            variants[mode+'/'+profile['id']]=c
        del probs
    dump(target/'results.json',{'sourceId':record['sourceId'],'style':record['style'],'split':record['split'],'size':record['size'],
        'blends':blends,'variants':variants,'A':a,'B':b,'seconds':time.perf_counter()-tick,'resources':resources(),'modelCalls':0,'trainingRuns':0})
    print(args.phase,record['sourceId'],'complete',round(time.perf_counter()-tick,2),flush=True)
