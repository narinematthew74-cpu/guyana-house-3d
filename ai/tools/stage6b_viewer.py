"""Extend the sealed offline inspector using new data and full-source geometry panels."""
from pathlib import Path
import sys,json,re,copy
import numpy as np
from PIL import Image,ImageDraw
from shapely.geometry import Polygon,shape
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
from ghai.realworld.stage5g_geometry import native,band,projected
from ghai.realworld.stage5d_viewer import rings
from ghai.realworld.stage5f_quality import reference
if __name__=='__main__':
    directory=WORK/'evaluation-report-v1';data=read(directory/'results.json');records={r['sourceId']:r for r in read(PREPARED/'evaluation.json')['rows']};examples=[]
    regression_ids={r['sourceId'] for r in data['regressions13']}
    for i,row in enumerate(data['rows']):
        record=records.get(row['sourceId']) or read(row['recordPath']);folder=directory/('case-'+str(i).zfill(3));folder.mkdir(exist_ok=False)
        original=Image.open(record['image']['file']).convert('RGB');factor=min(1.,1400/max(original.size));size=tuple(round(v*factor) for v in original.size)
        def save(im,name):im.resize(size).save(folder/(name+'.png'))
        save(original,'original');truth=original.copy();draw=ImageDraw.Draw(truth);ex,_=reference(record['context']['base']);sx,sy=record['size'][0]/ex.image.width,record['size'][1]/ex.image.height
        for o in ex.objects:
            points=[(p[0]*sx,p[1]*sy) for p in o.geometry.points];draw.line(points+[points[0]],fill={'wall':'#777777','door':'#159a42','window':'#205be0','room':'#e0a030'}.get(o.cls,'#777777'),width=2)
        save(truth,'truth')
        for mode in ['A','B','C']:
            image=original.copy();draw=ImageDraw.Draw(image);output=row['outputs'][mode];wall_ids=[w['id'] for w in output['house']['walls']];parent={k:k for k in wall_ids}
            def root(k):
                while parent[k]!=k:k=parent[k]
                return k
            for contact in output['bandContacts']['contacts']:
                a,b=contact['wallIds'];parent[root(a)]=root(b)
            roots=sorted({root(k) for k in wall_ids});palette=['#e43a35','#146ac5','#a735c9','#e17c13','#188579','#ca3577','#53649c']
            for w in output['house']['walls']:
                color=palette[roots.index(root(w['id']))%len(palette)] if mode=='C' else '#d43131'
                rings(draw,Polygon(native(np.array(band(w).exterior.coords),output['context'])),color,3)
                for point in native([w['start'],w['end']],output['context']):x,y=point;draw.ellipse((x-3,y-3,x+3,y+3),fill=color)
            for cls,_,poly in projected(output['house'],output['context']):rings(draw,poly,'#159a42' if cls=='door' else '#205be0',3)
            save(image,mode+'-geometry')
        # Display differences between actual B/C wall bands; identical variants must be visibly identical.
        diff=original.copy();draw=ImageDraw.Draw(diff);b=row['outputs']['B'];c=row['outputs']['C']
        from shapely.ops import unary_union
        def union(o):return unary_union([Polygon(native(np.array(band(w).exterior.coords),o['context'])) for w in o['house']['walls']])
        before,after=union(b),union(c)
        for geom,color in [(before.intersection(after),'#777777'),(before.difference(after),'#00a5cd'),(after.difference(before),'#e02a35')]:
            if not geom.is_empty:rings(draw,geom,color,2)
        save(diff,'differences');dump(folder/'inspection.json',row)
        examples.append({'id':row['sourceId'],'path':folder.name,'house':row['outputs']['A']['house'],'houses':{k:v['house'] for k,v in row['outputs'].items()},'confusion':[[0]],'cohort':row['cohort'],'style':row['style'],'categories':{'previousRegression':row['sourceId'] in regression_ids},'metrics':{k:{'reconstruction':v['reconstructionMetrics'],'recognition':v.get('recognition'),'bandContacts':v['bandContacts']} for k,v in row['outputs'].items()},'fallback':row['fallback'],'note':'C colors distinguish finite wall-band components; same colors may repeat. Endpoints are dots. No verified junction truth. Source annotations may not support every architectural category. All heights and scale remain illustrative.'})
    examples.sort(key=lambda r:(not r['categories']['previousRegression'],r['metrics']['B']['reconstruction']['wallOccupancyIoU']-r['metrics']['A']['reconstruction']['wallOccupancyIoU'] if r['metrics']['A']['reconstruction']['wallOccupancyIoU'] is not None else 0))
    embedded={'models':[{'runId':'Stage6B full-plan refinement comparison','selected':False,'sha256':read(ROOT/'ai/runs/active-model.json')['sha256'],'examples':examples,'syntheticDiagnostics':[]}],'selectedModelUnchanged':True,'researchOnly':True,'failures':[]}
    html=(PREVIOUS/'evaluation-report-v1/index.html').read_text(encoding='utf8');html=re.sub(r'(<script id="data" type="application/json">).*?(</script>)',lambda m:m[1]+json.dumps(embedded,separators=(',',':')).replace('<','\\u003c')+m[2],html,count=1,flags=re.S)
    html=html.replace('<option>D</option>','<option>F</option>').replace('<option>independent</option>','<option>independent</option><option>unseen</option>')
    html=html.replace('A-segmentation.png','A-geometry.png').replace('B-segmentation.png','B-geometry.png').replace('C-differences.png','differences.png')
    html=html.replace('A: production segmentation display replay','A: production wall/opening geometry').replace('B/C: full-plan segmentation, unchanged weights','B: Stage6A wall/opening geometry').replace('C: corrected wall/opening geometry','C: Stage6B wall components and endpoints').replace('C wall differences: matched green, missing cyan, extra red','B to C wall-band differences: retained gray, removed cyan, added red').replace('Selected experimental house; D uses ground truth','Selected experimental house; F is the frozen fallback result')
    (directory/'index.html').write_text(html,encoding='utf8');dump(directory/'viewer-data.json',embedded);print('Offline inspector:',len(examples),'drawings; original 13 regressions first')
