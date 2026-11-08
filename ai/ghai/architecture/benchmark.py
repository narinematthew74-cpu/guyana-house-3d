"""Read-only geometry benchmark on cached selected-model outputs; no optimizer.

Cached full-frame inputs isolate geometry effects. They are not a replay of adaptive
production preprocessing. A separate four-source full-production smoke is provided.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import time

import numpy as np
from PIL import Image, ImageDraw

from .reasoning import propose, preview, diagnostics, canonical, _anchor
from ..benchmark.manifest import digest
from ..benchmark.metrics import occupancy, reconstructed_wall_mask, shape
from ..benchmark.viewer import write_viewer
from ..datasets.example import TrainingExample
from ..normalize import normalize
from ..schemas import SheetAnnotation
from ..to_house import to_house
from ..pilots.evaluate import summarize, instance_metrics

ROOT = Path(__file__).resolve().parents[3]
NOW = '2026-10-25T00:00:00Z'


def dump(path, value):
    Path(path).write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


def anchors_for(ann, frame):
    anchors={};origin=frame['originM'];mpp=frame['metresPerPixel']
    for obj in ann.objects:
        bindings=frame['bindings'].get(obj.id,{}).get('openings',[])
        if obj.label not in ('door','window') or not bindings:
            continue
        xs,ys=zip(*obj.geometry.points);x,y=(min(xs)+max(xs))/2,(min(ys)+max(ys))/2
        # Existing detector boxes carry an approximate along-wall axis, not a trained angle.
        axis=[1,0] if max(xs)-min(xs)>=max(ys)-min(ys) else [0,1]
        for oid in bindings:
            anchors[oid]={'centreM':[x*mpp-origin[0],y*mpp-origin[1]],
                          'axis':axis,'sourceObjectId':obj.id}
    return anchors


def opening_errors(house, ann, ex, frame, row):
    """Position errors conditional on the original native source-instance matches."""
    walls={w['id']:w for w in house['walls']};ops={o['id']:o for o in house['openings']}
    truth={o.id:o for o in ex.objects};errors=[]
    for label in ('door','window'):
        metrics=row['nativeInstances'].get(label)
        if metrics is None:
            continue
        for match in metrics['matches']:
            ids=frame['bindings'].get(match['prediction'],{}).get('openings',[])
            if len(ids)!=1 or ids[0] not in ops:
                continue
            p=_anchor(ops[ids[0]],walls)
            if p is None:
                continue
            gt=truth[match['truth']];centre=shape(gt.geometry.points,gt.geometry.kind,gt.geometry.holes).centroid
            pixel=[(p[i]+frame['originM'][i])/frame['metresPerPixel'] for i in (0,1)]
            errors.append({'label':label,'sourcePredictionId':match['prediction'],'truthId':gt.id,
                           'openingId':ids[0],'centreErrorPx':float(np.linalg.norm(np.array(pixel)-[centre.x,centre.y]))})
    return errors


def simulate(house, bundle):
    selected=[];rejected=[]
    for p in bundle['proposals']:
        try:
            preview(house,bundle,[*selected,p['id']],reviewer='automated-benchmark-not-human-approval',timestamp=NOW)
            selected.append(p['id'])
        except ValueError as e:
            rejected.append({'proposalId':p['id'],'reason':str(e)})
    result,history=preview(house,bundle,selected,reviewer='automated-benchmark-not-human-approval',timestamp=NOW)
    return result,history,rejected


def run(output, *, oracle_count=12):
    import cv2
    from ..datasets.render import rasterize_mask
    from ..nn.extract import extract, one_hot
    output=Path(output)
    if output.exists():
        raise FileExistsError('New versioned benchmark directory required')
    if not 0 <= oracle_count <= 12:
        raise ValueError('Oracle diagnostic budget is at most 12 cases')
    output.mkdir(parents=True);cv2.setNumThreads(1)
    cached=ROOT/'.verification/stage4b/evaluation-final'
    source=json.loads((cached/'results.json').read_text())
    model=next(m for m in source['models'] if m['selected'])
    pin=json.loads((ROOT/'ai/runs/active-model.json').read_text())
    if model['runId']!=pin['runId'] or digest(ROOT/'ai/runs'/pin['runId']/'model.pt')!=model['sha256']:
        raise ValueError('Selected production checkpoint differs from cached evaluation')
    audit=json.loads((ROOT/'.verification/stage4b/data-audit/data.json').read_text())
    masks={r['id']:r for r in audit['evaluation']}
    oracle_ids={r['id'] for r in sorted(model['examples'],key=lambda r:(r['kind']!='synthetic',r['id']))[:oracle_count]}
    original=copy.deepcopy(model);original['runId']='selected-model-cached-full-frame';original['examples']=[]
    candidate=copy.deepcopy(original);candidate['runId']='review-only-geometry-preview';candidate['selected']=False
    report={'schema':'ghx.stage5a-benchmark/1','selectedModelSha256':model['sha256'],
            'sourceResultsSha256':digest(cached/'results.json'),'neuralTrainingPerformed':False,
            'productionChanged':False,'originalDrawingCount':0,'sealedFinalTestOpened':False,
            'protocol':'Cached full-frame Stage 4B selected-model outputs; identical objects and pixels. Geometry-only review simulation.',
            'cases':[],'oracleDiagnostics':[],'sourceHashes':{},'baselineSummary':model['summary']}
    begin=time.perf_counter()
    for n,r in enumerate(model['examples']):
        directory=output/'cases'/r['id'];directory.mkdir(parents=True)
        src=cached/r['path'];ann=SheetAnnotation.model_validate_json((src/'prediction.json').read_text())
        ex=TrainingExample.model_validate_json((src/'ground-truth.json').read_text())
        g=np.array(Image.open(src/'input.png').convert('L'))
        if r['kind']=='real_geometry_rendered':
            record=masks[r['id']]
            image=ROOT/'ai/datasets'/record['image'];mask=ROOT/'ai/datasets'/record['mask']
            if digest(image)!=record['imageSha256'] or digest(mask)!=record['maskSha256']:
                raise ValueError('Frozen development image/mask changed')
            if not np.array_equal(g,np.array(Image.open(image).convert('L'))):
                raise ValueError('Cached image mismatch')
            truth=np.array(Image.open(mask))
        else:
            frozen=ROOT/'ai/benchmarks/assets/stage4a-v1'/f'synth-{r["id"].split("-")[-1]}.png'
            # Synthetic IDs are checked against the actual frozen pixels, never relabeled real.
            if not frozen.exists():
                frozen=next((p for p in (ROOT/'ai/benchmarks/assets/stage4a-v1').glob('*.png')
                             if np.array_equal(np.array(Image.open(p).convert('L')),g)),None)
            if frozen is None or not np.array_equal(np.array(Image.open(frozen).convert('L')),g):
                raise ValueError('Synthetic evaluation image not frozen')
            truth=rasterize_mask(ex)
        report['sourceHashes'][r['id']]={file:digest(src/file) for file in ('input.png','prediction.json','ground-truth.json','inspection.json')}
        # Both model choices share the exact unmodified image/prediction/GT, avoiding duplicate raster artifacts.
        for file in ('input.png','truth.png','prediction.png','difference.png','prediction.json','ground-truth.json'):
            shutil.copyfile(src/file,directory/file)
        base=copy.deepcopy(r);changed=copy.deepcopy(r);base['path']=changed['path']=directory.relative_to(output).as_posix()
        row={'id':r['id'],'kind':r['kind'],'baselineValid':r['houseValid'], 'proposalCount':0,
             'simulatedAccepted':0,'humanApproved':False,'manualCorrectionSeconds':None,
             'manualCorrectionEffortAccuracy':None,'buildingFootprintIoU':None,
             'proposalDiagnostics':None,'regressions':[]}
        if r['house'] is not None:
            conversion=to_house(normalize([ann],house_id=ex.exampleId),now=NOW)
            if conversion.house != r['house']:
                raise ValueError(f'Cached 2D-to-3D baseline does not reproduce: {r["id"]}')
            h=r['house'];frame=conversion.review_frames[0]
            evidence={'gray':g,'originM':frame['originM'],'metresPerPixel':frame['metresPerPixel']}
            t=time.perf_counter()
            bundle=propose(h,evidence,anchors_for(ann,frame),scale_status=frame['scaleStatus'])
            new,history,rejected=simulate(h,bundle)
            elapsed=time.perf_counter()-t
            changed['house']=new;changed['reconstruction']=diagnostics(new)['quality']
            changed['houseValid']=changed['reconstruction']['valid']
            changed['reconstruction']['deterministic']=canonical(new)==canonical(simulate(h,bundle)[0])
            changed['reconstructedWalls']=occupancy(reconstructed_wall_mask(new,conversion.origin_m,ex.metresPerPixel,truth.shape),truth==1)
            before_error=opening_errors(h,ann,ex,frame,r);after_error=opening_errors(new,ann,ex,frame,r)
            row.update(proposalCount=len(bundle['proposals']),simulatedAccepted=len(history['selectedProposalIds']),
                       rejectedPreview=rejected,reasoningSeconds=elapsed,proposalDiagnostics=bundle['diagnostics'],
                       previewDiagnostics=changed['reconstruction'],withheld=bundle['withheld'],
                       baselineWallIoU=r['reconstructedWalls']['iou'],previewWallIoU=changed['reconstructedWalls']['iou'],
                       baselineMatchedOpeningCentres=before_error,previewMatchedOpeningCentres=after_error,
                       selectedProposalIds=history['selectedProposalIds'],frame=frame)
            if changed['reconstructedWalls']['iou'] < r['reconstructedWalls']['iou']-.005:
                row['regressions'].append('Per-case reconstructed wall occupancy IoU loss > 0.005')
            if r['houseValid'] and not changed['houseValid']:
                row['regressions'].append('New invalid preview')
            if changed['reconstruction']['endpointConnectivityFraction'] < r['reconstruction']['endpointConnectivityFraction']-1e-9:
                row['regressions'].append('Endpoint connectivity diagnostic regressed')
            if len(changed['reconstruction']['openingSupportErrors']) > len(r['reconstruction']['openingSupportErrors']):
                row['regressions'].append('Opening support errors increased')
            if len(before_error)!=len(after_error):
                row['regressions'].append('Matched opening-centre coverage changed')
            elif any(b['centreErrorPx']>a['centreErrorPx']+1 for a,b in zip(before_error,after_error)):
                row['regressions'].append('Matched opening-centre error increased more than 1px')
            dump(directory/'proposals.json',bundle);dump(directory/'preview-history.json',history)
            dump(directory/'baseline-house.json',h);dump(directory/'preview-house.json',new)
            overlay=Image.fromarray(g).convert('RGB');draw=ImageDraw.Draw(overlay)
            for p in bundle['proposals']:
                for u in p['updates']:
                    if u['collection']=='walls':
                        for key in ('start','end'):
                            a,b=u['before'][key],u['after'][key]
                            if a!=b:
                                pts=[tuple((v[i]+frame['originM'][i])/frame['metresPerPixel'] for i in (0,1)) for v in (a,b)]
                                draw.line(pts,fill=(220,50,160),width=3)
                                x,y=pts[-1];draw.ellipse((x-4,y-4,x+4,y+4),outline=(220,50,160),width=2)
            overlay.save(directory/'proposals.png')
        else:
            # Failed baseline remains failed and in every applicable denominator.
            row.update(reasoningSeconds=0.,reason='No baseline HouseModel; no geometry or new structures invented')
            dump(directory/'proposals.json',{'proposals':[],'reason':row['reason']})
            shutil.copyfile(src/'input.png',directory/'proposals.png')
        dump(directory/'inspection.json',row)
        original['examples'].append(base);candidate['examples'].append(changed);report['cases'].append(row)
        if r['id'] in oracle_ids:
            # Perfect segmentation is a diagnostic upper-input control, never a deployable prediction.
            oa=extract(one_hot(truth),house_id=ex.exampleId,document_id=ex.exampleId+'-L0',
                       image_file=ex.exampleId+'.png',metres_per_pixel=ex.metresPerPixel,gray=g)
            native,unavailable=instance_metrics(oa,ex)
            oracle={'id':ex.exampleId,'kind':r['kind'],'nativeInstances':native,'unavailable':unavailable,
                    'segmentation':'ground-truth one-hot diagnostic, not AI recognition'}
            try:
                converted=to_house(normalize([oa],house_id=ex.exampleId),now=NOW)
                oracle.update(quality=diagnostics(converted.house)['quality'],
                              wallOccupancy=occupancy(reconstructed_wall_mask(converted.house,converted.origin_m,ex.metresPerPixel,truth.shape),truth==1))
            except Exception as e:
                oracle.update(quality={'valid':False,'error':str(e)},wallOccupancy={'iou':0.})
            report['oracleDiagnostics'].append(oracle);dump(directory/'oracle-diagnostic.json',oracle)
        if (n+1)%16==0:
            print('GEOMETRY',n+1,'/',len(model['examples']),flush=True)
    for model_row in (original,candidate):
        model_row['summary']={kind:summarize([r for r in model_row['examples'] if r['kind']==kind])
                              for kind in ('real_geometry_rendered','synthetic')}
    report['comparison']={'baseline':original['summary'],'reviewPreview':candidate['summary']}
    report['seconds']=time.perf_counter()-begin
    report['regressions']=[{'id':r['id'],'errors':r['regressions']} for r in report['cases'] if r['regressions']]
    report['eligibleForProduction']=False
    report['recommendation']='Review-only research; independent original drawings and architectural reference graphs remain unavailable.'
    dump(output/'results.json',report)
    view={'models':[original,candidate], 'protocolHash':canonical(report['sourceHashes']),
          'selectedModelUnchanged':True,'failures':report['regressions']}
    write_viewer(output,view)
    page=output/'index.html';html=page.read_text(encoding='utf-8')
    html=html.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics',
                      'development diagnostic cases; previews are simulated, not approved')
    html=html.replace("['Pixel recognition differences','difference.png']", "['Pixel recognition differences','difference.png'],['Pending geometry proposals (magenta)','proposals.png']")
    html=html.replace("'prediction.json','inspection.json'", "'prediction.json','inspection.json','proposals.json','baseline-house.json','preview-house.json'")
    html=html.replace('Original rendered drawing','Original development drawing')
    html=html.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.',
                      'Sources: ResPlan derived geometry (CC BY 4.0, Abouagour et al.) and project-owned synthetic drawings; no independent original drawings.')
    page.write_text(html,encoding='utf-8')
    print('BENCHMARK COMPLETE',round(report['seconds'],2),'seconds',flush=True)
    return report
