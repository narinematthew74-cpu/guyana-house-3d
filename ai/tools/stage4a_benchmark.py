"""Bounded offline preprocessing/reconstruction comparison. No training or model promotion."""
from pathlib import Path
import argparse
import hashlib
import json
import sys
import time
import numpy as np

AI=Path(__file__).resolve().parents[1];sys.path.insert(0,str(AI))


def run(output, real_count=2, synthetic_count=2):
    import cv2,torch
    from PIL import Image
    from ghai.benchmark.manifest import digest
    from ghai.datasets.example import read_jsonl
    from ghai.datasets.synthetic_adapter import sheet_to_example
    from ghai.datasets.render import rasterize_mask
    from ghai.nn.model import load_checkpoint
    from ghai.nn.infer import small_probs,probs_from_small
    from ghai.nn.metrics import confusion,from_confusion
    from ghai.nn.extract import extract
    from ghai.normalize import normalize
    from ghai.to_house import to_house
    from ghai.preparation.preprocessing import CAPTURES,METHODS,capture,prepare,restore
    from ghai.preparation.reconstruction import quality
    from ghai.nn import viz
    if output.exists():raise ValueError('Use a new versioned results directory')
    output.mkdir(parents=True);torch.set_num_threads(4);cv2.setNumThreads(1)
    manifest=json.loads((AI/'benchmarks/manifests/stage2-v1.json').read_text())
    records=manifest['examples'][:real_count]
    wanted={r['id']:r for r in records}
    base=AI/'datasets/public/commercial_compatible/resplan/prepared'
    sources=[]
    for ex in read_jsonl(base/'examples.jsonl'):
        if ex.exampleId in wanted:
            rec=wanted[ex.exampleId]
            image=AI/'datasets'/rec['image'];mask=AI/'datasets'/rec['mask']
            if ex.split!='validation' or digest(image)!=rec['imageSha256'] or digest(mask)!=rec['maskSha256']:
                raise ValueError('Frozen validation data changed')
            sources.append((ex,np.array(Image.open(image).convert('L')),np.array(Image.open(mask)),'real_geometry_rendered'))
    for i in range(synthetic_count):
        ex=sheet_to_example(400001+i,'validation',output/'generated-sources')
        sources.append((ex,np.array(Image.open(ex.image.file).convert('L')),rasterize_mask(ex),'synthetic'))
    pin=AI/'runs/active-model.json';pin_bytes=pin.read_bytes();selected=json.loads(pin_bytes)['runId']
    runs=[selected,'R20261009-103214-commercial_compatible-quick']
    model_hashes={r:digest(AI/'runs'/r/'model.pt') for r in runs}
    report={'schema':'ghx.stage4a-preprocessing/1','productionChanged':False,'trainingPerformed':False,
        'models':model_hashes,'selectedModel':selected,'sources':[{'id':e.exampleId,'group':e.sourceId,'kind':k,
        'imageSha256':hashlib.sha256(g.tobytes()).hexdigest(),'scaleBasis':e.unitsBasis} for e,g,_,k in sources],
        'captures':CAPTURES,'methods':METHODS,'rows':[],'errors':[],
        'limitations':['Small development sample; no real scans/photos or Guyanese originals.',
            'Generated capture variants are correlated and are not additional houses.',
            'Pixel labels remain registered under geometric transforms; ink-style labels retain original physical band semantics.',
            'Structural checks use inherited estimated or generator scale; not dimensional accuracy.',
            'Full independent footprint and measured user correction time unavailable.']}
    start=time.monotonic()
    for run_id in runs:
        model,ck=load_checkpoint(AI/'runs'/run_id/'model.pt');size=ck['config']['inputSize']
        for source_index,(ex,image,mask,kind) in enumerate(sources):
            for capture_name in CAPTURES:
                g,truth,capture_meta=capture(image,mask,capture_name,source_index)
                for method in METHODS:
                    key=f'{run_id}/{ex.exampleId}/{capture_name}/{method}';begin=time.monotonic()
                    try:
                        work,gt,offset,actions=prepare(g,truth,method,size)
                        small=small_probs(model,work,size)
                        local=probs_from_small(small,*work.shape)
                        probs=restore(local,gt.shape,offset);pred=probs.argmax(-1)
                        full=np.full(gt.shape,255,np.uint8);x,y=offset;h,w=work.shape;full[y:y+h,x:x+w]=work
                        row={'key':key,'model':run_id,'source':ex.exampleId,'sourceGroup':ex.sourceId,'kind':kind,
                            'capture':capture_name,'method':method,'confusion':confusion(pred,gt).tolist(),
                            'actions':actions,'captureTransform':capture_meta,'scaleAccuracy':None}
                        mpp=(ex.metresPerPixel or .02)/(2 if capture_name=='high_resolution' else .85 if capture_name=='rotated' else 1)
                        ann=extract(probs,house_id=ex.exampleId,document_id=ex.exampleId+'-L0',image_file=ex.exampleId+'.png',metres_per_pixel=mpp,gray=full)
                        try:
                            plan=normalize([ann],house_id=ex.exampleId,scale_basis='diagnostic inherited approximate scale')
                            house=to_house(plan,now='2026-10-23T00:00:00Z').house
                            row['reconstruction']=quality(house)
                            again=to_house(plan,now='2026-10-23T00:00:00Z').house
                            row['reconstruction']['deterministic']=house==again
                        except Exception as error:
                            row['reconstruction']={'valid':False,'error':str(error),'footprintIoU':None}
                        row['seconds']=time.monotonic()-begin;report['rows'].append(row)
                        if source_index==0 and capture_name in ('clean','scan','photo'):
                            directory=output/run_id/ex.exampleId/capture_name/method;directory.mkdir(parents=True,exist_ok=True)
                            Image.fromarray(full).save(directory/'prepared.png');Image.fromarray(viz.colorize(full,gt)).save(directory/'truth.png')
                            Image.fromarray(viz.colorize(full,pred)).save(directory/'prediction.png')
                    except Exception as error:
                        report['errors'].append({'key':key,'error':f'{type(error).__name__}: {error}'})
            print(run_id,ex.exampleId,'completed',round(time.monotonic()-start,1),'seconds',flush=True)
    aggregates=[]
    for run_id in runs:
        for kind in ('real_geometry_rendered','synthetic'):
            for method in METHODS:
                rows=[r for r in report['rows'] if r['model']==run_id and r['kind']==kind and r['method']==method]
                if not rows:continue
                cm=np.sum([r['confusion'] for r in rows],axis=0)
                aggregates.append({'model':run_id,'kind':kind,'method':method,'cases':len(rows),
                    'pixel':from_confusion(cm),'validReconstructionFraction':sum(r['reconstruction']['valid'] for r in rows)/len(rows),
                    'meanDisconnectedEndpoints':float(np.mean([len(r['reconstruction'].get('disconnectedEndpoints',[])) for r in rows if r['reconstruction']['valid']])) if any(r['reconstruction']['valid'] for r in rows) else None,
                    'seconds':sum(r['seconds'] for r in rows)})
    report['aggregates']=aggregates;report['seconds']=time.monotonic()-start
    assert pin.read_bytes()==pin_bytes and all(digest(AI/'runs'/r/'model.pt')==sha for r,sha in model_hashes.items())
    (output/'results.json').write_text(json.dumps(report,indent=1,allow_nan=False),encoding='utf-8')
    summary={k:v for k,v in report.items() if k!='rows'}
    (output/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False),encoding='utf-8')
    lines=['# Stage 4A preprocessing development comparison','','No production change or model promotion. Correlated capture variants; real-derived renders and synthetic sources remain separate.','',
        '| Model | Source kind | Method | Wall IoU | Door IoU | Window IoU | Room IoU | Valid reconstruction |','|---|---|---|---:|---:|---:|---:|---:|']
    for a in aggregates:
        v=a['pixel'];lines.append(f"| {a['model']} | {a['kind']} | {a['method']} | {v['wall']['iou']} | {v['door']['iou']} | {v['window']['iou']} | {v['room']['iou']} | {a['validReconstructionFraction']:.3f} |")
    lines.extend(['','Footprint accuracy, real-photo accuracy and measured user effort are unavailable.','',f"Cases scored: {len(report['rows'])}; failures: {len(report['errors'])}; seconds: {report['seconds']:.1f}."])
    (output/'summary.md').write_text('\n'.join(lines),encoding='utf-8')
    print('RESULTS',output,'cases',len(report['rows']),'errors',len(report['errors']),flush=True)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--real-count',type=int,default=2);p.add_argument('--synthetic-count',type=int,default=2)
    a=p.parse_args();result=run(a.output,a.real_count,a.synthetic_count);sys.exit(1 if result['errors'] else 0)
