"""Exactly one claimed, bounded CPU pilot; all output paths are research-only."""
from pathlib import Path
import json
import os
import shutil
import threading
import time
import uuid

import numpy as np

from .stage5c_data import ROOT,WORK,assert_protected,sha,dump
from ..pilots.data import safe_augment
from ..pilots.runtime import resources

EXPERIMENTS=ROOT/'ai/experiments/stage5c'
POLICY={'maxTrainingRuns':1,'maxOptimizerUpdates':12,'maxTrainingSeconds':120,'checkpointUpdates':[4,8,12],
        'batchSize':4,'examplesPerSourcePerBatch':2,'learningRate':1e-5,'weightDecay':1e-4,
        'seed':42,'torchThreads':4,'opencvThreads':1,'maxRssBytes':int(2.5*1024**3),'minimumFreeBytes':1024**3,
        'classWeights':[.25,.7,2.01,1.77,.27],'diceWeight':.5,'freezeEncoderStages':[0,1],
        'freezeBatchNormStatistics':True,'criticalMonitorStopDrop':.02,'criticalSelectionTolerance':.005,
        'earlyStoppingPatience':1,'gradientClipNorm':1.,'automaticResumeOrRetryAllowed':False,
        'augmentation':'paired rot90/mirror and +/-5% brightness, +/-5 levels; no crop, zoom or structural erasure',
        'clock':'From before first batch through checkpoint/monitoring; input audit and initial baseline monitor recorded separately',
        'promotionAllowed':False,'researchOnly':True,'commercialUse':'not_allowed'}


def safe_output(directory,name):
    directory=Path(directory).resolve();path=directory/name
    if not directory.is_relative_to(EXPERIMENTS.resolve()) or path.resolve().parent!=directory or path.is_symlink():
        raise ValueError('All training writes must remain in their isolated research directory')
    return path


def guard(snapshot,elapsed):
    if elapsed>=POLICY['maxTrainingSeconds']:raise RuntimeError('120-second training/monitoring bound reached')
    if snapshot['rssBytes']>POLICY['maxRssBytes']:raise RuntimeError('Research pilot RSS bound exceeded')
    if snapshot['availablePhysicalBytes']<POLICY['minimumFreeBytes']:raise RuntimeError('Free physical memory below 1 GiB')


def monitor(model,records):
    import torch
    from ..nn.metrics import confusion,from_confusion
    model.eval();counts={source:np.zeros((5,5),np.int64) for source in ('cubicasa','resplan')}
    with torch.inference_mode():
        for row,image,mask in records:
            pred=model(torch.from_numpy(image.astype(np.float32)/255.)[None,None]).argmax(1)[0].numpy()
            counts[row['dataset']]+=confusion(pred,mask)
    return {source:from_confusion(counts[source]) for source in counts}


def regressions(baseline,candidate,tolerance):
    return [f'{source}:{label}:{metric}' for source in baseline for label in ('wall','window','room') for metric in ('iou','precision')
        if candidate[source][label][metric] is None or baseline[source][label][metric] is None
        or candidate[source][label][metric]<baseline[source][label][metric]-tolerance]


def finalize(directory):
    """Publish only a fully saved checkpoint. This performs no optimizer work."""
    directory=Path(directory);record=json.loads(safe_output(directory,'run.json').read_text())
    completed=record['checkpoints']
    if not completed:
        record.update(status='stopped-no-complete-checkpoint',modelSha256=None)
        dump(safe_output(directory,'run.json'),record);return None
    safe=[r for r in completed if not r['criticalSelectionRegressions']]
    chosen=max(safe or completed,key=lambda r:r['meanMonitorIoU'])
    source=safe_output(directory,chosen['file']);assert sha(source)==chosen['sha256']
    target=safe_output(directory,'model.pt')
    if not target.exists():
        with source.open('rb') as a,target.open('xb') as b:shutil.copyfileobj(a,b)
    assert sha(target)==chosen['sha256']
    record.update(modelSha256=sha(target),evaluationCheckpoint=chosen['file'],monitorSafe=bool(safe),
        evaluationSelection='Best critical-safe mean monitor IoU; if none are safe, best completed checkpoint for failure analysis only',
        researchOnly=True,promotionAllowed=False,commercialUse='not_allowed')
    fatal=WORK/'pilot-fatal-stop.json'
    if fatal.exists():record.update(status='resource-stopped',fatalStop=json.loads(fatal.read_text()))
    dump(safe_output(directory,'run.json'),record)
    dump(WORK/'candidate.json',{'directory':str(directory),'runId':directory.name,'modelSha256':record['modelSha256'],
         'researchOnly':True,'promotionAllowed':False,'monitorSafe':record['monitorSafe']})
    assert_protected();return directory


