"""Read-only verification of final Stage5G evidence and immutable production inputs."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ai'))
from ghai.realworld.stage5g import ROOT,WORK,PREVIOUS,read,sha,protected

if __name__=='__main__':
    seal=read(ROOT/'docs/benchmarks/stage5g-v1/verification.json');assert seal['completed']
    protected()
    assert sha(ROOT/'docs/AI_STAGE5G_ROOT_CAUSE_REPORT.md')==seal['reportSha256']
    assert sha(ROOT/'docs/benchmarks/stage5g-v1/results-summary.json')==seal['summarySha256']
    for name,digest in seal['sourceHashes'].items():assert sha(ROOT/name)==digest,name
    for name,digest in seal['evidenceHashes'].items():assert sha(WORK/name)==digest,name
    for checkpoint in ('preStageCheckpoint','postStageCheckpoint'):
        c=seal[checkpoint];assert sha(c['archive'])==c['archiveSha256']
    previous=read(ROOT/'docs/benchmarks/stage5f-v1/verification.json')
    for name,digest in previous['evidenceJsonHashes'].items():assert sha(PREVIOUS/name)==digest,name
    for name,digest in previous['evidenceOtherFileHashes'].items():assert sha(PREVIOUS/name)==digest,name
    assert seal['trainingRuns']==0 and not seal['productionChanged'] and not seal['modelPromoted']
    print('Stage5G source, evidence, checkpoints and production integrity verified; no files changed')
