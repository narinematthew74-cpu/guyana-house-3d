"""Original synthetic coverage-isolation plans, rendered only into a requested directory."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from html import escape
import numpy as np
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[2]
TRUTH=ROOT/'ai/tests/fixtures/coverage-isolation/independent-plan-truth.json'

def plans():
    return json.loads(TRUTH.read_text())['plans']

def svg(spec):
    w,h=spec['width'],spec['height']
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',f'<title>{escape(spec["id"])} — original synthetic regression plan</title>','<rect width="100%" height="100%" fill="white"/>']
    for r in spec['rooms']:
        rings=[r['polygon'],*r.get('holes',[])]
        d=' '.join('M '+' L '.join(f'{x} {y}' for x,y in ring)+' Z' for ring in rings)
        parts.append(f'<path d="{d}" fill="#fef3c7" fill-rule="evenodd" stroke="#b45309" stroke-width="1"/>')
    for kind,color in [('walls','#0f172a'),('doors','#059669'),('windows','#2563eb')]:
        for x,y,X,Y in spec[kind]:parts.append(f'<rect x="{x}" y="{y}" width="{X-x}" height="{Y-y}" fill="{color}"/>')
    parts.append('</svg>');return '\n'.join(parts)+'\n'

def arrays(spec):
    # Authored label masks are oracle inputs, not outputs of a simulated neural network.
    size=(spec['width'],spec['height']);mask=Image.new('L',size,0);d=ImageDraw.Draw(mask)
    for room in spec['rooms']:
        d.polygon([tuple(p) for p in room['polygon']],fill=4)
        for hole in room.get('holes',[]):d.polygon([tuple(p) for p in hole],fill=0)
    for kind,label in [('walls',1),('doors',2),('windows',3)]:
        for x,y,X,Y in spec[kind]:d.rectangle([x,y,X-1,Y-1],fill=label)
    labels=np.asarray(mask).copy();gray=np.full(labels.shape,255,np.uint8)
    gray[labels==1]=20;gray[labels==2]=80;gray[labels==3]=130
    return gray,labels

def annotation(spec):
    objects=[]
    for i,(x,y,X,Y) in enumerate(spec['walls']):
        objects.append({'id':f'wall-{i}','label':'wall','geometry':{'type':'polygon','points':[[x,y],[X,y],[X,Y],[x,Y]]},'attributes':{'wallType':'exterior'}})
    for room in spec['rooms']:
        # SheetAnnotation has no polygon-hole field: eligibility for this special
        # courtyard shape is reported separately; never pretend it is filled truth.
        objects.append({'id':room['id'],'label':'room','geometry':{'type':'polygon','points':room['polygon']},'attributes':{'name':room['id'],'independentHoleReference':room.get('holes',[])}})
    for kind,label in [('doors','door'),('windows','window')]:
        for i,(x,y,X,Y) in enumerate(spec[kind]):objects.append({'id':f'{label}-{i}','label':label,'geometry':{'type':'box','points':[[x,y],[X,Y]]},'attributes':{}})
    return {'schema':'ghx.annotation/1','houseId':spec['id'],'documentId':spec['id']+'-L0','level':'L0','image':{'file':spec['id']+'.png','width':spec['width'],'height':spec['height']},'taxonomyVersion':'1.0.0','producedBy':{'kind':'human','name':'independent synthetic author'},'metresPerPixel':spec['metresPerPixel'],'objects':objects}

def emit(destination):
    destination=Path(destination);destination.mkdir(parents=True,exist_ok=True)
    output=[]
    for spec in plans():
        gray,mask=arrays(spec);stem=spec['id']
        image=destination/(stem+'.png');Image.fromarray(gray).save(image)
        Image.fromarray(mask).save(destination/(stem+'.oracle.png'))
        ann=destination/(stem+'.annotation.json');ann.write_text(json.dumps(annotation(spec),indent=2)+'\n')
        (destination/(stem+'.svg')).write_text(svg(spec))
        output.append({'id':stem,'source':str(image),'sha256':hashlib.sha256(image.read_bytes()).hexdigest(),'annotation':str(ann)})
    cases=[]
    for spec in plans():
        stem=spec['id']
        def asset(suffix):
            file=destination/(stem+suffix)
            return {'path':file.name,'sha256':hashlib.sha256(file.read_bytes()).hexdigest()}
        known=spec['metresPerPixel'] is not None
        cases.append({'caseId':stem,'familyId':'independent-'+stem,'sourceGroup':'independent-synthetic-author/'+stem,'split':'development','kind':'synthetic-regression','source':asset('.png'),'annotation':asset('.annotation.json'),'oracle':asset('.oracle.png'),'cache':None,'permissions':{'evaluation':'granted','annotation':'granted','training':'denied','redistribution':'granted'},'labelEligibility':{'room':'unknown' if any(r.get('holes') for r in spec['rooms']) else 'complete','wall':'complete','door':'complete','window':'complete'},'scale':{'metresPerPixel':spec['metresPerPixel'],'basis':'confirmed' if known else 'unknown','evidence':'Independent synthetic authored dimensions in prepared-sheet pixels' if known else None,'coordinateFrame':'prepared-sheet-pixels'},'sheetId':stem+'-L0','floorId':'ground','viewId':'L0','tags':['synthetic-regression-only','oracle-not-neural',*(['room-holes-unrepresentable-reference'] if any(r.get('holes') for r in spec['rooms']) else [])],'priorExposure':'development'})
    manifest={'schema':'ghai.coverage-isolation-cohort/1','cohortId':'independent-original-synthetic-controls','researchOnly':True,'trainingAllowed':False,'cases':cases}
    (destination/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (destination/'empty-manifest.json').write_text(json.dumps({**manifest,'cohortId':'independent-empty-intake','cases':[]},indent=2)+'\n')
    protocol=ROOT/'ai/experiments/coverage-isolation-v1/protocol.json'
    if protocol.exists():(destination/'protocol.json').write_bytes(protocol.read_bytes())
    (destination/'scope.txt').write_text('Original synthetic regression controls only. Three source cases, zero genuine plans. No training or neural accuracy claim. The courtyard room reference is unavailable because SheetAnnotation cannot represent holes. Unknown-scale/no-wall conversion failure must remain in the report.\n')
    return output

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);args=p.parse_args();print(json.dumps(emit(args.out),indent=2))
