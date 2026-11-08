"""Generate offline, self-contained per-case inspection and actual 3D render copies."""
from pathlib import Path
import sys,json,html
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read
from ghai.realworld.stage7b_metrics import logical_rooms
from ghai.realworld.stage7a_evaluation import truth_rooms
from ghai.datasets.example import TrainingExample
from shapely.geometry import mapping
from PIL import Image
import numpy as np
WORK=ROOT/'.verification/stage7b'
if __name__=='__main__':
    bases=sorted((WORK/'final').glob('*/topology.json'));wanted={read(p)['sourceId'] for p in bases};examples={}
    for line in (CONVERTED/'examples.jsonl').open(encoding='utf8'):
        if json.loads(line)['sourceId'] in wanted:
            ex=TrainingExample.model_validate_json(line);examples[ex.sourceId]=ex
    links=[];script=(ROOT/'ai/experiments/stage7b/inspector.js').read_text(encoding='utf8')
    for path in bases:
        base=path.parent;r=read(base/'results.json');t=read(path);record=read(base/'record.json');scene=read(base/'scene.json');outputs={**r['outputs'],'T':t['output']}
        truth,_=truth_rooms(examples[r['sourceId']]);data={'sourceId':r['sourceId'],'size':r['size'],'scene':scene,'metrics':t['metrics'],'ledger':t['output']['ledger'],
            'houses':{k:o['house'] for k,o in outputs.items()},'regions':{k:[{'id':i,'geometry':mapping(p)} for i,p in logical_rooms(o)] for k,o in outputs.items()},
            'truth':[{'id':i,'geometry':mapping(p)} for i,p in truth]}
        im=Image.open(record['image']['file']).convert('RGB');im.thumbnail((1000,1000));im.save(base/'source-preview.jpg',quality=90)
        mask=np.asarray(Image.open(base/'B-segmentation.png'));palette=np.array([[255,255,255],[35,35,35],[230,90,20],[0,150,200],[170,120,210]],np.uint8)
        seg=Image.fromarray(palette[mask]);seg.thumbnail((1000,1000),Image.Resampling.NEAREST);seg.save(base/'segmentation-preview.png')
        title=html.escape(r['sourceId']);payload=json.dumps(data,separators=(',',':'),allow_nan=False).replace('<','\\u003c')
        page='''<!doctype html><meta charset="utf-8"><title>Stage7B inspection</title><style>body{font:15px system-ui;margin:24px;background:#f8fafc;color:#172033}canvas{background:white;max-width:100%;border:1px solid #cbd5e1;touch-action:none}button,select{padding:8px;margin:4px}pre{white-space:pre-wrap;max-height:430px;overflow:auto}.views{display:flex;gap:12px;flex-wrap:wrap}.views>div{flex:1;min-width:280px}#review button{display:block;text-align:left}details{margin:18px 0}</style>'''
        page+=f'<h1>{title}</h1><p>Research only · CC BY-NC-SA 4.0 · no project changes. Graph links are hypotheses, not certified adjacency. All 209 categories are vocabulary, not trained recognition.</p>'
        page+='''<label>Inspect <select id="mode"><option value="original">Original</option><option value="raw">Raw segmentation</option><option value="candidates">Candidate regions</option><option value="loss">Missing (red) / merged (orange)</option><option value="graph">Wall-room graph hypotheses</option><option value="A">Production rooms</option><option value="B">Full-coverage rooms</option><option value="T">Stage7B rooms</option></select></label><p>Click a candidate for provenance and review reasons. Purple: preview region; orange: retained for review.</p><canvas id="plan" width="1000" height="850"></canvas><pre id="details">Select a room region.</pre><details><summary>Retained review regions and reasons</summary><div id="review"></div></details><h2>Actual disposable 3D geometry</h2><p>Drag a view to rotate all cameras. Each building is centered and fitted separately; these views do not verify physical dimensions. Floors retain voids through explicit mesh parts. Floor parts are not separate semantic rooms.</p><div class="views">'''
        for k,label in [('A','Production'),('B','Full coverage'),('T','Stage7B')]:page+=f'<div><h3>{label}</h3><canvas id="view-{k}" width="500" height="400"></canvas></div>'
        page+='</div><details><summary>Metrics, loss trace and projection ledger</summary><pre id="metrics"></pre></details>'
        page+='<script type="application/json" id="case-data">'+payload+'</script><script>'+script+'</script>'
        (base/'inspection.html').write_text(page,encoding='utf8');links.append(f'<li><a href="final/{base.name}/inspection.html">{title}</a> — <a href="final/{base.name}/topology.json">metrics and geometry</a></li>')
    (WORK/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Stage7B inspection</title><h1>Stage7B independent final cases</h1><p>Local research inspection; no external requests, project writes or training.</p><ul>'+''.join(links)+'</ul>',encoding='utf8')
    print('Generated',len(links),'offline case inspectors')
