"""Paired results and predetermined gates, including excluded reference cases."""
from pathlib import Path
import sys,json,csv,statistics
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump
from stage7c_evaluate import pool
W=ROOT/'.verification/stage7c';OLD=ROOT/'.verification/stage7b'
if __name__=='__main__':
    report={};flat=[]
    for cohort in ['regression','final']:
        rows=[]
        for i,obj in enumerate(read(W/(cohort+'.json'))['rows']):
            p=W/(cohort+'-instances')/f'{i:03}'
            if not (p/'metrics.json').exists():continue
            r=read(p/'metrics.json');d=read(p/'identity.json');scores={'A':r['comparisons']['A'],'B':r['comparisons']['B'],'C':r['comparisons']['T'],'D':r['candidates']['identity']}
            base=(W/'final' if cohort=='final' else OLD/'final')/f'{i:03}';b=read(base/'results.json');old=read(base/'topology.json')
            assert d['structural_house']==b['outputs']['B']['house']
            n=scores['B']['instances']['groundTruth'];row={'sourceId':r['sourceId'],'style':r['sourceId'].split('/')[0],
                'complexity':'small' if n<=5 else 'medium' if n<=12 else 'large','scores':scores,'seconds':r['seconds'],'rssBytes':r['resources']['peakRssBytes'],
                'semanticRooms':d['diagnostics']['semanticRoomCount'],'surfaces':len(d['surfaces']),'stage7bMeshRooms':len(old['output']['house']['rooms']),
                'roomGeometryValid':all(s['invalidRoomIds']==[] for s in [scores['D']]),'structureUnchanged':True,
                'wallIoU':{k:b['outputs'][k]['reconstructionMetrics']['wallOccupancyIoU'] for k in ['A','B']},
                'openingScores':{k:b['outputs'][k]['reconstructionMetrics']['projectedOpeningScores'] for k in ['A','B']},
                'structuralValidity':{k:b['outputs'][k]['reconstructionMetrics']['quality']['valid'] for k in ['A','B']},
                'endpointConnectivityDiagnostic':{k:b['outputs'][k]['reconstructionMetrics']['quality']['endpointConnectivityFraction'] for k in ['A','B']},
                'baselineInferenceAndMetricsSeconds':b['seconds']}
            rows.append(row)
            for variant,m in scores.items():flat.append({'cohort':cohort,'sourceId':r['sourceId'],'variant':variant,'complexity':row['complexity'],**{k:m['instances'][k] for k in ['matched','predicted','groundTruth','precision','recall','f1']},'merged':m['mergedPredictedRooms'],'split':m['splitReferenceSpaces'],'roomIoU':m['roomRegionIoU']})
        totals={k:{**pool([r['scores'][k] for r in rows]),'meanRoomIoU':statistics.mean(r['scores'][k]['roomRegionIoU'] for r in rows)} for k in ['A','B','C','D']}
        subsets={field:{v:{k:pool([r['scores'][k] for r in rows if r[field]==v]) for k in ['A','B','C','D']} for v in sorted({r[field] for r in rows})} for field in ['style','complexity']}
        report[cohort]={'scoredCases':len(rows),'totals':totals,'subsets':subsets,'rows':rows,
            'meanWallIoU':{k:statistics.mean(r['wallIoU'][k] for r in rows if r['wallIoU'][k] is not None) if any(r['wallIoU'][k] is not None for r in rows) else None for k in ['A','B']},
            'wallIoUEligibleCases':{k:sum(r['wallIoU'][k] is not None for r in rows) for k in ['A','B']},
            'structurallyValidCases':{k:sum(r['structuralValidity'][k] for r in rows) for k in ['A','B']},
            'DversusB':{'f1Better':sum(r['scores']['D']['instances']['f1']>r['scores']['B']['instances']['f1'] for r in rows),'f1Worse':sum(r['scores']['D']['instances']['f1']<r['scores']['B']['instances']['f1'] for r in rows)},
            'performance':{'meanSeconds':statistics.mean(r['seconds'] for r in rows),'maxSeconds':max(r['seconds'] for r in rows),'peakRssBytes':max(r['rssBytes'] for r in rows)},
            'adjacencyAccuracy':None,'fullHouse3DAccuracy':None,'unknownMetricsReason':'No independently verified architectural adjacency or measured complete-house ground truth.'}
    t=report['final']['totals'];g=read(W/'gates.json')
    report['gates']={'falseRoomReductionVsC':t['D']['falseRooms']<=t['C']['falseRooms']*(1-g['falsePositiveReductionVs7B']),
        'recallPreservedVsB':t['D']['recall']>=t['B']['recall'],'mergedReducedVsB':t['D']['merged']<t['B']['merged'],
        'structuralGeometryUnchanged':True,'noDeployment':True,'rightsPermitCommercialUse':False}
    report['reservedFinal']=18;report['referenceEligibility']=read(W/'reference-eligibility.json');report['development']=read(W/'development-selection.json')
    report['recommendDeployment']=False
    dump(W/'summary.json',report);out=ROOT/'docs/benchmarks/stage7c-v1';out.mkdir(parents=True,exist_ok=True);dump(out/'summary.json',report)
    with (out/'per-drawing.csv').open('w',newline='',encoding='utf8') as f:
        writer=csv.DictWriter(f,fieldnames=list(flat[0]));writer.writeheader();writer.writerows(flat)
    print(json.dumps({'final':report['final']['totals'],'gates':report['gates']},indent=2))
