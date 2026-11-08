"""Finish saved-output evaluation only after every bounded inference worker completes."""
from pathlib import Path
import sys,time,subprocess,json
ROOT=Path(__file__).resolve().parents[2];W=ROOT/'.verification/stage7c'
if __name__=='__main__':
    begin=time.perf_counter()
    while len(list((W/'final').glob('*/results.json')))<18 or len(list((W/'final').glob('*/topology.json')))<15:
        status=json.loads((W/'continued-status.json').read_text())
        if any(r.get('exitCode',0)!=0 for r in status):raise RuntimeError('Comparison worker failure requires review')
        if time.perf_counter()-begin>3600:raise RuntimeError('Final worker wait cap reached')
        time.sleep(5)
    jobs=[('final-evaluation',[sys.executable,'ai/tools/stage7c_evaluate.py','final'],900),
          ('unscorable',[sys.executable,'ai/tools/stage7c_unscorable.py'],720),
          ('diagnostics',[sys.executable,'ai/tools/stage7c_diagnostics.py'],600),
          ('report',[sys.executable,'ai/tools/stage7c_report.py'],240),
          ('visualize',[sys.executable,'ai/tools/stage7c_visualize.py'],300),
          ('mesh-final',['node','tools/stage7c-mesh-audit.mjs'],300)]
    statuses=[]
    for name,command,timeout in jobs:
        with (W/(name+'.log')).open('x',encoding='utf8') as f:
            r=subprocess.run(command,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,timeout=timeout)
        statuses.append({'step':name,'exitCode':r.returncode});(W/'completion-steps.json').write_text(json.dumps(statuses,indent=2));print(name,r.returncode,flush=True)
        if r.returncode:raise RuntimeError('Stop and inspect '+name)
    with (W/'desktop-integrity-v2.json').open('x',encoding='utf8') as f:
        r=subprocess.run([sys.executable,'tools/stage6c_verify.py'],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,timeout=600)
    assert r.returncode==0
    print('Desktop identities verified; evaluate final report and seal separately',flush=True)
