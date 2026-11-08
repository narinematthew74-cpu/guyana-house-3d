"""Fresh unchanged production baseline: 64 legacy and 12 newly frozen test cases."""
from pathlib import Path
import os,shutil,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5e_data import ROOT,WORK,CONVERTED,read,dump,sha,protected
from ghai.realworld.evaluate import evaluate

if __name__=='__main__':
    protected();ready=read(WORK/'readiness.json');assert ready['passed']
    assert sha(WORK/'pools.json')==ready['poolSha256']
    actual=evaluate(CONVERTED,WORK/'baseline-real-v1',include_pilot=False,profile=True,max_seconds=2400)
    old=read(ROOT/'.verification/stage5c/baseline-real-v1/results.json')['models'][0]
    current=actual['models'][0]
    assert current['sha256']==old['sha256'] and len(current['examples'])==64
    for a,b in zip(old['examples'],current['examples']):
        for key in ('sourceId','sourceImageSha256','originalToPreparedMatrix','pixel','nativeInstances','houseValid','reconstructedWallIoU'):
            assert a[key]==b[key],(a['sourceId'],key)
    pools=read(WORK/'pools.json');converted=WORK/'additional-evaluation-inputs';converted.mkdir()
    for name in ('examples.jsonl','validation.json'):
        try:os.link(CONVERTED/name,converted/name)
        except OSError:shutil.copy2(CONVERTED/name,converted/name)
    dump(converted/'evaluation-selection.json',{'ids':[r['sourceId'] for r in pools['independentEvaluation']],
        'purpose':'Stage5E newly frozen independent official-test layouts; never training/monitoring'})
    additional=evaluate(converted,WORK/'baseline-independent-v1',include_pilot=False,profile=True,max_seconds=900)
    assert len(additional['models'][0]['examples'])==12
    dump(WORK/'baseline-gate.json',{'passed':True,'freshLegacyCases':64,'freshIndependentCases':12,
        'legacyMetricsAndGeometryExactlyReproduced':True,'modelSha256':current['sha256'],
        'legacyResultsSha256':sha(WORK/'baseline-real-v1/results.json'),
        'independentResultsSha256':sha(WORK/'baseline-independent-v1/results.json'),
        'productionChanged':False,'trainingPerformed':False})
    protected();print('FRESH BASELINE GATE PASSED: 64 exact reproductions + 12 new test cases',flush=True)
