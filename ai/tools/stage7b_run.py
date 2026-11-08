"""Bounded subprocess runner; refuses replacement of partial evidence."""
from pathlib import Path
import sys,argparse,time,subprocess
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump
WORK=ROOT/'.verification/stage7b'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('cohort',choices=['historical','development','final']);a=p.parse_args()
    start=time.perf_counter();statuses=[]
    if a.cohort!='historical':assert read(WORK/'baseline-reproduction.json')['passed']
    for i,_ in enumerate(read(WORK/(a.cohort+'.json'))['rows']):
        if time.perf_counter()-start>7200:raise RuntimeError('Two-hour batch cap reached')
        out=WORK/a.cohort/str(i).zfill(3)
        if (out/'results.json').exists():continue
        assert not out.exists(),'Partial run requires investigation; never overwrite'
        with (WORK/f'{a.cohort}-{i:03}.log').open('x',encoding='utf8') as log:
            try:
                r=subprocess.run([sys.executable,str(ROOT/'ai/tools/stage7b_case.py'),'--cohort',a.cohort,'--index',str(i)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,timeout=240)
                status={'index':i,'exitCode':r.returncode,'timeout':False}
            except subprocess.TimeoutExpired:status={'index':i,'exitCode':None,'timeout':True}
        statuses.append(status);dump(WORK/(a.cohort+'-status.json'),statuses);print(status,flush=True)
        if status['exitCode']!=0:raise RuntimeError('Stop at failed worker; inspect retained log')
