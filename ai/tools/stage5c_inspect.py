"""Internal licensed-source review and no-neural-training resolution/oracle controls."""
from pathlib import Path
from collections import defaultdict
import json
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image,ImageDraw,ImageOps
from ghai.realworld.stage5c_data import ROOT,WORK,CONVERTED,cubi_pair,rejected_details,dump
from ghai.realworld.cubicasa import CORE
from ghai.datasets.example import read_jsonl,Geom,ImageInfo
from ghai.realworld.evaluate import transform_points,truth_rasters,detection_scores,pixel_scores,map_annotation


def main():
    import cv2
    from ghai.nn.viz import colorize
    from ghai.nn.extract import extract,one_hot
    output=WORK/'source-review-v2'
    if output.exists():raise FileExistsError('New review version required')
    output.mkdir(parents=True);cv2.setNumThreads(1)
    validation=json.loads((CONVERTED/'validation.json').read_text());base=Path(validation['base'])
    rejected=rejected_details(base,validation['samples']);rows={r['id']:r for r in validation['samples']}
    dump(output/'rejected-examples.json',rejected)
    page=Image.new('RGB',(4*320,6*285),'white');draw=ImageDraw.Draw(page)
    for i,row in enumerate(rejected):
        x,y=(i%4)*320,(i//4)*285
        image=Image.open(base/row['sourceId']/'F1_scaled.png').convert('RGB');image.thumbnail((305,235))
        page.paste(image,(x+5,y+42));draw.text((x+5,y+3),row['sourceId'],fill='black')
        draw.text((x+5,y+20),'; '.join(sorted({f['sourceLabel'] for f in row['faults']}))[:48],fill='#a32626')
    page.save(output/'all-23-rejections.jpg',quality=92)
    cross=[p for p in validation['possibleDuplicates'] if p['crossPartition']]
    for start in range(0,len(cross),6):
        page=Image.new('RGB',(1000,6*240),'white');draw=ImageDraw.Draw(page)
        for i,pair in enumerate(cross[start:start+6]):
            for col,key in enumerate(('a','b')):
                sid=pair[key];x,y=col*500,i*240
                image=Image.open(base/sid/'F1_scaled.png').convert('RGB');image.thumbnail((485,205))
                draw.text((x+5,y+5),sid+' '+rows[sid]['split']+(' EXACT' if pair['exact'] else ' NEAR'),fill='black');page.paste(image,(x+5,y+28))
        page.save(output/f'cross-partition-{start//6+1}.jpg',quality=92)
    proposal=json.loads((ROOT/'ai/experiments/stage5b/partition-proposal-v1.json').read_text())
    selected={r['sourceId'] for role in ('cubicasaTraining','cubicasaMonitoring') for r in proposal[role]}
    examples={e.sourceId:e for e in read_jsonl(CONVERTED/'examples.jsonl') if e.sourceId in selected}
    # Fixed source-ID ordering within each source style; no evaluation metrics used.
    groups=defaultdict(list)
    for row in proposal['cubicasaTraining']:groups[row['sourceId'].split('/')[0]].append(row['sourceId'])
    train=[sid for style in sorted(groups) for sid in sorted(groups[style])[:3]]
    page=Image.new('RGB',(3*540,3*305),'#eef2f5');draw=ImageDraw.Draw(page)
    for i,sid in enumerate(train):
        x,y=(i%3)*540,(i//3)*305;image,mask,transform=cubi_pair(examples[sid])
        page.paste(Image.fromarray(image).convert('RGB'),(x+5,y+35));page.paste(Image.fromarray(colorize(image,mask)),(x+275,y+35))
        draw.text((x+5,y+5),sid+' | exact pilot input and mapped mask',fill='black')
    page.save(output/'pilot-input-alignment.jpg',quality=92)
    sizes={str(size):{label:[] for label in ('door','window')} for size in (256,512)}
    for row in proposal['cubicasaTraining']:
        ex=examples[row['sourceId']]
        for size in (256,512):
            _,_,transform=cubi_pair(ex,size)
            grouped=defaultdict(list)
            for obj in ex.objects:
                if obj.cls in ('door','window'):grouped[(obj.cls,obj.attributes['sourceGroupKey'])].extend(transform_points(obj.geometry.points,transform))
            for (label,key),points in grouped.items():
                p=np.asarray(points);sizes[str(size)][label].append({'sourceId':ex.sourceId,'sourceGroup':key,
                    'minimumBoxDimensionPx':float(np.ptp(p,axis=0).min()),'boxAreaPx':float(np.ptp(p,axis=0).prod())})
    size_summary={size:{label:{'sourceObjects':len(values),'minDimensionBelow1Px':sum(v['minimumBoxDimensionPx']<1 for v in values),
            'minDimensionBelow2Px':sum(v['minimumBoxDimensionPx']<2 for v in values),
            'medianMinimumDimensionPx':float(np.median([v['minimumBoxDimensionPx'] for v in values]))} for label,values in groups.items()} for size,groups in sizes.items()}
    dump(output/'small-object-resolution.json',{'summary':size_summary,'objects':sizes,'trainingSourcesOnly':True,
         'interpretation':'Projected source bounding dimensions, not model accuracy or a guarantee of surviving rasterization.'})
    # Native and 256-pixel truth-mask controls isolate extraction and resolution.
    # These use six declared validation monitors, never the 64 test cases.
    groups=defaultdict(list)
    for row in proposal['cubicasaMonitoring']:groups[row['sourceId'].split('/')[0]].append(row['sourceId'])
    oracle=[]
    for sid in [sid for style in sorted(groups) for sid in sorted(groups[style])[:2]]:
        ex=examples[sid];H,W=ex.image.height,ex.image.width;f=min(1.,1024/max(H,W));w,h=round(W*f),round(H*f)
        scale=np.diag([w/W,h/H,1.]);objects=[o.model_copy(update={'geometry':Geom(kind='polygon',points=transform_points(o.geometry.points,scale))}) for o in ex.objects]
        reference=ex.model_copy(update={'objects':objects,'image':ImageInfo(file=ex.image.file,width=w,height=h,rendered=False)})
        truth,_=truth_rasters(reference);labels=np.zeros((h,w),np.uint8)
        for label,n in [('room',4),('wall',1),('window',3),('door',2)]:labels[truth[label]]=n
        with Image.open(ex.image.file) as im:g=cv2.resize(np.asarray(im.convert('L')),(w,h),interpolation=cv2.INTER_AREA)
        _,small,matrix=cubi_pair(ex)
        restored=cv2.warpPerspective(small,scale@np.linalg.inv(matrix),(w,h),flags=cv2.INTER_NEAREST,borderValue=0)
        for name,mask in [('source-truth-reference',labels),('source-truth-256-restored',restored)]:
            begin=time.monotonic();ann=extract(one_hot(mask),house_id='oracle',document_id='oracle',image_file=ex.sourceId+'.png',metres_per_pixel=None,gray=g)
            oracle.append({'sourceId':sid,'officialPartition':'validation','control':name,'noNeuralPrediction':True,
                'nativeInstances':detection_scores(map_annotation(ann,np.eye(3),w,h),reference,ex.metadata['classEligible']),
                'pixel':pixel_scores(mask,truth,ex.metadata['classEligible']),'extractedObjects':len(ann.objects),'seconds':time.monotonic()-begin})
        print('ORACLE REVIEW',sid,flush=True)
    dump(output/'oracle-extraction.json',{'researchOnly':True,'license':'CC BY-NC-SA 4.0','results':oracle,
        'interpretation':'Ground-truth semantic masks supplied to unchanged extractor; diagnostic upper controls, not trained-model predictions.'})
    dump(output/'review.json',{'license':'CC BY-NC-SA 4.0','researchOnly':True,'rejectedExamples':23,'crossPartitionPairs':len(cross),
         'pilotAlignedExamples':len(train),'oracleValidationExamples':6,'testExamplesUsedForDiagnostics':0})


if __name__=='__main__':main()
