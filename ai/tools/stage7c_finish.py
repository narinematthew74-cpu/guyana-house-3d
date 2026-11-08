"""Immutable completion receipt after comparison, tests and manual report review."""
from pathlib import Path
import sys,zipfile,datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read,dump,sha
W=ROOT/'.verification/stage7c'
if __name__=='__main__':
    assert not (W/'completion.json').exists()
    initial=read(W/'initial.json');frozen=read(W/'frozen.json')
    for n,h in initial['protected'].items():assert sha(ROOT/n)==h,n
    assert sha(Path(initial['archive']))==initial['archiveSha256']
    assert sha(ROOT/'.verification/stage7b/completion.json')==initial['stage7bSealSha256']
    for n,h in frozen['codeHashes'].items():assert sha(ROOT/n)==h,n
    for n,key in [('final.json','reservationSha256'),('gates.json','gatesSha256'),('development-selection.json','selectionSha256'),('reference-eligibility.json','referenceEligibilitySha256')]:assert sha(W/n)==frozen[key],n
    assert sha(CONVERTED/'examples.jsonl')==read(W/'reference-eligibility.json')['sourceSha256']
    images={}
    for cohort in ['development','regression','final']:
        for row in read(W/(cohort+'.json'))['rows']:
            assert sha(Path(row['image']['file']))==row['sourceImageSha256'];images[row['sourceId']]=row['sourceImageSha256']
    summary=read(W/'summary.json');assert summary['final']['scoredCases']==15 and summary['regression']['scoredCases']==24
    assert len(list((W/'final-instances').glob('*/identity.json')))==18
    for n in ['native-stable/report.json','native-research-v2/report.json','browser-v1.json','mesh-audit.json','desktop-integrity-v2.json']:
        assert read(W/n)['passed'],n
    tests=read(W/'test-results.json');assert all(r['exitCode']==0 for r in tests if r['check']!='frontend')
    assert read(W/'frontend-rerun.json')['exitCode']==0
    for n,marker in [('python-tests.log','261 passed'),('backend-tests.log','22 passed'),('frontend-tests-v2.log','627 passed'),('review-final-tests.log','22 passed')]:
        assert marker in (W/n).read_text(encoding='utf8'),n
    patterns=['ai/ghai/realworld/stage7c*.py','ai/tools/stage7c*.py','ai/tests/test_stage7c*.py','ai/experiments/stage7c/*','tools/stage7c*.mjs','docs/AI_STAGE7C_ROOM_INSTANCE_REPORT.md','docs/benchmarks/stage7c-v1/*']
    sources=sorted({p for pattern in patterns for p in ROOT.glob(pattern) if p.is_file()})
    archive=ROOT.parent/'guyana-house-3d-removed-files/checkpoints/stage7c-complete-20261028.zip'
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sources:z.write(p,p.relative_to(ROOT).as_posix())
    evidence={}
    for p in sorted(W.rglob('*')):
        if not p.is_file() or p.name=='completion.json':continue
        if any(s.startswith(('native-data-','pytest-','__pycache__')) for s in p.relative_to(W).parts):continue
        if p.name.startswith('finish') and p.suffix=='.log':continue
        evidence[p.relative_to(W).as_posix()]=sha(p)
    dump(W/'completion.json',{'completedAtUtc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'protectedFilesVerified':len(initial['protected']),'sourceImagesVerified':len(images),
        'sourceHashes':{p.relative_to(ROOT).as_posix():sha(p) for p in sources},'evidenceHashes':evidence,
        'archive':str(archive),'archiveSha256':sha(archive),'trainingRuns':0,'productionChanged':False,'deployed':False,
        'recommendDeployment':False,'freshReservedCases':18,'freshRoomScoredCases':15,
        'referenceExcludedCases':3,'knownFamilyIsolationOnly':True,
        'limitations':['Merged-room recognition unresolved','No independent adjacency or complete-house truth','Research-only dataset rights',
                       'Native research check uses test-only resource routing, not packaged integration']})
    print('Sealed',len(sources),'sources and',len(evidence),'evidence files. Production unchanged; no deployment.')
