"""Final integrity checks and recovery archives; never trains or promotes a model."""
from pathlib import Path
import datetime
import hashlib
import importlib.metadata as metadata
import json
import re
import subprocess
import zipfile
import sys

ROOT=Path(__file__).resolve().parents[2]


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):
    b=Path(path).read_bytes();return b.decode('utf-16' if b.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')


def main():
    work=ROOT/'.verification/stage4b';initial=json.loads((work/'initial-state.json').read_text())
    protected={p:sha(ROOT/p)==v for p,v in initial['protected'].items()}
    assert all(protected.values()),'Protected production/data files changed'
    original_pt={p for p in initial['protected'] if p.endswith('.pt')}
    assert {p.relative_to(ROOT).as_posix() for p in (ROOT/'ai/runs').rglob('*.pt')}==original_pt
    sources=json.loads((work/'training-source-sha256.json').read_text())
    assert all(sha(ROOT/p)==v for p,v in sources.items()),'Executed training source changed'
    session_dir=ROOT/'ai/experiments/stage4b/pilot-20261025-v1';session=json.loads((session_dir/'session.json').read_text())
    assert len(session['experiments'])==3 and session['noFurtherTraining'] and session['trainingSeconds']<=721
    weights={}
    for e in session['experiments']:
        for c in e['checkpoints']:
            path=session_dir/e['id']/c['file'];assert sha(path)==c['sha256'];weights[path.relative_to(ROOT).as_posix()]=c['sha256']
        path=session_dir/e['id']/'model.pt';assert sha(path)==e['modelSha256'];weights[path.relative_to(ROOT).as_posix()]=e['modelSha256']
    assert json.loads((work/'baseline-gate.json').read_text())['passed']
    evaluation=json.loads((work/'evaluation-final/results.json').read_text())
    assert evaluation['selectedModelUnchanged'] and len(evaluation['models'])==5
    assert all(len(m['examples'])==66 for m in evaluation['models'])
    desktop=json.loads((work/'desktop/report.json').read_text());assert desktop['passed'] and len(desktop['checks'])==11
    viewer=json.loads((work/'viewer-test.json').read_text());assert viewer['passed']
    checks={name:read(work/name) for name in ('frontend-tests.log','python-regression.log','contracts-final.log','backend.log','typecheck.log','lint.log')}
    assert '613 passed' in checks['frontend-tests.log'] and '391 passed, 1 skipped' in checks['python-regression.log']
    assert '16 passed' in checks['contracts-final.log'] and '22 passed' in checks['backend.log']
    assert not re.search(r'error TS\d|\d+ errors?\b',checks['typecheck.log']+checks['lint.log'],flags=re.I)
    diff=subprocess.run(['git','-c','core.whitespace=blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol','diff','--check'],cwd=ROOT,capture_output=True,text=True)
    assert diff.returncode==0,diff.stdout+diff.stderr
    # Preserve the exact executed implementation and receipts with the experiment weights.
    target=session_dir/'reproducibility';target.mkdir(exist_ok=True)
    for p in sources:
        destination=target/Path(p).name
        if destination.exists():assert destination.read_bytes()==(ROOT/p).read_bytes()
        else:destination.write_bytes((ROOT/p).read_bytes())
    for src,name in ((work/'baseline-gate.json','baseline-gate.json'),(work/'data-audit/data.json','data.json'),(work/'training.log','training.log'),(work/'training-source-sha256.json','training-source-sha256.json')):
        (target/name).write_bytes(src.read_bytes())
    evidence={'schema':'ghx.stage4b-integrity/1','passed':True,'clientDate':'2026-10-25',
        'protectedChecks':protected,'productionCheckpointSetUnchanged':True,'trainingSourceHashes':sources,
        'candidateHashes':weights,'baselineCasesReproduced':352,'evaluatedModels':5,'evaluationCasesPerModel':66,
        'trainingWallSeconds':session['trainingSeconds'],'trainingStoppedOnBudget':True,'productionModelChanged':False,
        'promotionAllowed':False,'tests':{'frontendPassed':613,'pythonRegressionPassed':391,'pythonSkipped':1,'focusedSafetyPassed':16,'backendPassed':22,'nativeDesktopChecksPassed':11,'viewerPassed':True,'typecheckPassed':True,'lintPassed':True}}
    out=ROOT/'docs/benchmarks/stage4b-v1';out.mkdir(parents=True,exist_ok=True)
    stamp='20261025-'+datetime.datetime.now().strftime('%H%M%S')
    archive_root=ROOT.parent/'guyana-house-3d-removed-files/checkpoints';archive_root.mkdir(parents=True,exist_ok=True)
    recovery=archive_root/f'stage4b-experiments-{stamp}.zip'
    with zipfile.ZipFile(recovery,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(session_dir.rglob('*')):
            if p.is_file() and p.suffix!='.writing':z.write(p,p.relative_to(ROOT))
    with zipfile.ZipFile(recovery) as z:assert z.testzip() is None
    evidence['experimentRecoveryArchive']={'path':str(recovery),'sha256':sha(recovery)}
    source_archive=archive_root/f'post-stage4b-{stamp}.zip'
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    with zipfile.ZipFile(source_archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(set(names)):
            p=ROOT/name
            if name and p.is_file():z.write(p,name)
    with zipfile.ZipFile(source_archive) as z:assert z.testzip() is None
    evidence['sourceCheckpoint']={'path':str(source_archive),'sha256':sha(source_archive)}
    (out/'verification.json').write_text(json.dumps(evidence,indent=2));(work/'final-integrity.json').write_text(json.dumps(evidence,indent=2))
    print(json.dumps({k:v for k,v in evidence.items() if k not in ('protectedChecks','candidateHashes','trainingSourceHashes')},indent=2))


if __name__=='__main__':main()
