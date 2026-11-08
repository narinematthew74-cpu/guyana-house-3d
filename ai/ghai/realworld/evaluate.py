"""Held-out original-drawing evaluation through unchanged production inference.

Capture exact OpenCV preprocessing matrices and float32 neural output without changing
their calculations. Score in a declared full-frame <=1024px reference raster; original
images, production input resolution, preprocessing and selected checkpoint stay intact.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .cubicasa import CORE,sha
from ..datasets.example import read_jsonl,Geom,ImageInfo
from ..schemas import Geometry,SheetAnnotation
from ..benchmark.metrics import match_instances,shape,occupancy,reconstructed_wall_mask
from ..benchmark.viewer import write_viewer
from ..preparation.reconstruction import quality
from ..normalize import normalize
from ..to_house import to_house

ROOT=Path(__file__).resolve().parents[3]
NOW='2026-10-25T00:00:00Z'


def dump(path,value):Path(path).write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


def transform_points(points,transform):
    a=np.column_stack((np.asarray(points,float),np.ones(len(points))))@np.asarray(transform).T
    if np.any(np.abs(a[:,2])<1e-12):raise ValueError('Unresolved projection denominator')
    return (a[:,:2]/a[:,2,None]).tolist()


def map_annotation(ann,transform,width,height):
    objects=[]
    for o in ann.objects:
        points=o.geometry.points
        if o.geometry.type=='box':
            (x,y),(X,Y)=points;points=[[x,y],[X,y],[X,Y],[x,Y]]
        objects.append(o.model_copy(update={'geometry':Geometry(type='polygon',points=transform_points(points,transform))}))
    return ann.model_copy(update={'objects':objects,'image':ann.image.model_copy(update={'width':width,'height':height})})


def native_truth(ex,label):
    groups={}
    for o in ex.of(label):
        p=Polygon(o.geometry.points,o.geometry.holes)
        if not p.is_valid or p.area<=0:raise ValueError('Invalid native reference polygon')
        groups.setdefault(o.attributes['sourceGroupKey'],[]).append(p)
    return [(key,unary_union(parts)) for key,parts in sorted(groups.items())]


def truth_rasters(ex):
    import cv2
    masks={c:np.zeros((ex.image.height,ex.image.width),np.uint8) for c in CORE}
    outdoors=np.zeros_like(masks['wall'])
    for o in ex.objects:
        if o.cls not in CORE or not o.attributes['validation']['validPolygon']:continue
        points=[np.rint(o.geometry.points).astype(np.int32)]
        cv2.fillPoly(masks[o.cls],points,1)
        if o.cls=='room' and o.attributes.get('roomEnclosure')=='outdoor':cv2.fillPoly(outdoors,points,1)
    masks={c:m.astype(bool) for c,m in masks.items()}
    masks['wall'] &= ~(masks['door']|masks['window'])
    masks['room'] &= ~(masks['wall']|masks['door']|masks['window'])
    return masks,outdoors.astype(bool)


def pixel_scores(pred,truth,eligible):
    result={c:None for c in CORE}
    for label in CORE:
        usable=eligible[label]
        if label=='wall':usable=usable and eligible['door'] and eligible['window']
        if label=='room':usable=usable and all(eligible.values())
        if not usable:continue
        prediction=pred=={'wall':1,'door':2,'window':3,'room':4}[label];gt=truth[label]
        result[label]={'tp':int((prediction & gt).sum()),'fp':int((prediction & ~gt).sum()),'fn':int((~prediction & gt).sum())}
    return result


def detection_scores(ann,reference,eligible):
    result={c:None for c in ('door','window','room')}
    for label in result:
        if not eligible[label]:continue
        predictions=[]
        for obj in ann.objects if ann is not None else []:
            if obj.label!=label:continue
            polygon=Polygon(obj.geometry.points)
            predictions.append((obj.id,polygon if polygon.is_valid and polygon.area>0 else Polygon()))
        result[label]=match_instances(predictions,native_truth(reference,label))
    return result


def production(image,run_dir,out_dir,mpp):
    """All neural/extraction/reconstruction calculations are the existing nn.infer.run."""
    import cv2
    from ..nn import infer
    originals=(infer.small_probs,cv2.warpPerspective,cv2.warpAffine)
    captured={};events=[]
    def small(*args,**kwargs):
        output=originals[0](*args,**kwargs);captured['small']=output.copy();return output
    def perspective(src,m,dsize,*args,**kwargs):
        events.append(('perspective',np.asarray(m).copy(),src.shape,dsize))
        return originals[1](src,m,dsize,*args,**kwargs)
    def affine(src,m,dsize,*args,**kwargs):
        matrix=np.eye(3);matrix[:2]=m;events.append(('affine',matrix,src.shape,dsize))
        return originals[2](src,m,dsize,*args,**kwargs)
    infer.small_probs=small;cv2.warpPerspective=perspective;cv2.warpAffine=affine
    try:result=infer.run(image,run_dir,out_dir,mpp=mpp,house_id=out_dir.name,log=lambda *_:None)
    finally:infer.small_probs,cv2.warpPerspective,cv2.warpAffine=originals
    with np.load(out_dir/(Path(image).stem+'.replay.npz'),allow_pickle=False) as replay:
        metadata=json.loads(str(replay['meta']));prepared_shape=replay['gray0'].shape
        local_shape=replay['gray'].shape;model_shape=replay['model_input'].shape
    matrix=np.eye(3);rect=metadata.get('rect')
    if rect and rect['action']=='cropped to the sheet':
        x,y,_,_=rect['sheet'];matrix=np.array([[1,0,-x],[0,1,-y],[0,0,1.]])
    if sum(kind=='perspective' for kind,*_ in events)>1 or sum(kind=='affine' for kind,*_ in events)>1:
        raise ValueError('Unexpected preprocessing transform sequence; do not approximate registration')
    for _,m,_,_ in events:matrix=m@matrix
    local_probs=infer.probs_from_small(captured['small'],*local_shape)
    predicted=infer.predict_full_mask(local_probs,metadata['f'],(metadata['cx'],metadata['cy']),prepared_shape)
    visible=np.zeros(prepared_shape,np.uint8);x,y=metadata['cx'],metadata['cy'];h,w=model_shape
    visible[y:y+h,x:x+w]=1
    return result,predicted,visible,matrix,prepared_shape,metadata


def summarize(rows):
    pixel={};instances={}
    for label in CORE:
        scored=[r['pixel'][label] for r in rows if r['pixel'][label] is not None]
        tp,fp,fn=[sum(v[k] for v in scored) for k in ('tp','fp','fn')]
        pixel[label]={'casesScored':len(scored),'casesUnavailable':len(rows)-len(scored),'tp':tp,'fp':fp,'fn':fn,
            'precision':tp/(tp+fp) if tp+fp else None,'recall':tp/(tp+fn) if tp+fn else None,'iou':tp/(tp+fp+fn) if tp+fp+fn else None}
    for label in ('door','window','room'):
        scored=[r['nativeInstances'][label] for r in rows if r['nativeInstances'][label] is not None]
        p,g,t=[sum(v[k] for v in scored) for k in ('predicted','groundTruth','matched')]
        errors=[m['centreErrorPx'] for v in scored for m in v['matches']]
        instances[label]={'casesScored':len(scored),'predicted':p,'groundTruth':g,'matched':t,
            'precision':t/p if p else None,'recall':t/g if g else None,'f1':2*t/(p+g) if p+g else None,
            'falsePositives':p-t,'missed':g-t,'matchedCentreErrorReferencePx':float(np.mean(errors)) if errors else None}
    valid=[r for r in rows if r['houseValid']]
    def mean(values):
        v=[n for n in values if n is not None];return float(np.mean(v)) if v else None
    return {'cases':len(rows),'pixel':pixel,'nativeInstances':instances,
            'reconstruction':{'validHouses':len(valid),'houseValidRate':len(valid)/len(rows) if rows else None,
                'meanEndpointConnectivityDiagnostic':mean([r['reconstruction']['endpointConnectivityFraction'] for r in valid]),
                'meanClosedEnclosuresDiagnostic':mean([r['reconstruction']['closedWallEnclosures'] for r in valid]),
                'openingSupportErrorsAmongValid':sum(len(r['reconstruction']['openingSupportErrors']) for r in valid),
                'wallOccupancyIoU':mean([r['reconstructedWallIoU'] for r in rows]),
                'footprintAccuracy':None,'trueRoomClosureAccuracy':None,'trueWallConnectivityAccuracy':None,
                'correctOpeningWallAssociationAccuracy':None,'physicalScaleAccuracy':None},
            'executionErrors':sum(bool(r.get('executionError')) for r in rows),
            'meanInferenceWallSeconds':mean([r['seconds'] for r in rows])}


def evaluate(converted,output,*,include_pilot=True,max_seconds=2400,model_ids=None,extra_model_dirs=None,profile=False):
    import cv2,torch
    from ..nn import viz
    from ..pilots.runtime import resources
    converted,output=Path(converted),Path(output)
    if output.exists():raise FileExistsError('Use a new evaluation version')
    validation=json.loads((converted/'validation.json').read_text())
    if not validation['passed'] or sha(converted/'examples.jsonl')!=validation['examplesSha256']:
        raise ValueError('Validated annotation version changed')
    selection=json.loads((converted/'evaluation-selection.json').read_text());wanted=set(selection['ids'])
    examples={e.sourceId:e for e in read_jsonl(converted/'examples.jsonl') if e.sourceId in wanted}
    if set(examples)!=wanted or any(e.split!='test' for e in examples.values()):raise ValueError('Frozen official test examples unavailable')
    pin_path=ROOT/'ai/runs/active-model.json';pin_bytes=pin_path.read_bytes();pin=json.loads(pin_bytes)
    selected_dir=ROOT/'ai/runs'/pin['runId']
    if sha(selected_dir/'model.pt')!=pin['sha256']:raise ValueError('Production model checksum mismatch')
    models=[(pin['runId'],selected_dir,pin['sha256'],True)]
    if include_pilot:
        session_dir=ROOT/'ai/experiments/stage4b/pilot-20261025-v1';session=json.loads((session_dir/'session.json').read_text())
        pilot=next(r for r in session['experiments'] if r['variant']=='uniform');path=session_dir/pilot['id']
        if sha(path/'model.pt')!=pilot['modelSha256']:raise ValueError('Preserved pilot checksum mismatch')
        models.append((pilot['id'],path,pilot['modelSha256'],False))
    for path in extra_model_dirs or []:
        path=Path(path).resolve()
        if not path.is_relative_to((ROOT/'ai/experiments/stage5c').resolve()):raise ValueError('Isolated Stage 5C model required')
        record=json.loads((path/'run.json').read_text())
        if record.get('researchOnly') is not True or record.get('promotionAllowed') is not False:
            raise ValueError('Explicit research-only candidate provenance required')
        if sha(path/'model.pt')!=record['modelSha256']:raise ValueError('Candidate hash mismatch')
        models.append((path.name,path,record['modelSha256'],False))
    if model_ids is not None:
        models=[m for m in models if m[0] in model_ids]
        if {m[0] for m in models}!=set(model_ids):raise ValueError('Requested preserved model unavailable')
    output.mkdir(parents=True);torch.set_num_threads(4);cv2.setNumThreads(1)
    report={'schema':'ghx.stage5b-cubicasa-evaluation/1','license':'CC BY-NC-SA 4.0','researchOnly':True,
            'protocolHash':sha(converted/'evaluation-selection.json'),'annotationsSha256':validation['examplesSha256'],
            'neuralTrainingPerformed':False,'productionChanged':False,'selectedModelUnchanged':False,
            'protocol':'Unmodified production nn.infer.run on original scaled PNGs, adapt=True, max_side=2048; exact captured transforms; <=1024px whole-frame scoring only.',
            'scaleAssumption':'Illustrative max image span 15 m for conditional 3D reconstruction only; no physical scale truth.',
            'models':[],'failures':[],'referenceLimits':['No compatible independent footprint, wall graph or measured source scale.',
                'Primary room metrics collapse all Space polygons, including Outdoor, into the existing generic room class; enclosure/type recognition is not measured.',
                'Invalid/absent class references are unavailable.',
                'Canonical test families may have near duplicates across official partitions; no regional generalization claim.']}
    start=time.perf_counter();cpu=time.process_time()
    for run_id,run_dir,model_hash,is_selected in models:
        rows=[]
        for index,sid in enumerate(selection['ids']):
            snapshot=resources()
            if time.perf_counter()-start>max_seconds or snapshot['rssBytes']>3*1024**3 or snapshot['availablePhysicalBytes']<768*1024**2:
                raise RuntimeError('Evaluation resource bound exceeded; retain partial results, do not train')
            ex=examples[sid];source=Path(ex.image.file)
            if sha(source)!=ex.metadata['sourceImageSha256']:raise ValueError('Original drawing changed')
            folder=output/run_id/ex.exampleId;folder.mkdir(parents=True)
            g=cv2.imread(str(source),cv2.IMREAD_GRAYSCALE);H,W=g.shape
            factor=min(1.,1024/max(H,W));w,h=round(W*factor),round(H*factor)
            g=cv2.resize(g,(w,h),interpolation=cv2.INTER_AREA) if factor<1 else g
            scale=np.diag([w/W,h/H,1.])
            objects=[o.model_copy(update={'geometry':Geom(kind=o.geometry.kind,points=transform_points(o.geometry.points,scale),
                                        holes=[transform_points(r,scale) for r in o.geometry.holes])}) for o in ex.objects]
            reference=ex.model_copy(update={'objects':objects,'image':ImageInfo(file=str(source),width=w,height=h,rendered=False)})
            truth,outdoor=truth_rasters(reference);eligible=ex.metadata['classEligible']
            row={'id':ex.exampleId,'sourceId':sid,'kind':'real_original_cubicasa','categories':{'officialStyle':ex.metadata['officialCategory'],'partition':'official-test'},
                 'path':folder.relative_to(output).as_posix(),'house':None,'houseValid':False,'pixel':{c:None for c in CORE},
                 'nativeInstances':{c:None for c in ('door','window','room')},'reconstruction':None,'reconstructedWallIoU':0. if all(eligible[c] for c in ('wall','door','window')) else None,
                 'sourceImageSha256':ex.metadata['sourceImageSha256'],'referenceSize':[w,h],'originalSize':[W,H],
                 'unavailableReasons':ex.metadata['classIssues'],'confusion':[[0]],'seconds':0.}
            begin=time.perf_counter();ann=None;pred=np.zeros((h,w),np.uint8)
            # Pipeline failures receive missing predictions on every eligible reference,
            # rather than disappearing from the metric denominator.
            row['pixel']=pixel_scores(pred,truth,eligible)
            row['nativeInstances']=detection_scores(None,reference,eligible)
            try:
                if profile:
                    from .stage5c_profile import PhaseProfiler
                    with PhaseProfiler() as clock:
                        result,pred_prepared,seen_prepared,matrix,prepared_shape,metadata=production(source,run_dir,folder,15/max(H,W))
                    row['phaseProfile']=clock.result()
                else:
                    result,pred_prepared,seen_prepared,matrix,prepared_shape,metadata=production(source,run_dir,folder,15/max(H,W))
                inverse=scale@np.linalg.inv(matrix)
                pred=cv2.warpPerspective(pred_prepared,inverse,(w,h),flags=cv2.INTER_NEAREST,borderValue=0)
                seen=cv2.warpPerspective(seen_prepared,inverse,(w,h),flags=cv2.INTER_NEAREST,borderValue=0).astype(bool)
                original_ann=SheetAnnotation.model_validate(result['review']['annotation'])
                ann=map_annotation(original_ann,inverse,w,h)
                row['preprocessing']=result['inputPreparation'];row['originalToPreparedMatrix']=matrix.tolist()
                row['unseenTruthPixels']={c:int((truth[c]&~seen).sum()) if eligible[c] else None for c in CORE}
                row['pixel']=pixel_scores(pred,truth,eligible)
                row['nativeInstances']=detection_scores(ann,reference,eligible)
                from ..benchmark.metrics import boundary_metrics
                row['roomBoundary']=boundary_metrics(pred==4,truth['room']) if row['pixel']['room'] is not None else None
                row['wallBoundary']=boundary_metrics(pred==1,truth['wall']) if row['pixel']['wall'] is not None else None
                if row['pixel']['room'] is not None:
                    prediction=pred==4;gt=truth['room'];inside=~outdoor
                    row['enclosedRoomPixelDiagnostic']={'tp':int((prediction & gt & inside).sum()),
                        'fp':int((prediction & ~gt & inside).sum()),'fn':int((~prediction & gt & inside).sum())}
                plan=normalize([original_ann],house_id=ex.exampleId,scale_basis='Illustrative 15 m image span; actual scale unknown')
                conversion=to_house(plan,now=NOW);house=conversion.house
                row['house']=house;row['reconstruction']=quality(house);row['houseValid']=row['reconstruction']['valid']
                row['reconstruction']['deterministic']=house==to_house(plan,now=NOW).house
                if row['houseValid'] and eligible['wall'] and eligible['door'] and eligible['window']:
                    prepared_wall=reconstructed_wall_mask(house,conversion.origin_m,original_ann.metresPerPixel,prepared_shape)
                    back=cv2.warpPerspective(prepared_wall.astype(np.uint8),inverse,(w,h),flags=cv2.INTER_NEAREST,borderValue=0).astype(bool)
                    row['reconstructedWallIoU']=occupancy(back,truth['wall'])['iou']
                for key in ('walls','openings','rooms','defaults','roof'):
                    if result.get('houseModel') and house[key]!=result['houseModel'][key]:
                        raise ValueError('Diagnostic reconstruction differs from actual production geometry')
            except Exception as error:
                row['executionError']=f'{type(error).__name__}: {error}'
                # A failed conversion is retained; it does not erase already scored neural output.
                row['houseValid']=False
            row['seconds']=time.perf_counter()-begin
            Image.fromarray(g).save(folder/'input.png')
            gt_labels=np.zeros((h,w),np.uint8)
            for c,n in [('room',4),('wall',1),('window',3),('door',2)]:gt_labels[truth[c]]=n
            from ..nn.metrics import confusion
            row['confusion']=confusion(pred,gt_labels).tolist()
            row['confusionScope']='Inspection sorting only; formal class metrics use explicit per-class reference eligibility'
            Image.fromarray(viz.colorize(g,gt_labels)).save(folder/'truth.png')
            Image.fromarray(viz.draw_objects(viz.colorize(g,pred),ann)).save(folder/'prediction.png')
            difference=np.full((h,w,3),255,np.uint8)
            difference[(pred==gt_labels)&(gt_labels>0)]=(40,150,75)
            difference[(pred==0)&(gt_labels>0)]=(0,175,225)
            difference[(pred>0)&(gt_labels==0)]=(230,55,65)
            difference[(pred>0)&(gt_labels>0)&(pred!=gt_labels)]=(200,40,200)
            Image.fromarray(difference).save(folder/'difference.png')
            dump(folder/'ground-truth.json',reference.model_dump(by_alias=True,exclude_none=True))
            dump(folder/'prediction.json',ann.model_dump(by_alias=True,exclude_none=True) if ann else {})
            dump(folder/'inspection.json',row);rows.append(row)
            print('REAL EVALUATION',run_id,index+1,'/',len(selection['ids']),round(row['seconds'],2),'seconds',flush=True)
            dump(output/'partial.json',{'completedModel':run_id,'rows':rows,'productionChanged':False})
        info={'runId':run_id,'sha256':model_hash,'selected':is_selected,'examples':rows,'syntheticDiagnostics':[],
              'summary':summarize(rows),'categories':{c:summarize([r for r in rows if r['categories']['officialStyle']==c]) for c in sorted({r['categories']['officialStyle'] for r in rows})}}
        report['models'].append(info);dump(output/'results.json',report)
    assert pin_path.read_bytes()==pin_bytes and all(sha(p/'model.pt')==v for _,p,v,_ in models)
    report.update(selectedModelUnchanged=True,seconds=time.perf_counter()-start,processCpuSeconds=time.process_time()-cpu,resourcesAtEnd=resources())
    dump(output/'results.json',report);write_viewer(output,report)
    html=output/'index.html';text=html.read_text(encoding='utf-8')
    text=text.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics','original CubiCasa official-test drawings; noncommercial research')
    text=text.replace('Original rendered drawing','Original drawing (whole-frame reference resize)')
    text=text.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.',
        'CubiCasa5K, Kalervo et al. (2019), official Zenodo archive CC BY-NC-SA 4.0. Internal noncommercial research. Generic room includes annotated Outdoor spaces; unavailable classes require annotation review. 3D scale is illustrative.')
    html.write_text(text,encoding='utf-8')
    return report
