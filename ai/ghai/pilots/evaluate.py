"""Identical-input model comparisons using existing recognition/extraction/3D metrics."""
from pathlib import Path
import json
import time
import numpy as np
from .data import ROOT,BASE,sha
from .train import dump


def instance_metrics(ann,ex):
    from ..benchmark.metrics import match_instances,shape
    result={};unavailable={}
    for label in ('door','window','room'):
        ground=ex.of(label)
        invalid=[]
        for o in ground:
            from shapely.geometry import Polygon,box
            p=box(*o.geometry.points[0],*o.geometry.points[1]) if o.geometry.kind=='box' else Polygon(o.geometry.points,o.geometry.holes)
            if not p.is_valid or p.is_empty or any(x<0 or y<0 or x>ex.image.width or y>ex.image.height for x,y in o.geometry.points):invalid.append(o.id)
        if invalid:
            result[label]=None;unavailable[label]={'reason':'Invalid or out-of-frame source annotation; native instance metric not scored','objectIds':invalid};continue
        result[label]=match_instances([(o.id,shape(o.geometry.points,o.geometry.type)) for o in ann.objects if o.label==label],
            [(o.id,shape(o.geometry.points,o.geometry.kind,o.geometry.holes)) for o in ground])
    return result,unavailable


def infer(model,config,image,mask,ex,directory):
    from PIL import Image
    from ..nn.infer import small_probs,probs_from_small
    from ..nn.extract import extract
    from ..nn.metrics import confusion
    from ..nn import viz
    from ..benchmark.metrics import boundary_metrics,reconstructed_wall_mask,occupancy
    from ..normalize import normalize
    from ..to_house import to_house
    from ..preparation.reconstruction import quality
    g=np.asarray(Image.open(image).convert('L'));truth=np.asarray(Image.open(mask)) if isinstance(mask,Path) else mask
    probs=probs_from_small(small_probs(model,g,config['inputSize']),*g.shape);pred=probs.argmax(-1)
    ann=extract(probs,house_id=ex.exampleId,document_id=ex.exampleId+'-L0',image_file=ex.exampleId+'.png',metres_per_pixel=ex.metresPerPixel,gray=g)
    native,unavailable=instance_metrics(ann,ex)
    row={'id':ex.exampleId,'confusion':confusion(pred,truth).tolist(),'nativeInstances':native,
         'nativeMetricUnavailable':unavailable,'wallBoundary':boundary_metrics(pred==1,truth==1),
         'roomBoundary':boundary_metrics(pred==4,truth==4),'house':None,'houseValid':False,'errors':[],
         'buildingFootprintIoU':None,'correctWallAssociationAccuracy':None,
         'referenceLimits':'No independently reviewed complete footprint/support-wall truth. Scale inherited from dataset; often estimated.'}
    try:
        plan=normalize([ann],house_id=ex.exampleId);converted=to_house(plan,now='2026-10-25T00:00:00Z')
        house=converted.house;row['reconstruction']=quality(house);row['house']=house;row['houseValid']=row['reconstruction']['valid']
        row['reconstruction']['deterministic']=house==to_house(plan,now='2026-10-25T00:00:00Z').house
        wallmask=reconstructed_wall_mask(house,converted.origin_m,ex.metresPerPixel,truth.shape)
        row['reconstructedWalls']=occupancy(wallmask,truth==1)
    except Exception as error:
        row['errors'].append(f'{type(error).__name__}: {error}')
        row['reconstruction']={'valid':False,'error':str(error),'footprintIoU':None}
        row['reconstructedWalls']={'iou':0. if (truth==1).any() else None}
    directory.mkdir(parents=True,exist_ok=False)
    Image.fromarray(g).save(directory/'input.png');Image.fromarray(viz.colorize(g,truth)).save(directory/'truth.png')
    Image.fromarray(viz.draw_objects(viz.colorize(g,pred),ann)).save(directory/'prediction.png')
    # Viewer expects green/cyan/red/magenta difference legend; use its established convention.
    difference=np.full((*pred.shape,3),255,np.uint8)
    difference[(truth==pred)&(truth>0)]=(40,150,75);difference[(truth>0)&(pred==0)]=(0,175,225)
    difference[(truth==0)&(pred>0)]=(230,55,65);difference[(truth>0)&(pred>0)&(truth!=pred)]=(200,40,200)
    Image.fromarray(difference).save(directory/'difference.png')
    dump(directory/'prediction.json',ann.model_dump(by_alias=True,exclude_none=True));dump(directory/'ground-truth.json',ex.model_dump(by_alias=True,exclude_none=True))
    return row


