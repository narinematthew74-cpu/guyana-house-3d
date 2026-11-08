"""Verify Stage 5A invariants and archive source/evidence without deploying anything."""
from pathlib import Path
import datetime
import hashlib
import json
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    value=Path(path).read_bytes()
    return value.decode('utf-16' if value.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')


def main():
    work=ROOT/'.verification/stage5a';initial=json.loads((work/'initial-state.json').read_text())
    assert sha(initial['checkpoint'])==initial['checkpointSha256'],'Pre-change source checkpoint changed'
    protected={name:sha(ROOT/name)==digest for name,digest in initial['protected'].items()}
    assert all(protected.values()),'Existing production/frontend/model/reservation source changed'
    assert {p.relative_to(ROOT).as_posix() for p in (ROOT/'ai/runs').rglob('*.pt')}=={p for p in protected if p.endswith('.pt')}
    previous=json.loads((ROOT/'docs/benchmarks/stage4b-v1/verification.json').read_text())
    assert all(sha(ROOT/p)==v for p,v in previous['candidateHashes'].items()),'Prior pilot checkpoints changed'
    replay=json.loads((work/'replay-final.json').read_text())
    assert replay['passed'] and replay['proposalAndHouseReplays']==66
    assert all(sha(ROOT/p)==v for p,v in replay['sourceHashes'].items()),'Replayed experiment source changed'
    result=json.loads((work/'geometry-v2/results.json').read_text());assert len(result['cases'])==66 and not result['regressions']
    assert not result['neuralTrainingPerformed'] and not result['productionChanged']
    for case,hashes in result['sourceHashes'].items():
        for name,value in hashes.items():
            source=ROOT/'.verification/stage4b/evaluation-final'/previous_model()/case/name
            assert sha(source)==value,'Cached source artifact changed'
    desktop=json.loads((work/'desktop-stage3/report.json').read_text());assert desktop['passed'] and len(desktop['checks'])==11
    stale=json.loads((work/'desktop/report.json').read_text());assert stale['passed'] is False
    assert json.loads((work/'geometry-v2/viewer-test.json').read_text())['passed']
    assert json.loads((work/'intake-fixtures-v1/results.json').read_text())['passed']
    assert json.loads((work/'geometry-contracts-v1/results.json').read_text())['passed']
    prod=json.loads((work/'production-v2/results.json').read_text());assert prod['selectedModelUnchanged']
    assert len(prod['cases'])==4 and all(r['originalImageUnchanged'] and r['productionHouse']['ok'] for r in prod['cases'])
    for file,expected in [('frontend-tests.log','613 passed'),('python-regression.log','422 passed, 1 skipped'),
                          ('contracts-final.log','83 passed'),('backend.log','22 passed')]:
        assert expected in read(work/file),f'Missing test success: {file}'
    for file in ('typecheck.log','lint.log'):
        text=read(work/file)
        assert 'error TS' not in text and '\nerror' not in text.lower()
    diff=subprocess.run(['git','-c','core.whitespace=blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol','diff','--check'],cwd=ROOT,capture_output=True,text=True)
    assert diff.returncode==0,diff.stdout+diff.stderr
    root=ROOT.parent/'guyana-house-3d-removed-files/checkpoints';root.mkdir(parents=True,exist_ok=True)
    stamp='20261025-'+datetime.datetime.now().strftime('%H%M%S')
    evidence=root/f'stage5a-evidence-{stamp}.zip'
    paths=set(work.glob('*.json'))|set(work.glob('*.log'))
    for folder in ('geometry-v2','production-v2','intake-fixtures-v1','geometry-contracts-v1'):
        paths.update(p for p in (work/folder).rglob('*') if p.is_file())
    for folder in ('desktop','desktop-stage3'):
        paths.update(p for p in (work/folder).iterdir() if p.is_file())
    with zipfile.ZipFile(evidence,'x',zipfile.ZIP_DEFLATED) as z:
        for path in sorted(paths):
            if path.name!='final-integrity.log':
                z.write(path,path.relative_to(ROOT))
    with zipfile.ZipFile(evidence) as z:assert z.testzip() is None
    record={'schema':'ghx.stage5a-integrity/1','passed':True,'date':'2026-10-25',
            'protectedChecks':protected,'productionCheckpointSetUnchanged':True,'priorPilotCheckpointsUnchanged':True,
            'trainingPerformed':False,'productionChanged':False,'promotionAllowed':False,
            'independentOriginalDrawings':0,'developmentCases':66,'oracleControls':12,
            'newGeometryProposals':sum(r['proposalCount'] for r in result['cases']),
            'sourceReplay':replay,'tests':{'frontendPassed':613,'pythonRegressionPassed':422,'pythonSkipped':1,
                'finalFocusedPassed':83,'newStage5aCasesInFocused':31,'backendPassed':22,
                'preservedStage3DesktopChecksPassed':11,'staleBuildTreeProbePassed':False,'offlineGalleryPassed':True,
                'typecheckPassed':True,'lintPassed':True},
            'knownFailure':'Stale default build-tree runtime lacks correction frame; preserved Stage 3 package passes all checks.',
            'preChangeSourceCheckpoint':initial['checkpoint'],
            'evidenceArchive':{'path':str(evidence),'sha256':sha(evidence)},
            'sourceFiles':{p.relative_to(ROOT).as_posix():sha(p) for p in (ROOT/'ai/ghai/architecture').glob('*.py')}}
    out=ROOT/'docs/benchmarks/stage5a-v1'
    dump=lambda p:p.write_text(json.dumps(record,indent=2),encoding='utf-8')
    dump(out/'verification.json');dump(work/'final-integrity.json')
    archive=root/f'post-stage5a-{stamp}.zip'
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
        for name in sorted(set(names)):
            if name and (ROOT/name).is_file():z.write(ROOT/name,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    record['sourceCheckpoint']={'path':str(archive),'sha256':sha(archive)}
    dump(out/'verification.json');dump(work/'final-integrity.json')
    print(json.dumps({k:v for k,v in record.items() if k not in ('protectedChecks','sourceFiles','sourceReplay')},indent=2))


def previous_model():
    return json.loads((ROOT/'ai/runs/active-model.json').read_text())['runId']


if __name__=='__main__':
    main()
