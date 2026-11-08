"""Compatible native matching plus standard COCO bbox AP in original pixels."""
import contextlib
import io
import numpy as np
from shapely.geometry import Polygon, box, mapping, shape
from shapely.affinity import scale

from .stage5e_data import WORK,read,dump
from .stage5d import count_scores
from ..benchmark.metrics import match_instances

LABELS=('door','window')


def prediction_shape(pred):
    return shape(pred['geometry']) if 'geometry' in pred else box(*pred['bboxXYXY'])


def legacy(cases,cutoff=0.):
    scores={};details={}
    for label in LABELS:
        rows=[];errors=[];fp_cases=0
        for case in cases:
            if case['truth'][label] is None:continue
            predicted=[(p['id'],prediction_shape(p)) for p in case['predictions'] if p['label']==label and p['score']>=cutoff]
            truth=[(p['id'],shape(p['geometry'])) for p in case['truth'][label]]
            match=match_instances(predicted,truth)
            details.setdefault(case['sourceId'],{})[label]=match
            rows.append(match);errors.extend(m['centreErrorPx'] for m in match['matches'])
            fp_cases+=bool(match['falsePositiveIds'])
        scores[label]={**count_scores(rows),'cases':len(rows),
            'falsePositives':sum(r['predicted']-r['matched'] for r in rows),
            'falseNegatives':sum(r['groundTruth']-r['matched'] for r in rows),
            'matchedCentreErrorOriginalPx':float(np.mean(errors)) if errors else None,
            'casesWithFalsePositives':fp_cases,'scoreCutoff':cutoff}
    return {'perClass':scores,'cases':details,'protocol':'Original source polygons; existing greedy one-to-one IoU>=.5. Score cutoff fixed on validation only.'}


def coco_ap(cases):
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval
    result={}
    for cid,label in enumerate(LABELS,1):
        usable=[c for c in cases if c['truth'][label] is not None]
        images=[];annotations=[];predictions=[]
        for image_id,case in enumerate(usable,1):
            images.append({'id':image_id,'width':case['size'][0],'height':case['size'][1]})
            for obj in case['truth'][label]:
                p=shape(obj['geometry']);x,y,X,Y=p.bounds
                annotations.append({'id':len(annotations)+1,'image_id':image_id,'category_id':cid,
                    'bbox':[x,y,X-x,Y-y],'area':p.area,'iscrowd':0})
            for pred in case['predictions']:
                if pred['label']!=label:continue
                x,y,X,Y=prediction_shape(pred).bounds
                predictions.append({'id':len(predictions)+1,'image_id':image_id,'category_id':cid,
                    'bbox':[x,y,X-x,Y-y],'area':(X-x)*(Y-y),'score':pred['score'],'iscrowd':0})
        if not annotations:
            result[label]=None;continue
        with contextlib.redirect_stdout(io.StringIO()):
            gt=COCO();gt.dataset={'images':images,'annotations':annotations,'categories':[{'id':cid,'name':label}]};gt.createIndex()
            dt=COCO();dt.dataset={'images':images,'annotations':predictions,'categories':gt.dataset['categories']};dt.createIndex()
            evaluator=COCOeval(gt,dt,'bbox');evaluator.params.catIds=[cid]
            evaluator.evaluate();evaluator.accumulate();evaluator.summarize()
        def metric(i):return float(evaluator.stats[i]) if evaluator.stats[i]>=0 else None
        result[label]={'AP50_95':metric(0),'AP50':metric(1),'AP75':metric(2),'APsmall':metric(3),
            'APmedium':metric(4),'APlarge':metric(5),'AR100':metric(8),'cases':len(usable),
            'groundTruth':len(annotations),'predictionsBeforeCocoMaxDet':len(predictions)}
    return {'perClass':result,'evaluator':'pycocotools 2.0.11 COCOeval bbox; IoU .50:.05:.95; 101 recall points; maxDets 1/10/100',
            'coordinateFrame':'original F1_scaled pixels; small area uses native polygon area, not physical size',
            'unavailablePolicy':'Each category scored only on its eligible source images; missing annotations never negative'}


def baseline_cases(directory):
    from ..datasets.example import TrainingExample
    from .evaluate import native_truth
    report=read(directory/'results.json');cases=[]
    for row in report['models'][0]['examples']:
        ex=TrainingExample.model_validate(read(directory/row['path']/'ground-truth.json'))
        pred=read(directory/row['path']/'prediction.json')
        sx,sy=row['originalSize'][0]/row['referenceSize'][0],row['originalSize'][1]/row['referenceSize'][1]
        truths={label:None if row['nativeInstances'][label] is None else
            [{'id':k,'geometry':mapping(scale(p,xfact=sx,yfact=sy,origin=(0,0)))} for k,p in native_truth(ex,label)] for label in LABELS}
        predictions=[]
        for obj in pred['objects']:
            if obj['label'] not in LABELS:continue
            polygon=scale(Polygon(obj['geometry']['points']),xfact=sx,yfact=sy,origin=(0,0))
            score=obj.get('confidence')
            if score is None:raise ValueError('Cannot invent a ranking confidence for baseline AP')
            predictions.append({'id':obj['id'],'label':obj['label'],'geometry':mapping(polygon),
                'bboxXYXY':list(polygon.bounds),'score':score,'scoreCalibrated':False})
        cases.append({'id':row['id'],'sourceId':row['sourceId'],'style':row['categories']['officialStyle'],
            'size':row['originalSize'],'image':{'file':ex.image.file,'width':row['originalSize'][0],'height':row['originalSize'][1]},
            'truth':truths,'predictions':predictions,'baselineHouse':row['house'],'houseValid':row['houseValid'],
            'baselineSeconds':row['seconds'],'baselinePhaseProfile':row.get('phaseProfile'),'path':row['path']})
    return cases


def metrics(cases,cutoff=0.):
    point=legacy(cases,cutoff)
    filtered=[{**c,'predictions':[p for p in c['predictions'] if p['score']>=cutoff]} for c in cases]
    return {'legacy':point,'AP':coco_ap(cases),'styles':{style:legacy([c for c in cases if c['style']==style],cutoff)['perClass']
        for style in sorted({c['style'] for c in cases})},'APUsesAllRetainedScores':True,'pointScoreCutoff':cutoff}


def record_truth(record):
    return {label:None if not record['eligibleClasses'][label] else
            [{'id':o['id'],'geometry':o['geometry']} for o in record['objects'] if o['label']==label] for label in LABELS}


def choose_cutoff(cases):
    choices=[]
    for cutoff in (.0001,.001,.005,.01,.025,.05,.1,.25):
        result=legacy(cases,cutoff)['perClass'];f1=sum(r['f1'] or 0 for r in result.values())/2
        precision=sum(r['precision'] or 0 for r in result.values())/2
        choices.append({'cutoff':cutoff,'macroF1':f1,'macroPrecision':precision})
    return max(choices,key=lambda r:(r['macroF1'],r['macroPrecision'],r['cutoff'])),choices
