"""Sequential bounded unseen evaluation, stopped on any failure."""
from pathlib import Path
import sys,subprocess,time,os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
if __name__=='__main__':
    protected();assert read(WORK/'evaluation-v1/progress.json')['complete'];directory=WORK/'unseen-v1';directory.mkdir(exist_ok=True);rows=[]
    for i,obj in enumerate(read(WORK/'unseen-reservation.json')['rows']):
        folder=directory/str(i).zfill(3)
        if not (folder/'results.json').exists():
            if folder.exists():raise RuntimeError('Preserve partial unseen run '+str(folder))
            with (directory/(str(i).zfill(3)+'.log')).open('w',encoding='utf8') as log:
                tick=time.perf_counter();proc=subprocess.Popen([sys.executable,str(ROOT/'ai/tools/stage6b_unseen.py'),'--index',str(i)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'OMP_NUM_THREADS':'2','MKL_NUM_THREADS':'2','PYTHONDONTWRITEBYTECODE':'1'})
                try:code=proc.wait(timeout=240)
                except subprocess.TimeoutExpired:proc.kill();proc.wait();raise RuntimeError('Unseen worker timeout')
            if code:raise RuntimeError('Unseen worker failed '+str(folder)+'.log')
            print(i,obj['sourceId'],round(time.perf_counter()-tick,2),flush=True)
        rows.append({'sourceId':obj['sourceId'],'path':str(folder),'complete':True});dump(directory/'progress.json',{'rows':rows,'complete':len(rows)==12})
    protected()