def summarize(rows):
    from ..nn.metrics import from_confusion
    def average(values):
        a=[v for v in values if v is not None];return float(np.mean(a)) if a else None
    result={'cases':len(rows),'pixel':from_confusion(np.sum([r['confusion'] for r in rows],axis=0)),'nativeInstances':{}}
    for label in ('door','window','room'):
        native=[r['nativeInstances'][label] for r in rows if r['nativeInstances'][label] is not None]
        p,g,t=[sum(r[k] for r in native) for k in ('predicted','groundTruth','matched')]
        result['nativeInstances'][label]={'casesScored':len(native),'casesUnavailable':len(rows)-len(native),
            'predicted':p,'groundTruth':g,'matched':t,'precision':t/p if p else None,'recall':t/g if g else None,
            'f1':2*t/(p+g) if p+g else None,'falsePositives':p-t,'missed':g-t,
            'matchedCentreErrorPx':average([m['centreErrorPx'] for r in native for m in r['matches']])}
    valid=[r for r in rows if r['houseValid']]
    result['reconstruction']={'houseValidRate':len(valid)/len(rows),
        'structuralDiagnosticPassRate':sum(r['reconstruction'].get('structuralDiagnosticsPassed',False) for r in rows)/len(rows),
        'meanEndpointConnectivityFraction':average([r['reconstruction'].get('endpointConnectivityFraction') for r in valid]),
        'meanDisconnectedEndpoints':average([len(r['reconstruction'].get('disconnectedEndpoints',[])) for r in valid]),
        'invalidRoomPolygons':sum(len(r['reconstruction'].get('invalidRoomIds',[])) for r in valid),
        'meanClosedWallEnclosures':average([r['reconstruction'].get('closedWallEnclosures') for r in valid]),
        'openingSupportErrors':sum(len(r['reconstruction'].get('openingSupportErrors',[])) for r in valid),
        'meanRoomVertexWallDistanceM':average([r['reconstruction'].get('roomVertexWallDistanceMeanM') for r in valid]),
        'reconstructedWallOccupancyIoU':average([r['reconstructedWalls']['iou'] for r in rows]),
        'deterministicAmongValid':all(r['reconstruction'].get('deterministic') for r in valid) if valid else None,
        'buildingFootprintIoU':None,'footprintReason':'Independent compatible footprint annotations unavailable',
        'correctSupportingWallAccuracy':None,'absoluteDimensionAccuracy':None}
    result['roomBoundaryMeanDistancePx']=average([r['roomBoundary']['meanDistancePx'] for r in rows])
    return result


