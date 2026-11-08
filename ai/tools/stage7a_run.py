"""Freeze once, then run a bounded sequential research evaluation. No model fitting."""
from pathlib import Path
import sys,json,subprocess,time,argparse
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump,sha
from ghai.realworld.stage7a_rooms import POLICY
WORK=ROOT/'.verification/stage7a'
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--freeze',action='store_true');p.add_argument('--index',type=int);a=p.parse_args()
    if a.freeze:
        assert not (WORK/'frozen.json').exists()
        dump(WORK/'protocol.json',{**POLICY,'maximumWorkerRssBytes':3*1024**3,'minimumAvailablePhysicalBytes':768*1024**2,
            'maximumTiles':196,'workerDeadlineSeconds':240,'totalDeadlineSeconds':3600,
            'variants':{'A':'unchanged production','B':'preserved Stage6A full coverage','C':'B plus isolated room boundary separation and small-region review projection'},
            'selection':'No result selector; no test-set parameter tuning. No deployment or training.',
            'reference':'Native grouped Space annotations including outdoors; illustrative scale only. No physical enclosure/footprint truth.',
            'comparison':'Paired case metrics; report failures and invalid geometry explicitly; no promotion.'})
        files=[*ROOT.glob('ai/ghai/realworld/stage7a*.py'),*ROOT.glob('ai/tools/stage7a*.py'),ROOT/'ai/tests/test_stage7a.py']
        dump(WORK/'frozen.json',{'codeHashes':{p.relative_to(ROOT).as_posix():sha(p) for p in files},'reservationSha256':sha(WORK/'reservation.json'),
            'protocolSha256':sha(WORK/'protocol.json'),'selectedModel':read(ROOT/'ai/runs/active-model.json'),'reason':'Frozen before first held-out result; no training or parameter selection on this cohort'})
        print('Protocol frozen');sys.exit()
    frozen=read(WORK/'frozen.json');assert sha(WORK/'protocol.json')==frozen['protocolSha256']
    for n,h in frozen['codeHashes'].items():assert sha(ROOT/n)==h,n
    start=time.perf_counter();outcomes=[]
    indices=[a.index] if a.index is not None else range(12)
    for index in indices:
        if time.perf_counter()-start>3600:raise RuntimeError('Total evaluation budget reached')
        output=WORK/'unseen-v1'/str(index).zfill(3)
        if (output/'results.json').exists():continue
        assert not output.exists(),'Never overwrite a failed or partial run; inspect and document it first'
        log=WORK/f'case-{index:03}.log'
        with log.open('w',encoding='utf8') as f:
            try:
                result=subprocess.run([sys.executable,str(ROOT/'ai/tools/stage7a_case.py'),'--index',str(index)],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,timeout=240)
                status={'index':index,'exitCode':result.returncode,'timeout':False}
            except subprocess.TimeoutExpired:status={'index':index,'exitCode':None,'timeout':True}
        outcomes.append(status);print(status,flush=True)
        dump(WORK/'run-status.json',outcomes)
        if status['exitCode']!=0:break
