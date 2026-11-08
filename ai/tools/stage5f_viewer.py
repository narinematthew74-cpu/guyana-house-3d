"""Offline A/B/C/D inspection, object errors and actual baseline/hybrid geometry."""
from pathlib import Path
import copy,re,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw
from shapely.geometry import shape
from ghai.realworld.stage5f import ROOT,WORK,read,dump,sha
from ghai.realworld.stage5e_metrics import prediction_shape
from ghai.realworld.stage5d_viewer import rings
from ghai.benchmark.viewer import write_viewer

if __name__=='__main__':
    directory=WORK/'evaluation-v1';report=read(directory/'results.json');rows=[]
    assert sha(WORK/'frozen-calibration.json')==report['frozenConfigurationSha256']
    for case in report['rows']:
        folder=directory/case['path']
        with Image.open(case['image']['file']) as image:original=image.convert('RGB')
        factor=min(1.,1400/max(original.size));size=(round(original.width*factor),round(original.height*factor))
        original.resize(size).save(folder/'original.png');truth=original.copy();draw=ImageDraw.Draw(truth)
        for label,color in [('door','#00883d'),('window','#0068e0')]:
            for obj in case['truth'][label] or []:rings(draw,shape(obj['geometry']),color,3)
        truth.resize(size).save(folder/'truth.png')
        for mode in ('A','B','C','D'):
            drawing=original.copy();draw=ImageDraw.Draw(drawing)
            for pred in case['predictions'][mode]:rings(draw,prediction_shape(pred),'#00883d' if pred['label']=='door' else '#0068e0',3)
            drawing.resize(size).save(folder/(mode+'.png'))
        drawing=original.copy();draw=ImageDraw.Draw(drawing)
        scored=report['cohorts'][case['cohort']]['D']['detection']['legacy']['cases'][case['sourceId']]
        for label,score in scored.items():
            gt={o['id']:o for o in case['truth'][label]};pred={p['id']:p for p in case['predictions']['D'] if p['label']==label}
            for key in score['missedIds']:rings(draw,shape(gt[key]['geometry']),'#00abc7',3)
            for key in score['falsePositiveIds']:rings(draw,prediction_shape(pred[key]),'#ef2941',3)
            for match in score['matches']:rings(draw,prediction_shape(pred[match['prediction']]),'#168140',3)
        drawing.resize(size).save(folder/'difference.png')
        rows.append({'id':case['id'],'sourceId':case['sourceId'],'style':case['style'],'cohort':case['cohort'],'path':case['path'],
            'house':case['houses']['A'],'experimentalHouse':case['houses']['D'],'confusion':[[0]],
            'quality':case['quality'],'fusionLedger':case['fusionLedgers']['D'],'filterLedger':case['filterLedger'],
            'nativeScores':{mode:report['cohorts'][case['cohort']][mode]['detection']['legacy']['cases'][case['sourceId']] for mode in ('A','B','C','D')},
            'categories':{'officialStyle':case['style'],'cohort':case['cohort']},
            'note':'D detection includes accepted proposals. Preserved original 3D openings are scored separately; scores and geometry heuristics are not calibrated probabilities.'})
    models=[{'runId':'Stage5F fixed A/B/C/D research comparison','selected':False,'sha256':report['modelSha256'],'examples':rows,'syntheticDiagnostics':[]}]
    data={'models':models,'protocolHash':report['frozenConfigurationSha256'],'researchOnly':True,'failures':[]}
    write_viewer(directory,data);page=directory/'index.html';html=page.read_text(encoding='utf-8')
    controls='<label>Cohort <select id="cohort"><option value="">All drawings</option><option>legacy</option><option>independent</option></select></label><label>Style <select id="style"><option value="">All styles</option>'+''.join('<option>'+s+'</option>' for s in sorted({r['style'] for r in rows}))+'</select></label>'
    html=html.replace('<label>Checkpoint',controls+'<label>Checkpoint')
    html=html.replace('rows=[...m.examples];',"rows=m.examples.filter(r=>(!$('cohort').value||r.cohort===$('cohort').value)&&(!$('style').value||r.style===$('style').value));")
    html=html.replace('if(!r)return;',"if(!r){$('panels').replaceChildren();$('details').textContent='No examples';house=null;peerHouse=null;draw();return;}")
    html=html.replace("['Original rendered drawing','input.png'],['Source ground truth','truth.png'],['Prediction and extracted objects','prediction.png'],['Pixel recognition differences','difference.png']",
        "['Original drawing (display resize)','original.png'],['Source apertures: doors green, windows blue','truth.png'],['A: production recognition','A.png'],['B: YOLOX threshold 0.1','B.png'],['C: calibrated YOLOX','C.png'],['D: calibrated plus geometry accepted proposals','D.png'],['D agreement: green TP, cyan FN, red unmatched','difference.png']")
    html=html.replace("['input.png','ground-truth.json','prediction.json','inspection.json']","['original.png','inspection.json']")
    html=html.replace('let rows=[],house=null,angle=','let rows=[],house=null,peerHouse=null,angle=').replace('house=h;draw();','house=h;peerHouse=r.experimentalHouse;draw();')
    html=html.replace('w.height||house.wallHeight||2.7','w.height||house.defaults?.wallHeight||2.7')
    begin=html.index('function draw(){');end=html.index('let drag=null;',begin)
    block=html[begin:end].replace("function draw(){const c=$('three')","function render(canvasId,shown){const c=$(canvasId)")
    block=re.sub(r'\bhouse\b','shown',block)
    html=html[:begin]+block+"function draw(){render('three',house);render('peer-three',peerHouse)}\n"+html[end:]
    html=html.replace('<div class="grid"><figure><figcaption>Errors, matches, confidence and geometry diagnostics</figcaption>',
        '<figure><figcaption>D: isolated geometry-aware hybrid HouseModel</figcaption><canvas id="peer-three" width="1000" height="550"></canvas></figure><div class="grid"><figure><figcaption>Errors, matches and geometry diagnostics</figcaption>')
    html=html.replace('Generated 3D wall and opening inspection','A: production reference HouseModel (illustrative scale)')
    html=html.replace('Largest pixel error first','Most D misses and unmatched objects first')
    html=html.replace("function accuracy(r){let n=0,t=0;r.confusion.forEach((row,i)=>row.forEach((v,j)=>{n+=v;if(i===j)t+=v}));return n?t/n:1}",
        "function accuracy(r){return -Object.values(r.nativeScores.D).reduce((n,s)=>n+s.falsePositiveIds.length+s.missedIds.length,0)}")
    html=html.replace('Correct foreground','Matched annotation (TP)').replace('Missed / background prediction','Missed annotation (FN)').replace('Extra foreground','Unmatched prediction (FP)').replace(' <span class="wrong">Incorrect class</span>','')
    html=html.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.',
        'CubiCasa5K / Kalervo et al.; CC BY-NC-SA 4.0 archive / CC BY-NC 4.0 repository. Noncommercial research only.')
    html=html.replace('Not original scans or Guyanese drawings.','No independently permissioned Guyanese/Caribbean cohort.').replace('pixel colors show segmentation differences.','difference overlays show aperture-object matches.').replace('Softmax confidence is uncalibrated.','Detector scores and geometry heuristics are not calibrated architectural probabilities.')
    html=html.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics','held-out original drawings; configuration frozen before final evaluation')
    html=html.replace("$('model').onchange=populate;","$('style').onchange=populate;$('cohort').onchange=populate;$('model').onchange=populate;")
    page.write_text(html,encoding='utf-8');dump(directory/'viewer-data.json',data);print('Stage5F offline seven-panel inspector built')
