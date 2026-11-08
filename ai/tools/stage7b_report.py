"""Paired final comparisons and auditable per-drawing tables; no parameter selection."""
from pathlib import Path
import sys,json,csv,statistics,collections
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump,sha
WORK=ROOT/'.verification/stage7b'
def mean(values):
    values=[v for v in values if v is not None];return statistics.mean(values) if values else None
def aggregate(rows):
    result={}
    for key in ['A','B','T']:
        scores=[r['topology']['metrics'][key] for r in rows]
        tp,npred,ngt=[sum(s['instances'][k] for s in scores) for k in ['matched','predicted','groundTruth']]
        outputs=[r['topology']['output'] if key=='T' else r['baseline']['outputs'][key] for r in rows]
        result[key]={'drawings':len(rows),'matched':tp,'predicted':npred,'referenceSpaces':ngt,'precision':tp/npred if npred else None,
            'recall':tp/ngt if ngt else None,'f1':2*tp/(npred+ngt) if npred+ngt else None,'missingRoomRate':1-tp/ngt if ngt else None,
            'meanRoomRegionIoU':mean(s['roomRegionIoU'] for s in scores),'mergedPredictions':sum(s['mergedPredictedRooms'] for s in scores),
            'splitReferences':sum(s['splitReferenceSpaces'] for s in scores),'meanMergeRate':mean(s['mergedRoomRate'] for s in scores),
            'meanSplitRate':mean(s['splitRoomRate'] for s in scores),'meanLegacyRoomOccupancyIoU':mean(o['reconstructionMetrics']['roomOccupancyIoU'] for o in outputs),
            'meanWallOccupancyIoU':mean(o['reconstructionMetrics']['wallOccupancyIoU'] for o in outputs),
            'validCases':sum(o['reconstructionMetrics']['quality']['valid'] for o in outputs),
            'meanEndpointConnectivityDiagnostic':mean(o['reconstructionMetrics']['quality']['endpointConnectivityFraction'] for o in outputs),
            'openingSupportErrors':sum(len(o['reconstructionMetrics']['quality']['openingSupportErrors']) for o in outputs),
            'meanRawRoomSegmentationIoU':mean(r['baseline']['outputs']['B' if key=='T' else key]['recognition']['perClass']['room']['iou'] for r in rows)}
    return result
