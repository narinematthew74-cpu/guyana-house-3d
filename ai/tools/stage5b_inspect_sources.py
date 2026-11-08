"""Research-only visual contact sheet, selected only from official validation IDs."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def main(raw,output):
    import cv2
    import numpy as np
    from PIL import Image,ImageDraw,ImageOps
    from ghai.datasets.cubicasa_adapter import find_base,read_splits
    from ghai.realworld.cubicasa import parse,sha
    from ghai.nn import viz
    if output.exists():raise FileExistsError('Use a new inspection directory')
    output.mkdir(parents=True);base=find_base(raw);splits=read_splits(base)
    groups=sorted({sid.split('/')[0] for sid,p in splits.items() if p=='validation'})
    chosen=[]
    for group in groups:
        ids=sorted((s for s,p in splits.items() if p=='validation' and s.startswith(group+'/')),key=lambda s:hashlib.sha256(s.encode()).hexdigest())
        chosen.extend(ids[:2])
    canvas=Image.new('RGB',(640*len(groups),820*2),'white');draw=ImageDraw.Draw(canvas);records=[]
    for i,sid in enumerate(chosen):
        folder=base/sid;source=folder/'F1_scaled.png';image=Image.open(source).convert('L')
        objects,metadata=parse((folder/'model.svg').read_text(),sid,image.width,image.height)
        mask=np.zeros((image.height,image.width),np.uint8)
        for label,n in [('room',4),('wall',1),('window',3),('door',2)]:
            for o in objects:
                if o.cls==label and o.attributes['validation']['validPolygon']:
                    cv2.fillPoly(mask,[np.rint(o.geometry.points).astype(np.int32)],n)
        overlay=Image.fromarray(viz.colorize(np.array(image),mask,.45))
        x,y=(i//2)*640,(i%2)*820
        draw.text((x+10,y+10),sid,fill='black')
        for panel,top in [(image.convert('RGB'),y+35),(overlay,y+425)]:
            fitted=ImageOps.contain(panel,(620,375));canvas.paste(fitted,(x+10,top))
        file=sid.replace('/','-')+'-truth.png';overlay.thumbnail((1400,1000));overlay.save(output/file)
        records.append({'sourceId':sid,'partition':'official-validation-only','sourceImageSha256':sha(source),
                        'sourceCategory':sid.split('/')[0],'overlay':file,'classIssueCounts':{k:len(v) for k,v in metadata['classIssues'].items()}})
    canvas.save(output/'contact-sheet.jpg',quality=90)
    (output/'inspection.json').write_text(json.dumps({'license':'CC BY-NC-SA 4.0','internalResearchOnly':True,'testSourcesInspected':0,'examples':records},indent=2))
    print('Research-only validation contact sheet written')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--raw',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();main(a.raw,a.output)
