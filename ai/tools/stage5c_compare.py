"""Pair identical evaluation inputs and create offline five-panel/two-3D reports."""
from pathlib import Path
import copy
import json
import os
import re
import shutil
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5c_data import ROOT,WORK,assert_protected,dump
from ghai.realworld.cubicasa import sha
from ghai.benchmark.viewer import write_viewer


def comparison(directory,a,b,cohort):
    if directory.exists():raise FileExistsError('Use a new paired report version')
    left=json.loads((a/'results.json').read_text());right=json.loads((b/'results.json').read_text())
    assert left['protocolHash']==right['protocolHash']
    models=[copy.deepcopy(left['models'][0]),copy.deepcopy(right['models'][0])]
    assert [r['id'] for r in models[0]['examples']]==[r['id'] for r in models[1]['examples']]
    if cohort=='original':
        assert len(models[0]['examples'])==64
        for x,y in zip(models[0]['examples'],models[1]['examples']):
            for key in ('sourceId','sourceImageSha256','referenceSize','originalToPreparedMatrix'):
                assert x[key]==y[key],(x['id'],key)
    directory.mkdir(parents=True)
    for model,source in zip(models,(a,b)):
        for row in model['examples']:
            original=source/row['path'];target=directory/model['runId']/row['id'];target.mkdir(parents=True)
            for name in ('input.png','truth.png','prediction.png','difference.png','ground-truth.json','prediction.json','inspection.json'):
                file=original/name
                if not file.exists():continue
                try:os.link(file,target/name)
                except OSError:shutil.copy2(file,target/name)
            row['path']=target.relative_to(directory).as_posix()
    report={'schema':'ghx.stage5c-paired-evaluation/1','models':models,'protocolHash':left['protocolHash'],
        'selectedModelUnchanged':True,'neuralTrainingPerformedDuringEvaluation':False,'productionChanged':False,
        'researchOnly':True,'cohort':cohort,'failures':left.get('failures',[])+right.get('failures',[])}
    dump(directory/'results.json',report)
    dump(directory/'summary.json',{**report,'models':[{k:v for k,v in m.items() if k!='examples'} for m in models]})
    write_viewer(directory,report);page=directory/'index.html';html=page.read_text(encoding='utf-8')
    html=html.replace('let rows=[],house=null,angle=', 'let rows=[],house=null,peerHouse=null,angle=')
    html=html.replace("const r=rows[+$('example').value],m=data.models[+$('model').value];if(!r)return;",
        "const r=rows[+$('example').value],m=data.models[+$('model').value];if(!r)return;const peerModel=data.models.find(x=>x.runId!==m.runId),peer=peerModel.examples.find(x=>x.id===r.id);")
    html=html.replace("['Prediction and extracted objects','prediction.png'],['Pixel recognition differences','difference.png']",
        "[m.selected?'Production baseline predictions':'Research candidate predictions','prediction.png'],[peerModel.selected?'Production baseline predictions':'Research candidate predictions',peer.path+'/prediction.png',true],['Current checkpoint differences','difference.png']")
    html=html.replace('forEach(([label,file])=>','forEach(([label,file,full])=>')
    html=html.replace("img.src=r.path+'/'+file;","img.src=full?file:r.path+'/'+file;")
    html=html.replace('house=h;draw();','house=h;peerHouse=peer.house;draw();')
    html=html.replace('w.height||house.wallHeight||2.7','w.height||house.defaults?.wallHeight||2.7')
    begin=html.index('function draw(){');end=html.index('let drag=null;',begin)
    block=html[begin:end].replace("function draw(){const c=$('three')","function render(canvasId,shown){const c=$(canvasId)")
    block=re.sub(r'\bhouse\b','shown',block)
    html=html[:begin]+block+"function draw(){render('three',house);render('peer-three',peerHouse)}\n"+html[end:]
    marker='<div class="grid"><figure><figcaption>Errors, matches, confidence and geometry diagnostics</figcaption>'
    html=html.replace(marker,'<figure><figcaption>Other checkpoint 3D geometry (orbit synchronized above)</figcaption><canvas id="peer-three" width="1000" height="550"></canvas></figure>'+marker)
    html=html.replace('repeat(auto-fit,minmax(350px,1fr))','repeat(2,minmax(0,1fr))')
    html=html.replace('Original rendered drawing','Original drawing (display raster)')
    html=html.replace('rendered validation examples + ${m.syntheticDiagnostics.length} synthetic diagnostics',
        'paired diagnostic cases; cohort ${r.kind} / ${JSON.stringify(r.categories)}')
    html=html.replace('Ground truth: ResPlan derived vector geometry, rendered locally; CC BY 4.0, Abouagour et al.',
        'Ground truth: '+('CubiCasa5K / Kalervo et al. 2019 / CC BY-NC-SA 4.0 / INTERNAL NONCOMMERCIAL RESEARCH. Partial/unavailable classes are withheld; inspect unavailableReasons. Generic room includes Outdoor Space.' if cohort=='original' else '64 ResPlan derived-geometry renders (CC BY 4.0) and two project-owned synthetic cases; cohorts scored separately.'))
    html=html.replace('Not original scans or Guyanese drawings.','No permissioned Guyanese/Caribbean accuracy evidence. Physical scale/height/roof can be assumptions; 3D validity does not establish faithful reconstruction.')
    html=html.replace('Softmax confidence is uncalibrated.','Softmax and rule-derived confidence values are uncalibrated; neither is a calibrated architectural probability.')
    page.write_text(html,encoding='utf-8')
    return report


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--cohort',choices=['both','original','retention'],default='both');args=parser.parse_args()
    assert_protected()
    if args.cohort in ('both','original'):
        comparison(WORK/'comparison-real-v1',WORK/'baseline-real-v1',WORK/'candidate-real-v1','original')
    if args.cohort in ('both','retention'):comparison(WORK/'comparison-retention-v1',WORK/'baseline-retention-v1',WORK/'candidate-retention-v1','retention')
    assert_protected();print('Paired real and retention reports written; production unchanged')
