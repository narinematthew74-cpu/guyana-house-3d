"""Merge per-drawing A/B/C/D results, retaining every failed reference denominator."""
from pathlib import Path
import sys,time,copy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import *
from ghai.realworld.stage6a_metrics import geometry
from ghai.realworld.stage6a_validation import band_contacts

def aggregate(rows):
    result={}
    for mode in 'ABCD':
        outputs=[r['outputs'][mode] for r in rows];reconstruction=[o['reconstructionMetrics'] for o in outputs]
        seg={}
        for label in ('wall','door','window','room'):
            values=[o['recognition']['perClass'][label] for o in outputs if o.get('recognition') and o['recognition']['perClass'][label] is not None]
            seg[label]={'cases':len(values),'meanIoU':float(np.mean([v['iou'] for v in values if v['iou'] is not None])) if values else None}
        result[mode]={'cases':len(rows),'segmentation':seg,'pythonValidHouses':sum(o['quality']['valid'] for o in reconstruction),
            'failedHouses':sum(o.get('house') is None for o in outputs),
            'wallOccupancyIoU':float(np.mean([o['wallOccupancyIoU'] for o in reconstruction if o['wallOccupancyIoU'] is not None])),
            'wallOccupancyCases':sum(o['wallOccupancyIoU'] is not None for o in reconstruction),
            'roomOccupancyIoU':float(np.mean([o['roomOccupancyIoU'] for o in reconstruction if o['roomOccupancyIoU'] is not None])),
            'roomCases':sum(o['roomOccupancyIoU'] is not None for o in reconstruction),
            'closedWallEnclosuresMean':float(np.mean([o['quality'].get('closedWallEnclosures',0) for o in reconstruction])),
            'geometryGraphAccuracy':None,'roomClosureAccuracy':None,'buildingFootprintAccuracy':None,
            'unavailableReason':'No independent junction graph, room enclosure graph or full-building footprint/level/scale reference.'}
    return result

if __name__=='__main__':
    out=fresh(WORK/'evaluation-report-v1');records=read(PREVIOUS/'prepared-v3/evaluation.json')['rows'];progress=read(WORK/'evaluation-v1/progress.json');assert progress['completed']
    old={r['sourceId']:r for r in read(PREVIOUS/'evaluation-v2/results.json')['rows']};truth={r['sourceId']:r['output'] for r in read(WORK/'truth-native-v2/results.json')['rows']};rows=[]
    selected=read(WORK/'frozen.json')['selectedCoverage']['id']
    for index,r in enumerate(records):
        item=progress['rows'][index];assert item['sourceId']==r['sourceId'];baseline=old[r['sourceId']]['outputs']['production']
        cached=read(Path(r['context']['base'])/'inspection.json');recognition={'perClass':{}}
        for label,v in cached['pixel'].items():
            recognition['perClass'][label]=None if v is None else {**v,'iou':v['tp']/(v['tp']+v['fp']+v['fn']) if v['tp']+v['fp']+v['fn'] else None}
        a={'house':baseline['house'],'context':r['context'],'reconstructionMetrics':baseline['quality'],'recognition':recognition,'errors':[]}
        path=Path(item['path'])
        if item['completed']:
            experiment=read(path/'results.json');assert experiment['modelSha256']==read(ROOT/'ai/runs/active-model.json')['sha256']
            outputs=experiment['outputs'];b={**outputs['B'],'recognition':experiment['recognition']};c={**outputs['C'],'recognition':experiment['recognition']}
            coverage=experiment['coverageEvidence'];assert coverage['sourcePixels']==coverage['coveredPixels'];performance={k:experiment[k] for k in ('seconds','cpuSeconds','resources','imageDecodeSeconds','modelLoadingSeconds')}
        else:
            coverage=None;performance={'timedOut':item.get('timedOut',False)};rec={'perClass':{}}
            for label,v in recognition['perClass'].items():rec['perClass'][label]=None if v is None else {'iou':0.,'tp':0,'fp':0,'fn':v['tp']+v['fn']}
            b={'house':None,'errors':['Controlled inference failed; keep reference denominator'],'recognition':rec};b['reconstructionMetrics']=geometry(b,r);c=copy.deepcopy(b)
        d=truth[r['sourceId']];outputs={'A':a,'B':b,'C':c,'D':d}
        for output in outputs.values():
            if output.get('house'):output['bandContacts']=band_contacts(output['house'])
        rows.append({'id':r['id'],'sourceId':r['sourceId'],'style':r['style'],'cohort':r['split'],'image':r['image'],'size':r['size'],'path':str(path),
            'outputs':outputs,'coverage':coverage,'performance':performance})
        print('Collected A/B/C/full-source D',r['sourceId'],flush=True)
    summaries={'pooled':aggregate(rows)}
    for cohort in ('legacy','independent'):summaries[cohort]=aggregate([r for r in rows if r['cohort']==cohort])
    dump(out/'results.json',{'rows':rows,'summary':summaries,'frozenConfigurationSha256':sha(WORK/'frozen.json'),
        'productionChanged':False,'trainingRuns':0,'groundTruthIsDiagnosticOnly':True,
        'baseline':'Unmodified production cached float32 recognition and Stage5G exact reconstruction; no training.'})
