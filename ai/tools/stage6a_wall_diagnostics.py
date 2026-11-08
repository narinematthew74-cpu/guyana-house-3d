"""Observational wall diagnostics with the existing IoU>=.5 matching convention."""
from pathlib import Path
from collections import Counter
import sys
import numpy as np
from shapely.geometry import Polygon,LineString,Point,shape
from shapely.ops import unary_union
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import WORK,read,dump
from ghai.realworld.stage5g_geometry import native,band,iou

def summary(values):
    return {'count':len(values),'mean':float(np.mean(values)),'median':float(np.median(values)),'maximum':float(max(values))} if values else {'count':0,'mean':None,'median':None,'maximum':None}

if __name__=='__main__':
    report=read(WORK/'evaluation-report-v1/results.json');rows=[]
    for row in report['rows']:
        d=row['outputs']['D'];context=d['context'];ledger=d['sourceWallCoverage']['ledger']
        truth=[(v,shape(v['sourceGeometry']),LineString(native([v['wall']['start'],v['wall']['end']],context))) for v in ledger if v['verified']]
        network=unary_union([v[2] for v in truth]);attributes={o['id']:o['attributes'] for o in read(Path(context['base'])/'ground-truth.json')['objects'] if o['cls']=='wall'}
        outputs={}
        for mode,output in row['outputs'].items():
            walls=[]
            for wall in output['house']['walls']:
                endpoints=native([wall['start'],wall['end']],output['context']);line=LineString(endpoints)
                polygon=Polygon(native(np.asarray(band(wall).exterior.coords),output['context']))
                best=max(truth,key=lambda v:iou(polygon,v[1])) if truth else None;overlap=iou(polygon,best[1]) if best else None
                match=best is not None and overlap>=.5;role=attributes.get(best[0]['sourceId'],{}).get('wallRole') if match else None
                true_thickness=best[0]['wall']['thickness']/context['mpp'] if match else None
                thickness=polygon.area/line.length if line.length else None
                walls.append({'wallId':wall['id'],'bestVerifiedSourcePart':best[0]['sourceId'] if best else None,'bestPartIoU':overlap,
                    'matchedAtExistingIoUThreshold':match,'relativeThicknessErrorOnMatchedPart':abs(thickness-true_thickness)/true_thickness if match else None,
                    'endpointDistanceToVerifiedSourceAxesNativePx':[network.distance(Point(p)) for p in endpoints],
                    'sourceRole':role,'exteriorInteriorAgreementOnMatchedKnownRole':wall.get('exterior')==(role=='exterior') if role in ('exterior','interior') and isinstance(wall.get('exterior'),bool) else None})
            outputs[mode]=walls
        rows.append({'sourceId':row['sourceId'],'outputs':outputs})
        print('Wall diagnostic',row['sourceId'],flush=True)
    result={}
    for mode in 'ABCD':
        walls=[w for row in rows for w in row['outputs'][mode]];roles=[w['exteriorInteriorAgreementOnMatchedKnownRole'] for w in walls if w['exteriorInteriorAgreementOnMatchedKnownRole'] is not None]
        result[mode]={'wallParts':len(walls),'matchedVerifiedParts':sum(w['matchedAtExistingIoUThreshold'] for w in walls),
            'relativeThicknessErrorPositiveMatchedParts':summary([w['relativeThicknessErrorOnMatchedPart'] for w in walls if w['relativeThicknessErrorOnMatchedPart'] is not None]),
            'endpointDistanceToVerifiedSourceAxesNativePx':summary([v for w in walls for v in w['endpointDistanceToVerifiedSourceAxesNativePx']]),
            'exteriorInteriorAgreementOnPositiveMatchedParts':{'partsWithKnownSourceRole':len(roles),'agreement':sum(roles)/len(roles) if roles else None}}
    dump(WORK/'wall-diagnostics.json',{'rows':rows,'summary':result,
        'interpretation':'All 76 drawings, diagnostic source straight-band subset. Best-part IoU>=.5 is existing matching convention; fragmentation/duplicates can share a match, so these counts are not instance precision/recall. Thickness and role errors are conditional on positive matched parts, not overall wall accuracy. Axis endpoint distances are native pixels, not annotated-junction error or surveyed metre accuracy. No algorithm parameter was selected from these observations.'})
