"""Publish a compact local preparation report from completed evaluation; never train/promote."""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'ai'))


def publish(source,output):
    from ghai.preparation.gates import evaluate,POLICY
    report=json.loads((source/'results.json').read_text())
    if output.exists():raise FileExistsError('Use a new versioned publication directory')
    generated=[e for e in report['sources'] if e.get('kind')=='synthetic']
    if generated:
        import numpy as np
        from PIL import Image
        dataset=json.loads((ROOT/'ai/benchmarks/manifests/stage2-v1.json').read_text())['dataset']
        assets=ROOT/'ai/benchmarks/assets'/output.name;assets.mkdir(parents=True,exist_ok=True)
        reservations=[]
        for e in generated:
            image=source/'generated-sources'/f"synth-{e['group']}.png"
            if hashlib.sha256(np.asarray(Image.open(image).convert('L')).tobytes()).hexdigest()!=e['imageSha256']:
                raise ValueError('Generated benchmark source changed')
            target=assets/image.name;data=image.read_bytes()
            if target.exists() and target.read_bytes()!=data:raise ValueError('Frozen source image changed')
            if not target.exists():target.write_bytes(data)
            reservations.append({'id':e['id'],'dataset':'ghai-synthetic','sourceGroup':e['group'],
                'split':'validation','kind':'synthetic','seed':int(e['group']),
                'image':os.path.relpath(target,ROOT/'ai/datasets').replace('\\','/'),
                'imageSha256':hashlib.sha256(data).hexdigest(),'license':'project-owned generated drawing'})
        reservation={'schema':'ghx.benchmark-manifest/1','version':output.name,'dataset':dataset,
            'purpose':'Stage 4A development source exclusion. All generated captures remain in their parent evaluation group. Not a standalone Stage 2 scoring manifest.',
            'examples':[],'syntheticDiagnostics':reservations,
            'limitations':['ID, source-group and exact-file exclusion; cross-source near-duplicate audit remains mandatory.']}
        frozen=ROOT/'ai/benchmarks/manifests'/f'{output.name}.json'
        if frozen.exists():
            if json.loads(frozen.read_text())!=reservation:raise ValueError('Frozen exclusion manifest changed')
        else:
            with frozen.open('x',encoding='utf-8') as f:json.dump(reservation,f,indent=2)
    output.mkdir(parents=True,exist_ok=False)
    summary={k:v for k,v in report.items() if k!='rows'}
    (output/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False),encoding='utf-8')
    (output/'summary.md').write_text((source/'summary.md').read_text(),encoding='utf-8')
    (output/'proposed-gates.json').write_text(json.dumps(POLICY,indent=2))
    historical=json.loads((ROOT/'.verification/stage4a/history/history.json').read_text())
    (output/'history-summary.json').write_text(json.dumps({k:v for k,v in historical.items() if k!='runs'},indent=2))
    pin=json.loads((ROOT/'ai/runs/active-model.json').read_text())['runId']
    groups={e['id']:e['group'] for e in report['sources']}
    baseline=candidate=None
    for run in report['models']:
        a=next(a for a in report['aggregates'] if a['model']==run and a['kind']=='real_geometry_rendered' and a['method']=='production')
        p=a['pixel'];metrics={}
        for label in ('wall','window'):
            for metric in ('iou','f1','precision','recall'):
                metrics[label+{'iou':'IoU','f1':'F1','precision':'Precision','recall':'Recall'}[metric]]=p[label].get('dice' if metric=='f1' else metric)
        metrics.update(validReconstructionRate=a['validReconstructionFraction'],structuralValidityRate=None,
                       realDrawingMeanIoU=None,reviewedCorrectionEventsPerHouse=None)
        record={'manifestSha256':hashlib.sha256((ROOT/'ai/benchmarks/manifests/stage2-v1.json').read_bytes()).hexdigest(),
                'annotationSha256':'development-manifest-and-controlled-transforms-only',
                'caseIds':list(groups),'houseGroups':groups,'preprocessingVersion':'registered-replay-v1','metricVersion':'stage4a-development/1',
                'realDrawingHouses':0,'realHouseIds':[],'guyaneseCaribbeanHouses':0,'guyaneseCaribbeanHouseIds':[],
                'seeds':1,'metrics':metrics,'pairedHouseBootstrapGainLower95':None,
                'leakageAuditPassed':False,'independentReviewPassed':False,'licensedSourcesVerified':True,'reproducibilityPassed':False,
                'basis':'Diagnostic existing validation renders; not independent original drawing evaluation or a trained candidate'}
        if run==pin:baseline=record
        else:candidate=record
    gate=evaluate(baseline,candidate)
    (output/'current-data-gates.json').write_text(json.dumps(gate,indent=2,allow_nan=False))
    # Offline gallery embeds its index, so file:// inspection needs no server or network fetch.
    cases=[]
    for path in sorted(source.glob('*/*/*/*/prediction.png')):
        relative=path.relative_to(source);model,example,capture,method,_=relative.parts
        row=next(r for r in report['rows'] if r['key']=='/'.join(relative.parts[:-1]))
        cases.append({'name':f'{model} / {example} / {capture} / {method}',
                      'prepared':str(relative.parent/'prepared.png').replace('\\','/'),
                      'truth':str(relative.parent/'truth.png').replace('\\','/'),
                      'prediction':str(relative).replace('\\','/'),
                      'original':os.path.relpath(ROOT/f'ai/datasets/public/commercial_compatible/resplan/prepared/images/{example}.png',source).replace('\\','/'),
                      'diagnostics':row['reconstruction']})
    data=json.dumps(cases,allow_nan=False).replace('<','\\u003c')
    page='''<!doctype html><html lang="en"><meta charset="utf-8"><title>Stage 4A preprocessing inspection</title>
<style>body{font:16px system-ui;margin:24px;background:#f1f5f9;color:#172033}select{width:100%;padding:10px}main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}figure{margin:15px 0;background:white;padding:12px}img{width:100%;max-height:65vh;object-fit:contain}pre{white-space:pre-wrap;font-size:13px}</style>
<h1>Stage 4A preprocessing inspection</h1><p>Existing ResPlan geometry rendered locally. Controlled capture variants are not new houses or real photographs. No production change or model promotion.</p>
<p>Overlay legend: walls red, doors green, windows blue, rooms yellow. Truth and prediction use the same prepared coordinate frame; the preserved original may have a different crop or orientation.</p>
<select id="case" aria-label="Inspection example"></select><main>'''
    for key,label in (('original','Original render'),('prepared','Prepared input'),('truth','Registered ground truth'),('prediction','Model prediction')):
        page+=f'<figure><figcaption>{html.escape(label)}</figcaption><img id="{key}" alt="{html.escape(label)}"></figure>'
    page+='</main><h2>Reconstruction diagnostics</h2><pre id="details"></pre><script>const cases='+data+''';const select=document.getElementById('case');cases.forEach((c,i)=>{const o=document.createElement('option');o.value=i;o.textContent=c.name;select.append(o)});function show(){const c=cases[Number(select.value)];if(!c)return;for(const k of ['original','prepared','truth','prediction'])document.getElementById(k).src=c[k];document.getElementById('details').textContent=JSON.stringify(c.diagnostics,null,2)}select.addEventListener('change',show);show();</script></html>'''
    (source/'inspection.html').write_text(page,encoding='utf-8')
    print(json.dumps({'cases':len(report['rows']),'errors':len(report['errors']),'inspectionExamples':len(cases),'reservedGeneratedSources':len(generated),'output':str(output),'evaluationGatesPassed':gate['evaluationPassed']},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();publish(a.source,a.output)