def run():
    if (WORK/'pilot-claim.json').exists():raise RuntimeError('The single authorized pilot has already been claimed; no additional run/resume')
    import cv2,torch
    from ..nn.model import load_checkpoint,save_checkpoint,n_params
    from ..nn.train import dice_loss
    initial=assert_protected();data=json.loads((WORK/'readiness.json').read_text());gate=json.loads((WORK/'baseline-gate.json').read_text())
    assert data['passed'] and data['knownPilotLeakageAfterExclusions']==0 and data['rejectedExamples']==23
    assert gate['passed'] and gate['comparedOriginalDrawings']==64 and gate['modelSha256']==initial['selected']['sha256']
    assert data['reservedCubicasaSources']==800 and data['officialPartitionsUnchanged']
    retained=json.loads((WORK/'baseline-retention-v1/results.json').read_text())
    assert retained['selectedModelUnchanged'] and len(retained['models'][0]['examples'])==66
    assert '48 passed' in (WORK/'contracts-v2.log').read_text(encoding='utf-16'),'Safety contracts must pass'
    config_file=EXPERIMENTS/'pilot-v1.json';frozen=json.loads(config_file.read_text())
    assert frozen['policy']==POLICY and frozen['initialCheckpointSha256']==initial['selected']['sha256']
    cv2.setNumThreads(1);torch.set_num_threads(4);torch.use_deterministic_algorithms(True);torch.manual_seed(42)
    prepared_start=time.monotonic();arrays={'train':[],'monitor':[]}
    for role,key in [('train','training'),('monitor','monitoring')]:
        for row in data[key]:
            path=Path(row['file']);assert path.resolve().is_relative_to((WORK/'pilot-inputs').resolve()) and sha(path)==row['sha256']
            with np.load(path,allow_pickle=False) as z:image=z['image'].copy();mask=z['mask'].copy()
            assert image.shape==mask.shape==(256,256) and set(np.unique(mask))<=set(range(5))
            arrays[role].append((row,image,mask))
    directory=EXPERIMENTS/('C'+time.strftime('%Y%m%d-%H%M%S')+'-mixed-frozen-s42-'+uuid.uuid4().hex[:8])
    directory.mkdir(parents=True,exist_ok=False)
    source=ROOT/'ai/runs'/initial['selected']['runId']/'model.pt';assert sha(source)==initial['selected']['sha256']
    # Only the isolated byte-for-byte copy is loaded by the training process.
    parent=safe_output(directory,'initial-readonly-copy.pt')
    with source.open('rb') as a,parent.open('xb') as b:shutil.copyfileobj(a,b)
    assert sha(parent)==initial['selected']['sha256']
    model,checkpoint=load_checkpoint(parent);config=checkpoint['config']
    assert config['inputSize']==256 and config['base']==16 and len(config['classes'])==5
    for stage in POLICY['freezeEncoderStages']:
        for parameter in model.enc[stage].parameters():parameter.requires_grad_(False)
    baseline_monitor=monitor(model,arrays['monitor']);guard(resources(),0.)
    claim={'directory':str(directory),'claimedUtc':time.time(),'policy':POLICY,'parentSha256':sha(parent),
           'dataSha256':sha(WORK/'readiness.json'),'baselineGateSha256':sha(WORK/'baseline-gate.json'),
           'frozenConfigSha256':sha(config_file),'trainingSourceSha256':sha(Path(__file__)),
           'inputPreparationSourceSha256':sha(Path(__file__).with_name('stage5c_data.py')),
           'augmentationSourceSha256':sha(ROOT/'ai/ghai/pilots/data.py')}
    with (WORK/'pilot-claim.json').open('x',encoding='utf-8') as file:json.dump(claim,file,indent=2)
    record={**claim,'runId':directory.name,'status':'running','researchOnly':True,'commercialUse':'not_allowed','promotionAllowed':False,
        'sourceConfig':config,'baselineMonitor':baseline_monitor,'steps':0,'checkpoints':[],
        'totalParameters':n_params(model),'trainableParameters':sum(p.numel() for p in model.parameters() if p.requires_grad),
        'preparationAndInitialMonitorSeconds':time.monotonic()-prepared_start,
        'software':{'torch':torch.__version__,'opencv':cv2.__version__,'numpy':np.__version__},'modelSha256':None}
    dump(safe_output(directory,'run.json'),record);dump(safe_output(directory,'policy.json'),POLICY)
    optimizer=torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],lr=1e-5,weight_decay=1e-4)
    ce=torch.nn.CrossEntropyLoss(weight=torch.tensor(POLICY['classWeights'],dtype=torch.float32))
    by_source={name:[r for r in arrays['train'] if r[0]['dataset']==name] for name in ('cubicasa','resplan')}
    rng=np.random.default_rng(42);orders={name:rng.permutation(len(rows)).tolist() for name,rows in by_source.items()}
    assert min(map(len,orders.values()))>=24
    begin=time.monotonic();cpu=time.process_time();done=threading.Event();stale=0;best=-float('inf')
    def watchdog():
        while not done.wait(.1):
            try:guard(resources(),time.monotonic()-begin)
            except Exception as error:
                dump(WORK/'pilot-fatal-stop.json',{'runId':directory.name,'reason':str(error),'wallSeconds':time.monotonic()-begin,'resources':resources()})
                os._exit(124)
    guardian=threading.Thread(target=watchdog,daemon=True);guardian.start()
    try:
        with safe_output(directory,'steps.jsonl').open('x',encoding='utf-8') as log:
            for step in range(1,13):
                guard(resources(),time.monotonic()-begin);model.train()
                for module in model.modules():
                    if isinstance(module,torch.nn.modules.batchnorm._BatchNorm):module.eval()
                batch=[by_source[name][i] for name in ('cubicasa','resplan') for i in orders[name][(step-1)*2:step*2]]
                transformed=[safe_augment(image,mask,np.random.default_rng((42,step,j))) for j,(_,image,mask) in enumerate(batch)]
                x=torch.from_numpy(np.stack([r[0] for r in transformed]).astype(np.float32)/255.)[:,None]
                y=torch.from_numpy(np.stack([r[1] for r in transformed]).astype(np.int64))
                optimizer.zero_grad(set_to_none=True);logits=model(x);loss=ce(logits,y)+.5*dice_loss(logits,y,5)
                if not torch.isfinite(loss):raise RuntimeError('Nonfinite loss; stop without retry')
                loss.backward();norm=torch.nn.utils.clip_grad_norm_(model.parameters(),1.,error_if_nonfinite=True);optimizer.step()
                record['steps']=step
                entry={'step':step,'loss':float(loss.detach()),'gradientNorm':float(norm),
                    'samples':[{'dataset':row['dataset'],'sourceId':row['sourceId']} for row,_,_ in batch],
                    'wallSeconds':time.monotonic()-begin,'resources':resources()}
                log.write(json.dumps(entry,allow_nan=False)+'\n');log.flush();os.fsync(log.fileno())
                if step%4==0:
                    metrics=monitor(model,arrays['monitor']);unsafe=regressions(baseline_monitor,metrics,.02)
                    eligible=regressions(baseline_monitor,metrics,.005)
                    score=float(np.mean([metrics[s]['mean']['iou'] for s in metrics]))
                    path=safe_output(directory,f'step-{step:03d}.pt');temporary=safe_output(directory,f'step-{step:03d}.writing')
                    extra={'runId':directory.name,'lineage':{'licenceClass':'research_only','datasets':['cubicasa5k','resplan'],
                        'commercialUse':'not_allowed','licenses':['CC BY-NC-SA 4.0','CC BY 4.0']},
                        'stage5c':{'seed':42,'step':step,'parentSha256':sha(parent),'dataSha256':claim['dataSha256'],'promotionAllowed':False}}
                    with temporary.open('xb') as file:save_checkpoint(file,model,config,extra);file.flush();os.fsync(file.fileno())
                    if path.exists():raise FileExistsError('Immutable checkpoint exists')
                    temporary.rename(path)
                    record['checkpoints'].append({'file':path.name,'step':step,'sha256':sha(path),'monitor':metrics,
                        'meanMonitorIoU':score,'criticalSelectionRegressions':eligible,'criticalStopRegressions':unsafe})
                    dump(safe_output(directory,'run.json'),record)
                    print('PILOT',step,'/12','loss',round(entry['loss'],5),'monitor',round(score,5),'stop flags',unsafe,flush=True)
                    if unsafe:record['earlyStop']='Critical monitor regression >0.02';break
                    if not eligible and score>best:best=score;stale=0
                    else:stale+=1
                    if stale>=1:record['earlyStop']='No critical-safe validation improvement; patience 1';break
                guard(resources(),time.monotonic()-begin)
        record['status']='early-stopped' if record.get('earlyStop') else 'completed'
    except Exception as error:record.update(status='stopped',error=f'{type(error).__name__}: {error}')
    finally:
        done.set();guardian.join(timeout=1)
        record.update(trainingWallSeconds=time.monotonic()-begin,trainingProcessCpuSeconds=time.process_time()-cpu,resourceEnd=resources())
        dump(safe_output(directory,'run.json'),record)
    finalize(directory)
    print('Single research pilot finished; no further runs or promotion',flush=True)
