"""Same cached proposals and unchanged hard rules: isolate structural support effects."""
from pathlib import Path
import sys,copy
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import *
from ghai.realworld.stage5g_geometry import place,proposals_from_truth
from ghai.realworld.stage5g_selection import opening_scores,aggregate
from ghai.realworld.stage5e_metrics import legacy

if __name__=='__main__':
    out=fresh(WORK/'opening-diagnostics-v1');report=read(WORK/'evaluation-report-v1/results.json');inputs={r['sourceId']:r for r in read(PREVIOUS/'prepared-v3/evaluation.json')['rows']}
    profile=read(ROOT/'.verification/stage5f/frozen-calibration.json')['configuration']['geometryProfile'];rows=[]
    for case in report['rows']:
        record=inputs[case['sourceId']];outputs={}
        for mode,output in case['outputs'].items():
            if not output['house']:continue
            house=copy.deepcopy(output['house']);house['openings']=[]
            for source,proposals in [('sameCachedDetector',record['calibrated']),('exactSourceOpenings',proposals_from_truth(record['truth']))]:
                result=place(house,proposals,output['context'],profile,mode='hard',source_key=case['sourceId'])
                scores=opening_scores(result['house'],output['context'],record['truth'])
                outputs[mode+'-'+source]={'scores':scores,'ledger':result['ledger'],'placed':len(result['house']['openings'])}
        rows.append({'sourceId':case['sourceId'],'outputs':outputs});print('Opening support controls',case['sourceId'],flush=True)
    summary={}
    for key in rows[0]['outputs']:
        scores=[r['outputs'][key]['scores'] for r in rows if key in r['outputs']];reasons=Counter()
        for r in rows:
            if key in r['outputs']:reasons.update(item.get('reason','placed') for item in r['outputs'][key]['ledger'])
        summary[key]={'perClass':aggregate(scores),'reasons':dict(reasons)}
    # Actual B/C final geometry is scored separately from the fixed proposal controls.
    actual={mode:aggregate([r['outputs'][mode]['reconstructionMetrics']['projectedOpeningScores'] for r in report['rows']]) for mode in 'ABCD'}
    dump(out/'results.json',{'rows':rows,'summary':summary,'actualFinalGeometry':actual,'trainingRuns':0,'detectorInferenceCalls':0,
        'interpretation':'Fixed source-native cached YOLOX proposals and a separate true-aperture diagnostic on isolated wall scaffolds. Original automatic openings cleared only in these private copies. Same Stage5F hard constraints throughout; no threshold selected using test data. All rejected proposals remain in their ledger. Not production integration.'})
