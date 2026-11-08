"""Stage 5E provenance, full-source verification and immutable experimental pools."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import time

from PIL import Image, ImageOps
from shapely.geometry import shape, Polygon, box

from .stage5d import ROOT, CONVERTED, read, dump, sha
from .stage5d_contracts import tiles

WORK = ROOT/'.verification/stage5e'
EXPORT = ROOT/'.verification/stage5d/objects-v1'


def protected():
    for name,digest in read(WORK/'initial-state.json')['protected'].items():
        if sha(ROOT/name)!=digest:
            raise ValueError('Protected production/checkpoint changed: '+name)


def output(path):
    path=Path(path).resolve()
    if not path.is_relative_to(WORK.resolve()) or path==WORK.resolve() or path.suffix in ('.pt','.pth','.onnx'):
        raise ValueError('Use a new Stage5E research output directory')
    path.mkdir(parents=True,exist_ok=False)
    return path


def valid_training_tiles(record, side=1024, overlap=256):
    """Skip whole training tiles with partial targets; never drop only their labels."""
    result=[]
    for tile in tiles(record['image']['width'],record['image']['height'],side,overlap):
        boundary=box(*tile['bounds']);labels=[];partial=False
        for obj in record['objects']:
            polygon=shape(obj['geometry'])
            if polygon.intersection(boundary).area<=0:
                continue
            if not boundary.covers(polygon):
                partial=True;break
            labels.append(obj)
        if not partial:
            result.append({**tile,'objects':labels,'sourceId':record['sourceId']})
    return result


def conflicting_instances(records):
    """Flag duplicate/contradictory source instances; never merge original truth."""
    import numpy as np
    conflicts=[]
    for row in records.values():
        if not row['eligibleForFutureApprovedExperiment']:continue
        objects=row['objects'];b=np.asarray([o['bboxXYWH'] for o in objects],float)
        if len(b)<2:continue
        xy=b[:,:2];end=xy+b[:,2:];area=b[:,2]*b[:,3]
        inter=np.maximum(0,np.minimum(end[:,None],end[None])-np.maximum(xy[:,None],xy[None])).prod(2)
        iou=inter/np.maximum(1e-12,area[:,None]+area[None]-inter)
        for i,j in zip(*np.where(np.triu(iou>=.98,1))):
            p,q=shape(objects[i]['geometry']),shape(objects[j]['geometry']);value=p.intersection(q).area/p.union(q).area
            if value>=.98:
                conflicts.append({'sourceId':row['sourceId'],'split':row['officialSplit'],'classA':objects[i]['label'],
                    'classB':objects[j]['label'],'idA':objects[i]['id'],'idB':objects[j]['id'],'polygonIoU':value})
    return conflicts


def audit():
    from .cubicasa import phashes
    from ..datasets.example import TrainingExample
    from ..datasets.checks import fingerprint,FingerprintIndex
    protected()
    if (WORK/'readiness.json').exists():raise FileExistsError('Readiness already sealed')
    started=time.perf_counter()
    stage5d=read(ROOT/'docs/benchmarks/stage5d-v1/verification.json')
    assert stage5d['completed'] and sha(ROOT/'docs/AI_STAGE5D_RECOGNITION_REDESIGN_REPORT.md')==stage5d['reportSha256']
    summary=read(EXPORT/'summary.json')
    assert all(sha(EXPORT/name)==digest for name,digest in summary['files'].items())
    validation=read(CONVERTED/'validation.json')
    assert sha(CONVERTED/'examples.jsonl')==summary['convertedSha256']==validation['examplesSha256']
    base=Path(validation['base'])
    acquisition=read(base.parent.parent/'acquisition-stage5b-v1/acquisition.json')
    assert acquisition['archiveLicense']=='CC BY-NC-SA 4.0' and acquisition['commercialUse']=='not_allowed'
    assert acquisition['sha256']==validation['archiveSha256']
    for name,digest in validation['officialSplitHashes'].items():
        assert sha(base/name)==digest==sha(CONVERTED/name)
    records={};counts=Counter();invalid=Counter();core_sources={}
    screening_candidates=defaultdict(list)
    for image in read(EXPORT/'train.coco.json')['images']:
        screening_candidates[image['sourceId'].split('/')[0]].append(image['sourceId'])
    screening_rng=random.Random(42)
    for style in sorted(screening_candidates):
        ids=screening_candidates[style]
        ids.sort();screening_rng.shuffle(ids)
    possible={s for ids in screening_candidates.values() for s in ids[:128]}
    with (CONVERTED/'examples.jsonl').open(encoding='utf-8') as original,(EXPORT/'objects.jsonl').open(encoding='utf-8') as native:
        for index,line in enumerate(original,1):
            ex=json.loads(line);record=json.loads(next(native))
            if ex['sourceId'] in possible:core_sources[ex['sourceId']]=ex
            assert record['sourceId']==ex['sourceId'] and record['officialSplit']==ex['split']
            assert ex['datasetGroup']=='research_only' and record['commercialUse']=='not_allowed'
            assert ex['metadata']['archiveSha256']==validation['archiveSha256']
            assert sha(ex['image']['file'])==record['sourceImageSha256']==ex['metadata']['sourceImageSha256']
            assert sha(base/ex['sourceId']/'model.svg')==record['annotationSha256']==ex['metadata']['annotationSha256']
            with Image.open(ex['image']['file']) as image:
                assert image.size==(ex['image']['width'],ex['image']['height']) and image.getexif().get(274,1)==1
            source_objects={o['id']:o for o in ex['objects']}
            for obj in record['objects']:
                for part in obj['sourceParts']:
                    assert part==source_objects[part['id']] and part['cls']==obj['label']
                polygon=shape(obj['geometry']);a,b,c,d=polygon.bounds
                assert polygon.is_valid and polygon.area>0 and 0<=a<c<=ex['image']['width'] and 0<=b<d<=ex['image']['height']
                x,y,w,h=obj['bboxXYWH'];assert max(abs(a-x),abs(b-y),abs(c-x-w),abs(d-y-h))<1e-7
                assert all(Polygon(p['geometry']['points'],p['geometry'].get('holes',[])).is_valid for p in obj['sourceParts'])
                counts[ex['split']+':native:'+obj['label']]+=1
            counts[ex['split']+':sources']+=1
            invalid.update(e['reason'] for e in record['rejectedObjects'])
            records[record['sourceId']]=record
            if index%500==0:print('VERIFIED SOURCES',index,flush=True)
        assert next(native,None) is None
    assert sum(counts[s+':sources'] for s in ('train','validation','test'))==4976
    coco_count=0
    split_ids={}
    for split in ('train','validation','test'):
        coco=read(EXPORT/(split+'.coco.json'));images={i['id']:i for i in coco['images']};split_ids[split]={i['sourceId'] for i in images.values()}
        assert len(images)==len(coco['images']) and len({a['id'] for a in coco['annotations']})==len(coco['annotations'])
        for ann in coco['annotations']:
            row=records[images[ann['image_id']]['sourceId']]
            assert row['officialSplit']==split and row['eligibleForFutureApprovedExperiment']
            obj=next(o for o in row['objects'] if o['id']==ann['nativeId'])
            assert ann['bbox']==obj['bboxXYWH'] and abs(ann['area']-obj['area'])<1e-7
            assert ann['category_id']=={'door':1,'window':2}[obj['label']]
            assert ann['segmentation']==[[n for p in part['geometry']['points'] for n in p] for part in obj['sourceParts']]
            counts[split+':coco:'+obj['label']]+=1;coco_count+=1
    assert coco_count==90307 and not split_ids['train']&(split_ids['validation']|split_ids['test'])
    legacy=set(read(CONVERTED/'evaluation-selection.json')['ids'])
    assert len(legacy)==64 and not legacy&split_ids['train']
    assert all(not records[s]['knownDuplicateFamily'] for s in split_ids['train'])
    conflicts=conflicting_instances(records);conflict_ids={r['sourceId'] for r in conflicts}
    dump(WORK/'annotation-conflicts.json',{'nearIdenticalObjects':conflicts,'quarantinedSources':sorted(conflict_ids),
        'sameClassPairs':sum(r['classA']==r['classB'] for r in conflicts),
        'crossClassPairs':sum(r['classA']!=r['classB'] for r in conflicts),'sourceAnnotationsChanged':False})
    assert not legacy&conflict_ids,'Legacy benchmark annotation conflicts require review before training'
    frozen=[r for p in (ROOT/'ai/benchmarks/manifests').glob('*.json') for r in read(p)['examples']]
    reserved_hashes={r['imageSha256'] for r in frozen};reserved_ids={r['id'] for r in frozen}
    assert all(records[s]['sourceImageSha256'] not in reserved_hashes and records[s]['id'] not in reserved_ids for s in split_ids['train'])
    heldout=[r for r in validation['samples'] if r['split'] in ('test','validation')]
    assert len(heldout)==800
    hashes=[(r['id'],[int(n,16) for n in r['images']['F1_scaled.png']['rotatedPhashes']]) for r in heldout]
    reserved_index=FingerprintIndex([(r['id'],r['fingerprint']) for r in frozen if r.get('fingerprint')])
    groups=defaultdict(list)
    for sid in sorted(split_ids['train']):groups[sid.split('/')[0]].append(sid)
    rng=random.Random(42)
    for ids in groups.values():rng.shuffle(ids)
    train=[];screened=[];excluded=[];training_tiles={}
    for style in sorted(groups):
        wanted=43 if style!='high_quality_architectural' else 42
        for sid in groups[style]:
            if sid in conflict_ids:continue
            row=records[sid]
            with Image.open(row['image']['file']) as image:own=[*phashes(image),*phashes(ImageOps.mirror(image))]
            risks=[other for other,values in hashes if any((a^b).bit_count()<=8 for a in own for b in values)]
            # Compare vector-layout fingerprints to reserved cross-source data, without reading final-test pixels.
            if sid not in core_sources:raise RuntimeError('Too many screening exclusions; stop, do not silently use unchecked sources')
            ex=TrainingExample.model_validate(core_sources[sid])
            from .stage5c_data import cubi_pair
            _,mask,_=cubi_pair(ex)
            near=reserved_index.near(fingerprint(mask))
            windows=valid_training_tiles(row)
            positives=[t for t in windows if t['objects']]
            screened.append(sid)
            if risks or near or not positives:
                excluded.append({'sourceId':sid,'heldoutImageRisks':risks,'reservedLayoutRisk':bool(near),'noCompletePositiveTile':not positives});continue
            train.append(row);training_tiles[sid]=positives
            if sum(r['sourceId'].startswith(style+'/') for r in train)==wanted:break
        assert sum(r['sourceId'].startswith(style+'/') for r in train)==wanted
    monitors=[];independent=[]
    for split,target in [('validation',monitors),('test',independent)]:
        for style in sorted(groups):
            candidates=[sid for sid in sorted(split_ids[split]) if sid.startswith(style+'/') and not records[sid]['knownDuplicateFamily'] and sid not in legacy]
            rng.shuffle(candidates)
            chosen=[sid for sid in candidates if sid not in conflict_ids][:4]
            target.extend(records[sid] for sid in chosen)
    assert len(train)==128 and len(monitors)==12 and len(independent)==12
    exclusions=read(ROOT/'ai/experiments/stage5e/data-exclusions-v1.json')
    manual={r['sourceId'] for r in exclusions['manualSourceQuarantine']}
    train=[r for r in train if r['sourceId'] not in manual]
    training_tiles={sid:windows for sid,windows in training_tiles.items() if sid not in manual}
    dump(WORK/'pools.json',{'training':train,'monitoring':monitors,'independentEvaluation':independent,
        'legacyEvaluationIds':sorted(legacy),'trainingTiles':training_tiles,'seed':42,'researchOnly':True,
        'note':'Pool sizes are not optimizer exposure. No test-derived threshold selection.'})
    dump(WORK/'screening.json',{'screened':screened,'excluded':excluded,'heldoutSources':800,'relativeOrientations':8,
        'phashHammingThreshold':8,'knownDuplicateSourcesExcluded':summary['knownDuplicateSourcesQuarantinedFromTraining'],
        'limitations':'No known scoped-pool leakage; unknown building-family duplicates may remain.'})
    result={'passed':True,'convertedSources':4976,'exportedInstances':coco_count,'counts':dict(counts),'invalidNativeObjects':dict(invalid),
        'originalsUnchanged':True,'officialPartitionsUnchanged':True,'reserved64NotTraining':True,'legacyEvaluationCases':64,
        'independentEvaluationCases':12,'trainPoolImages':len(train),'monitorPoolImages':12,'knownScopedLeakage':False,
        'sourceAnnotationPolicy':'Original source aperture polygons, exact coordinates; absent/invalid classes unavailable, not negatives.',
        'ambiguousLabels':'Hinges, occlusion and symbol exhaustiveness not independently labelled. 177 invalid groups and 157 COCO-excluded sources remain withheld.',
        'license':'CC BY-NC-SA 4.0 archive / CC BY-NC 4.0 repository; research only','commercialUse':'not_allowed',
        'exportSha256':sha(EXPORT/'objects.jsonl'),'convertedSha256':sha(CONVERTED/'examples.jsonl'),
        'poolSha256':sha(WORK/'pools.json'),'seconds':time.perf_counter()-started,'trainingPerformed':False}
    dump(WORK/'readiness.json',result);protected();print('DATA READINESS PASSED',coco_count,flush=True)


if __name__=='__main__':audit()
