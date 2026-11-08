"""Exactly one bounded detector-head research pilot; production is read-only."""
from datetime import datetime,timezone
import hashlib
import json
import math
import os
from pathlib import Path
import random
import threading
import time

import numpy as np
from PIL import Image

from .stage5e_data import ROOT,WORK,read,dump,sha,protected,valid_training_tiles
from .stage5e_detector import build,train_mode,prepare,targets,infer
from .stage5e_metrics import record_truth,choose_cutoff


POLICY={'schema':'ghx.stage5e-pilot-policy/1','maximumRuns':1,'seed':42,'device':'cpu','torchThreads':2,
    'architecture':'YOLOX-Nano 0.33/0.25 depthwise, two classes','inputSide':1024,'tileOverlap':256,
    'maximumUpdates':120,'maximumWallSeconds':900,'checkpointEvery':30,'earlyStoppingPatience':2,
    'maximumRssBytes':int(2.5*1024**3),'minimumFreeBytes':1024**3,'batch':1,
    'learningRate':.0003,'weightDecay':.0001,'gradientClip':5.,'freezeBackboneAndNeck':True,'freezeAllBatchNormStats':True,
    'trainPoolSources':127,'monitorSources':12,'productionPromotionAllowed':False,'researchOnly':True,
    'trainingLicense':'CubiCasa5K noncommercial research, archive CC BY-NC-SA 4.0',
    'sampling':'Alternate door/window and styles; every visible complete tile object remains labelled',
    'augmentation':'paired mirror and right-angle rotations only; no destructive crops/erasure/resolution reduction',
    'selection':'Validation native macro F1, then lower validation loss; thresholds chosen on monitoring only'}


def guard_resources(snapshot,elapsed,policy=POLICY):
    if elapsed>policy['maximumWallSeconds']:raise RuntimeError('Pilot wall-time budget reached')
    if snapshot['rssBytes']>policy['maximumRssBytes']:raise RuntimeError('Pilot RSS budget reached')
    if snapshot['availablePhysicalBytes']<policy['minimumFreeBytes']:raise RuntimeError('Insufficient free RAM')


def claim(policy):
    with (WORK/'pilot-claim.json').open('x',encoding='utf-8') as stream:
        json.dump({'claimedUtc':datetime.now(timezone.utc).isoformat(),'maximumRuns':1,'policy':policy,
                   'warning':'Authorization consumed; no automatic retry, resume or second run'},stream,indent=2)


def augment(array,labels,rng):
    # Array is a padded square; integer isometries preserve every source pixel.
    result=array.copy();lab=labels.copy();side=array.shape[-1]
    rotations=rng.randrange(4)
    for _ in range(rotations):
        result=np.rot90(result,1,axes=(1,2));old=lab[:,1:3].copy();lab[:,1]=old[:,1];lab[:,2]=side-old[:,0]
        lab[:,[3,4]]=lab[:,[4,3]]
    mirror=bool(rng.randrange(2))
    if mirror:result=result[:,:,::-1];lab[:,1]=side-lab[:,1]
    return np.ascontiguousarray(result),lab,{'rot90':rotations,'mirror':mirror}


def monitor(model,records):
    import torch
    losses=[];cases=[]
    for record in records:
        with Image.open(record['image']['file']) as image:
            rgb=image.convert('RGB');windows=valid_training_tiles(record)
            positive=next((w for w in windows if w['objects']),None)
            bounds=positive['bounds'] if positive else [0,0,image.width,image.height]
            objects=positive['objects'] if positive else record['objects']
            array,transform=prepare(rgb,bounds);labels=targets(objects,transform)
        train_mode(model)
        with torch.no_grad():loss=model(torch.from_numpy(array)[None],torch.from_numpy(labels)[None])
        losses.append({k:float(v) for k,v in loss.items()})
        prediction=infer(model,record,'tiled')
        cases.append({'sourceId':record['sourceId'],'truth':record_truth(record),'predictions':prediction['predictions']})
    selected,choices=choose_cutoff(cases)
    return {'losses':{k:float(np.mean([v[k] for v in losses])) for k in losses[0]},
            'selectedCutoff':selected,'cutoffChoices':choices,'cases':cases}


