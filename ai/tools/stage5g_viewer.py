"""Offline original/source/rejection/oracle overlays and actual HouseModel volumes."""
from pathlib import Path
import copy,re,sys
from collections import Counter
import numpy as np
from PIL import Image,ImageDraw
from shapely.geometry import shape
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5g import *
from ghai.realworld.stage5g_geometry import projected,proposal_geometry
from ghai.realworld.stage5d_viewer import rings
from ghai.benchmark.viewer import write_viewer

if __name__=='__main__':
    directory=WORK/'evaluation-v2';result=read(directory/'results.json');inputs={r['sourceId']:r for r in read(WORK/'prepared-v3/evaluation.json')['rows']}
    losses=read(WORK/'diagnosis-v2/summary.json')['legitimateGeometryRejections'];rows=[]
    for n,case in enumerate(result['rows']):
        r=inputs[case['sourceId']];folder=directory/('case-'+str(n).zfill(3));folder.mkdir(exist_ok=False)
        with Image.open(r['image']['file']) as source:original=source.convert('RGB')
        factor=min(1,1400/max(original.size));size=tuple(round(v*factor) for v in original.size)
        def save(drawing,name):drawing.resize(size).save(folder/(name+'.png'))
        save(original,'original');drawing=original.copy();draw=ImageDraw.Draw(drawing)
        for g in r['groundTruthWalls']['ledger']:rings(draw,shape(g['sourceGeometry']),'#777777' if g['verified'] else '#e46a00',2)
        for label,color in [('door','#00883d'),('window','#0068e0')]:
            for obj in r['truth'][label] or []:rings(draw,shape(obj['geometry']),color,3)
        save(drawing,'truth')
        for mode in ('production','oracle-C','oracle-D','oracle-parent','soft','hard'):
            drawing=original.copy();draw=ImageDraw.Draw(drawing);output=case['outputs'][mode]
            projections={key:p for _,key,p in projected(output['house'],r['context'])}
            for label,score in output['scores'].items():
                gt={o['id']:o for o in r['truth'][label]}
                for key in score['missedIds']:rings(draw,shape(gt[key]['geometry']),'#00a5c5',3)
                for key in score['falsePositiveIds']:rings(draw,projections[key],'#ef2941',3)
                for match in score['matches']:rings(draw,projections[match['prediction']],'#168140',3)
            save(drawing,mode)
        drawing=original.copy();draw=ImageDraw.Draw(drawing)
        for p in r['calibrated']:rings(draw,proposal_geometry(p),'#168140' if p['label']=='door' else '#0068e0',3)
        save(drawing,'calibrated')
        drawing=original.copy();draw=ImageDraw.Draw(drawing)
        for loss in losses:
            if loss['sourceId']!=r['sourceId']:continue
            p=next(p for p in r['raw'] if p['id']==loss['predictionId']);rings(draw,proposal_geometry(p),'#ef2941',3)
            if loss['bestSourceOpeningId']:
                gt=next(g for g in r['truth'][loss['class']] if g['id']==loss['bestSourceOpeningId']);rings(draw,shape(gt['geometry']),'#00a5c5',2)
        save(drawing,'rejected-true')
        dump(folder/'inspection.json',{'sourceId':r['sourceId'],'groundTruthWallCoverage':r['groundTruthWalls'],'sourceParentMap':r['sourceParentMap'],**case})
        rows.append({'id':r['sourceId'],'sourceId':r['sourceId'],'style':r['style'],'cohort':r['split'],'path':folder.name,
            'house':case['outputs']['production']['house'],'houses':{mode:o['house'] for mode,o in case['outputs'].items()},'confusion':[[0]],
            'categories':{'officialStyle':r['style'],'cohort':r['split']},'scores':{mode:o['scores'] for mode,o in case['outputs'].items()},
            'geometryValidation':{mode:o['quality']['quality'] for mode,o in case['outputs'].items()},
            'rejections':[{k:v for k,v in loss.items() if k!='sourceGeometry'} for loss in losses if loss['sourceId']==r['sourceId']],
            'note':'Original pixels unchanged. Green matched projected openings, cyan missed source apertures, red unmatched projected openings. Source-parent is a diagnostic oracle; wall/roof height and physical scale are not verified.'})
    data={'models':[{'runId':'Stage5G frozen diagnostics, no deployment','selected':False,'sha256':result['frozenConfigurationSha256'],'examples':rows,'syntheticDiagnostics':[]}],
        'protocolHash':result['protocolSha256'],'researchOnly':True,'selectedModelUnchanged':True,'failures':[]}
    write_viewer(directory,data);page=directory/'index.html';html=page.read_text(encoding='utf-8')
    controls='<label>Cohort <select id="cohort"><option value="">All drawings</option><option>legacy</option><option>independent</option></select></label><label>Style <select id="style"><option value="">All styles</option>'+''.join('<option>'+s+'</option>' for s in sorted({r['style'] for r in rows}))+'</select></label>'
    modes=list(rows[0]['houses']);controls+='<label>Diagnostic 3D <select id="strategy">'+''.join('<option'+(' selected' if m=='oracle-parent' else '')+'>'+m+'</option>' for m in modes)+'</select></label>'
    html=html.replace('<label>Checkpoint',controls+'<label>Checkpoint').replace('rows=[...m.examples];',"rows=m.examples.filter(r=>(!$('cohort').value||r.cohort===$('cohort').value)&&(!$('style').value||r.style===$('style').value));")
    panels=[('Original source drawing','original.png'),('Source walls: verified gray / unsupported orange; doors green, windows blue','truth.png'),('Production: projected aperture matches and misses','production.png'),('Frozen confidence-calibrated detector proposals','calibrated.png'),('C: exact source openings + predicted walls, hard placement','oracle-C.png'),('D: source openings + verified walls, hard placement','oracle-D.png'),('Source-parent association oracle, relaxed policy','oracle-parent.png'),('Frozen soft strategy: actual 3D aperture differences','soft.png'),('True detections lost by Stage5F geometry: red proposals, cyan source','rejected-true.png')]
    old="['Original rendered drawing','input.png'],['Source ground truth','truth.png'],['Prediction and extracted objects','prediction.png'],['Pixel recognition differences','difference.png']"
    html=html.replace(old,','.join(repr(list(p)) for p in panels)).replace("['input.png','ground-truth.json','prediction.json','inspection.json']","['original.png','inspection.json']")
    html=html.replace('const {house:h,confusion,categories,path,...details}=r;','const {house:h,houses,confusion,categories,path,...details}=r;')
    html=html.replace('let rows=[],house=null,angle=','let rows=[],house=null,peerHouse=null,angle=').replace('house=h;draw();',"house=h;peerHouse=r.houses[$('strategy').value];draw();")
    html=html.replace('w.height||house.wallHeight||2.7','w.height||house.defaults?.wallHeight||2.7')
    begin=html.index('function draw(){');end=html.index('let drag=null;',begin)
    block=html[begin:end].replace("function draw(){const c=$('three')","function render(canvasId,shown){const c=$(canvasId)")
    block=re.sub(r'\bhouse\b','shown',block)
    html=html[:begin]+block+"function draw(){render('three',house);render('peer-three',peerHouse)}\n"+html[end:]
    html=html.replace('<div class="grid"><figure><figcaption>Errors, matches, confidence and geometry diagnostics</figcaption>',
        '<figure><figcaption>Selected diagnostic HouseModel (oracle inputs are unavailable in production)</figcaption><canvas id="peer-three" width="1000" height="550"></canvas></figure><div class="grid"><figure><figcaption>Errors, matches and geometry diagnostics</figcaption>')
    html=html.replace('Largest pixel error first','Most soft reconstruction errors first')
    html=html.replace("function accuracy(r){let n=0,t=0;r.confusion.forEach((row,i)=>row.forEach((v,j)=>{n+=v;if(i===j)t+=v}));return n?t/n:1}","function accuracy(r){return -Object.values(r.scores.soft).reduce((n,s)=>n+s.falsePositiveIds.length+s.missedIds.length,0)}")
    html=html.replace('Correct foreground','Matched projected opening').replace('Missed / background prediction','Missed source opening').replace('Extra foreground','Unmatched projected opening').replace(' <span class="wrong">Incorrect class</span>','')
    html=html.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.','CubiCasa5K / Kalervo et al.; CC BY-NC-SA 4.0 archive / CC BY-NC 4.0 repository. Noncommercial research only.').replace('Not original scans or Guyanese drawings.','No permissioned Guyanese/Caribbean cohort.').replace('pixel colors show segmentation differences.','colors show source-polygon aperture agreement, not whole-house accuracy.').replace('Softmax confidence is uncalibrated.','Detector scores and soft evidence scores are not calibrated architectural probabilities.')
    html=html.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics','held-out original drawings; frozen validation-selected settings')
    html=html.replace("$('model').onchange=populate;","$('strategy').onchange=show;$('style').onchange=populate;$('cohort').onchange=populate;$('model').onchange=populate;")
    html=html.replace('model SHA256','frozen configuration SHA256')
    page.write_text(html,encoding='utf-8');dump(directory/'viewer-data.json',data);print('Stage5G nine-panel offline inspector built',flush=True)
