"""Replay current fusion code against all saved prototype outputs; no neural inference."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from ghai.realworld.stage5e_data import WORK,read,dump,protected
from ghai.realworld.stage5e_fusion import fuse
from ghai.schemas import SheetAnnotation
from ghai.normalize import normalize
from ghai.to_house import to_house
if __name__=='__main__':
    protected();evaluation=read(WORK/'detector-evaluation-v1/results.json');hybrid=read(WORK/'hybrid-evaluation-v1/results.json')
    expected={r['sourceId']:r['house'] for r in hybrid['rows']};raw={}
    for cohort,folder in [('legacy','baseline-real-v1'),('independent','baseline-independent-v1')]:
        raw[cohort]={r['sourceId']:r for r in read(WORK/folder/'results.json')['models'][0]['examples']}
    for case in evaluation['rows']:
        original=raw[case['cohort']][case['sourceId']]
        base=WORK/('baseline-real-v1' if case['cohort']=='legacy' else 'baseline-independent-v1')/original['path']
        ann=SheetAnnotation.model_validate(read(base/'F1_scaled.prediction.json'))
        converted=to_house(normalize([ann],house_id=ann.houseId),now='2026-10-25T00:00:00Z')
        actual=fuse(case['baselineHouse'],case['tiled'],original_to_prepared=np.asarray(original['originalToPreparedMatrix']),
            metres_per_pixel=ann.metresPerPixel,origin_m=converted.origin_m,
            source_key=case['sourceId']+'#'+evaluation['modelSha256'],protected_ids=set(),score_cutoff=evaluation['cutoffChosenOnValidation'])
        assert actual['house']==expected[case['sourceId']],case['sourceId']
    dump(WORK/'fusion-replay.json',{'passed':True,'cases':len(evaluation['rows']),
        'currentFusionMatchesSavedHousesExactly':True,'neuralInferenceRepeated':False,'trainingPerformed':False})
    protected();print('Current fusion exactly reproduces all 76 saved houses')
