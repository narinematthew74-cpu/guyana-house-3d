"""Merge complete identical-input model evaluations; stop only the owned redundant worker.

The original serial worker is stopped after its 64-case baseline is fully persisted.
The separate preserved-pilot worker performs the other 64 cases, avoiding a duplicated
second model and permitting bounded independent CPU evaluation without any training.
"""
from pathlib import Path
import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.cubicasa import sha
from ghai.realworld.evaluate import ROOT,dump
from ghai.benchmark.viewer import write_viewer


def annotate_viewer(page):
    text=page.read_text(encoding='utf-8')
    text=text.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics',
                      'original CubiCasa official-test drawings; noncommercial research')
    text=text.replace('Original rendered drawing','Original drawing (whole-frame reference resize)')
    text=text.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.',
        'CubiCasa5K, Kalervo et al. (2019), official archive CC BY-NC-SA 4.0. Internal noncommercial research. Generic room includes all annotated Space subtypes; 3D scale is illustrative. Unavailable classes are withheld.')
    text=text.replace('Not original scans or Guyanese drawings.',
        'No Guyanese or Caribbean representation is established. Colored difference panels may contain partial annotations: inspect unavailableReasons and casesScored before interpreting a class. Original files remain unchanged; display/scoring rasters are at most 1024 pixels on the long edge.')
    text=text.replace('w.height||house.wallHeight||2.7','w.height||house.defaults?.wallHeight||2.7')
    page.write_text(text,encoding='utf-8')


def stop_owned_baseline():
    script=r'''
$owned = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object {
  $_.CommandLine -like '*ai/tools/stage5b_evaluate.py*' -and
  ($_.CommandLine.EndsWith('--output ' + $env:GHAI_EVAL_OUTPUT_MARKER) -or $_.CommandLine.Contains('--output ' + $env:GHAI_EVAL_OUTPUT_MARKER + ' '))
})
if ($owned.Count -gt 2) { throw 'Unexpected owned evaluator count' }
if ($owned.Count -eq 2 -and -not ($owned | Where-Object { $_.ParentProcessId -in $owned.ProcessId })) { throw 'Evaluator pair is not a launcher and child' }
$stats = @($owned | ForEach-Object { Get-Process -Id $_.ProcessId | Select-Object Id,CPU,WorkingSet64,PeakWorkingSet64 })
$owned | ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
ConvertTo-Json -InputObject @{ ownedProcesses=$stats; stoppedAfterCompleteBaseline=$true } -Depth 5
'''
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                          env={**os.environ,'GHAI_EVAL_OUTPUT_MARKER':'.verification/stage5b/real-evaluation-v1'},
                          capture_output=True,text=True,timeout=45,check=True)
    return json.loads(result.stdout)


def main(output):
    if output.exists():raise FileExistsError('New final evaluation directory required')
    work=ROOT/'.verification/stage5b';baseline=work/'real-evaluation-v1';candidate=work/'real-candidate-v1'
    stopped=False;receipt=None;start=time.monotonic()
    while time.monotonic()-start<3600:
        try:
            a=json.loads((baseline/'results.json').read_text())
            model=next(m for m in a['models'] if m['selected'])
            if len(model['examples'])==64:
                if not stopped:
                    receipt=stop_owned_baseline();dump(work/'baseline-worker-stop.json',receipt);stopped=True
                b=json.loads((candidate/'results.json').read_text())
                if b.get('selectedModelUnchanged') and len(b['models'])==1 and len(b['models'][0]['examples'])==64:break
        except (FileNotFoundError,json.JSONDecodeError,StopIteration):pass
        time.sleep(2)
    else:raise TimeoutError('Complete model evaluations were not available in the bounded collection window')
    if a['protocolHash']!=b['protocolHash'] or a['annotationsSha256']!=b['annotationsSha256'] or a['protocol']!=b['protocol']:
        raise ValueError('Model evaluation protocols differ')
    second=b['models'][0]
    if [r['sourceId'] for r in model['examples']]!=[r['sourceId'] for r in second['examples']]:
        raise ValueError('Model evaluations have different frozen examples/order')
    for x,y in zip(model['examples'],second['examples']):
        if x['sourceImageSha256']!=y['sourceImageSha256'] or x['referenceSize']!=y['referenceSize']:
            raise ValueError('Model reference images differ')
        if x.get('originalToPreparedMatrix')!=y.get('originalToPreparedMatrix'):
            raise ValueError('Production preprocessing transforms differ between models')
    initial=json.loads((work/'initial-state.json').read_text())
    if not all(sha(ROOT/p)==v for p,v in initial['protected'].items()):
        raise ValueError('Production model/source, prior checkpoints or frozen ledgers changed')
    report={k:copy.deepcopy(v) for k,v in a.items() if k!='models'}
    report.update(models=[model,second],selectedModelUnchanged=True,productionChanged=False,
                  collection={'separateReadOnlyProcesses':True,'maximumEvaluationProcesses':2,'torchThreadsPerProcess':4,
                              'baselineStopReceipt':receipt,'candidateResources':b['resourcesAtEnd'],
                              'candidateProcessCpuSeconds':b['processCpuSeconds'],
                              'timingNote':'Concurrent diagnostic measurements; not a controlled production speed comparison.'})
    report['failures']=[{'runId':m['runId'],'id':r['id'],'error':r['executionError']} for m in report['models'] for r in m['examples'] if r.get('executionError')]
    output.mkdir(parents=True)
    for directory,m in [(baseline,model),(candidate,second)]:
        shutil.copytree(directory/m['runId'],output/m['runId'])
    dump(output/'results.json',report);write_viewer(output,report)
    annotate_viewer(output/'index.html')
    dump(output/'summary.json',{**report,'models':[{k:v for k,v in m.items() if k!='examples'} for m in report['models']]})
    print('Merged complete two-model, 64-original-drawing evaluation',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    main(p.parse_args().output)
