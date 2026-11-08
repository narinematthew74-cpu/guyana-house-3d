"""Evaluate one fixed detector on both frozen test cohorts; never train/promote."""
from pathlib import Path
import copy,json,sys,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image,ImageDraw
from shapely.geometry import box,shape
from ghai.realworld.stage5e_data import ROOT,WORK,read,dump,sha,protected,output
from ghai.realworld.stage5e_detector import build,infer
from ghai.realworld.stage5e_metrics import baseline_cases,metrics,legacy,prediction_shape
from ghai.realworld.stage5d_viewer import rings


def paired_interval(baseline,candidate,label,seed=4242):
    rng=np.random.default_rng(seed);values=[];base=baseline['legacy']['cases'];other=candidate['legacy']['cases']
    ids=[sid for sid in base if label in base[sid] and label in other[sid]]
    for _ in range(1000):
        chosen=rng.choice(ids,len(ids),replace=True)
        def f1(rows):
            p=sum(rows[s][label]['predicted'] for s in chosen);g=sum(rows[s][label]['groundTruth'] for s in chosen);t=sum(rows[s][label]['matched'] for s in chosen)
            return 2*t/(p+g) if p+g else 0.
        values.append(f1(other)-f1(base))
    return {'deltaF1_95Interval':np.quantile(values,[.025,.975]).tolist(),'bootstrapSamples':1000,
        'unit':'paired drawing, not certified building-family cluster','seed':seed}


def images(directory,case,full,tiled,cutoff):
    directory.mkdir(parents=True)
    with Image.open(case['image']['file']) as source:original=source.convert('RGB')
    factor=min(1.,1400/max(original.size));size=(round(original.width*factor),round(original.height*factor))
    original.resize(size).save(directory/'original.png')
    truth=original.copy();draw=ImageDraw.Draw(truth)
    for label,color in [('door','#00883d'),('window','#0068e0')]:
        for obj in case['truth'][label] or []:rings(draw,shape(obj['geometry']),color,3)
    truth.resize(size).save(directory/'truth.png')
    for name,predictions in [('baseline',case['predictions']),('full',full['predictions']),('tiled',tiled['predictions'])]:
        image=original.copy();draw=ImageDraw.Draw(image)
        for pred in predictions:
            if name!='baseline' and pred['score']<cutoff:continue
            polygon=prediction_shape(pred);color='#00883d' if pred['label']=='door' else '#0068e0'
            rings(draw,polygon,color,3)
        image.resize(size).save(directory/(name+'.png'))
    image=original.copy();draw=ImageDraw.Draw(image)
    scored=legacy([{**case,'predictions':tiled['predictions']}],cutoff)['cases'][case['sourceId']]
    for label,match in scored.items():
        truth_by_id={o['id']:o for o in case['truth'][label]};pred_by_id={p['id']:p for p in tiled['predictions'] if p['label']==label}
        for key in match['missedIds']:rings(draw,shape(truth_by_id[key]['geometry']),'#00abc7',3)
        for key in match['falsePositiveIds']:rings(draw,prediction_shape(pred_by_id[key]),'#ef2941',3)
        for match_obj in match['matches']:rings(draw,prediction_shape(pred_by_id[match_obj['prediction']]),'#168140',3)
    image.resize(size).save(directory/'difference.png')