def train():
    import torch,cv2
    from ..pilots.runtime import resources
    protected()
    assert read(WORK/'readiness.json')['passed'] and read(WORK/'preflight.json')['passed']
    assert read(WORK/'loss-probe.json')['passed'] and read(WORK/'baseline-metrics.json')['passed']
    assert read(WORK/'isolation.json')['passed']
    frozen_policy=read(ROOT/'ai/experiments/stage5e/pilot-v1.json')
    if frozen_policy!=POLICY:raise ValueError('Pilot policy changed after freezing')
    ready=read(WORK/'readiness.json');assert sha(WORK/'pools.json')==ready['poolSha256']
    assert read(WORK/'isolation.json')['poolSha256']==ready['poolSha256']
    torch.set_num_threads(2);cv2.setNumThreads(1);torch.manual_seed(42);np.random.seed(42);random.seed(42)
    torch.use_deterministic_algorithms(True,warn_only=True)
    pools=read(WORK/'pools.json');records={r['sourceId']:r for r in pools['training']}
    assert len(records)==POLICY['trainPoolSources']
    manual={r['sourceId'] for r in read(ROOT/'ai/experiments/stage5e/data-exclusions-v1.json')['manualSourceQuarantine']}
    assert not manual&set(records)
    conflict_ids={r['sourceId'] for r in read(WORK/'annotation-conflicts.json')['nearIdenticalObjects']}
    assert all(r['sourceId'] not in conflict_ids for role in ('training','monitoring','independentEvaluation') for r in pools[role])
    signature=hashlib.sha256(json.dumps(POLICY,sort_keys=True).encode()).hexdigest()[:8]
    directory=ROOT/'ai/experiments/stage5e'/('E'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-nano-head-s42-'+signature)
    if not directory.resolve().is_relative_to((ROOT/'ai/experiments/stage5e').resolve()):raise ValueError('Unsafe experiment destination')
    guard_resources(resources(),0);claim(POLICY);directory.mkdir(parents=True,exist_ok=False)
    dump(directory/'policy.json',POLICY);dump(WORK/'pilot-policy.json',POLICY)
    started=time.perf_counter();cpu=time.process_time();stop_event=threading.Event()
    def watchdog():
        while not stop_event.wait(2):
            try:guard_resources(resources(),time.perf_counter()-started)
            except RuntimeError as error:
                dump(directory/'resource-stop.json',{'error':str(error),'seconds':time.perf_counter()-started,'resources':resources()})
                os._exit(124)
    thread=threading.Thread(target=watchdog,daemon=True);thread.start()
    updates=0;checkpoints=[];best=None;early_stop=None;history=[];exposure=[]
    try:
        model,info=build()
        for p in model.backbone.parameters():p.requires_grad=False
        frozen={k:v.clone() for k,v in model.state_dict().items() if k.startswith('backbone.') or k.endswith(('running_mean','running_var','num_batches_tracked'))}
        optimizer=torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],lr=POLICY['learningRate'],weight_decay=POLICY['weightDecay'])
        initial=monitor(model,pools['monitoring']);dump(directory/'monitor-initial.json',initial)
        initial_checkpoint=directory/'initial-adapted.pt'
        torch.save({'format':'ghai-yolox-nano-research/1','state_dict':model.state_dict(),'classes':['door','window'],
            'policy':POLICY,'updates':0,'lineage':{'datasets':['official COCO-pretrained YOLOX-Nano weights'],
                'selectionDataset':'CubiCasa5K validation','researchOnly':True,'commercialUse':'not_allowed'},
            'cutoff':initial['selectedCutoff']['cutoff']},initial_checkpoint)
        checkpoints.append({'updates':0,'file':initial_checkpoint.name,'sha256':sha(initial_checkpoint)})
        rng=random.Random(42);schedule={}
        for label in ('door','window'):
            for style in ('colorful','high_quality','high_quality_architectural'):
                schedule[label,style]=[(sid,t) for sid,windows in pools['trainingTiles'].items() if sid.startswith(style+'/')
                    for t in windows if any(o['label']==label for o in t['objects'])]
                if not schedule[label,style]:raise ValueError('Empty class/style sampling stratum')
        best=initial_checkpoint
        best_key=(initial['selectedCutoff']['macroF1'],-initial['losses']['total_loss']);bad=0
        for step in range(1,POLICY['maximumUpdates']+1):
            guard_resources(resources(),time.perf_counter()-started)
            label=('door','window')[(step-1)%2];style=('colorful','high_quality','high_quality_architectural')[(step-1)%3]
            sid,tile=rng.choice(schedule[label,style]);record=records[sid]
            assert sha(record['image']['file'])==record['sourceImageSha256']
            with Image.open(record['image']['file']) as image:array,transform=prepare(image.convert('RGB'),tile['bounds'])
            labels=targets(tile['objects'],transform);array,labels,aug=augment(array,labels,rng)
            train_mode(model);optimizer.zero_grad(set_to_none=True)
            loss=model(torch.from_numpy(array)[None],torch.from_numpy(labels)[None]);total=loss['total_loss']
            if not torch.isfinite(total):raise RuntimeError('Nonfinite loss; stop the single experiment')
            total.backward();norm=torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad],POLICY['gradientClip'])
            if not torch.isfinite(norm):raise RuntimeError('Nonfinite gradients')
            optimizer.step();updates=step
            item={'update':step,'sourceId':sid,'tileId':tile['id'],'objects':len(labels),'samplingClass':label,'style':style,
                'losses':{k:float(v.detach()) if hasattr(v,'detach') else float(v) for k,v in loss.items()},
                'inputSha256':hashlib.sha256(array.tobytes()).hexdigest(),'sourceImageSha256':record['sourceImageSha256'],
                'labels':labels.tolist(),'transform':transform,'augmentation':aug,'elapsedSeconds':time.perf_counter()-started}
            exposure.append(item)
            with (directory/'steps.jsonl').open('a',encoding='utf-8') as stream:stream.write(json.dumps(item,allow_nan=False)+'\n')
            print('TRAIN UPDATE',step,'LOSS',round(float(total.detach()),4),'SECONDS',round(time.perf_counter()-started,2),flush=True)
            if step%POLICY['checkpointEvery']==0:
                result=monitor(model,pools['monitoring']);cut=result['selectedCutoff'];key=(cut['macroF1'],-result['losses']['total_loss'])
                checkpoint=directory/f'step-{step:03d}.pt'
                assert not checkpoint.exists()
                torch.save({'format':'ghai-yolox-nano-research/1','state_dict':model.state_dict(),'classes':['door','window'],
                    'policy':POLICY,'updates':step,'lineage':{'datasets':['cubicasa5k','official COCO-pretrained YOLOX-Nano weights'],
                    'researchOnly':True,'commercialUse':'not_allowed'},'cutoff':cut['cutoff']},checkpoint)
                checkpoints.append({'updates':step,'file':checkpoint.name,'sha256':sha(checkpoint)})
                dump(directory/f'monitor-{step:03d}.json',result)
                history.append({'updates':step,'validationLoss':result['losses']['total_loss'],'macroF1':cut['macroF1'],'cutoff':cut['cutoff']})
                if key>best_key:
                    best=checkpoint;best_key=key;bad=0
                else:bad+=1
                if bad>=POLICY['earlyStoppingPatience']:early_stop='Validation selection did not improve for two checks';break
                # Leave headroom for checkpoint/monitor serialization and deterministic finish.
                if time.perf_counter()-started>POLICY['maximumWallSeconds']-180:
                    early_stop='Reserved resource headroom reached';break
        if best is None:raise RuntimeError('No completed validation checkpoint; do not evaluate an unvalidated model')
        assert all(torch.equal(v,model.state_dict()[k]) for k,v in frozen.items())
        import shutil
        shutil.copyfile(best,directory/'model.pt')
        result={'schema':'ghx.stage5e-training-run/1','status':'completed','directory':str(directory),'model':info,'policy':POLICY,
            'optimizerUpdates':updates,'selectedUpdates':next(r['updates'] for r in checkpoints if r['file']==best.name),
            'modelSha256':sha(directory/'model.pt'),'history':history,'checkpoints':checkpoints,
            'trainingSourcesActuallyUsed':len({r['sourceId'] for r in exposure}),'trainingTilesActuallyUsed':len({(r['sourceId'],r['tileId']) for r in exposure}),
            'frozenTensorsVerified':len(frozen),'wallSeconds':time.perf_counter()-started,'processCpuSeconds':time.process_time()-cpu,
            'resourceEnd':resources(),'earlyStop':early_stop,'researchOnly':True,'productionPromotionAllowed':False}
        dump(directory/'run.json',result);dump(WORK/'candidate.json',result)
        protected();print('SINGLE PILOT COMPLETE',updates,'selected',result['selectedUpdates'],flush=True)
        return result
    except Exception as error:
        dump(directory/'failure.json',{'error':f'{type(error).__name__}: {error}','completedUpdates':updates,
            'checkpointFiles':checkpoints,'automaticRetryAllowed':False})
        raise
    finally:stop_event.set()
