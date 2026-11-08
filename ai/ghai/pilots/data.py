"""Read-only dataset audit and full-frame experimental inputs."""
from pathlib import Path
import hashlib
import json
import numpy as np

ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'ai/datasets/public/commercial_compatible/resplan/prepared'


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require_coverage(mask,box):
    x,y,x1,y1=box;h,w=mask.shape
    if not (0<=x<x1<=w and 0<=y<y1<=h):raise ValueError('Invalid crop bounds')
    outside=mask.copy();outside[y:y1,x:x1]=0
    if np.any(outside>0):raise ValueError('Preprocessing discards annotated structures')


def full_frame(image,mask,size):
    import cv2
    if image.shape!=mask.shape:raise ValueError('Image/mask frame mismatch')
    h,w=image.shape;factor=size/max(h,w);hh,ww=max(1,round(h*factor)),max(1,round(w*factor))
    g=cv2.resize(image,(ww,hh),interpolation=cv2.INTER_AREA if factor<1 else cv2.INTER_LINEAR)
    m=cv2.resize(mask,(ww,hh),interpolation=cv2.INTER_NEAREST)
    if not set(np.unique(mask))<=set(np.unique(m)):raise ValueError('Resolution removes a complete annotation class')
    out=np.full((size,size),255,np.uint8);truth=np.zeros((size,size),np.uint8)
    x,y=(size-ww)//2,(size-hh)//2;out[y:y+hh,x:x+ww]=g;truth[y:y+hh,x:x+ww]=m
    return out,truth


def safe_augment(g,m,rng):
    k=int(rng.integers(4));g,m=np.rot90(g,k),np.rot90(m,k)
    if rng.random()<.5:g,m=g[:,::-1],m[:,::-1]
    g=np.clip(g.astype(float)*rng.uniform(.95,1.05)+rng.uniform(-5,5),0,255).astype(np.uint8)
    return np.ascontiguousarray(g),np.ascontiguousarray(m)


def sampling_weights(counts):
    counts=np.asarray(counts,dtype=float)
    frequency=counts.sum(0)/counts.sum()
    fractions=counts/np.maximum(counts.sum(1,keepdims=True),1)
    scores=(fractions[:,1:]/np.maximum(frequency[1:],1e-5)).mean(1)
    return np.clip(scores/max(scores.mean(),1e-8),.5,2.)


