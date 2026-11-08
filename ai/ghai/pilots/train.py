"""Explicit bounded pilot runner. Requires a successful baseline replay and data receipt."""
from pathlib import Path
import gc
import hashlib
import json
import time
import uuid
import shutil
import threading
import numpy as np
from .data import ROOT,BASE,sha,full_frame,safe_augment,sampling_weights
from .runtime import resources,check_budget,critical_changes


def dump(path,value):
    Path(path).write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


def assert_prerequisites(data,receipt):
    if receipt.get('passed') is not True or receipt.get('comparedCases')!=352:raise ValueError('Baseline not reproduced; training forbidden')
    if data.get('passed') is not True or data.get('syntheticTraining') is not False:raise ValueError('Verified local real-derived data required')
    state=json.loads((ROOT/'.verification/stage4b/initial-state.json').read_text())
    for path,value in state['protected'].items():
        if sha(ROOT/path)!=value:raise ValueError(f'Protected production/evaluation input changed: {path}')
    from ..benchmark.manifest import MANIFESTS
    if data['reservedManifests']!={p.name:sha(p) for p in MANIFESTS.glob('*.json')}:raise ValueError('Evaluation reservations changed')
    for row in data['training']:
        if sha(BASE/row['image'])!=row['imageSha256'] or sha(BASE/row['mask'])!=row['maskSha256']:raise ValueError('Training input changed since audit')
    return state


def monitor(model,records,size):
    import torch
    from PIL import Image
    from ..nn.infer import small_probs,probs_from_small
    from ..nn.metrics import confusion,from_confusion
    model.eval();cm=np.zeros((5,5),np.int64)
    for r in records:
        image=ROOT/'ai/datasets'/r['image'];mask=ROOT/'ai/datasets'/r['mask']
        with Image.open(image) as im:g=np.asarray(im.convert('L'))
        with Image.open(mask) as im:m=np.asarray(im)
        probs=probs_from_small(small_probs(model,g,size),*g.shape)
        cm+=confusion(probs.argmax(-1),m)
    return from_confusion(cm)


