"""Read-only checks of sealed Stage6A source, evidence, splits and production inputs."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage6a import ROOT,WORK,PREVIOUS,read,sha,protected

def previous_evidence():
    previous=read(ROOT/'docs/benchmarks/stage5g-v1/verification.json')
    for name,digest in previous['evidenceHashes'].items():assert sha(PREVIOUS/name)==digest,name
    for name,digest in previous['sourceHashes'].items():assert sha(ROOT/name)==digest,name
    assert sha(ROOT/'docs/AI_STAGE5G_ROOT_CAUSE_REPORT.md')==previous['reportSha256']
    assert sha(ROOT/'docs/benchmarks/stage5g-v1/results-summary.json')==previous['summarySha256']

def frozen_inputs():
    protected();frozen=read(WORK/'frozen.json')
    assert not frozen['heldOutDataOpenedBySelection'] and not frozen['trainingRuns'] and not frozen['deploymentApproved']
    for name,digest in frozen['codeHashes'].items():assert sha(ROOT/name)==digest,name
    assert sha(ROOT/'ai/experiments/stage6a/protocol-v1.json')==frozen['protocolSha256']
    pools=read(ROOT/'.verification/stage5e/pools.json');roles=[{r['sourceId'] for r in pools[k]} for k in ('training','monitoring','independentEvaluation')]
    assert all(not a&b for i,a in enumerate(roles) for b in roles[i+1:])
    assert not set(pools['legacyEvaluationIds'])&(roles[0]|roles[1]|roles[2])
    val={r['sourceId'] for r in read(PREVIOUS/'prepared-v3/validation.json')['rows']}
    test={r['sourceId'] for r in read(PREVIOUS/'prepared-v3/evaluation.json')['rows']}
    assert len(val)==12 and len(test)==76 and not val&test and not test&roles[0]
    assert set(frozen['validationSourceIds'])==val

if __name__=='__main__':
    seal=read(ROOT/'docs/benchmarks/stage6a-v1/verification.json');assert seal['completed']
    frozen_inputs();previous_evidence()
    assert sha(ROOT/'docs/AI_STAGE6A_STRUCTURAL_RECONSTRUCTION_REPORT.md')==seal['reportSha256']
    assert sha(ROOT/'docs/benchmarks/stage6a-v1/results-summary.json')==seal['summarySha256']
    for name,digest in seal['sourceHashes'].items():assert sha(ROOT/name)==digest,name
    for name,digest in seal['evidenceHashes'].items():assert sha(WORK/name)==digest,name
    for name,digest in seal['externalEvidenceHashes'].items():assert sha(ROOT/name)==digest,name
    for checkpoint in ('preStageCheckpoint','postStageCheckpoint'):
        c=seal[checkpoint];assert sha(c['archive'])==c['archiveSha256']
    assert sha(WORK/'frozen.json')==seal['frozenConfigurationSha256']
    assert seal['trainingRuns']==0 and not seal['productionChanged'] and not seal['modelPromoted'] and not seal['deploymentRecommended']
    print('Stage6A source, frozen algorithms, evidence, split reservations, checkpoints, Stage5G seal and production integrity verified; no files changed')
