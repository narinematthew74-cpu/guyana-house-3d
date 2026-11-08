"""Seal completed research only after independent evaluation and compatibility checks."""
from pathlib import Path
from datetime import datetime,timezone
import sys,subprocess,zipfile,re
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage6b import ROOT,WORK,read,dump,sha
from stage6b_verify import inputs
def log(name):
    b=(WORK/name).read_bytes();return b.decode('utf-16' if b.startswith(b'\xff\xfe') else 'utf-8-sig')
if __name__=='__main__':
    final=ROOT/'docs/benchmarks/stage6b-v1/verification.json';assert not final.exists();inputs();initial=read(WORK/'initial-state.json');assert sha(initial['archive'])==initial['archiveSha256']
    frozen=read(WORK/'frozen.json');when=datetime.fromisoformat(frozen['createdUtc']).timestamp()
    for phase,n in [('validation',12),('evaluation',76),('unseen',12)]:
        progress=read(WORK/(phase+'-v1/progress.json'));assert progress['complete'] and len(progress['rows'])==n
        if phase!='validation':
            for r in progress['rows']:assert (Path(r['path'])/'results.json').stat().st_mtime>when
    result=read(WORK/'evaluation-report-v1/results.json');assert len(result['rows'])==88 and len(result['regressions13'])==13
    assert all(r['outputs']['C']['openingsPreservedFromStage6A'] for r in result['rows'])
    assert '295 passed, 1 skipped' in log('python-tests.log') and '613 passed' in log('frontend-tests.log') and '22 passed' in log('backend-tests.log')
    assert '1 passed' in log('coco-test.log')
    status=read(WORK/'frontend-status.json');assert all(v==0 for v in status.values())
    assert read(WORK/'desktop-native/report.json')['passed'] and read(WORK/'desktop-verification.json')['passed']
    assert read(WORK/'evaluation-report-v1/viewer-test.json')['passed'] and read(WORK/'frontend-geometry.json')['passed']
    for phase in ['performance-v1','production-performance-v1']:
        p=read(WORK/phase/'results.json');assert p['completed'] and len(p['rows'])==3 and not p['errors']
    assert read(WORK/'visual-review.json')['parameterChangesAfterReview'] is False
    for p in WORK.rglob('*.pt'):assert any(part.startswith('pytest-') for part in p.relative_to(WORK).parts),'Unexpected checkpoint '+str(p)
    source=[p for base in ['ai/ghai/realworld','ai/tools','ai/tests','tools'] for p in (ROOT/base).glob('*stage6b*') if p.is_file()]+[p for p in (ROOT/'ai/experiments/stage6b').iterdir() if p.is_file()]
    for p in source:
        if p.suffix=='.py':compile(p.read_text(encoding='utf8'),str(p),'exec')
    report=ROOT/'docs/AI_STAGE6B_STRUCTURAL_REFINEMENT_REPORT.md'
    for target in re.findall(r'\]\(([^)]+)\)',report.read_text(encoding='utf8')):
        if target=='benchmarks/stage6b-v1/verification.json':continue
        assert (report.parent/target).exists(),target
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0');files=[]
    for name in sorted(set(names)):
        p=ROOT/name
        if not name or not p.is_file() or name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')) or p==final:continue
        if p.suffix.lower() in ('.pt','.pth','.exe','.zip','.pyd','.msi'):continue
        files.append((p,name))
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'/('post-stage6b-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p,name in files:z.write(p,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    evidence={p.relative_to(WORK).as_posix():sha(p) for p in WORK.rglob('*') if p.is_file() and p.suffix.lower() in ('.json','.jsonl','.html','.png','.npz','.log') and p.name not in ('finish.log','completion.json','verify.log') and not any(x.startswith(('native-data-','pytest-')) for x in p.relative_to(WORK).parts)}
    seal={'schema':'ghx.stage6b-verification/1','completed':True,'completedUtc':datetime.now(timezone.utc).isoformat(),'trainingRuns':0,'classicalFittingRuns':0,'productionChanged':False,'modelPromoted':False,'deploymentRecommended':False,'researchAssetsPackaged':False,
        'productionSha256':read(ROOT/'ai/runs/active-model.json')['sha256'],'sourceHashes':{p.relative_to(ROOT).as_posix():sha(p) for p in source},'evidenceHashes':evidence,
        'reportSha256':sha(report),'summarySha256':sha(ROOT/'docs/benchmarks/stage6b-v1/results-summary.json'),'frozenConfigurationSha256':sha(WORK/'frozen.json'),
        'tests':{'pythonPassed':296,'developmentEnvironmentSkippedCoveredSeparately':1,'frontend':613,'backend':22,'nativeInstalled':True,'desktopPayloadsUnchanged':4,'executableHashesUnchanged':3,'offlineInspectorCases':88,'frontendGeometryOutputs':352},
        'validationDrawings':12,'reusedEvaluationDrawings':76,'previouslyUnevaluatedOfficialTestDrawings':12,
        'preStageCheckpoint':{k:initial[k] for k in ['archive','archiveSha256','sourceFiles']},'postStageCheckpoint':{'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':len(files)},
        'recommendation':'No deployment; unchanged geometry is not a refinement gain. Improve structural extraction and obtain junction/footprint truth before automatic fallback. Stop for review.'}
    dump(final,seal);dump(WORK/'completion.json',seal);print('Stage6B completed and sealed; no training, deployment or production changes')