def evaluate(data_path,session_path,output,model_ids=None):
    import cv2,torch
    from ..datasets.example import read_jsonl
    from ..datasets.synthetic_adapter import sheet_to_example
    from ..datasets.render import rasterize_mask
    from ..nn.model import load_checkpoint
    from ..benchmark.viewer import write_viewer
    output=Path(output)
    if output.exists():raise FileExistsError('Use a new evaluation version')
    output.mkdir(parents=True);torch.set_num_threads(4);cv2.setNumThreads(1);torch.use_deterministic_algorithms(True)
    data=json.loads(Path(data_path).read_text());session=json.loads(Path(session_path).read_text())
    initial=json.loads((ROOT/'.verification/stage4b/initial-state.json').read_text())
    examples={e.exampleId:e for e in read_jsonl(BASE/'examples.jsonl')}
    sources=[]
    for r in data['evaluation']:
        image,mask=ROOT/'ai/datasets'/r['image'],ROOT/'ai/datasets'/r['mask']
        if sha(image)!=r['imageSha256'] or sha(mask)!=r['maskSha256']:raise ValueError('Frozen evaluation input changed')
        sources.append((examples[r['id']],image,mask,'real_geometry_rendered',r['categories']))
    for i in range(2):
        ex=sheet_to_example(400001+i,'validation',output/'generated-source')
        frozen=ROOT/f'ai/benchmarks/assets/stage4a-v1/synth-{400001+i}.png'
        if sha(Path(ex.image.file))!=sha(frozen):raise ValueError('Frozen synthetic source changed')
        sources.append((ex,Path(ex.image.file),rasterize_mask(ex),'synthetic',{'kind':'synthetic','rooms':'generated'}))
    selected=initial['selected'];models=[(selected['runId'],ROOT/'ai/runs'/selected['runId']/'model.pt',True)]
    for record in session['experiments']:
        path=Path(session_path).parent/record['id']/'model.pt'
        if path.exists():
            if sha(path)!=record['modelSha256']:raise ValueError('Candidate checkpoint digest mismatch')
            models.append((record['id'],path,False))
    # A saved first-epoch uniform control gives the stopped weighting experiment
    # a matched-epoch reference without spending any additional training compute.
    if session.get('stopped'):
        control=next((r for r in session['experiments'] if r['variant']=='uniform'),None)
        if control:
            path=Path(session_path).parent/control['id']/'epoch-1.pt'
            expected=next(c['sha256'] for c in control['checkpoints'] if c['file']=='epoch-1.pt')
            if sha(path)!=expected:raise ValueError('Matched-epoch reference checksum mismatch')
            models.append((control['id']+'-epoch1-reference',path,False))
    if model_ids is not None:
        models=[m for m in models if m[0] in model_ids]
        if {m[0] for m in models}!=set(model_ids):raise ValueError('Requested evaluation model unavailable')
    result={'schema':'ghx.stage4b-evaluation/1','models':[],'failures':[],'selectedModelUnchanged':False,
        'protocolHash':sha(Path(data_path)),'dataSha256':sha(Path(data_path)),'productionPreprocessingChanged':False,
        'neuralProtocol':'Existing small_probs/probs_from_small, full original frame, no adaptive production cropping, identical for all models',
        'limitations':['Existing development-validation geometry renders, not independent real originals or Guyanese plans.',
                       'Native instance metrics omitted per class when source polygons are invalid/out of frame.',
                       'Footprint, support-wall association and absolute dimension accuracy lack independently reviewed ground truth.']}
    start=time.monotonic()
    for run_id,path,selected_flag in models:
        model,ck=load_checkpoint(path);rows=[]
        for i,(ex,image,mask,kind,categories) in enumerate(sources):
            begin=time.monotonic();directory=output/run_id/ex.exampleId
            row=infer(model,ck['config'],image,mask,ex,directory)
            row.update(kind=kind,categories=categories,path=directory.relative_to(output).as_posix(),seconds=time.monotonic()-begin)
            rows.append(row);dump(directory/'inspection.json',row)
            if (i+1)%16==0:print('EVALUATION',run_id,i+1,'/',len(sources),flush=True)
        real=[r for r in rows if r['kind']=='real_geometry_rendered'];synthetic=[r for r in rows if r['kind']=='synthetic']
        info={'runId':run_id,'sha256':sha(path),'selected':selected_flag,'examples':rows,'syntheticDiagnostics':[],
              'summary':{'real_geometry_rendered':summarize(real),'synthetic':summarize(synthetic)},
              'categories':{k:summarize([r for r in real if r['categories']['rooms']==k]) for k in sorted({r['categories']['rooms'] for r in real})}}
        result['models'].append(info);dump(output/'results.json',result)
        print('EVALUATED',run_id,round(time.monotonic()-start,1),'seconds',flush=True)
    for path,value in initial['protected'].items():
        if sha(ROOT/path)!=value:raise ValueError(f'Protected input changed: {path}')
    result['selectedModelUnchanged']=True;result['seconds']=time.monotonic()-start
    dump(output/'results.json',result);write_viewer(output,result)
    viewer=output/'index.html';text=viewer.read_text(encoding='utf-8')
    text=text.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics','held-out diagnostic cases (source kind is shown in metadata)')
    text=text.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.',
        'Ground truth: 64 ResPlan derived-geometry renders (CC BY 4.0, Abouagour et al.) and two project-owned synthetic drawings. Metrics keep these cohorts separate.')
    viewer.write_text(text,encoding='utf-8')
    summary={**result,'models':[{k:v for k,v in m.items() if k!='examples'} for m in result['models']]}
    dump(output/'summary.json',summary)
    return result