def main():
    import torch,cv2
    from ghai.pilots.runtime import resources
    protected();candidate=read(WORK/'candidate.json');directory=Path(candidate['directory'])
    assert sha(directory/'model.pt')==candidate['modelSha256']
    torch.set_num_threads(2);cv2.setNumThreads(1)
    target=output(WORK/'detector-evaluation-v1');started=time.perf_counter();cpu=time.process_time()
    tick=time.perf_counter();model,info=build(pretrained=False)
    checkpoint=torch.load(directory/'model.pt',map_location='cpu',weights_only=True);model.load_state_dict(checkpoint['state_dict'],strict=True);model.eval()
    loading=time.perf_counter()-tick;cutoff=checkpoint['cutoff'];results={};all_rows=[]
    for cohort,path in [('legacy',WORK/'baseline-real-v1'),('independent',WORK/'baseline-independent-v1')]:
        originals=baseline_cases(path);modes={'full':[],'tiled':[]}
        for i,case in enumerate(originals):
            snapshot=resources()
            if time.perf_counter()-started>2400 or snapshot['rssBytes']>3*1024**3 or snapshot['availablePhysicalBytes']<768*1024**2:
                raise RuntimeError('Detector evaluation resource budget reached; no retraining')
            record={'image':case['image']};pairs={}
            for mode in modes:
                tick_cpu=time.process_time();before=resources()
                pred=infer(model,record,mode)
                pred.update(cpuSeconds=time.process_time()-tick_cpu,resourcesBefore=before,resourcesAfter=resources())
                item={**case,'predictions':pred['predictions'],'detectorPerformance':{k:v for k,v in pred.items() if k!='predictions'}}
                modes[mode].append(item);pairs[mode]=item
            name=case['id'];folder=target/cohort/name
            images(folder,case,pairs['full'],pairs['tiled'],cutoff)
            row={'id':name,'sourceId':case['sourceId'],'style':case['style'],'cohort':cohort,
                'path':folder.relative_to(target).as_posix(),'truth':case['truth'],'baseline':case['predictions'],
                'full':pairs['full']['predictions'],'tiled':pairs['tiled']['predictions'],
                'baselineHouse':case['baselineHouse'],'baselineHouseValid':case['houseValid'],
                'baselineSeconds':case['baselineSeconds'],'baselinePhaseProfile':case['baselinePhaseProfile'],
                'fullPerformance':pairs['full']['detectorPerformance'],'tiledPerformance':pairs['tiled']['detectorPerformance']}
            dump(folder/'inspection.json',row);all_rows.append(row)
            print('DETECTOR EVALUATION',cohort,i+1,'/',len(originals),'tiled seconds',round(pairs['tiled']['detectorPerformance']['seconds'],2),flush=True)
            dump(target/'partial.json',{'rows':all_rows,'complete':False,'trainingPerformed':False})
        baseline=metrics(originals);results[cohort]={'baseline':baseline}
        for mode,cases in modes.items():
            measured=metrics(cases,cutoff)
            results[cohort][mode]=measured
            results[cohort][mode]['pairedUncertainty']={label:paired_interval(baseline,measured,label) for label in ('door','window')}
    gates=[]
    for label in ('door','window'):
        b=results['legacy']['baseline']['legacy']['perClass'][label];c=results['legacy']['tiled']['legacy']['perClass'][label]
        new_b=results['independent']['baseline']['legacy']['perClass'][label];new_c=results['independent']['tiled']['legacy']['perClass'][label]
        gates.append({'class':label,'legacyF1Delta':c['f1']-b['f1'],'independentF1Delta':new_c['f1']-new_b['f1'],
            'legacyDeltaAtLeast002':c['f1']-b['f1']>=.02,'independentImprovement':new_c['f1']>new_b['f1'],
            'independentAtLeastThreeMatches':new_c['matched']>=3,'minimumPrecisionPointOne':(c['precision'] or 0)>=.1 and (new_c['precision'] or 0)>=.1})
    useful=candidate['selectedUpdates']>0 and all(all(g[k] for k in ['legacyDeltaAtLeast002','independentImprovement','independentAtLeastThreeMatches','minimumPrecisionPointOne']) for g in gates)
    report={'schema':'ghx.stage5e-detector-evaluation/1','modelSha256':candidate['modelSha256'],'selectedUpdates':candidate['selectedUpdates'],
        'cutoffChosenOnValidation':cutoff,'loadingSeconds':loading,'cohorts':results,'gates':gates,'usefulRecognitionForHybridPrototype':useful,
        'rows':all_rows,'seconds':time.perf_counter()-started,'cpuSeconds':time.process_time()-cpu,'resourcesEnd':resources(),
        'researchOnly':True,'productionChanged':False,'modelPromoted':False,
        'limitations':['All three official drawing styles are represented in training; these are unseen layouts, not proven unseen-style generalization.',
            'AP uses standard bbox COCO evaluation; legacy F1 uses source polygons after fixed validation score cutoff.',
            'Whole-image diagnostic downsampling retains full footprint; native tiles preserve original resolution.',
            'Host load uncontrolled; no HTTP deadline enforced. Model load is per session and not included in warm case times.',
            'No independent regional drawings or calibrated confidence. Unknown annotation omissions may remain.']}
    dump(target/'results.json',report)
    protected();assert sha(directory/'model.pt')==candidate['modelSha256']
    print('DETECTOR EVALUATION COMPLETE; hybrid recognition gate',useful,flush=True)


if __name__=='__main__':main()