def run(data_path,gate_path,output):
    import cv2,torch
    from PIL import Image
    from ..nn.model import load_checkpoint,save_checkpoint
    from ..nn.train import dice_loss
    data=json.loads(Path(data_path).read_text());gate=json.loads(Path(gate_path).read_text())
    state=assert_prerequisites(data,gate)
    output=Path(output)
    # Only isolated experiment directories; never production or desktop paths.
    if not output.resolve().is_relative_to((ROOT/'ai/experiments/stage4b').resolve()) or output.exists():
        raise ValueError('Use a new directory under ai/experiments/stage4b')
    output.mkdir(parents=True);torch.set_num_threads(4);cv2.setNumThreads(1);torch.use_deterministic_algorithms(True)
    parent=ROOT/'ai/runs'/state['selected']['runId']/'model.pt'
    baseline,ck=load_checkpoint(parent);config=ck['config'];size=config['inputSize']
    if size!=256:raise ValueError('This approved bounded protocol requires the existing 256 px model')
    initial=monitor(baseline,data['monitor'],size);del baseline
    images=[]
    for r in data['training']:
        with Image.open(BASE/r['image']) as im:g=np.asarray(im.convert('L'))
        with Image.open(BASE/r['mask']) as im:m=np.asarray(im)
        images.append(full_frame(g,m,size))
    counts=np.array([r['pixelCounts'] for r in data['training']],float)
    frequency=counts.sum(0)/counts.sum();weights=1/np.sqrt(np.maximum(frequency,1e-4));weights/=weights.mean()
    policy={'maxRuns':4,'maxEpochs':2,'batch':8,'inputSize':256,'maxStepsPerRun':32,
            'maxRunTrainingSeconds':180,'maxTotalTrainingSeconds':720,'threads':4,'device':'cpu',
            'maxRssGiB':2.5,'minAvailablePhysicalMiB':768,'learningRate':.00003,'weightDecay':.0001,
            'schedule':'constant','patience':1,'criticalValidationStopDrop':.02,
            'selectionCriticalTolerance':.005,'augmentation':'full-frame rot90/mirror; brightness/contrast +/-5%; no crops',
            'normalization':'freeze BatchNorm running statistics; affine weights trainable',
            'seed42Controls':['uniform','balanced-sampling','critical-loss'],
            'repeat':'Best monitor-safe variant with seed 1729; no repeat when none meet critical tolerance',
            'realWorldGeneralizationClaim':False,'promotionAllowed':False}
    session={'schema':'ghx.stage4b-pilots/1','clientDate':'2026-10-25','policy':policy,
             'dataSha256':sha(Path(data_path)),'baselineReceiptSha256':sha(Path(gate_path)),
             'parentSha256':sha(parent),'baselineMonitor':initial,'experiments':[],
             'resourceStart':resources(),'software':{'torch':torch.__version__,'opencv':cv2.__version__,'numpy':np.__version__},
             'trainingSeconds':0.,'promotionAllowed':False,'stopped':None}
    dump(output/'session.json',session)
    variants=[('uniform',42),('balanced-sampling',42),('critical-loss',42)]
    total_training=0.
    for index in range(4):
        if index==3:
            eligible=[e for e in session['experiments'] if e.get('monitorEligible') and e['status']=='completed']
            if not eligible:break
            best=max(eligible,key=lambda e:e['bestMonitor']['mean']['iou'])
            variants.append((best['variant'],1729))
        variant,seed=variants[index];run_id=f"B20261025-{variant}-s{seed}-{uuid.uuid4().hex[:8]}"
        directory=output/run_id;directory.mkdir();torch.manual_seed(seed)
        model,checkpoint=load_checkpoint(parent)
        optimizer=torch.optim.AdamW(model.parameters(),lr=policy['learningRate'],weight_decay=.0001)
        w=weights.copy()
        if variant=='critical-loss':w[[1,3]]*=1.25;w/=w.mean()
        ce=torch.nn.CrossEntropyLoss(weight=torch.tensor(w,dtype=torch.float32))
        record={'id':run_id,'variant':variant,'seed':seed,'status':'running','history':[],
                'parentSha256':sha(parent),'classWeights':w.tolist(),'steps':0,'bestMonitor':None,
                'sourceConfig':config,'policy':policy,'resources':[],'checkpoints':[]}
        dump(directory/'run.json',record);session['experiments'].append(record)
        begin=time.monotonic();cpu_begin=time.process_time();best_score=-1.;stale=0
        x=y=logits=loss=None
        finished=threading.Event()
        def watchdog():
            import os
            while not finished.wait(.25):
                try:check_budget(resources(),time.monotonic()-begin,total_training+time.monotonic()-begin)
                except Exception as error:
                    dump(output/'fatal-stop.json',{'run':run_id,'reason':str(error),'elapsedSeconds':time.monotonic()-begin})
                    os._exit(124)
        guardian=threading.Thread(target=watchdog,daemon=True);guardian.start()
        try:
            for epoch in range(2):
                model.train()
                for module in model.modules():
                    if isinstance(module,torch.nn.modules.batchnorm._BatchNorm):module.eval()
                generator=torch.Generator().manual_seed(seed+epoch*1000)
                if variant=='balanced-sampling':
                    order=torch.multinomial(torch.tensor(sampling_weights(counts)),len(images),replacement=True,generator=generator).tolist()
                else:order=torch.randperm(len(images),generator=generator).tolist()
                losses=[]
                for start in range(0,len(order),8):
                    snapshot=resources();elapsed=time.monotonic()-begin
                    check_budget(snapshot,elapsed,total_training+elapsed)
                    batch=order[start:start+8];xs=[];ys=[]
                    for i in batch:
                        g,m=safe_augment(*images[i],np.random.default_rng((seed,epoch,i)))
                        xs.append(g);ys.append(m)
                    x=torch.from_numpy(np.stack(xs).astype(np.float32)/255.)[:,None]
                    y=torch.from_numpy(np.stack(ys).astype(np.int64))
                    optimizer.zero_grad(set_to_none=True);logits=model(x);loss=ce(logits,y)+.5*dice_loss(logits,y,5)
                    if not torch.isfinite(loss):raise RuntimeError('Nonfinite training loss')
                    loss.backward();norm=torch.nn.utils.clip_grad_norm_(model.parameters(),1.,error_if_nonfinite=True)
                    optimizer.step();record['steps']+=1;losses.append(float(loss.detach()))
                    record['resources'].append({**snapshot,'step':record['steps'],'elapsedSeconds':elapsed,'gradientNorm':float(norm)})
                    check_budget(resources(),time.monotonic()-begin,total_training+time.monotonic()-begin)
                metrics=monitor(model,data['monitor'],size)
                safety=critical_changes(initial,metrics,.02)
                eligible=not critical_changes(initial,metrics,.005)
                record['history'].append({'epoch':epoch+1,'meanLoss':float(np.mean(losses)),
                    'monitor':metrics,'criticalTolerancePassed':eligible,'uniqueImagesSampled':len(set(order))})
                checkpoint_path=directory/f'epoch-{epoch+1}.pt'
                extra={'runId':run_id,'lineage':checkpoint.get('lineage',{}),'stage4b':{'parentSha256':sha(parent),'seed':seed,'epoch':epoch+1,'dataSha256':session['dataSha256'],'promotionAllowed':False}}
                if checkpoint_path.exists():raise FileExistsError('Refuse to overwrite an existing epoch checkpoint')
                temporary=checkpoint_path.with_suffix('.writing');save_checkpoint(temporary,model,config,extra);temporary.replace(checkpoint_path)
                record['checkpoints'].append({'file':checkpoint_path.name,'sha256':sha(checkpoint_path)})
                score=metrics['mean']['iou']
                if record['bestMonitor'] is None or (eligible and not record.get('monitorEligible')) or (eligible and score>best_score):
                    best_score=score;stale=0;record['bestMonitor']=metrics;record['bestEpoch']=epoch+1
                else:stale+=1
                record['monitorEligible']=not critical_changes(initial,record['bestMonitor'],.005)
                dump(directory/'run.json',record);dump(output/'session.json',session)
                print(run_id,'epoch',epoch+1,'loss',round(float(np.mean(losses)),4),'monitor mean',metrics['mean']['iou'],'critical stop',safety,flush=True)
                if safety:raise RuntimeError('Critical validation regression exceeds safety limit: '+','.join(safety))
                if stale>=1:record['earlyStop']='No eligible mean-IoU improvement';break
            record['status']='completed'
        except Exception as error:
            record['status']='stopped';record['error']=f'{type(error).__name__}: {error}';session['stopped']=record['error']
        finally:
            finished.set();guardian.join(timeout=1)
            if record['bestMonitor'] is not None:
                shutil.copyfile(directory/f"epoch-{record['bestEpoch']}.pt",directory/'model.pt')
            elapsed=time.monotonic()-begin;total_training+=elapsed
            record.update(wallSeconds=elapsed,processCpuSeconds=time.process_time()-cpu_begin,
                          resourceEnd=resources(),modelSha256=sha(directory/'model.pt') if (directory/'model.pt').exists() else None)
            session['trainingSeconds']=total_training;dump(directory/'run.json',record);dump(output/'session.json',session)
            del model,optimizer,checkpoint,x,y,logits,loss;gc.collect()
        if session['stopped']:break
    assert_prerequisites(data,gate)
    session['productionUnchanged']=True;dump(output/'session.json',session)
    print('PILOTS',output,'runs',len(session['experiments']),'seconds',round(total_training,1),'stopped',session['stopped'],flush=True)
    return session
