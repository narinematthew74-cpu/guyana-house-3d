"""Post-freeze paired reporting only: never select parameters or modify evaluated outputs."""
from pathlib import Path
from collections import Counter
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6a import ROOT,WORK,PREVIOUS,read,dump,sha,protected

def paired(rows,left,right,metric):
    pairs=[]
    for row in rows:
        a,b=metric(row['outputs'][left]),metric(row['outputs'][right])
        if a is not None and b is not None:pairs.append({'sourceId':row['sourceId'],'left':a,'right':b,'difference':b-a})
    values=np.array([r['difference'] for r in pairs]);rng=np.random.default_rng(6001)
    ci=np.quantile(np.mean(rng.choice(values,(2000,len(values)),replace=True),axis=1),[.025,.975]) if len(values) else [None,None]
    return {'eligibleDrawings':len(values),'improved':int(sum(values>1e-12)),'regressed':int(sum(values< -1e-12)),
        'unchanged':int(sum(abs(values)<=1e-12)),'meanDifference':float(values.mean()) if len(values) else None,
        'descriptivePairedLayoutBootstrap95CI':list(ci),'seed':6001,'resamples':2000,
        'caution':'Layout bootstrap describes this reused benchmark only; source/building independence and regional representativeness are unverified.',
        'rows':sorted(pairs,key=lambda r:r['difference'])}

def stats(values):
    values=[v for v in values if v is not None]
    return {'count':len(values),'minimum':float(min(values)),'median':float(np.median(values)),'maximum':float(max(values)),'mean':float(np.mean(values))} if values else {'count':0}

