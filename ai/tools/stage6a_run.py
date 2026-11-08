"""Sequential bounded evaluation launcher; selection is validation-only."""
from pathlib import Path
import argparse,sys,subprocess,time,os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import *
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--phase',choices=['validation','evaluation'],required=True);args=p.parse_args()
    protected();policy=read(ROOT/'ai/experiments/stage6a/protocol-v1.json');directory=WORK/(args.phase+'-v1');directory.mkdir(exist_ok=True)
    rows=read(PREVIOUS/('prepared-v3/'+args.phase+'.json'))['rows']
    configs=policy['coverageCandidates'] if args.phase=='validation' else [read(WORK/'frozen.json')['selectedCoverage']]
    outcomes=[]
    for index,record in enumerate(rows):
        for config in configs:
            name=str(index).zfill(3)+'-'+config['id'];target=directory/name
            if (target/'results.json').exists():
                outcomes.append({'sourceId':record['sourceId'],'configuration':config['id'],'path':str(target),'completed':True,'reused':True});continue
            if target.exists():raise FileExistsError('Partial run retained: '+str(target))
            start=time.perf_counter()
            with (directory/(name+'.log')).open('w',encoding='utf-8') as log:
                process=subprocess.Popen([sys.executable,str(ROOT/'ai/tools/stage6a_worker.py'),'--split',args.phase,'--index',str(index),'--coverage',config['id'],'--output',str(target)],cwd=ROOT,
                    stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OMP_NUM_THREADS':'2','MKL_NUM_THREADS':'2','PYTHONDONTWRITEBYTECODE':'1'})
                timed_out=False
                try:code=process.wait(timeout=policy['maximumWorkerSeconds'])
                except subprocess.TimeoutExpired:timed_out=True;process.kill();process.wait();code=-1
            completed=code==0 and (target/'results.json').exists()
            outcomes.append({'sourceId':record['sourceId'],'configuration':config['id'],'path':str(target),'completed':completed,'timedOut':timed_out,'exitCode':code,'seconds':time.perf_counter()-start})
            dump(directory/'progress.json',{'rows':outcomes,'completed':False,'trainingRuns':0})
            print(args.phase,record['sourceId'],config['id'],'OK' if completed else 'FAILED',round(time.perf_counter()-start,2),'seconds',flush=True)
    dump(directory/'progress.json',{'rows':outcomes,'completed':True,'trainingRuns':0,'productionChanged':False})
    if args.phase=='validation':
        scores=[]
        for config in configs:
            values=[read(Path(r['path'])/'results.json')['recognition']['perClass']['wall']['iou'] for r in outcomes if r['configuration']==config['id'] and r['completed'] and read(Path(r['path'])/'results.json')['recognition']['perClass']['wall'] is not None]
            scores.append({'configuration':config,'meanWallIoU':sum(values)/len(values) if values else -1,'eligibleCompleted':len(values),
                'allCompleted':all(r['completed'] for r in outcomes if r['configuration']==config['id'])})
        valid=[s for s in scores if s['allCompleted']]
        if not valid:raise RuntimeError('No complete validation configuration; stop before held-out evaluation')
        selected=max(valid,key=lambda s:(s['meanWallIoU'],s['configuration']['id']=='whole'))
        paths=[ROOT/'ai/ghai/realworld'/n for n in ('stage6a_coverage.py','stage6a_geometry.py','stage6a_reconstruction.py','stage6a_metrics.py')]+[ROOT/'ai/tools/stage6a_worker.py']
        dump(WORK/'frozen.json',{'selectedCoverage':selected['configuration'],'validationComparisons':scores,'validationSourceIds':[r['sourceId'] for r in rows],
            'protocolSha256':sha(ROOT/'ai/experiments/stage6a/protocol-v1.json'),'codeHashes':{p.relative_to(ROOT).as_posix():sha(p) for p in paths},
            'heldOutDataOpenedBySelection':False,'trainingRuns':0,'deploymentApproved':False})
        print('Frozen coverage:',selected,flush=True)
