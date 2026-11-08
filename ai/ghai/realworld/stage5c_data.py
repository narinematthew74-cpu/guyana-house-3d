"""Read-only annotation audit and conservative exclusions for one research pilot."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import subprocess
import time
import zipfile
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image,ImageOps

from .cubicasa import CORE,parse,sha,local,phashes,ID_CLASSES
from .evaluate import ROOT,truth_rasters,transform_points
from ..datasets.example import read_jsonl,TrainingExample,Geom,ImageInfo
from ..datasets.checks import fingerprint,FingerprintIndex
from ..datasets.svg_frame import numbers
from ..pilots.data import full_frame

WORK=ROOT/'.verification/stage5c'
DATA=ROOT/'ai/datasets/public/research_only/cubicasa5k'
CONVERTED=DATA/'converted-stage5b-v2'
RESPLAN=ROOT/'ai/datasets/public/commercial_compatible/resplan/prepared'


def dump(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


def initialize():
    if (WORK/'initial-state.json').exists():raise FileExistsError('Stage 5C already initialized')
    previous=json.loads((ROOT/'.verification/stage5b/initial-state.json').read_text())
    for path,value in previous['protected'].items():
        if sha(ROOT/path)!=value:raise ValueError('Previously protected production input changed: '+path)
    protected=dict(previous['protected'])
    for path in (ROOT/'ai/benchmarks/manifests').glob('*.json'):protected[path.relative_to(ROOT).as_posix()]=sha(path)
    pin=json.loads((ROOT/'ai/runs/active-model.json').read_text())
    directory=ROOT.parent/'guyana-house-3d-removed-files/checkpoints';directory.mkdir(parents=True,exist_ok=True)
    path=directory/('pre-stage5c-'+time.strftime('%Y%m%d-%H%M%S')+'.zip')
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as archive:
        for name in sorted(set(names)):
            source=(ROOT/name).resolve()
            if not name or not source.is_relative_to(ROOT) or not source.is_file():continue
            if name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')) or source.suffix in ('.pt','.exe','.zip','.pyd'):continue
            archive.write(source,name)
    with zipfile.ZipFile(path) as archive:assert archive.testzip() is None
    dump(WORK/'initial-state.json',{'protected':protected,'selected':pin,'sourceCheckpoint':str(path),'sourceCheckpointSha256':sha(path),
        'authorization':'Stage 5C user approval: one bounded research-only pilot after data and baseline gates; no model promotion',
        'maxTrainingRuns':1,'maxOptimizerUpdates':12,'maxTrainingSeconds':120})
    print('Stage 5C production/model/source checkpoint created',flush=True)


def assert_protected():
    initial=json.loads((WORK/'initial-state.json').read_text())
    for path,value in initial['protected'].items():
        if sha(ROOT/path)!=value:raise ValueError('Protected production/evaluation input changed: '+path)
    return initial


def cubi_pair(ex,size=256):
    """Whole-frame letterbox, native annotation pixels, no adaptive crop."""
    import cv2
    with Image.open(ex.image.file) as im:g=np.asarray(im.convert('L'))
    h,w=g.shape;f=size/max(h,w);ww,hh=round(w*f),round(h*f);x,y=(size-ww)//2,(size-hh)//2
    # Match the actual rounded raster dimensions, not an approximate scalar.
    matrix=np.array([[ww/w,0,x],[0,hh/h,y],[0,0,1.]])
    objects=[o.model_copy(update={'geometry':Geom(kind=o.geometry.kind,points=transform_points(o.geometry.points,matrix),
                 holes=[transform_points(r,matrix) for r in o.geometry.holes])}) for o in ex.objects]
    scaled=ex.model_copy(update={'objects':objects,'image':ImageInfo(file=ex.image.file,width=size,height=size,rendered=False)})
    masks,_=truth_rasters(scaled);mask=np.zeros((size,size),np.uint8)
    for label,n in [('room',4),('wall',1),('window',3),('door',2)]:mask[masks[label]]=n
    image=np.full((size,size),255,np.uint8);image[y:y+hh,x:x+ww]=cv2.resize(g,(ww,hh),interpolation=cv2.INTER_AREA if f<1 else cv2.INTER_LINEAR)
    return image,mask,matrix


def rejected_details(base,rows):
    result=[]
    for row in rows:
        if row['annotationValid'] or row['id']=='high_quality_architectural/13044':continue
        text=(base/row['id']/'model.svg').read_text(encoding='utf-8-sig');faults=[]
        def walk(node,path,label,parent_semantic=False):
            gid,cls=node.get('id',''),node.get('class','').strip();first=cls.split()[0] if cls else ''
            semantic=local(node.tag)=='g' and (gid in ID_CLASSES or first in ('Space','FixedFurniture','Stairs','Stair','Column','Wall','Door','Window','Railing'))
            if semantic:label=cls or gid
            if local(node.tag)=='polygon' and parent_semantic:
                values=numbers(node.get('points'))
                points=list(zip(values[::2],values[1::2]))
                if points and points[0]==points[-1]:points.pop()
                if len(values)%2 or len(points)<3:
                    faults.append({'xmlPath':path,'sourceLabel':label,'coordinateValues':len(values),
                        'verticesAfterClosingPointRemoval':len(points),'uniqueVertices':len(set(points)),
                        'reason':'Malformed coordinate list or fewer than three polygon vertices; excluded, never repaired'})
            for i,child in enumerate(node):walk(child,path+'.'+str(i),label,semantic)
        walk(ET.fromstring(text),'svg','unknown')
        assert faults,'Rejected-source cause needs further investigation: '+row['id']
        result.append({'sourceId':row['id'],'split':row['split'],'originalErrors':row['errors'],
                       'annotationSha256':sha(base/row['id']/'model.svg'),'faults':faults,'disposition':'quarantined; no pilot use'})
    assert len(result)==23
    return result


def raw_hashes(path):
    with Image.open(path) as image:
        a=phashes(image);b=phashes(ImageOps.mirror(image))
    return [int(v) for v in a+b]


def audit():
    import cv2
    from ..benchmark.manifest import assert_training_disjoint
    cv2.setNumThreads(1);initial=assert_protected();start=time.monotonic()
    if (WORK/'readiness.json').exists():raise FileExistsError('Readiness already sealed')
    validation=json.loads((CONVERTED/'validation.json').read_text());base=Path(validation['base'])
    receipt=json.loads((DATA/'acquisition-stage5b-v1/acquisition.json').read_text())
    assert receipt['archiveLicense']=='CC BY-NC-SA 4.0' and receipt['commercialUse']=='not_allowed'
    assert receipt['sha256']==validation['archiveSha256']
    assert sha(CONVERTED/'examples.jsonl')==validation['examplesSha256']
    for name,value in validation['officialSplitHashes'].items():assert sha(base/name)==value and sha(CONVERTED/name)==value
    proposal=json.loads((ROOT/'ai/experiments/stage5b/partition-proposal-v1.json').read_text())
    keep={r['sourceId'] for role in ('cubicasaTraining','cubicasaMonitoring','cubicasaEvaluation') for r in proposal[role]}
    selected={};unmapped=Counter();partial=Counter();checked=0;core_objects=0
    rows={r['id']:r for r in validation['samples']}
    for ex in read_jsonl(CONVERTED/'examples.jsonl'):
        folder=base/ex.sourceId
        assert ex.datasetGroup=='research_only' and ex.split==rows[ex.sourceId]['split']
        assert Path(ex.image.file).resolve()==(folder/'F1_scaled.png').resolve()
        assert sha(folder/'model.svg')==ex.metadata['annotationSha256']
        assert sha(folder/'F1_scaled.png')==ex.metadata['sourceImageSha256']
        objects,metadata=parse((folder/'model.svg').read_text(encoding='utf-8-sig'),ex.sourceId,ex.image.width,ex.image.height)
        assert objects==ex.objects,'Converted/source object mismatch: '+ex.sourceId
        assert metadata['classIssues']==ex.metadata['classIssues']
        assert {c:not metadata['classIssues'][c] for c in CORE}==ex.metadata['classEligible']
        for obj in objects:
            if obj.cls not in CORE:unmapped[obj.sourceLabel]+=1
            else:core_objects+=1
        partial.update(c for c in CORE if metadata['classIssues'][c])
        if ex.sourceId in keep:selected[ex.sourceId]=ex
        checked+=1
        if checked%500==0:print('ANNOTATIONS VERIFIED',checked,flush=True)
    assert checked==4976 and set(selected)==keep
    large=TrainingExample.model_validate_json((ROOT/'.verification/stage5b/large-source-v2/example.json').read_text())
    objects,_=parse((base/large.sourceId/'model.svg').read_text(encoding='utf-8-sig'),large.sourceId,large.image.width,large.image.height)
    assert objects==large.objects
    assert large.sourceId not in keep
    dump(WORK/'rejected-examples.json',rejected_details(base,validation['samples']))
    # Quarantine complete candidate families, even same-partition candidates; no
    # optimistic "different enough" decisions are needed for this small pilot.
    quarantine={x for pair in validation['possibleDuplicates'] for x in (pair['a'],pair['b'])}
    train=[r for r in proposal['cubicasaTraining'] if r['sourceId'] not in quarantine]
    monitors=[r for r in proposal['cubicasaMonitoring'] if r['sourceId'] not in quarantine]
    assert len(monitors)==32 and len(proposal['cubicasaEvaluation'])==64
    for row in train+monitors:
        ex=selected[row['sourceId']]
        assert all(ex.metadata['classEligible'].values()) and not rows[ex.sourceId]['errors']
    # Screen mirrored/rotated raw drawings across ALL official validation/test
    # sources. ResPlan's reserved final-test images remain unread: source layout
    # fingerprints from the existing frozen ledgers cover those identities.
    heldout=[r for r in rows.values() if r['split'] in ('validation','test')]
    refhash=[];refids=[]
    for row in heldout:
        refhash.append(raw_hashes(base/row['id']/'F1_scaled.png'));refids.append(row['id'])
    refhash=np.array(refhash,dtype=np.uint64);risks=[];pairs={};selected_fingerprints={}
    for row in train:
        sid=row['sourceId'];ex=selected[sid];image,mask,_=cubi_pair(ex)
        pairs[('cubicasa',sid)]=(image,mask);selected_fingerprints[sid]=fingerprint(mask)
        hashes=np.array(raw_hashes(ex.image.file),dtype=np.uint64)
        distances=np.bitwise_count(refhash[:,:,None]^hashes[None,None,:]).min(axis=(1,2))
        for index in np.flatnonzero(distances<=8):risks.append({'trainingDataset':'cubicasa','trainingId':sid,'heldoutDataset':'cubicasa','heldoutId':refids[index],'method':'eight-orientation raw pHash <=8','distance':int(distances[index])})
        assert_training_disjoint([(Path(ex.image.file),None,ex)])
    reserved=[]
    for path in (ROOT/'ai/benchmarks/manifests').glob('*.json'):
        reserved.extend(r for r in json.loads(path.read_text()).get('examples',[]) if r.get('fingerprint'))
    index=FingerprintIndex([(r['id'],r['fingerprint']) for r in reserved])
    for sid,fp in selected_fingerprints.items():
        for ident,distance in index.near(fp):risks.append({'trainingDataset':'cubicasa','trainingId':sid,'heldoutDataset':'resplan','heldoutId':ident,'method':'existing source-layout fingerprint','distance':distance})
    old=json.loads((ROOT/'.verification/stage4b/data-audit/data.json').read_text())
    resplan_train=proposal['resplanTraining']
    for row in resplan_train:
        image=RESPLAN/row['image'];mask=RESPLAN/row['mask']
        assert sha(image)==row['imageSha256'] and sha(mask)==row['maskSha256']
        with Image.open(image) as im:g=np.asarray(im.convert('L'))
        with Image.open(mask) as im:m=np.asarray(im)
        pairs[('resplan',row['id'])]=full_frame(g,m,256)
        if index.near(row['fingerprint']):raise ValueError('Existing retention data overlaps reserved layout')
        hashes=np.array(raw_hashes(image),dtype=np.uint64)
        distances=np.bitwise_count(refhash[:,:,None]^hashes[None,None,:]).min(axis=(1,2))
        for i in np.flatnonzero(distances<=8):risks.append({'trainingDataset':'resplan','trainingId':row['id'],'heldoutDataset':'cubicasa','heldoutId':refids[i],'method':'eight-orientation raw pHash <=8','distance':int(distances[i])})
    # Reviewable exclusions are conservative, not a claim of certified global
    # family independence. No identified risk may survive in the scoped pilot.
    bad_cubi={r['trainingId'] for r in risks if r['trainingDataset']=='cubicasa'}
    bad_resplan={r['trainingId'] for r in risks if r['trainingDataset']=='resplan'}
    train=[r for r in train if r['sourceId'] not in bad_cubi]
    resplan_train=[r for r in resplan_train if r['id'] not in bad_resplan]
    assert len(train)>=24 and len(resplan_train)>=24,'Too little leakage-screened data; do not train'
    assert not {r['sourceId'] for r in train}&{r['sourceId'] for r in monitors+proposal['cubicasaEvaluation']}
    dump(WORK/'duplicate-exclusions.json',{'allPriorCandidates':validation['possibleDuplicates'],'quarantinedSourceIds':sorted(quarantine),
        'additionalPilotRisks':risks,'disposition':'Exclude implicated training sources without changing official partitions',
        'remainingKnownTrainingLeakage':0,'familyIndependenceCertified':False,'noReservedResplanFinalTestPixelsRead':True})
    array_dir=WORK/'pilot-inputs';array_dir.mkdir(parents=True)
    records=[];monitor_records=[]
    for source,values,role in [('cubicasa',train,'train'),('resplan',resplan_train,'train'),('cubicasa',monitors,'monitor'),('resplan',proposal['resplanMonitoring'],'monitor')]:
        for row in values:
            sid=row['sourceId'] if source=='cubicasa' else row['id']
            if source=='cubicasa':g,m,transform=cubi_pair(selected[sid])
            else:
                image=ROOT/'ai/datasets'/row['image'] if role=='monitor' else RESPLAN/row['image']
                mask=ROOT/'ai/datasets'/row['mask'] if role=='monitor' else RESPLAN/row['mask']
                assert sha(image)==row['imageSha256'] and sha(mask)==row['maskSha256']
                with Image.open(image) as im:g=np.asarray(im.convert('L'))
                with Image.open(mask) as im:m=np.asarray(im)
                g,m=full_frame(g,m,256);transform=None
            file=array_dir/(source+'-'+sid.replace('/','-')+'.npz')
            assert not file.exists();np.savez_compressed(file,image=g,mask=m)
            r={'dataset':source,'sourceId':sid,'role':role,'file':str(file),'sha256':sha(file),
               'pixelCounts':np.bincount(m.ravel(),minlength=5).tolist(),'originalToLetterbox':transform.tolist() if transform is not None else None}
            (records if role=='train' else monitor_records).append(r)
    assert_protected()
    report={'schema':'ghx.stage5c-readiness/1','passed':True,'trainingScope':'one approved bounded research pilot only',
        'researchOnly':True,'commercialUse':'not_allowed','license':'CC BY-NC-SA 4.0','productionPromotionAllowed':False,
        'convertedAnnotationsReverified':4977,'mainAnnotationsSha256':validation['examplesSha256'],
        'rejectedExamples':23,'rejectedDisposition':'All excluded; original files unchanged','partiallyUnavailableClasses':dict(partial),
        'nonProductionSourceLabels':dict(unmapped),'coreObjectsReverified':core_objects,
        'training':records,'monitoring':monitor_records,'evaluation':proposal['cubicasaEvaluation'],
        'officialPartitionsUnchanged':True,'reservedCubicasaSources':800,'knownPilotLeakageAfterExclusions':0,
        'duplicateExclusionsSha256':sha(WORK/'duplicate-exclusions.json'),
        'limitations':['Duplicate screening plus conservative exclusions is not certified global building-family independence.',
            'Generic Space includes Outdoor; no room semantic/enclosure prediction.',
            'Missing class annotations are never treated as verified negatives; use complete-core pilot sources only.',
            'Unsupported stairs/columns/furniture labels remain source metadata, not new model output classes.'],
        'seconds':time.monotonic()-start}
    dump(WORK/'readiness.json',report);print('READINESS PASSED',len(records),'training',len(monitor_records),'monitor examples',flush=True)
