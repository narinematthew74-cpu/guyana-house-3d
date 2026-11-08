"""Sequential, resumable bounded validation/evaluation, never fits a model."""
from pathlib import Path
import argparse,sys,subprocess,os,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--phase',choices=['validation','evaluation'],required=True);args=p.parse_args()
    protected();rows=read(PREPARED/(args.phase+'.json'))['rows'];directory=WORK/(args.phase+'-v1');directory.mkdir(exist_ok=True);out=[]
    for i,row in enumerate(rows):
        target=directory/str(i).zfill(3)
        if not (target/'results.json').exists():
            if target.exists():raise RuntimeError('Preserve partial run; investigate '+str(target))
            with (directory/(str(i).zfill(3)+'.log')).open('w',encoding='utf8') as log:
                start=time.perf_counter();proc=subprocess.Popen([sys.executable,str(ROOT/'ai/tools/stage6b_worker.py'),'--phase',args.phase,'--index',str(i),'--output',str(target)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','OMP_NUM_THREADS':'2','MKL_NUM_THREADS':'2'})
                try:code=proc.wait(timeout=240)
                except subprocess.TimeoutExpired:proc.kill();proc.wait();raise RuntimeError('Worker timeout; stopped')
            if code:raise RuntimeError('Worker failed; see '+str(target)+'.log')
            print(i,row['sourceId'],round(time.perf_counter()-start,2),flush=True)
        out.append({'sourceId':row['sourceId'],'path':str(target),'completed':True})
        dump(directory/'progress.json',{'rows':out,'complete':len(out)==len(rows)})
    protected()
