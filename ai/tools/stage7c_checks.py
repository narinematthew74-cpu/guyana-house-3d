"""Bounded non-training regression checks with true subprocess exit codes."""
from pathlib import Path
import subprocess,sys,json
ROOT=Path(__file__).resolve().parents[2];W=ROOT/'.verification/stage7c'
if __name__=='__main__':
    tests=['stage7c','stage7c_review','stage7b','stage7a','stage7a_trace','stage6a','stage6b','stage6c','stage5g','stage5g_visibility','to_house','multi_storey','normalize','geometry','taxonomy','annotation','benchmark','public_datasets','realeval']
    jobs=[('python',[sys.executable,'-m','pytest',*[f'ai/tests/test_{n}.py' for n in tests],'-q','--basetemp=.verification/stage7c/pytest-regression'],ROOT),
          ('backend',[sys.executable,'-m','pytest','backend/tests','-q','--basetemp=.verification/stage7c/pytest-backend'],ROOT),
          ('frontend',['node','node_modules/vitest/vitest.mjs','run'],ROOT/'frontend'),
          ('typecheck',['node','node_modules/typescript/bin/tsc','--noEmit'],ROOT/'frontend'),
          ('research-typecheck',['node','frontend/node_modules/typescript/bin/tsc','-p','ai/experiments/stage7c/tsconfig.json'],ROOT)]
    results=[]
    for name,command,cwd in jobs:
        with (W/(name+'-tests.log')).open('x',encoding='utf8') as f:
            try:r=subprocess.run(command,cwd=cwd,stdout=f,stderr=subprocess.STDOUT,timeout=900);code=r.returncode
            except subprocess.TimeoutExpired:code=-1
        results.append({'check':name,'exitCode':code});(W/'test-results.json').write_text(json.dumps(results,indent=2));print(name,code,flush=True)
    if any(r['exitCode']!=0 for r in results):sys.exit(1)
