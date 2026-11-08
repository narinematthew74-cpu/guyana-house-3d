"""Read-only Stage6B and preceding sealed evidence verification."""
from pathlib import Path
import sys,subprocess
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage6b import ROOT,WORK,PREVIOUS,PREPARED,read,sha,protected

def inputs():
    protected();f=read(WORK/'frozen.json');assert not f['testLabelsUsedForSelection']
    for name,digest in f['codeHashes'].items():assert sha(ROOT/name)==digest,name
    assert sha(WORK/'unseen-reservation.json')==f['unseenReservationSha256']
    val={r['sourceId'] for r in read(PREPARED/'validation.json')['rows']};old={r['sourceId'] for r in read(PREPARED/'evaluation.json')['rows']};new={r['sourceId'] for r in read(WORK/'unseen-reservation.json')['rows']};train={r['sourceId'] for r in read(ROOT/'.verification/stage5e/pools.json')['training']}
    assert (len(val),len(old),len(new))==(12,76,12)
    assert all(not a&b for i,a in enumerate([val,old,new,train]) for b in [val,old,new,train][i+1:]);assert val==set(f['validationSourceIds'])
    for r in read(WORK/'unseen-reservation.json')['rows']:
        assert r['officialSplit']=='test' and not r['knownDuplicateFamily'] and not r['reserved64']
        assert sha(r['image']['file'])==r['sourceImageSha256']
    for name,digest in read(WORK/'unseen-reservation.json')['priorResultHashes'].items():assert sha(ROOT/name)==digest,name
    subprocess.run([sys.executable,str(ROOT/'tools/stage6a_verify.py')],cwd=ROOT,check=True)

if __name__=='__main__':
    seal=read(ROOT/'docs/benchmarks/stage6b-v1/verification.json');assert seal['completed'];inputs()
    for name,digest in seal['sourceHashes'].items():assert sha(ROOT/name)==digest,name
    for name,digest in seal['evidenceHashes'].items():assert sha(WORK/name)==digest,name
    assert sha(ROOT/'docs/AI_STAGE6B_STRUCTURAL_REFINEMENT_REPORT.md')==seal['reportSha256']
    assert sha(ROOT/'docs/benchmarks/stage6b-v1/results-summary.json')==seal['summarySha256']
    for key in ['preStageCheckpoint','postStageCheckpoint']:
        c=seal[key];assert sha(c['archive'])==c['archiveSha256']
    assert seal['trainingRuns']==0 and seal['classicalFittingRuns']==0 and not seal['modelPromoted'] and not seal['productionChanged']
    print('Stage6B source, frozen algorithms, datasets, evidence, checkpoints and unchanged production verified; no files changed')
