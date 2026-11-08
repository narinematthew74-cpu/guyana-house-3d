"""Static source-registered recognition comparisons, no project or model changes."""
from pathlib import Path
import sys,json,html
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read
from ghai.realworld.stage7a_evaluation import truth_rooms,source_rooms
from ghai.datasets.example import TrainingExample
from PIL import Image,ImageDraw
from shapely.geometry import Polygon,shape
W=ROOT/'.verification/stage7c'
if __name__=='__main__':
    objects=read(W/'final.json')['rows'];examples={}
    wanted={o['sourceId'] for o in objects}
    for s in (CONVERTED/'examples.jsonl').open(encoding='utf8'):
        if json.loads(s)['sourceId'] in wanted:
            e=TrainingExample.model_validate_json(s);examples[e.sourceId]=e
    links=[]
    for i,obj in enumerate(objects):
        out=W/'final-instances'/f'{i:03}';base=W/'final'/f'{i:03}'
        if not (out/'identity.json').exists():continue
        d=read(out/'identity.json');r=read(base/'results.json');scene=read(base/'scene.json');truth,invalid=truth_rooms(examples[obj['sourceId']])
        collections={'Original':[],'Native spaces (unscorable)' if invalid else 'Native spaces':truth,
            'A production':[(key,Polygon(p)) for key,p in source_rooms(r['outputs']['A'])],
            'B full coverage':[(key,Polygon(p)) for key,p in source_rooms(r['outputs']['B'])],
            'C Stage 7B':[(n['id'],shape(n['geometry'])) for n in scene['nodes'] if n['kind']=='room' and n['attributes'].get('selectedForDisposablePreview')],
            'D Stage 7C':[(e['id'],shape(e['geometry'])) for e in d['entities'] if e['status'] not in ['review','rejected']]}
        source=Image.open(obj['image']['file']).convert('RGB');source.thumbnail((620,620));sx=source.width/obj['image']['width'];sy=source.height/obj['image']['height'];sheet=Image.new('RGB',(1920,1380),'#e8edf2')
        metrics=read(out/'metrics.json') if (out/'metrics.json').exists() else None
        for j,(title,regions) in enumerate(collections.items()):
            panel=Image.new('RGB',(640,690),'white');panel.paste(source,(10,40));draw=ImageDraw.Draw(panel);draw.text((10,10),title,fill='black')
            score=(metrics['candidates']['identity'] if title.startswith('D ') else metrics['comparisons'].get('T' if title.startswith('C ') else title[:1])) if metrics and title[0] in 'ABCD' else None
            false=set(score['instances']['falsePositiveIds']) if score else set();merged=set(score['mergedPredictionIds']) if score else set()
            for key,p in regions:
                color='#dc2929' if key in false else '#cf8500' if key in merged else '#08843c'
                for poly in ([p] if p.geom_type=='Polygon' else p.geoms):
                    for ring in [poly.exterior,*poly.interiors]:draw.line([(10+x*sx,40+y*sy) for x,y in ring.coords],fill=color,width=2)
            if score:draw.text((10,665),f"F1 {score['instances']['f1']:.3f} | red: unmatched | amber: merged overlap",fill='black')
            sheet.paste(panel,((j%3)*640,(j//3)*690))
        sheet.save(out/'comparison.jpg',quality=90);links.append(f'<li><a href="final-instances/{i:03}/comparison.jpg">{html.escape(obj["sourceId"])}</a> · <a href="final-instances/{i:03}/trace.json">candidate trace</a></li>')
    (W/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Stage 7C comparisons</title><h1>Stage 7C research comparisons</h1><p>Same source frame; no training or production integration. Room overlap is not complete-house accuracy. Three invalid-reference drawings are not scored.</p><ul>'+''.join(links)+'</ul>',encoding='utf8')
    print('Visual comparisons generated:',len(links))
