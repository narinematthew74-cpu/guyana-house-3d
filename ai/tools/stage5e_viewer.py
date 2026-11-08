"""Offline six-panel inspector with separately labelled baseline/experimental 3D."""
from pathlib import Path
import copy,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5e_data import ROOT,WORK,read,dump,protected
from ghai.benchmark.viewer import write_viewer


if __name__=='__main__':
    protected();directory=WORK/'detector-evaluation-v1';results=read(directory/'results.json')
    pin=read(ROOT/'ai/runs/active-model.json');hybrid_path=WORK/'hybrid-evaluation-v1/results.json'
    hybrids={r['sourceId']:r for r in read(hybrid_path)['rows']} if hybrid_path.exists() else {}
    rows=[]
    for original in results['rows']:
        r=copy.deepcopy(original);cohort=results['cohorts'][r['cohort']]
        r.update(house=r['baselineHouse'],experimentalHouse=hybrids.get(r['sourceId'],{}).get('house'),
            categories={'officialStyle':r['style'],'cohort':r['cohort']},confusion=[[0]],kind='real_original_cubicasa',
            nativeScores={m:cohort[m]['legacy']['cases'][r['sourceId']] for m in ('baseline','full','tiled')},
            candidateCutoff=results['cutoffChosenOnValidation'],confidenceNote='Uncalibrated scores; truth has no model score',
            reconstructionNote='Baseline HouseModel shown separately; candidate reconstruction exists only if research fusion was justified.')
        r['hasFalsePositives']=any(s['falsePositiveIds'] for s in r['nativeScores']['tiled'].values())
        r['hasMisses']=any(s['missedIds'] for s in r['nativeScores']['tiled'].values())
        rows.append(r)
    model={'runId':pin['runId']+' + isolated YOLOX-Nano comparison','selected':True,'sha256':pin['sha256'],
           'examples':rows,'syntheticDiagnostics':[]}
    report={'models':[model],'protocolHash':results['modelSha256'],'selectedModelUnchanged':True,
            'researchOnly':True,'failures':[]}
    write_viewer(directory,report);page=directory/'index.html';html=page.read_text(encoding='utf-8')
    styles=sorted({r['style'] for r in rows})
    controls='<label>Style <select id="style"><option value="">All styles</option>'+''.join('<option>'+s+'</option>' for s in styles)+'</select></label><label>Cohort <select id="cohort"><option value="">All test drawings</option><option>legacy</option><option>independent</option></select></label><label>Failure <select id="failure"><option value="">All cases</option><option value="fp">Unmatched detections</option><option value="fn">Missed annotations</option></select></label>'
    html=html.replace('<label>Checkpoint',controls+'<label>Checkpoint')
    html=html.replace('rows=[...m.examples];',"rows=m.examples.filter(r=>(!$('style').value||r.style===$('style').value)&&(!$('cohort').value||r.cohort===$('cohort').value)&&(!$('failure').value||($('failure').value==='fp'?r.hasFalsePositives:r.hasMisses)));")
    html=html.replace('if(!r)return;',"if(!r){$('panels').replaceChildren();$('details').textContent='No cases for these filters';house=null;peerHouse=null;draw();return;}")
    html=html.replace("['Original rendered drawing','input.png'],['Source ground truth','truth.png'],['Prediction and extracted objects','prediction.png'],['Pixel recognition differences','difference.png']",
        "['Original RGB drawing (display resize)','original.png'],['Source aperture annotations: doors green, windows blue','truth.png'],['Production U-Net recognition','baseline.png'],['Fixed candidate: whole-frame inference','full.png'],['Same candidate: native overlapping tiles','tiled.png'],['Tiled object matches: green TP, cyan FN, red FP','difference.png']")
    html=html.replace("['input.png','ground-truth.json','prediction.json','inspection.json']","['original.png','inspection.json']")
    html=html.replace('let rows=[],house=null,angle=', 'let rows=[],house=null,peerHouse=null,angle=')
    html=html.replace('house=h;draw();','house=h;peerHouse=r.experimentalHouse;draw();')
    html=html.replace('w.height||house.wallHeight||2.7','w.height||house.defaults?.wallHeight||2.7')
    begin=html.index('function draw(){');end=html.index('let drag=null;',begin)
    block=html[begin:end].replace("function draw(){const c=$('three')","function render(canvasId,shown){const c=$(canvasId)")
    import re
    block=re.sub(r'\bhouse\b','shown',block)
    html=html[:begin]+block+"function draw(){render('three',house);render('peer-three',peerHouse);if(!peerHouse){const c=$('peer-three'),ctx=c.getContext('2d');ctx.fillStyle='#243848';ctx.font='18px system-ui';ctx.fillText('No experimental house; see gate and validation details',30,80)}}\n"+html[end:]
    marker='<div class="grid"><figure><figcaption>Errors, matches, confidence and geometry diagnostics</figcaption>'
    html=html.replace(marker,'<figure><figcaption>Experimental hybrid reconstruction, only when justified</figcaption><canvas id="peer-three" width="1000" height="550"></canvas></figure>'+marker)
    html=html.replace('Generated 3D wall and opening inspection','Existing U-Net reference reconstruction (illustrative scale)')
    html=html.replace('Largest pixel error first','Most unmatched objects first')
    html=html.replace("function accuracy(r){let n=0,t=0;r.confusion.forEach((row,i)=>row.forEach((v,j)=>{n+=v;if(i===j)t+=v}));return n?t/n:1}",
        "function accuracy(r){return -Object.values(r.nativeScores.tiled).reduce((n,s)=>n+s.falsePositiveIds.length+s.missedIds.length,0)}")
    html=html.replace('Correct foreground','Matched annotation (TP)').replace('Missed / background prediction','Missed annotation (FN)').replace('Extra foreground','Unmatched prediction (FP)')
    html=html.replace(' <span class="wrong">Incorrect class</span>','')
    html=html.replace('pixel colors show segmentation differences.','difference overlays show aperture-object matches, not segmentation.').replace('Softmax confidence is uncalibrated.','Detector and production scores are uncalibrated.')
    html=html.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.',
        'CubiCasa5K / Kalervo et al. / CC BY-NC-SA 4.0. Noncommercial research only. Source annotations are aperture polygons; unsupported/missing classes are withheld.')
    html=html.replace('Not original scans or Guyanese drawings.','No independent Guyanese/Caribbean drawing cohort. Candidate scores are not calibrated probabilities; matched and unmatched mean annotation agreement.')
    html=html.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics','original held-out test drawings; candidate SHA256 '+results['modelSha256'])
    html=html.replace("$('model').onchange=populate;","$('style').onchange=populate;$('cohort').onchange=populate;$('failure').onchange=populate;$('model').onchange=populate;")
    page.write_text(html,encoding='utf-8');dump(directory/'viewer-data.json',report)
    protected();print('Offline 76-drawing detector inspector generated')