def audit(output):
    from PIL import Image
    from ..datasets.example import read_jsonl
    from ..datasets.checks import FingerprintIndex,fingerprint
    from ..preparation.ingest import check_geometry
    from ..benchmark.manifest import MANIFESTS,assert_training_disjoint
    output=Path(output)
    if output.exists():raise FileExistsError('Use a new audit directory')
    output.mkdir(parents=True)
    metadata=BASE/'examples.jsonl';prepared=json.loads((BASE/'prepared.json').read_text())
    if sha(metadata)!=prepared['examplesSha256']:raise ValueError('Prepared annotation digest changed')
    examples=list(read_jsonl(metadata));held=[e for e in examples if e.split in ('validation','test')]
    held_index=FingerprintIndex([(e.exampleId,e.metadata['fingerprint']) for e in held])
    reserved=[]
    for path in MANIFESTS.glob('*.json'):
        record=json.loads(path.read_text());reserved.extend(record['examples']);reserved.extend(record.get('syntheticDiagnostics',[]))
    ids={r['id'] for r in reserved};groups={(r['dataset'],r['sourceGroup']) for r in reserved}
    held_hashes={r['imageSha256'] for r in reserved if r.get('imageSha256')}
    seen_hashes={};seen=FingerprintIndex([]);good=[];excluded=[];warnings={};inventory=[]
    for i,e in enumerate(e for e in examples if e.split=='train'):
        image=BASE/e.image.file;mask=BASE/'masks'/f'{e.exampleId}.png';reasons=[]
        try:
            errors,warn=check_geometry(e);reasons.extend(errors)
            with Image.open(image) as im:g=np.asarray(im.convert('L'))
            with Image.open(mask) as im:m=np.asarray(im)
            if g.shape!=m.shape or g.shape!=(e.image.height,e.image.width):reasons.append('Image/mask dimensions differ')
            if m.ndim!=2 or not set(np.unique(m))<=set(range(5)):reasons.append('Invalid segmentation classes')
            if reasons:raise ValueError('; '.join(reasons))
            image_sha,mask_sha=sha(image),sha(mask);fp=fingerprint(m)
            if fp!=e.metadata['fingerprint']:reasons.append('Mask fingerprint differs from frozen annotation metadata')
            if e.exampleId in ids or (e.dataset,e.sourceId) in groups or image_sha in held_hashes or held_index.near(fp):
                reasons.append('Evaluation overlap (ID/group/hash/near-layout)')
            if image_sha in seen_hashes or seen.near(fp):reasons.append('Duplicate/near-duplicate training drawing')
            counts=np.bincount(m.ravel(),minlength=5).tolist()
            # Reject unresolved source/frame problems; do not repair or modify original files.
            if reasons:raise ValueError('; '.join(reasons))
            good.append({'id':e.exampleId,'sourceGroup':e.sourceId,'image':e.image.file,'mask':f'masks/{e.exampleId}.png',
                         'imageSha256':image_sha,'maskSha256':mask_sha,'pixelCounts':counts,'fingerprint':fp})
            seen_hashes[image_sha]=e.exampleId
            seen=FingerprintIndex([(r['id'],r['fingerprint']) for r in good])
            inventory.append((image,None,e));warnings[e.exampleId]=warn
        except Exception as error:excluded.append({'id':e.exampleId,'reason':str(error)})
        if (i+1)%250==0:print('Audited training drawings',i+1,flush=True)
    assert_training_disjoint(inventory)
    if len(good)<128:raise ValueError('Insufficient verified data for bounded pilots')
    ordered=sorted(good,key=lambda r:hashlib.sha256(('pilot-v1:'+r['id']).encode()).hexdigest())
    train=ordered[:128]
    benchmark=json.loads((ROOT/'ai/benchmarks/manifests/stage2-v1.json').read_text())
    stage4_ids={r['id'] for r in benchmark['examples'][:2]}
    val_order=sorted(benchmark['examples'],key=lambda r:hashlib.sha256(('pilot-eval-v1:'+r['id']).encode()).hexdigest())
    evaluation=[r for r in val_order if r['id'] in stage4_ids]+[r for r in val_order if r['id'] not in stage4_ids][:62]
    eval_ids={r['id'] for r in evaluation}
    monitor=[r for r in val_order if r['id'] not in eval_ids][:32]
    assert not {r['id'] for r in train}&({r['id'] for r in monitor}|eval_ids)
    for r in [*monitor,*evaluation]:
        for kind in ('image','mask'):
            if sha(ROOT/'ai/datasets'/r[kind])!=r[kind+'Sha256']:raise ValueError('Evaluation file changed')
    result={'schema':'ghx.stage4b-data/1','passed':True,'source':'ResPlan derived vector renders only',
            'license':prepared['license'],'reviewFlags':prepared['reviewFlags'],'sourceVersions':prepared['sourceVersions'],
            'preparedAnnotationsSha256':sha(metadata),'reservedManifests':{p.name:sha(p) for p in MANIFESTS.glob('*.json')},
            'trainingAvailable':len(good),'trainingAudited':len(good)+len(excluded),'excluded':excluded,'warnings':warnings,
            'training':train,'monitor':monitor,'evaluation':evaluation,'allVerifiedTraining':good,
            'syntheticTraining':False,'finalTestPixelsRead':False,'independentRealOriginals':0,
            'selection':'Fixed SHA256-ordered 128-image training subset; 32 monitor and disjoint 64 evaluation drawings from existing development validation'}
    (output/'data.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('DATA AUDIT',len(good),'eligible;',len(excluded),'excluded',flush=True)
    return result
