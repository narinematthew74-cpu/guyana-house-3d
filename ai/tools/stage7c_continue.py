"""Resume bounded workers after audited reference incompatibility, preserving failures."""
from pathlib import Path
import sys,subprocess,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump
W=ROOT/'.verification/stage7c'
if __name__=='__main__':
    begin=time.perf_counter();status=[];elig={r['sourceId']:r for r in read(W/'reference-eligibility.json')['rows']}
    for i,obj in enumerate(read(W/'final.json')['rows']):
        for name,result in [('baseline','results.json'),('topology','topology.json')]:
            if name=='topology' and not elig[obj['sourceId']]['eligible']:
                status.append({'index':i,'worker':name,'excludedFromMetrics':True,'reason':elig[obj['sourceId']]});continue
            if (W/'final'/f'{i:03}'/result).exists():continue
            assert time.perf_counter()-begin<10800
            with (W/f'continued-{i:03}-{name}.log').open('x',encoding='utf8') as f:
                try:
                    p=subprocess.run([sys.executable,str(ROOT/f'ai/tools/stage7c_{name}.py'),'--cohort','final','--index',str(i)],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,timeout=240)
                    r={'index':i,'worker':name,'exitCode':p.returncode,'timeout':False}
                except subprocess.TimeoutExpired:r={'index':i,'worker':name,'exitCode':None,'timeout':True}
            status.append(r);dump(W/'continued-status.json',status);print(r,flush=True)
            if r['exitCode']!=0:raise RuntimeError('Stop on unexpected worker failure')
    dump(W/'continued-status.json',status)
