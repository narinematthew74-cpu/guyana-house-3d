"""Assemble completed read-only evaluation shards without dropping cases or altering weights."""
from pathlib import Path
import argparse,copy,json,shutil,subprocess,sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.pilots.data import ROOT,sha
from ghai.pilots.train import dump
from ghai.benchmark.viewer import write_viewer


def main(original_pid):
    work=ROOT/'.verification/stage4b';base=work/'evaluation-v1';reference=work/'reference-evaluation';out=work/'evaluation-final'
    if out.exists():raise FileExistsError('Final evaluation directory already exists')
    deadline=time.monotonic()+1800
    while True:
        try:
            a=json.loads((base/'results.json').read_text());b=json.loads((reference/'results.json').read_text())
            if len(a['models'])>=4 and b['selectedModelUnchanged'] and len(b['models'])==1:break
        except (FileNotFoundError,json.JSONDecodeError):pass
        if time.monotonic()>deadline:raise RuntimeError('Read-only evaluation shard wait budget exceeded')
        time.sleep(5)
    # The original process would repeat the reference shard. Stop only that exact
    # owned read-only command after its four complete models are durably recorded.
    script="$p=Get-CimInstance Win32_Process -Filter \"ProcessId=__PID__\"; if ($p -and $p.CommandLine -like '*ai/tools/stage4b_evaluate.py*' -and $p.CommandLine -like '*--output .verification/stage4b/evaluation-v1*') { Stop-Process -Id __PID__ -Force }"
    script=script.replace('__PID__',str(int(original_pid)))
    subprocess.run(['powershell.exe','-NoProfile','-Command',script],check=True,capture_output=True)
    if a['dataSha256']!=b['dataSha256'] or a['neuralProtocol']!=b['neuralProtocol']:raise ValueError('Incompatible evaluation protocols')
    models=[(m,base) for m in a['models'][:4]]+[(b['models'][0],reference)]
    ids=[m['runId'] for m,_ in models]
    if len(set(ids))!=5:raise ValueError('Duplicate/missing evaluation models')
    cases=None
    for m,_ in models:
        current={r['id'] for r in m['examples']}
        if len(current)!=66 or (cases is not None and current!=cases):raise ValueError('Incomplete/mismatched cases')
        cases=current
    initial=json.loads((work/'initial-state.json').read_text())
    for path,value in initial['protected'].items():
        if sha(ROOT/path)!=value:raise ValueError(f'Protected source changed: {path}')
    out.mkdir()
    result=copy.deepcopy(a);result['models']=[];result['selectedModelUnchanged']=True
    result['execution']={'readOnlyReferenceShard':True,'torchThreadsPerProcess':4,'maximumConcurrentEvaluationProcesses':2,
        'productionPipelineChanged':False,'trainingResumed':False,'caseCountPerModel':66,
        'note':'Original serial evaluator stopped after four complete models to avoid repeating the independently completed reference shard.'}
    result.pop('seconds',None)
    for m,source in models:
        shutil.copytree(source/m['runId'],out/m['runId']);result['models'].append(m)
    dump(out/'results.json',result)
    dump(out/'summary.json',{**result,'models':[{k:v for k,v in m.items() if k!='examples'} for m in result['models']]})
    write_viewer(out,result)
    viewer=out/'index.html';text=viewer.read_text(encoding='utf-8')
    text=text.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics','held-out diagnostic cases (source kind is shown in metadata)')
    text=text.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.',
        'Ground truth: 64 ResPlan derived-geometry renders (CC BY 4.0, Abouagour et al.) and two project-owned synthetic drawings. Metrics keep these cohorts separate.')
    viewer.write_text(text,encoding='utf-8')
    print('FINAL EVALUATION',len(models),'models x',len(cases),'identical cases',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--original-pid',type=int,required=True);a=p.parse_args();main(a.original_pid)
