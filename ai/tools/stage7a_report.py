"""Summarize sealed Stage7A outputs. Reporting cannot change the evaluated variants."""
from pathlib import Path
import sys,json,statistics,html
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump,sha
WORK=ROOT/'.verification/stage7a'
def mean(v):return statistics.mean(x for x in v if x is not None)
def main():
    import cv2,numpy as np
    from ghai.realworld.stage5f_quality import reference
    from ghai.realworld.stage7a_evaluation import truth_rooms
    from ghai.benchmark.metrics import match_instances
    from shapely.geometry import Polygon
    frozen=read(WORK/'frozen.json')
    for n,h in frozen['codeHashes'].items():assert sha(ROOT/n)==h,n
    assert sha(WORK/'reservation.json')==frozen['reservationSha256']
    rows=[read(p) for p in sorted((WORK/'unseen-v1').glob('*/results.json'))]
    assert len(rows)==12,'Report all reserved examples or investigate the explicit run failure'
    summary={'evaluated':len(rows),'variants':{},'cases':[],'trainingRuns':0,'productionChanged':False,'candidateEvidenceDiagnostic':[]}
    for key in 'ABC':
        outs=[r['outputs'][key] for r in rows];scores=[o['roomInstances']['scores'] for o in outs]
        matched=sum(s['matched'] for s in scores);pred=sum(s['predicted'] for s in scores);truth=sum(s['groundTruth'] for s in scores)
        summary['variants'][key]={'predictedRooms':pred,'referenceSpaces':truth,'matched':matched,
            'precision':matched/pred if pred else None,'recall':matched/truth,'f1':2*matched/(pred+truth),
            'meanRoomOccupancyIoU':mean([o['reconstructionMetrics']['roomOccupancyIoU'] for o in outs]),
            'meanWallOccupancyIoU':mean([o['reconstructionMetrics']['wallOccupancyIoU'] for o in outs]),
            'validGeometryCases':sum(o['reconstructionMetrics']['quality']['valid'] for o in outs),
            'meanRoomBoundaryDistanceAt1024Px':mean([o['roomInstances']['boundary']['meanDistancePx'] for o in outs]),
            'singleRoomOutputs':sum(len(o['house']['rooms'])==1 for o in outs)}
    for index,r in enumerate(rows):
        a,b,c=[r['outputs'][k] for k in 'ABC'];ctx=a['context'];base=Path(ctx['base'])
        # Correctly measure coverage in original source coordinates, not the prepared crop.
        with np.load(base/'F1_scaled.replay.npz',allow_pickle=False) as replay:
            meta=json.loads(str(replay['meta']));seen=np.zeros(replay['gray0'].shape,np.uint8)
            x,y=meta['cx'],meta['cy'];h,w=replay['model_input'].shape;seen[y:y+h,x:x+w]=1
        W,H=r['size'];native=cv2.warpPerspective(seen,np.linalg.inv(ctx['matrix']),(W,H),flags=cv2.INTER_NEAREST)
        ex,truth=reference(str(base));small=cv2.resize(native,(ex.image.width,ex.image.height),interpolation=cv2.INTER_NEAREST).astype(bool)
        room_truth=truth['room'];missing=int((room_truth&~small).sum())
        case={'sourceId':r['sourceId'],'style':r['style'],'sourceSize':r['size'],'sourceCoverageFraction':float(native.mean()),
            'referenceRoomPixelsOutsideProductionView':missing,'referenceRoomPixels':int(room_truth.sum()),
            'referenceSpaces':a['roomInstances']['truthCount'],'roomCounts':{k:len(r['outputs'][k]['house']['rooms']) for k in 'ABC'},
            'f1':{k:r['outputs'][k]['roomInstances']['scores']['f1'] for k in 'ABC'},
            'productionTrace':a['roomTrace'],'fullCoverageTrace':b['roomTrace'],'discoveryTrace':c['roomEvidence']['diagnostics'],
            'withheldRoomCount':len(c['withheldRoomIds']),'holeCandidates':sum(bool(q['geometry']['holes']) for q in c['roomEvidence']['candidates'])}
        summary['cases'].append(case)
        # Diagnostic only: retained polygon-with-holes evidence is not a HouseModel or a deployable variant.
        candidates=[];withheld_area=0.;area=0.
        for q in c['roomEvidence']['candidates']:
            poly=Polygon(q['geometry']['points'],q['geometry']['holes'])
            if poly.is_valid and poly.area>0:
                candidates.append((q['id'],poly));area+=poly.area
                if not q['representable']:withheld_area+=poly.area
        # Reference polygons in this file are scaled; scale candidates identically for matching.
        from shapely.affinity import scale
        truth_groups,invalid=truth_rooms(ex);assert not invalid
        candidate_scores=match_instances([(i,scale(p,xfact=ex.image.width/W,yfact=ex.image.height/H,origin=(0,0))) for i,p in candidates],truth_groups)
        summary['candidateEvidenceDiagnostic'].append({'sourceId':r['sourceId'],'validCandidateAreaPixels':area,
            'withheldAreaPixels':withheld_area,'fractionAreaWithheld':withheld_area/area if area else None,'instanceScores':candidate_scores,
            'note':'Retained evidence with holes, before representability withholding; not reconstructed-house accuracy.'})
        for field in ['walls','openings','defaults','source']:assert b['house'].get(field)==c['house'].get(field),(r['sourceId'],field)
        from PIL import Image,ImageDraw
        original=Image.open(read(base/'record.json')['image']['file']).convert('RGB');original.thumbnail((700,700))
        panel=Image.new('RGB',(720,750),'white');panel.paste(original,(10,35));draw=ImageDraw.Draw(panel)
        draw.text((10,10),'C evidence: orange withheld; purple preview',fill='black')
        for q in c['roomEvidence']['candidates']:
            for ring in [q['geometry']['points'],*q['geometry']['holes']]:
                pts=[(10+x*original.width/W,35+y*original.height/H) for x,y in ring]
                if pts:draw.line(pts+[pts[0]],fill='purple' if q['representable'] else '#d87800',width=2)
        sheet=Image.open(base/'room-comparison.jpg');sheet.paste(panel,(1440,750));sheet.save(base/'room-inspection.jpg',quality=90)
    summary['performance']={'meanProductionSeconds':mean([r['performance']['production']['totalProductionSeconds'] for r in rows]),
        'meanCoverageSeconds':mean([r['performance']['fullPlanInference']['seconds'] for r in rows]),
        'meanDiscoverySeconds':mean([r['performance']['discoverySeconds'] for r in rows]),
        'meanAllVariantsSeconds':mean([r['seconds'] for r in rows]),'maximumPeakRssBytes':max(r['resources']['peakRssBytes'] for r in rows),
        'timeouts':sum(s['timeout'] for s in read(WORK/'run-status.json')),
        'note':'Sequential CPU inference, 2 torch threads; includes research diagnostics. Regression tests ran concurrently for part of evaluation. Not exclusive-machine, GUI or sustained-load latency.'}
    summary['coverage']={'fullCoverageCases':sum(r['performance']['fullPlanInference']['coveredPixels']==r['performance']['fullPlanInference']['sourcePixels'] for r in rows),
        'productionCasesMissingReferenceRoomPixels':sum(c['referenceRoomPixelsOutsideProductionView']>0 for c in summary['cases']),
        'meanProductionSourceCoverage':mean([c['sourceCoverageFraction'] for c in summary['cases']]),
        'warning':'Raw case preprocessingTrace.visibleSourceFraction was misnamed: it is the prepared-frame fraction. Only this summary back-projects it to source coordinates.'}
    summary['byStyle']={style:{key:{'meanRoomIoU':mean([r['outputs'][key]['reconstructionMetrics']['roomOccupancyIoU'] for r in rows if r['style']==style]),
        'meanRoomF1':mean([r['outputs'][key]['roomInstances']['scores']['f1'] for r in rows if r['style']==style])} for key in 'ABC'} for style in sorted({r['style'] for r in rows})}
    mapping=read(ROOT/'ai/taxonomy/cubicasa-stage7a-mapping.v1.json');summary['mapping']={'examples':mapping['examples'],'sourceLabels':len(mapping['mappings']),
        'mappedLabels':sum(m['target']!='unknown' for m in mapping['mappings']),
        'unknownLabels':[m['sourceLabel'] for m in mapping['mappings'] if m['target']=='unknown'],
        'convertedParts':sum(m['convertedPolygonPartCount'] for m in mapping['mappings']),
        'mappedConvertedParts':sum(m['convertedPolygonPartCount'] for m in mapping['mappings'] if m['target']!='unknown')}
    dump(WORK/'summary.json',summary)
    links=[]
    for index,r in enumerate(rows):
        links.append('<section><h2>'+html.escape(r['sourceId'])+'</h2><a href="unseen-v1/'+str(index).zfill(3)+'/results.json">Geometry, diagnostics and metrics JSON</a><img loading="lazy" style="width:100%" src="unseen-v1/'+str(index).zfill(3)+'/room-inspection.jpg"></section>')
    (WORK/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Stage7A room diagnostics</title><body style="font-family:system-ui;max-width:1400px;margin:auto"><h1>Stage7A research inspection</h1><p>Originals and native Space references; A production, B full coverage, C room discovery. CC BY-NC-SA 4.0 research only. These are diagnostic comparisons, not corrected projects. Multi-floor sheets remain unregistered 2D sheet coordinates.</p>'+''.join(links)+'</body>',encoding='utf8')
    print(json.dumps({k:v for k,v in summary.items() if k not in ('cases','mapping')},indent=2))
if __name__=='__main__':main()
