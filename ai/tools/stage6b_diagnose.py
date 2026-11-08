"""Describe all prior regressions without changing the frozen algorithm."""
from pathlib import Path
import sys,collections
import numpy as np,cv2
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
from ghai.realworld.stage5f_quality import reference
from ghai.benchmark.metrics import reconstructed_wall_mask
if __name__=='__main__':
    assert (WORK/'frozen.json').exists();cv2.setNumThreads(1)
    prior=read(PREVIOUS/'evaluation-report-v1/results.json');wallparts={r['sourceId']:r for r in read(PREVIOUS/'wall-diagnostics.json')['rows']};inputs={r['sourceId']:r for r in read(PREPARED/'evaluation.json')['rows']};rows=[]
    for row in prior['rows']:
        a,c=row['outputs']['A'],row['outputs']['C'];av=a['reconstructionMetrics']['wallOccupancyIoU'];cv=c['reconstructionMetrics']['wallOccupancyIoU']
        if av is None or cv is None or cv>=av:continue
        record=inputs[row['sourceId']];ex,truth=reference(record['context']['base']);w,h=ex.image.width,ex.image.height;target=truth['wall'];outputs={}
        for label,o in [('production',a),('stage6a',c)]:
            ctx=o['context'];prepared=ctx.get('preparedShape')
            if prepared is None:
                with np.load(Path(ctx['base'])/'F1_scaled.replay.npz',allow_pickle=False) as z:prepared=z['gray0'].shape
            mask=reconstructed_wall_mask(o['house'],ctx['origin'],ctx['mpp'],prepared);transform=np.diag([w/record['size'][0],h/record['size'][1],1.])@np.linalg.inv(ctx['matrix']);mask=cv2.warpPerspective(mask.astype(np.uint8),transform,(w,h),flags=cv2.INTER_NEAREST).astype(bool)
            missing=target&~mask;extra=mask&~target;parts=wallparts[row['sourceId']]['outputs']['A' if label=='production' else 'C']
            errors=[p['relativeThicknessErrorOnMatchedPart'] for p in parts if p['relativeThicknessErrorOnMatchedPart'] is not None]
            endpoints=[v for p in parts for v in p['endpointDistanceToVerifiedSourceAxesNativePx']]
            outputs[label]={'missingWallOccupancyPixels':int(missing.sum()),'extraWallOccupancyPixels':int(extra.sum()),'missingPixelRegionsDiagnostic':cv2.connectedComponents(missing.astype(np.uint8))[0]-1,'extraPixelRegionsDiagnostic':cv2.connectedComponents(extra.astype(np.uint8))[0]-1,
                'matchedThicknessRelativeErrorMean':float(np.mean(errors)) if errors else None,'matchedThicknessParts':len(errors),'endpointDistanceToVerifiedAxesNativePxMean':float(np.mean(endpoints)) if endpoints else None,
                'geometryDiagnostics':o['reconstructionMetrics']['quality'],'wallOccupancyIoU':o['reconstructionMetrics']['wallOccupancyIoU']}
        cached=read(Path(row['path'])/'results.json');seam=np.zeros((h,w),np.uint8);W,H=record['size'];radius=max(1,round(8*w/W))
        for t in cached['coverageEvidence']['transforms']:
            x,y,X,Y=t['bounds']
            for px in [x,X]:
                if 0<px<W:q=round(px*w/W);seam[:,max(0,q-radius):min(w,q+radius+1)]=1
            for py in [y,Y]:
                if 0<py<H:q=round(py*h/H);seam[max(0,q-radius):min(h,q+radius+1),:]=1
        labels=cv2.resize(np.asarray(Image.open(Path(row['path'])/'segmentation.png')),(w,h),interpolation=cv2.INTER_NEAREST)==1
        def rates(region):
            truth_n=int((target&region).sum());fp=int((labels&~target&region).sum());fn=int((~labels&target&region).sum());tp=int((labels&target&region).sum())
            return {'pixels':int(region.sum()),'truthWallPixels':truth_n,'tp':tp,'fp':fp,'fn':fn,'iou':tp/(tp+fp+fn) if tp+fp+fn else None,'recall':tp/truth_n if truth_n else None}
        rows.append({'sourceId':row['sourceId'],'outputs':outputs,'tileBoundaryBand':rates(seam.astype(bool)),'awayFromBoundary':rates(~seam.astype(bool)),'tiles':len(cached['coverageEvidence']['transforms']),'sourcePixelsCovered':cached['coverageEvidence']['coveredPixels'],'sourcePixels':W*H,
            'boundaryInterpretation':'Descriptive union of internal tile boundaries +/-8 source px, projected to scoring grid; not a randomized seam ablation. Tile overlap often covers these boundaries. No thresholds selected from this analysis.',
            'scaleAndThicknessLimitation':'Source pixels are preserved; each 1024 tile still reduces to the unchanged 256 network input. Thin lines can lose contrast. No surveyed scale truth; endpoint distance is to verified source axes, not to true junctions.',
            'segmentInterpretation':'Missing/extra connected pixel regions are not counts of architectural wall segments. Thickness errors use only best matched representable annotation parts; cannot describe unmatched walls.'})
    reasons=collections.Counter();proposed=0
    for path in (WORK/'validation-v1').glob('*/results.json'):
        r=read(path)
        for e in r['variants']['sine/supported']['continuity']['ledger']:
            proposed+=1;reasons[e.get('reason') or e.get('evidence',{}).get('reason','other')]+=1
    dump(WORK/'regression-diagnostics.json',{'rows':rows,'validationContinuity':{'proposedExtensions':proposed,'reasons':dict(reasons),'explanation':'Most fragmented segments do not share an exactly collinear axis and matching properties, or are farther apart than the bounded extension. The few candidate strips did not have sufficient source ink and neural wall evidence. This negative result does not prove there are no valid repairs.'},'parametersChanged':False});print('Diagnosed',len(rows),'prior regressions')
