"""Original-source-frame D control; no new inference or parameter selection."""
from pathlib import Path
from datetime import datetime,timezone
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import *
from ghai.realworld.stage6a_truth import reconstruct_truth
from ghai.realworld.stage6a_metrics import geometry
if __name__=='__main__':
    out=fresh(WORK/'truth-native-v2');rows=[]
    dump(out/'input-contract.json',{'createdUtc':datetime.now(timezone.utc).isoformat(),'parameterSelection':False,
        'reason':'Code inspection found inherited Stage5G source bands/rooms expressed in the old rectified canvas. Phase4 D must use the complete original source frame, not that potentially cropped raster. Native source polygons and rooms are reconstructed with unchanged adapter/normalization thresholds. B/C and coverage selection are unchanged.',
        'legacyWorkerDKeptAsSeparateDiagnostic':True,'codeSha256':sha(ROOT/'ai/ghai/realworld/stage6a_truth.py')})
    for r in read(PREVIOUS/'prepared-v3/evaluation.json')['rows']:
        tick=time.perf_counter();output=reconstruct_truth(r);output['reconstructionMetrics']=geometry(output,r);output['seconds']=time.perf_counter()-tick
        rows.append({'sourceId':r['sourceId'],'output':output});print('Full-source annotation control',r['sourceId'],flush=True)
    dump(out/'results.json',{'rows':rows,'trainingRuns':0,'productionChanged':False,'footprintAccuracy':None,'roomClosureAccuracy':None})
