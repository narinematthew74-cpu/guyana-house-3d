"""Independently replay training inputs and compare frozen checkpoint state; no updates."""
from pathlib import Path
from collections import Counter
import hashlib,json,random,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image
from ghai.realworld.stage5e_data import ROOT,WORK,read,dump,sha,protected
from ghai.realworld.stage5e_detector import prepare,targets
from ghai.realworld.stage5e_train import augment

if __name__=='__main__':
    import torch
    torch.set_num_threads(2);protected();run=read(WORK/'candidate.json');directory=Path(run['directory'])
    experiments=[p for p in (ROOT/'ai/experiments/stage5e').glob('E*') if p.is_dir()]
    assert experiments==[directory]
    assert sha(directory/'model.pt')==run['modelSha256']
    pool=read(WORK/'pools.json');records={r['sourceId']:r for r in pool['training']}
    steps=[json.loads(line) for line in (directory/'steps.jsonl').read_text().splitlines()]
    assert [r['update'] for r in steps]==list(range(1,run['optimizerUpdates']+1))
    assert len(steps)<=120 and run['wallSeconds']<=900
    schedule={}
    for label in ('door','window'):
        for style in ('colorful','high_quality','high_quality_architectural'):
            schedule[label,style]=[(sid,t) for sid,windows in pool['trainingTiles'].items() if sid.startswith(style+'/')
                for t in windows if any(o['label']==label for o in t['objects'])]
    rng=random.Random(42);sampling=Counter();label_counts=Counter();objects=set();selected_objects=set();selected_sources=set()
    for step in steps:
        number=step['update'];label=('door','window')[(number-1)%2];style=('colorful','high_quality','high_quality_architectural')[(number-1)%3]
        sid,tile=rng.choice(schedule[label,style]);record=records[sid]
        assert sid==step['sourceId'] and tile['id']==step['tileId']
        assert sha(record['image']['file'])==step['sourceImageSha256']
        with Image.open(record['image']['file']) as image:array,transform=prepare(image.convert('RGB'),tile['bounds'])
        labels=targets(tile['objects'],transform);array,labels,isometry=augment(array,labels,rng)
        assert transform==step['transform'] and isometry==step['augmentation']
        assert np.array_equal(labels,np.asarray(step['labels'],np.float32))
        assert hashlib.sha256(array.tobytes()).hexdigest()==step['inputSha256']
        sampling[label]+=1;sampling[style]+=1;label_counts.update(o['label'] for o in tile['objects'])
        objects.update((sid,o['id']) for o in tile['objects'])
        if number<=run['selectedUpdates']:
            selected_objects.update((sid,o['id']) for o in tile['objects']);selected_sources.add(sid)
    initial=torch.load(directory/'initial-adapted.pt',map_location='cpu',weights_only=True)['state_dict']
    selected=torch.load(directory/'model.pt',map_location='cpu',weights_only=True)['state_dict']
    frozen=[k for k in initial if k.startswith('backbone.') or k.endswith(('running_mean','running_var','num_batches_tracked'))]
    assert all(torch.equal(initial[k],selected[k]) for k in frozen)
    changed=[k for k in initial if not torch.equal(initial[k],selected[k])]
    assert bool(changed)==(run['selectedUpdates']>0)
    for ck in run['checkpoints']:assert sha(directory/ck['file'])==ck['sha256']
    result={'passed':True,'trainingRuns':1,'optimizerUpdates':len(steps),'selectedUpdates':run['selectedUpdates'],
        'allTrainingInputsReconstructedExactly':True,'sourceCounts':len({s['sourceId'] for s in steps}),
        'uniqueObjectsExposed':len(objects),'selectedCheckpointSourcesExposed':len(selected_sources),
        'selectedCheckpointObjectsExposed':len(selected_objects),'samplingStrata':dict(sampling),
        'labelPresentations':dict(label_counts),'frozenTensorsUnchanged':len(frozen),'changedHeadTensors':len(changed),
        'productionUnchanged':True,'trainingPerformedDuringAudit':False}
    dump(WORK/'training-audit.json',result);protected();print('Single pilot input/tensor audit passed')
