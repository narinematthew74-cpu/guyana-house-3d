"""Reference-privileged aperture representability ceiling for fixed wall sets.

Selects the best actual wall-band projection using the answer (source aperture
IoU). This intentionally cannot be deployed or called a recognition algorithm.
"""
from pathlib import Path
import sys,copy,time,hashlib
import numpy as np
from shapely.geometry import Polygon,shape
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5g_geometry import *
from ghai.realworld.stage5g_selection import opening_scores,aggregate
from ghai.realworld.stage5f_quality import reconstruction

if __name__=='__main__':
    start=time.perf_counter();out=fresh(WORK/'representability-v1');rows=[]
    for r in read(WORK/'prepared-v3/evaluation.json')['rows']:
        outputs={}
        for name in ('predictedWallHouse','verifiedWallHouse'):
            house=copy.deepcopy(r[name]);ledger=[];c=r['context']
            for p in sorted(proposals_from_truth(r['truth']),key=lambda p:p['id']):
                reference=proposal_geometry(p);candidates=[]
                for s in supports(p,house['walls'],c):
                    if s['lo']<-1e-9 or s['hi']>s['length']+1e-9:continue
                    a=np.array(s['wallStart']);b=np.array(s['wallEnd']);unit=(b-a)/s['length'];normal=np.array([-unit[1],unit[0]])*s['thickness']/2
                    first=a+s['lo']*unit;last=a+s['hi']*unit
                    actual=Polygon(native([first+normal,last+normal,last-normal,first-normal],c));agreement=iou(actual,reference)
                    if agreement>=.5:candidates.append((agreement,s))
                candidates.sort(key=lambda v:(-v[0],v[1]['wallId']))
                if not candidates:ledger.append({'sourceOpeningId':p['id'],'status':'unrepresentable-at-IoU05'});continue
                placed=False
                for agreement,s in candidates:
                    o={'id':'oracle-'+hashlib.sha256(p['id'].encode()).hexdigest()[:14],'wallId':s['wallId'],'type':p['label'],
                        'offset':s['offset'],'width':s['width'],'height':DEFAULT_ASSUMPTIONS['doorHeight' if p['label']=='door' else 'windowHeight'],
                        'sillHeight':0. if p['label']=='door' else DEFAULT_ASSUMPTIONS['windowSill']}
                    house['openings'].append(o)
                    if validate_house(house):house['openings'].pop();continue
                    ledger.append({'sourceOpeningId':p['id'],'status':'reference-privileged-placement','openingId':o['id'],'wallId':s['wallId'],'sourceIoU':agreement});placed=True;break
                if not placed:ledger.append({'sourceOpeningId':p['id'],'status':'overlap-or-schema-conflict'})
            outputs[name]={'house':house,'ledger':ledger,'scores':opening_scores(house,c,r['truth']),
                'quality':reconstruction(house,c,r['truth'])}
        rows.append({'sourceId':r['sourceId'],'split':r['split'],'outputs':outputs})
        print('Reference representability',r['sourceId'],flush=True)
    summary={}
    for cohort in ('pooled','legacy','independent'):
        subset=[r for r in rows if cohort=='pooled' or r['split']==cohort];summary[cohort]={}
        for mode in ('predictedWallHouse','verifiedWallHouse'):
            outputs=[r['outputs'][mode] for r in subset]
            summary[cohort][mode]={'perClass':aggregate([r['scores'] for r in outputs]),
                'wallOccupancyIoU':float(np.mean([r['quality']['wallOccupancyIoU'] for r in outputs if r['quality']['wallOccupancyIoU'] is not None])),
                'validHouses':sum(r['quality']['quality']['valid'] for r in outputs),'cases':len(outputs)}
    dump(out/'results.json',{'rows':rows,'summary':summary,'seconds':time.perf_counter()-start,'deployable':False,'referencePrivileges':'Uses source polygons to select a wall that reproduces each known aperture at IoU>=.5. Greedy ordered nonoverlap admission; conditional achievable diagnostic, not mathematical global maximum or calibrated accuracy.','trainingRuns':0})
