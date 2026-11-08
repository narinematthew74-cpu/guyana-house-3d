"""Summarize read-only research measurements and recheck preserved originals."""
from pathlib import Path
from collections import Counter
import argparse
import hashlib
import json
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'ai'))
from ghai.realworld.cubicasa import sha


def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


def main(output):
    from PIL import Image,ImageDraw
    if output.exists():raise FileExistsError('Use a new evidence version')
    output.mkdir(parents=True)
    start=time.perf_counter();work=ROOT/'.verification/stage5b'
    converted=ROOT/'ai/datasets/public/research_only/cubicasa5k/converted-stage5b-v2'
    validation=json.loads((converted/'validation.json').read_text())
    initial=json.loads((work/'initial-state.json').read_text())
    assert all(sha(ROOT/p)==v for p,v in initial['protected'].items())
    original_checkpoints={p for p in initial['protected'] if p.endswith('.pt')}
    current_checkpoints={p.relative_to(ROOT).as_posix() for base in ('ai/runs','ai/experiments') for p in (ROOT/base).rglob('*.pt')}
    assert original_checkpoints==current_checkpoints,'Unexpected checkpoint addition or loss'
    inventory=json.loads((converted/'source-inventory.json').read_text());base=Path(validation['base'])
    for index,(name,digest) in enumerate(inventory.items()):
        assert sha(base/name)==digest,name
        if (index+1)%3000==0:print('ORIGINAL HASHES',index+1,'/',len(inventory),flush=True)
    for name,digest in validation['officialSplitHashes'].items():
        assert sha(base/name)==digest and sha(converted/name)==digest
    for name in ('examples.jsonl','source-inventory.json'):
        assert sha(converted/name)==validation['examplesSha256' if name=='examples.jsonl' else 'sourceInventorySha256']
    large=json.loads((work/'large-source-v2/results.json').read_text())
    for row in large['images']:assert sha(base/large['sourceId']/row['file'])==row['sha256']
    receipt=json.loads((ROOT/'ai/datasets/public/research_only/cubicasa5k/acquisition-stage5b-v1/acquisition.json').read_text())
    archive=Path(receipt['archive']);assert sha(archive)==receipt['sha256']
    with archive.open('rb') as f:md5=hashlib.file_digest(f,'md5').hexdigest()
    assert md5=='0ce0b203d1e3c125b51087b219bd23b9'
    ledger=ROOT/'ai/benchmarks/manifests/stage5b-cubicasa-v1.json'
    assert sha(ledger)=='2f17a97ca02d5b06be6f3f19dbfd5d8d7b6c2aa839c9f2a3ed1854426547b336'
    results=json.loads((work/'real-evaluation-final/results.json').read_text())
    models=results['models'];assert len(models)==2 and not results['failures']
    assert all(len(m['examples'])==64 for m in models)
    assert [r['sourceId'] for r in models[0]['examples']]==[r['sourceId'] for r in models[1]['examples']]
    summaries=[]
    for m in models:
        summaries.append({k:m[k] for k in ('runId','sha256','selected','summary','categories')})
    compact={k:v for k,v in validation.items() if k not in ('samples','selectedEvaluation')}
    compact.update(mainAuditValidatedScaledImages=validation['validatedScaledImages'],
        totalValidatedScaledImages=validation['validatedScaledImages']+1,
        totalValidatedImageVariants=validation['validatedAllImages']+len(large['images']),
        totalConvertedWithSeparateLargeSupplement=validation['convertedExamples']+1,
        conversionRejections=[r for r in validation['samples'] if not r['annotationValid'] and r['id']!=large['sourceId']],
        supplementalLargeSource=large,
        categoryCountScope='Main audit only: excludes rejected conversions and separately converted large sample')
    dump(output/'dataset-summary.json',compact)
    dump(output/'comparison.json',{**{k:v for k,v in results.items() if k!='models'},'models':summaries,
         'promotionRecommended':False,'trainingPerformed':False,
         'interpretation':'Preserved pilot loses wall/window/room pixel IoU; increased validity/connectivity diagnostics do not establish real architectural correctness.'})
    baseline=models[0];rows=baseline['examples']
    eligible=[r for r in rows if r['pixel']['wall'] is not None]
    def wall_iou(r):
        p=r['pixel']['wall'];return p['tp']/max(1,p['tp']+p['fp']+p['fn'])
    chosen=[min(eligible,key=wall_iou),max(rows,key=lambda r:r['unseenTruthPixels'].get('room') or 0)]
    choices=[]
    for row in sorted(rows,key=lambda r:len(r['nativeInstances']['door']['missedIds']),reverse=True):
        if row['id'] not in {r['id'] for r in chosen}:chosen.append(row);break
    sheet=Image.new('RGB',(1440,3*435),'#eff2f4');draw=ImageDraw.Draw(sheet)
    for y,row in enumerate(chosen):
        score=wall_iou(row) if row['pixel']['wall'] else None
        choices.append({'id':row['id'],'sourceId':row['sourceId'],'galleryIndex':rows.index(row),
            'wallIoU':score,'unseenTruthPixels':row['unseenTruthPixels'],
            'pixel':row['pixel'],'nativeInstances':row['nativeInstances'],
            'unavailableReasons':row['unavailableReasons'],'path':row['path']})
        draw.text((12,y*435+8),f"{row['sourceId']} | wall IoU {score} | partial-reference warnings in failure-examples.json",fill='#132a38')
        for x,(file,title) in enumerate((('input.png','Original (display resize)'),('truth.png','Source truth'),('prediction.png','Prediction'),('difference.png','Differences'))):
            image=Image.open(work/'real-evaluation-final'/row['path']/file).convert('RGB');image.thumbnail((350,365))
            draw.text((x*360+8,y*435+32),title,fill='#132a38');sheet.paste(image,(x*360+5+(350-image.width)//2,y*435+58))
    draw.text((8,1290),'CubiCasa5K / Kalervo et al. 2019 / CC BY-NC-SA 4.0 / Internal noncommercial research',fill='#132a38')
    sheet.save(output/'failure-examples.jpg',quality=90)
    dump(output/'failure-examples.json',{'selection':'Three diagnostic failures, deliberately selected; not a representative accuracy estimate.',
        'license':'CC BY-NC-SA 4.0','examples':choices})
    unseen={c:sum(r['unseenTruthPixels'][c] or 0 for r in rows) for c in ('wall','door','window','room')}
    dump(output/'integrity.json',{'passed':True,'protectedFilesChecked':len(initial['protected']),
        'originalCheckpointCount':len(original_checkpoints),'noNewCheckpoints':True,
        'originalSourceFilesRehashed':len(inventory),'originalArchiveMd5':md5,'originalArchiveSha256':receipt['sha256'],
        'originalSplitsUnchanged':True,'allModelPreprocessingTransformsIdentical':all(a['originalToPreparedMatrix']==b['originalToPreparedMatrix'] for a,b in zip(*[m['examples'] for m in models])),
        'selectedModelUnchanged':True,'newExclusionLedgerUnchanged':True,'sourcePreservation':True,
        'neuralTrainingPerformed':False,'all128HousesDeterministic':all(r['reconstruction']['deterministic'] for m in models for r in m['examples']),
        'unseenEligibleTruthPixels':unseen,'seconds':time.perf_counter()-start})
    print('Source, model, partition and paired-evaluation integrity verified',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    main(p.parse_args().output)
