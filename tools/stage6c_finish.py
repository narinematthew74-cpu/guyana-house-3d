"""Seal the private comparison workflow only after successful acceptance checks."""
from pathlib import Path
from datetime import datetime,timezone
import json,subprocess,zipfile
from stage6c_verify import ROOT,read,sha
WORK=ROOT/'.verification/stage6c'
def log(name):
    b=(WORK/name).read_bytes()
    return b.decode('utf-16' if b.startswith(b'\xff\xfe') else 'utf-8-sig',errors='replace')
if __name__=='__main__':
    assert '304 passed, 1 skipped' in log('python-regression.log')
    assert '627 passed' in log('frontend-tests.log') and '22 passed' in log('backend-tests.log')
    assert '1 passed' in log('coco-test.log')
    assert log('lint-status.txt').strip()=='0'
    assert 'error TS' not in log('typecheck-v2.log') and 'tsc --noEmit' in log('typecheck-v2.log')
    assert 'test result: ok' in log('native-rust-tests.log')
    for mode in ['research','stable']:assert read(WORK/f'native-{mode}-v1/report.json')['passed']
    comparison=read(WORK/'native-research-v1/comparison-evidence.json')
    assert comparison['passed'] and comparison['projectByteEquivalent'] and comparison['matchingCamera'] and comparison['calls']==1
    protected=read(WORK/'protected-verification-v2.json');assert protected['passed']
    report=ROOT/'docs/AI_STAGE6C_COMPARISON_REPORT.md'
    assert 'pending final verification' not in report.read_text(encoding='utf8')
    source=['ai/ghai/realworld/stage6c.py','ai/tools/stage6c_compare.py','ai/tests/test_stage6c.py','ai/experiments/stage6c/assets.json',
            'frontend/src/lib/researchComparison.ts','frontend/src/lib/__tests__/researchComparison.test.ts',
            'frontend/src/app/api/research-comparison/route.ts','frontend/src/components/ResearchComparison.tsx',
            'frontend/src/components/AiPlanImport.tsx','frontend/next.config.ts','frontend/tsconfig.research.json',
            'frontend/eslint.config.mjs','frontend/.gitignore','tools/prepare-desktop.mjs','Start Research Desktop.cmd',
            'tools/stage6c-comparison-steps.mjs','tools/stage6c-native-smoke.mjs','tools/stage6c_verify.py','tools/stage6c_finish.py']
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    files=[]
    for name in sorted(set(names)):
        p=ROOT/name
        if not name or not p.is_file() or name.startswith(('ai/datasets/public/','.verification/','desktop-runtime/')):continue
        if p.suffix.lower() in ('.pt','.pth','.exe','.zip','.pyd','.msi'):continue
        files.append((p,name))
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints'/('post-stage6c-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip')
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p,name in files:z.write(p,name)
    with zipfile.ZipFile(archive) as z:assert z.testzip() is None
    evidence={}
    for p in WORK.rglob('*'):
        if not p.is_file() or any(part.startswith(('native-data-','pytest-','backend-pytest')) for part in p.relative_to(WORK).parts):continue
        if p.suffix not in ('.json','.log','.png','.txt') or p.name in ('completion.json','finish.log'):continue
        evidence[p.relative_to(WORK).as_posix()]=sha(p)
    result={'schema':'ghx.stage6c-verification/1','completed':True,'createdUtc':datetime.now(timezone.utc).isoformat(),
            'trainingRuns':0,'modelPromoted':False,'publicBuildCreated':False,'productionInferenceChanged':False,
            'sourceHashes':{name:sha(ROOT/name) for name in source},'evidenceHashes':evidence,'reportSha256':sha(report),
            'protectedAssets':protected,'tests':{'python':305,'frontend':627,'backend':22,'nativeResearch':True,'nativeStable':True},
            'postStageCheckpoint':{'archive':str(archive),'archiveSha256':sha(archive),'sourceFiles':len(files)},
            'recommendation':'Private comparison only. Stop for review; no promotion or public distributable.'}
    (WORK/'completion.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print('Stage 6C private comparison verified and checkpointed; no deployment or training.')