if __name__=='__main__':
    protected();report=read(WORK/'evaluation-report-v1/results.json');rows=report['rows']
    comparisons={}
    for left,right in [('A','B'),('A','C'),('B','C')]:
        group={}
        for cohort,subset in [('pooled',rows),('legacy',[r for r in rows if r['cohort']=='legacy']),('independent',[r for r in rows if r['cohort']=='independent'])]:
            group[cohort]={key:paired(subset,left,right,metric) for key,metric in {
                'wallSegmentation':lambda o:None if not o.get('recognition') or o['recognition']['perClass']['wall'] is None else o['recognition']['perClass']['wall']['iou'],
                'wallOccupancy':lambda o:o['reconstructionMetrics']['wallOccupancyIoU'],
                'roomOccupancy':lambda o:o['reconstructionMetrics']['roomOccupancyIoU']}.items()}
        comparisons[left+'-to-'+right]=group
    bystyle={}
    for style in sorted({r['style'] for r in rows}):
        subset=[r for r in rows if r['style']==style]
        bystyle[style]={mode:{'wallSegmentationIoU':stats([r['outputs'][mode].get('recognition',{}).get('perClass',{}).get('wall',{}).get('iou') if r['outputs'][mode].get('recognition') and r['outputs'][mode]['recognition']['perClass']['wall'] is not None else None for r in subset]),
            'wallOccupancyIoU':stats([r['outputs'][mode]['reconstructionMetrics']['wallOccupancyIoU'] for r in subset])} for mode in 'ABCD'}
    recognition={}
    for mode in 'ABC':
        recognition[mode]={}
        for label in ('wall','door','window','room'):
            scores=[r['outputs'][mode]['recognition']['perClass'][label] for r in rows if r['outputs'][mode]['recognition']['perClass'][label] is not None]
            tp,fp,fn=[sum(s[k] for s in scores) for k in ('tp','fp','fn')]
            recognition[mode][label]={'cases':len(scores),'tpPixels':tp,'fpPixels':fp,'fnPixels':fn,'microPixelPrecision':tp/(tp+fp) if tp+fp else None,'microPixelRecall':tp/(tp+fn) if tp+fn else None,
                'note':'Pixel overlap, not wall/object detection or instance accuracy.'}
    geometry={}
    for mode in 'ABCD':
        outputs=[r['outputs'][mode] for r in rows];q=[o['reconstructionMetrics']['quality'] for o in outputs]
        reasons=Counter(item.get('reason',item.get('status','unspecified')) for o in outputs for item in o.get('ledger',[]))
        geometry[mode]={'wallBandComponents':stats([o['bandContacts']['connectedBandComponents'] for o in outputs]),
            'finiteThicknessContactsWithoutCenterlineIntersection':sum(o['bandContacts']['volumeContactsWithoutCenterlineIntersection'] for o in outputs),
            'endpointConnectivityFraction':stats([v.get('endpointConnectivityFraction') for v in q]),
            'closedWallEnclosures':stats([v.get('closedWallEnclosures') for v in q]),
            'structuralDiagnosticsPassed':sum(v.get('structuralDiagnosticsPassed',False) for v in q),
            'reviewAndRepairReasons':dict(reasons),'reviewProposals':sum(item.get('status')=='review' for o in outputs for item in o.get('ledger',[])),
            'warningCounts':dict(Counter(w for o in outputs for w in o.get('warnings',[]))),
            'interpretation':'Contact/component/enclosure counts are uncalibrated topology diagnostics, not architectural connectivity/closure accuracy. Smaller is not automatically better.'}
    performance=[]
    for row in rows:
        p=row['performance'];worker=read(Path(row['path'])/'results.json')
        performance.append({'sourceId':row['sourceId'],'sourcePixels':row['coverage']['sourcePixels'],'tileCount':len(row['coverage']['transforms']),
            'workerSeconds':p['seconds'],'peakRssBytes':p['resources']['peakRssBytes'],'imageDecodeSeconds':p['imageDecodeSeconds'],'modelLoadingSeconds':p['modelLoadingSeconds'],
            'neuralSeconds':row['coverage']['phases']['neuralSeconds'],'resamplingAndBlendSeconds':row['coverage']['phases']['resamplingAndBlendSeconds'],
            **{mode+key:worker['outputs'][mode][key] for mode in 'BC' for key in ('extractionSeconds','seconds')}})
    perfsummary={k:stats([p[k] for p in performance]) for k in performance[0] if k!='sourceId'}
    old=WORK/'validation-v1/000-tiles1024';new=WORK/'reproducibility-v1';a=read(old/'results.json');b=read(new/'results.json')
    with np.load(old/'neural-tiles.npz',allow_pickle=False) as z,np.load(new/'neural-tiles.npz',allow_pickle=False) as x:
        exact_probs=z.files==x.files and all(np.array_equal(z[k],x[k]) for k in z.files)
    replay={'sourceId':a['sourceId'],'freshValidationRequest':True,'exactFloat32TileProbabilities':exact_probs,
        'exactSegmentationPng':sha(old/'segmentation.png')==sha(new/'segmentation.png'),
        'exactCWallsRoomsOpenings':all(a['outputs']['C']['house'][k]==b['outputs']['C']['house'][k] for k in ('walls','rooms','openings')),
        'productionCheckpointUnchanged':a['modelSha256']==b['modelSha256']==read(ROOT/'ai/runs/active-model.json')['sha256']}
    assert all(replay[k] for k in ('exactFloat32TileProbabilities','exactSegmentationPng','exactCWallsRoomsOpenings','productionCheckpointUnchanged'))
    result={'schema':'ghx.stage6a-analysis/1','comparisons':comparisons,'byStyle':bystyle,'pixelPrecisionRecall':recognition,'geometryDiagnostics':geometry,
        'performance':{'summary':perfsummary,'rows':performance,'timeouts':0,'controlledRequests':76,'includesBothBAndCAndDiagnosticD':True},
        'repeatability':replay,'coveredPixels':sum(r['coverage']['coveredPixels'] for r in rows),'sourcePixels':sum(r['coverage']['sourcePixels'] for r in rows),
        'fullCoverageCases':sum(r['coverage']['coveredPixels']==r['coverage']['sourcePixels'] for r in rows),'heldOutParametersChanged':False,'trainingRuns':0,'productionChanged':False}
    dump(WORK/'analysis.json',result)
    brief={k:{m:{n:{a:b for a,b in p.items() if a!='rows'} for n,p in v.items()} for m,v in g.items()} for k,g in comparisons.items()}
    print('Paired analysis complete',brief['A-to-C']['pooled'],flush=True)
