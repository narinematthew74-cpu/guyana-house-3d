"""Read-only verification of completed Stage5F evidence and immutable models."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage5f import ROOT,WORK,PREVIOUS,read,sha,protected

if __name__=='__main__':
    protected();seal=read(ROOT/'docs/benchmarks/stage5f-v1/verification.json')
    assert seal['completed'] and seal['trainingRuns']==0 and not seal['modelPromoted'] and not seal['productionChanged']
    assert sha(ROOT/'docs/AI_STAGE5F_CALIBRATION_REPORT.md')==seal['reportSha256']
    assert sha(ROOT/'docs/benchmarks/stage5f-v1/results-summary.json')==seal['summarySha256']
    assert sha(WORK/'frozen-calibration.json')==seal['calibrationConfigurationSha256']
    for name,digest in seal['sourceHashes'].items():assert sha(ROOT/name)==digest,name
    for name,digest in seal['evidenceJsonHashes'].items():assert sha(WORK/name)==digest,name
    for name,digest in seal['evidenceOtherFileHashes'].items():assert sha(WORK/name)==digest,name
    for key in ('preStageCheckpoint','postStageCheckpoint'):
        assert sha(seal[key]['archive'])==seal[key]['archiveSha256']
    print('Stage5F verification passed: source/evidence/checkpoints intact, zero training, no production change or deployment')
