"""Bounded sequential topology replay; final parameters must already be frozen."""
from pathlib import Path
import sys,argparse,subprocess,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump
WORK=ROOT/'.verification/stage7b'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('cohort',choices=['historical','development','final']);args=p.parse_args();start=time.perf_counter();statuses=[]
    for i in range(len(read(WORK/(args.cohort+'.json'))['rows'])):
        if time.perf_counter()-start>7200:raise RuntimeError('Topology batch deadline')
        base=WORK/args.cohort/str(i).zfill(3)
        if (base/'topology.json').exists():continue
        log=WORK/f'{args.cohort}-topology-{i:03}.log'
        with log.open('x',encoding='utf8') as f:
            try:
                r=subprocess.run([sys.executable,str(ROOT/'ai/tools/stage7b_topology_case.py'),'--cohort',args.cohort,'--index',str(i)],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,timeout=240)
                status={'index':i,'exitCode':r.returncode,'timeout':False}
            except subprocess.TimeoutExpired:status={'index':i,'exitCode':None,'timeout':True}
        statuses.append(status);dump(WORK/(args.cohort+'-topology-status.json'),statuses);print(status,flush=True)
        if status['exitCode']!=0:raise RuntimeError('Retain failed output and investigate')