if __name__=='__main__':
    frozen=read(WORK/'frozen.json')
    for n,h in frozen['codeHashes'].items():assert sha(ROOT/n)==h,n
    assert sha(WORK/'final.json')==frozen['reservationSha256'] and sha(WORK/'family-partitions.json')==frozen['familyPartitionsSha256']
    rows=[];table=[];hole_counts=collections.Counter();resources=[]
    for i,obj in enumerate(read(WORK/'final.json')['rows']):
        base=WORK/'final'/str(i).zfill(3);a=read(base/'results.json');t=read(base/'topology.json');scene=read(base/'scene.json')
        assert a['sourceId']==t['sourceId']==obj['sourceId'];truth=t['metrics']['B']['instances']['groundTruth'];complexity='small (<=5 spaces)' if truth<=5 else 'medium (6-12)' if truth<=12 else 'large (>12)'
        row={'sourceId':obj['sourceId'],'style':a['style'],'complexity':complexity,'baseline':a,'topology':t};rows.append(row)
        for field in a['outputs']['B']['house']:
            if field!='rooms':assert a['outputs']['B']['house'][field]==t['output']['house'][field],(i,field)
        rooms=[n for n in scene['nodes'] if n['kind']=='room'];hole_counts['candidateRegions']+=len(rooms)
        hole_counts['validRegions']+=sum(n['attributes']['geometryValid'] for n in rooms)
        hole_counts['holedRegions']+=sum(n['attributes']['holeCount']>0 for n in rooms)
        hole_counts['projectedLogicalRooms']+=len(t['output']['roomGroups']);hole_counts['meshParts']+=len(t['output']['house']['rooms'])
        hole_counts['retainedReviewRegions']+=sum(l['status']=='withheld' for l in t['output']['ledger'])
        hole_counts['projectedHoledRooms']+=sum(n['attributes']['holeCount']>0 and n['id'] in t['output']['roomGroups'] for n in rooms)
        assert all(l.get('holeAreaPreserved') is True for l in t['output']['ledger'] if l['status']=='projected')
        resources.append({'sourceId':obj['sourceId'],'baselineSeconds':a['seconds'],'graphSeconds':t['graphSeconds'],'projectionSeconds':t['projectionSeconds'],
            'topologyTotalSeconds':t['totalSeconds'],'peakRssBytes':t['resources']['peakRssBytes'],'meshParts':len(t['output']['house']['rooms'])})
        flat={'sourceId':obj['sourceId'],'style':a['style'],'complexity':complexity,'referenceSpaces':truth,'sourceWidth':a['size'][0],'sourceHeight':a['size'][1],
            'rawRoomComponents':scene['diagnostics']['rawRoomComponents'],'openedComponents':scene['diagnostics']['openedComponents'],
            'extractedB':scene['diagnostics']['baselineExtractedRooms'],'reconstructedB':scene['diagnostics']['baselineReconstructedRooms'],
            'logicalRoomsT':len(t['output']['roomGroups']),'meshPartsT':len(t['output']['house']['rooms']),
            'scaleFilteredA':len(a['outputs']['A']['roomTrace']['belowReconstructionHalfSquareMetre']),
            'scaleFilteredB':len(a['outputs']['B']['roomTrace']['belowReconstructionHalfSquareMetre'])}
        for key,m in t['metrics'].items():
            for field in ['precision','recall','f1']:flat[key+'_'+field]=m['instances'][field]
            for field in ['roomRegionIoU','missingRoomRate','mergedPredictedRooms','splitReferenceSpaces']:flat[key+'_'+field]=m[field]
        table.append(flat)
    summary={'schema':'ghx.stage7b-report/1','finalCases':len(rows),'historicalReproduction':read(WORK/'baseline-reproduction.json'),
        'development':read(WORK/'development-selection.json')['scores'],'final':aggregate(rows),
        'byStyle':{style:aggregate([r for r in rows if r['style']==style]) for style in sorted({r['style'] for r in rows})},
        'byComplexity':{group:aggregate([r for r in rows if r['complexity']==group]) for group in sorted({r['complexity'] for r in rows})},
        'holesAndPreservation':dict(hole_counts),'perDrawing':table,'performance':{'cases':resources,
            'meanGraphSeconds':mean(r['graphSeconds'] for r in resources),'meanProjectionSeconds':mean(r['projectionSeconds'] for r in resources),
            'meanTopologyIncludingReplayAndScoringSeconds':mean(r['topologyTotalSeconds'] for r in resources),
            'maximumPeakRssBytes':max(r['peakRssBytes'] for r in resources),'maximumMeshParts':max(r['meshParts'] for r in resources),
            'inferenceTimeouts':sum(s['timeout'] for s in read(WORK/'final-status.json')),'topologyTimeouts':sum(s['timeout'] for s in read(WORK/'final-topology-status.json')),
            'note':'CPU, two PyTorch threads. Regression/native verification overlapped some cases. Not exclusive-machine timing; no GUI timing inferred.'},
        'pairedRegressions':{'f1WorseThanB':sum(t['T_f1']<t['B_f1']-1e-12 for t in table),'f1BetterThanB':sum(t['T_f1']>t['B_f1']+1e-12 for t in table),
            'roomIoUWorseThanB':sum(t['T_roomRegionIoU']<t['B_roomRegionIoU']-1e-12 for t in table)},
        'unavailable':['Independently verified room-adjacency accuracy','True wall-connectivity accuracy','Physical dimensions','Whole-building 3D correctness','Regional generalization','Measured human correction effort'],
        'trainingRuns':0,'productionChanged':False,'candidatePromoted':False}
    assert len(rows)==24
    dump(WORK/'summary.json',summary)
    directory=ROOT/'docs/benchmarks/stage7b-v1';directory.mkdir(parents=True,exist_ok=True)
    dump(directory/'summary.json',{k:v for k,v in summary.items() if k not in ('perDrawing','historicalReproduction')})
    with (directory/'per-drawing.csv').open('w',encoding='utf8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(table[0]));writer.writeheader();writer.writerows(table)
    print(json.dumps({k:summary[k] for k in ['finalCases','final','holesAndPreservation','pairedRegressions']},indent=2))
