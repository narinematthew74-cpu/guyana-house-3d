"""Wait for prerequisites, launch one pilot once, then bounded read-only evaluation."""
from pathlib import Path
import json
import os
import subprocess
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5c_data import ROOT,WORK,assert_protected,dump


def main():
    if (WORK/'controller.json').exists():raise FileExistsError('Controller already exists; inspect it, never auto-restart training')
    state={'phase':'waiting-for-gates','maxTrainingInvocations':1,'trainingInvocations':0,'automaticRetry':False}
    dump(WORK/'controller.json',state);start=time.monotonic()
    gates=['readiness.json','baseline-gate.json','baseline-retention-v1/summary.json','source-review-v2/review.json','visual-review.json']
    while not all((WORK/p).is_file() for p in gates):
        if time.monotonic()-start>1800:raise TimeoutError('Prerequisite wait bound reached; no training started')
        time.sleep(2)
    for name in ('readiness.json','baseline-gate.json'):
        assert json.loads((WORK/name).read_text())['passed']
    assert_protected();state.update(phase='single-pilot',trainingInvocations=1);dump(WORK/'controller.json',state)
    environment={**os.environ,'OMP_NUM_THREADS':'4','MKL_NUM_THREADS':'4','PYTHONUTF8':'1'}
    with (WORK/'training.log').open('w',encoding='utf-8') as log:
        # This is the only training invocation in this controller. No retry path.
        trained=subprocess.run([sys.executable,str(ROOT/'ai/tools/stage5c_train.py')],cwd=ROOT,env=environment,stdout=log,stderr=subprocess.STDOUT)
    state['trainingExitCode']=trained.returncode
    if not (WORK/'candidate.json').exists() and (WORK/'pilot-claim.json').exists():
        from ghai.realworld.stage5c_train import finalize
        claim=json.loads((WORK/'pilot-claim.json').read_text());finalize(claim['directory'])
    if not (WORK/'candidate.json').exists():
        state.update(phase='finished-without-complete-candidate',additionalTrainingAllowed=False);dump(WORK/'controller.json',state);return
    assert_protected();candidate=json.loads((WORK/'candidate.json').read_text());state['phase']='read-only-candidate-evaluation'
    dump(WORK/'controller.json',state);processes=[]
    commands=[('real',[str(ROOT/'ai/tools/stage5c_candidate.py')]),
              ('retention',[str(ROOT/'ai/tools/stage5c_retention.py'),'--candidate',candidate['directory']])]
    for name,args in commands:
        log=(WORK/f'candidate-{name}.log').open('w',encoding='utf-8')
        process=subprocess.Popen([sys.executable,*args],cwd=ROOT,env=environment,stdout=log,stderr=subprocess.STDOUT)
        processes.append((name,process,log))
    begin=time.monotonic()
    while any(process.poll() is None for _,process,_ in processes):
        if time.monotonic()-begin>2460:
            for _,process,_ in processes:
                if process.poll() is None:subprocess.run(['taskkill.exe','/PID',str(process.pid),'/T','/F'],capture_output=True)
            state['evaluationStop']='Read-only evaluation bound reached';break
        time.sleep(1)
    state['evaluationExitCodes']={name:process.wait() for name,process,_ in processes}
    for _,_,log in processes:log.close()
    state.update(phase='finished',additionalTrainingAllowed=False);assert_protected();dump(WORK/'controller.json',state)
    print('One pilot and candidate evaluation finished; no further training or promotion',flush=True)


if __name__=='__main__':main()
