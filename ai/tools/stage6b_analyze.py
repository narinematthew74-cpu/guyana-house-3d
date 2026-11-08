"""Paired final scores and observational regression attribution; never selects parameters."""
from pathlib import Path
import sys,copy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
from ghai.realworld.stage6a_validation import band_contacts
from ghai.realworld.stage5f_quality import reference

def mean(values):
    v=[x for x in values if x is not None];return float(np.mean(v)) if v else None
def paired(rows,new,old,key):
    pairs=[(r['outputs'][new]['reconstructionMetrics'][key],r['outputs'][old]['reconstructionMetrics'][key]) for r in rows]
    d=np.array([a-b for a,b in pairs if a is not None and b is not None]);rng=np.random.default_rng(6002)
    boots=np.mean(rng.choice(d,(2000,len(d)),replace=True),axis=1) if len(d) else []
    return {'n':len(d),'meanDelta':float(d.mean()) if len(d) else None,'improved':int((d>1e-12).sum()),'unchanged':int((abs(d)<=1e-12).sum()),'regressed':int((d< -1e-12).sum()),'severeRegressionsOverPointOne':int((d<-.1).sum()),'pairedDrawingBootstrap95Percent':np.percentile(boots,[2.5,97.5]).tolist() if len(d) else None,'bootstrapSeed':6002,'bootstrapReplicates':2000}
def summary(rows):
    modes={}
    for mode in ['A','B','C','F']:
        out=[r['outputs'][mode] for r in rows];scores={}
        for label in ['wall','door','window','room']:
            values=[o.get('recognition',{}).get('perClass',{}).get(label) for o in out];values=[v for v in values if v]
            normalized=[{**v,'precision':v['tp']/(v['tp']+v['fp']) if v['tp']+v['fp'] else None,'recall':v['tp']/(v['tp']+v['fn']) if v['tp']+v['fn'] else None} for v in values]
            scores[label]={k:mean([v[k] for v in normalized]) for k in ['iou','precision','recall']};scores[label]['n']=len(values)
        opening={}
        for label in ['door','window']:
            vals=[o['reconstructionMetrics']['projectedOpeningScores'][label] for o in out if label in o['reconstructionMetrics']['projectedOpeningScores']]
            n,p,t=[sum(v[k] for v in vals) for k in ['groundTruth','predicted','matched']];opening[label]={'n':len(vals),'truth':n,'predicted':p,'matched':t,'precision':t/p if p else None,'recall':t/n if n else None,'f1':2*t/(n+p) if n+p else None}
        modes[mode]={'recognitionMeanPerDrawing':scores,'wallOccupancyIoU':mean([o['reconstructionMetrics']['wallOccupancyIoU'] for o in out]),'roomOccupancyIoU':mean([o['reconstructionMetrics']['roomOccupancyIoU'] for o in out]),'valid':sum(o['reconstructionMetrics']['quality']['valid'] for o in out),'meanBandComponents':mean([o['bandContacts']['connectedBandComponents'] for o in out]),'meanWallCount':mean([len(o['house']['walls']) for o in out]),'meanEndpointConnectivityDiagnostic':mean([o['reconstructionMetrics']['quality'].get('endpointConnectivityFraction') for o in out]),'meanEnclosuresDiagnostic':mean([o['reconstructionMetrics']['quality'].get('closedWallEnclosures') for o in out]),'openingScores':opening}
    return {'n':len(rows),'modes':modes,'paired':{a+'-'+b:{k:paired(rows,a,b,k) for k in ['wallOccupancyIoU','roomOccupancyIoU']} for a,b in [('B','A'),('C','A'),('C','B'),('F','A'),('F','C')]},'fullSourceCoverage':all(r.get('coverageComplete',True) for r in rows),'footprintAccuracy':None,'trueRoomClosureAccuracy':None,'trueJunctionAccuracy':None}

