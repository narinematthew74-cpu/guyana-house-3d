"""Annotation verification sheets and full derived-export consistency checks."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw
from shapely.geometry import shape,box,Polygon
from ghai.realworld.stage5d import WORK,read,dump,sha,protected,fresh_output
from ghai.realworld.stage5d_contracts import tiles,assign_complete_object
from ghai.realworld.stage5d_viewer import rings


def main():
    protected()
    source=WORK/'objects-v1';summary=read(source/'summary.json')
    assert all(sha(source/name)==digest for name,digest in summary['files'].items())
    output=fresh_output(WORK/'annotation-review-v1')
    selections={s:[] for s in ('colorful','high_quality','high_quality_architectural')}
    native={};seams={'eligibleTrainingObjects':0,'assignedWhole':0,'oversizeOrNoCompleteTile':0,'maxTiles':0,'sources':0,'tiles':0}
    with (source/'objects.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            row=json.loads(line)
            native[row['sourceId']]={k:row[k] for k in ('objects','officialSplit','eligibleForFutureApprovedExperiment')}
            if row['officialSplit']!='train' or not row['eligibleForFutureApprovedExperiment']:continue
            windows=tiles(row['image']['width'],row['image']['height']);seams['maxTiles']=max(seams['maxTiles'],len(windows));seams['sources']+=1;seams['tiles']+=len(windows)
            for o in row['objects']:
                seams['eligibleTrainingObjects']+=1
                key='assignedWhole' if assign_complete_object(shape(o['geometry']),windows) else 'oversizeOrNoCompleteTile'
                seams[key]+=1
            style=row['sourceId'].split('/')[0]
            if len(selections[style])<3:selections[style].append(row)
    checked=0
    for split in ('train','validation','test'):
        coco=read(source/(split+'.coco.json'));images={i['id']:i for i in coco['images']}
        assert len(images)==len(coco['images'])
        assert len({a['id'] for a in coco['annotations']})==len(coco['annotations'])
        for ann in coco['annotations']:
            image=images[ann['image_id']];row=native[image['sourceId']]
            obj=next(o for o in row['objects'] if o['id']==ann['nativeId'])
            polygon=shape(obj['geometry']);x,y,w,h=ann['bbox']
            assert row['officialSplit']==split and row['eligibleForFutureApprovedExperiment']
            assert ann['category_id']=={'door':1,'window':2}[obj['label']]
            # Addition can differ from the original max bound by one float ULP.
            a,b,c,d=polygon.bounds
            assert x<=a+1e-7 and y<=b+1e-7 and x+w>=c-1e-7 and y+h>=d-1e-7
            assert abs(ann['area']-polygon.area)<1e-6
            assert ann['segmentation']==[[v for p in part['geometry']['points'] for v in p] for part in obj['sourceParts']]
            checked+=1
    for style,rows in selections.items():
        sheet=Image.new('RGB',(1800,750),'white');draw=ImageDraw.Draw(sheet)
        for i,row in enumerate(rows):
            image=Image.open(row['image']['file']).convert('RGB');drawing=ImageDraw.Draw(image)
            for obj in row['objects']:
                color='#008638' if obj['label']=='door' else '#0069df'
                rings(drawing,shape(obj['geometry']),color,3)
                x,y,w,h=obj['bboxXYWH'];drawing.rectangle((x,y,x+w,y+h),outline='#aa6100',width=2)
            image.thumbnail((590,680));sheet.paste(image,(i*600,55));draw.text((i*600+5,8),row['sourceId']+' (official train, research only)',fill='black')
            draw.text((i*600+5,26),'Door: green / Window: blue / Derived AABB: amber',fill='black')
        sheet.save(output/(style+'.jpg'),quality=94)
    dump(output/'verification.json',{'passed':True,'cocoAnnotationsIndependentlyChecked':checked,
        'visualSources':{s:[r['sourceId'] for r in rows] for s,rows in selections.items()},
        'tiling1024Overlap256':seams,'trainingPerformed':False,'researchOnly':True,
        'occlusionPolicy':'Unknown unless explicitly labelled; no fabricated labels or clipped boxes.'})
    protected();print('Derived annotation consistency passed',checked,flush=True)


if __name__=='__main__':main()
