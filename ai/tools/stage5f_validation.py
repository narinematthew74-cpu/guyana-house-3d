"""Prepare only the 12 monitoring drawings; never open held-out detector caches."""
from pathlib import Path
import sys,time,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from shapely.geometry import mapping,Polygon
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,dump,sha,protected,fresh,load_model,raw_infer,save_cache
from ghai.realworld.stage5e_data import CONVERTED
from ghai.realworld.stage5e_metrics import record_truth
from ghai.realworld.evaluate import production,transform_points
from ghai.realworld.stage5c_profile import PhaseProfiler
from ghai.datasets.example import TrainingExample,Geom,ImageInfo
from ghai.schemas import SheetAnnotation
from ghai.normalize import normalize
from ghai.to_house import to_house

if __name__=='__main__':
    assert read(WORK/'reproduction.json')['passed'];protected();target=WORK/'validation-v1'
    if '--resume-existing-outputs' in sys.argv:assert target.is_dir() and not (target/'results.json').exists()
    else:target=fresh(target)
    records=read(PREVIOUS/'pools.json')['monitoring'];ids={r['sourceId'] for r in records};examples={}
    with (CONVERTED/'examples.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            obj=json.loads(line)
            if obj['sourceId'] in ids:examples[obj['sourceId']]=TrainingExample.model_validate(obj)
    assert set(examples)==ids and all(ex.split=='validation' for ex in examples.values())
    pin=read(ROOT/'ai/runs/active-model.json');candidate=read(PREVIOUS/'candidate.json');model,loading=load_model();rows=[]
    monitor_path=Path(candidate['directory'])/('monitor-%03d.json'%candidate['selectedUpdates'])
    monitoring={r['sourceId']:r for r in read(monitor_path)['cases']}
    assert set(monitoring)==ids
    for i,record in enumerate(records):
        assert record['officialSplit']=='validation' and sha(record['image']['file'])==record['sourceImageSha256']
        ex=examples[record['sourceId']];folder=target/record['id']
        if (folder/'context.json').exists():rows.append(read(folder/'context.json'));continue
        if folder.exists():folder=target/(record['id']+'-resume1')
        folder.mkdir();W,H=record['image']['width'],record['image']['height']
        begin=time.perf_counter()
        with PhaseProfiler() as clock:
            result,_,_,matrix,prepared_shape,_=production(Path(record['image']['file']),ROOT/'ai/runs'/pin['runId'],folder,15/max(W,H))
        ann=SheetAnnotation.model_validate(result['review']['annotation']);converted=to_house(normalize([ann],house_id=ann.houseId),now='2026-10-25T00:00:00Z')
        if result.get('houseModel'):
            assert all(converted.house[k]==result['houseModel'][k] for k in ('walls','openings','rooms','defaults','roof'))
        inverse=np.linalg.inv(matrix);baseline=[]
        for o in ann.objects:
            if o.label not in ('door','window'):continue
            points=o.geometry.points
            if o.geometry.type=='box':(x,y),(X,Y)=points;points=[[x,y],[X,y],[X,Y],[x,Y]]
            polygon=Polygon(transform_points(points,inverse));assert o.confidence is not None
            baseline.append({'id':o.id,'label':o.label,'geometry':mapping(polygon),'bboxXYXY':list(polygon.bounds),'score':o.confidence,'scoreCalibrated':False})
        factor=min(1.,1024/max(W,H));w,h=round(W*factor),round(H*factor);scale=np.diag([w/W,h/H,1.])
        reference=ex.model_copy(update={'objects':[o.model_copy(update={'geometry':Geom(kind='polygon',points=transform_points(o.geometry.points,scale),holes=[transform_points(p,scale) for p in o.geometry.holes])}) for o in ex.objects],
            'image':ImageInfo(file=record['image']['file'],width=w,height=h,rendered=False)})
        dump(folder/'ground-truth.json',reference.model_dump(by_alias=True,exclude_none=True))
        prediction={'predictions':monitoring[record['sourceId']]['predictions'],
            'raw':monitoring[record['sourceId']]['predictions'],'retainedStage5EPredictions':True,
            'monitorFileSha256':sha(monitor_path),'note':'Already NMS0.5/cap300; only additional suppression is calibrated.'}
        assert monitoring[record['sourceId']]['truth']==record_truth(record)
        save_cache(folder/'detector.json.gz',prediction)
        context={'house':converted.house,'productionErrors':result.get('house',{}).get('errors',[]),'matrix':matrix.tolist(),'origin':list(converted.origin_m),'mpp':ann.metresPerPixel,
            'sourceId':record['sourceId'],'originalSize':[W,H],'referenceSize':[w,h],'preparedShape':list(prepared_shape),'base':str(folder)}
        row={'id':record['id'],'sourceId':record['sourceId'],'style':record['sourceId'].split('/')[0],'split':'validation',
            'image':record['image'],'size':[W,H],'truth':record_truth(record),'context':context,'baseline':baseline,
            'detectorCache':str(folder/'detector.json.gz'),'productionPerformance':clock.result(),'preparationSeconds':time.perf_counter()-begin}
        rows.append(row);dump(folder/'context.json',row);print('VALIDATION',i+1,'/12',record['sourceId'],flush=True)
    dump(target/'results.json',{'rows':rows,'modelLoading':loading,'testDataOpened':False,'trainingRuns':0,'sourceIds':sorted(ids)})
    protected();print('Validation-only contexts ready',flush=True)
