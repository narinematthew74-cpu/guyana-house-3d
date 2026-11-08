"""Reproduce the frozen original-drawing baseline; cannot train or select models."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5c_data import WORK,CONVERTED,ROOT,assert_protected,dump
from ghai.realworld.evaluate import evaluate


def main():
    assert_protected()
    actual=evaluate(CONVERTED,WORK/'baseline-real-v1',include_pilot=False,profile=True)
    old=json.loads((ROOT/'.verification/stage5b/real-evaluation-final/results.json').read_text())
    baseline=next(m for m in old['models'] if m['selected']);new=actual['models'][0]
    assert new['sha256']==baseline['sha256'] and len(new['examples'])==64 and not actual['failures']
    for a,b in zip(baseline['examples'],new['examples']):
        for key in ('sourceId','sourceImageSha256','originalToPreparedMatrix','pixel','nativeInstances','houseValid','reconstructedWallIoU'):
            assert a[key]==b[key],(a['sourceId'],key)
        for key in ('endpointConnectivityFraction','closedWallEnclosures','openingSupportErrors','invalidRoomIds'):
            assert a['reconstruction'][key]==b['reconstruction'][key],(a['sourceId'],key)
    assert_protected()
    dump(WORK/'baseline-gate.json',{'passed':True,'comparedOriginalDrawings':64,'modelSha256':new['sha256'],
        'exactPixelAndNativeMetricsReproduced':True,'geometryDiagnosticsReproduced':True,'productionChanged':False,
        'protocolHash':actual['protocolHash'],'newBoundaryMetrics':'Additional diagnostic fields; same original protocol'})
    print('Baseline gate passed: 64 identical original drawings and exact prior metrics',flush=True)


if __name__=='__main__':main()
