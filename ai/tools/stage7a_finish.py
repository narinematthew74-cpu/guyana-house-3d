"""Seal Stage7A research evidence and verify protected inputs without building releases."""
from pathlib import Path
import sys,json,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump,sha
WORK=ROOT/'.verification/stage7a'
if __name__=='__main__':
    assert not (WORK/'completion-v2.json').exists(),'Do not overwrite a completed evidence seal'
    initial=read(WORK/'initial.json')
    for name,digest in initial['protected'].items():assert sha(ROOT/name)==digest,name
    assert sha(initial['archive'])==initial['archiveSha256']
    frozen=read(WORK/'frozen.json')
    for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest,name
    assert sha(WORK/'reservation.json')==frozen['reservationSha256']
    assert sha(WORK/'protocol.json')==frozen['protocolSha256']
    mapping=read(WORK/'mapping-validation.json');assert mapping['passed']
    assert sha(WORK/'mapped-annotations.jsonl')==mapping['outputSha256']
    assert read(WORK/'native-stable/report.json')['passed']
    files=sorted(set([*ROOT.glob('ai/ghai/realworld/stage7a*.py'),*ROOT.glob('ai/tools/stage7a*.py'),*ROOT.glob('ai/tests/test_stage7a*.py'),
        ROOT/'docs/AI_STAGE7A_REPORT.md',ROOT/'docs/ARCHITECTURAL_SYMBOL_CATALOG.md',
        ROOT/'ai/taxonomy/architectural-symbols.stage7a.v1.json',ROOT/'ai/taxonomy/cubicasa-stage7a-mapping.v1.json']))
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints/stage7a-complete-20261027-v2.zip'
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
    tests={'pythonSelected':215,'pythonAdditionalTrace':5,'frontend':627,'backend':22,'typecheck':'passed','nativeWindows':'passed',
        'frontendEvidence':'Observed npm test output: 41 files, 627 passed; captured in tool execution. Other command logs retained in this directory.',
        'trainingPerformed':False,'nativeExecutable':'existing build-tree release; isolated data profile'}
    dump(WORK/'tests.json',tests)
    evidence={p.relative_to(WORK).as_posix():sha(p) for p in sorted(WORK.rglob('*')) if p.is_file() and not p.name.startswith('finish') and not any(x.startswith('pytest-') or x.startswith('native-data-') for x in p.relative_to(WORK).parts)}
    dump(WORK/'completion-v2.json',{'passed':True,'supersedes':'completion.json: first seal included its still-open stdout log; v2 excludes volatile finish logs and preserves the original receipt.',
        'protectedFiles':len(initial['protected']),'sourceHashes':{p.relative_to(ROOT).as_posix():sha(p) for p in files},
        'evidenceHashes':evidence,'archive':str(archive),'archiveSha256':sha(archive),'tests':tests,'productionChanged':False,'trainingRuns':0,'deploymentPerformed':False})
    print('Sealed',len(files),'source files and',len(evidence),'evidence files;',len(initial['protected']),'protected inputs unchanged')