if __name__=='__main__':
    protected();frozen=read(WORK/'frozen.json');directory=WORK/'evaluation-report-v1';directory.mkdir(exist_ok=True);assert not (directory/'results.json').exists();old=read(PREVIOUS/'evaluation-report-v1/results.json')['rows'];inputs=read(PREPARED/'evaluation.json')['rows'];rows=[]
    for i,(previous,record) in enumerate(zip(old,inputs)):
        path=WORK/'evaluation-v1'/str(i).zfill(3);r=read(path/'results.json');c=r['variants'][frozen['blend']+'/'+frozen['continuity']['id']];a=previous['outputs']['A'];b=r['B'];decision=c['fallbackDecisions'][frozen['fallbackRule']]
        outputs={'A':a,'B':b,'C':c};outputs['F']=outputs[decision['selected']]
        for o in outputs.values():o['bandContacts']=band_contacts(o['house'])
        rows.append({'sourceId':record['sourceId'],'style':record['style'],'cohort':record['split'],'size':record['size'],'image':record['image'],'outputs':outputs,'fallback':decision,'path':str(path),'previousPath':previous['path'],'index':i,'seconds':r['seconds'],'resources':r['resources'],'coverageComplete':r['blends'][frozen['blend']]['coverage']['coveredPixels']==record['size'][0]*record['size'][1]})
    unseen=[]
    for folder in sorted((WORK/'unseen-v1').glob('[0-9][0-9][0-9]')):
        if (folder/'results.json').exists():unseen.append(read(folder/'results.json'))
    assert len(unseen)==12,'Unseen evaluation incomplete'
    for r in unseen:r['image']=read(r['recordPath'])['image']
    allrows=rows+unseen;regressions=[]
    for r,record in zip(rows,inputs):
        a,b=r['outputs']['A'],r['outputs']['B'];av=a['reconstructionMetrics']['wallOccupancyIoU'];bv=b['reconstructionMetrics']['wallOccupancyIoU']
        if av is None or bv is None or bv>=av:continue
        ex,masks=reference(record['context']['base']);ys,xs=np.where(masks['wall']|masks['room']);bounds=[int(xs.min()),int(ys.min()),int(xs.max()),int(ys.max())] if len(xs) else None
        walla=a['recognition']['perClass']['wall'];wallb=b['recognition']['perClass']['wall'];segdelta=wallb['iou']-walla['iou'];delta=bv-av
        cause='recognition-dominated: wall segmentation also regresses' if segdelta<0 else 'geometry-dominated: improved wall segmentation does not survive reconstruction'
        regressions.append({'sourceId':r['sourceId'],'originalSize':r['size'],'buildingFootprint':None,'annotatedStructuralExtentReferencePixels':bounds,'referenceSize':[ex.image.width,ex.image.height],'extentIsNotVerifiedFootprint':True,'wallOccupancy':{'production':av,'stage6a':bv,'stage6b':r['outputs']['C']['reconstructionMetrics']['wallOccupancyIoU'],'stage6aDelta':delta},'wallSegmentation':{'production':walla,'stage6a':wallb,'deltaIoU':segdelta},'fragmentation':{k:{'wallSegments':len(r['outputs'][k]['house']['walls']),'bandComponents':r['outputs'][k]['bandContacts']['connectedBandComponents']} for k in ['A','B','C']},'geometryValid':{k:r['outputs'][k]['reconstructionMetrics']['quality']['valid'] for k in ['A','B','C']},'attribution':cause,'missingExtraSemanticSegments':None,'incorrectJunctionCount':None,'limitations':'Pixel FP/FN quantify segmentation error, not semantic wall-segment counts. No independent junction graph or footprint annotation. Attribution is observed stage separation, not a counterfactual causal proof.'})
    assert len(regressions)==13
    summaries={'reused76':summary(rows),'unseen12':summary(unseen),'all88':summary(allrows)}
    for style in sorted({r['style'] for r in allrows}):summaries['style:'+style]=summary([r for r in allrows if r['style']==style])
    # Observational signal reliability; labels used only here after inference decisions were frozen.
    reliability={}
    for key in ['components','walls','centrelineContacts']:
        x=[];y=[]
        for r in allrows:
            score=r['outputs']['C']['reconstructionMetrics']['wallOccupancyIoU']
            if score is not None:x.append(r['fallback']['features']['C'][key]);y.append(score)
        reliability[key]={'n':len(x),'pearsonCorrelationWithWallOccupancyIoU':float(np.corrcoef(x,y)[0,1]) if np.std(x)>0 and np.std(y)>0 else None,'notCalibratedConfidence':True}
    result={'rows':allrows,'summary':summaries,'regressions13':regressions,'fallbackReliability':reliability,'configuration':frozen,'trainingRuns':0,'productionChanged':False}
    dump(directory/'results.json',result);dump(WORK/'regressions13.json',regressions);dump(WORK/'summary.json',summaries);print('Paired evaluation complete',summaries['reused76']['paired']['C-B'],flush=True)
