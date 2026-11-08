"""Controlled geometry defects with explicit owned truth; separate from recognition accuracy."""
from pathlib import Path
import argparse
import copy
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def run(output):
    import numpy as np
    from PIL import Image,ImageDraw
    from ghai.architecture.reasoning import propose, preview, diagnostics
    from ghai.preparation.reconstruction import quality
    if output.exists():
        raise FileExistsError('New contract output required')
    output.mkdir(parents=True)
    corners=[[0,0],[4,0],[4,3],[0,3]]
    truth={'schemaVersion':1,'defaults':{'wallHeight':3.,'wallThickness':.2},
           'walls':[{'id':str(i),'start':p,'end':corners[(i+1)%4],'thickness':.2,'exterior':True} for i,p in enumerate(corners)],
           'openings':[],'rooms':[{'id':'room','polygon':corners}], 'roof':{'pitchDeg':25,'overhang':.3}}
    image=Image.new('L',(460,360),'white');draw=ImageDraw.Draw(image)
    for wall in truth['walls']:
        draw.line([tuple(int(v*100+20) for v in p) for p in (wall['start'],wall['end'])],fill='black',width=8)
    image.save(output/'original-owned-fixture.png')
    evidence={'gray':np.array(image),'metresPerPixel':.01,'originM':[.2,.2]}
    cases=[]
    for kind in ('supported-endpoint-gap','unsupported-gap','orphan-opening','ambiguous-opening'):
        h=copy.deepcopy(truth);anchors={}
        if kind in ('supported-endpoint-gap','unsupported-gap'):
            h['walls'][0]['end']=[3.94,0]
        if kind in ('orphan-opening','ambiguous-opening'):
            h['openings']=[{'id':'d','wallId':'missing','type':'door','offset':2.,'width':.8,'height':2.}]
            anchors={'d':{'centreM':[2,0],'axis':[1,0],'sourceObjectId':'owned-door-annotation'}}
        if kind=='ambiguous-opening':
            h['walls'].append({**h['walls'][0],'id':'ambiguous','start':[0,.01],'end':[4,.01]})
            anchors['d']['centreM']=[2,.005]
        e=evidence if kind!='unsupported-gap' else {**evidence,'gray':np.full(image.size[::-1],255,np.uint8)}
        bundle=propose(h,e,anchors,scale_status='known')
        changed,history=preview(h,bundle,[p['id'] for p in bundle['proposals']],reviewer='automated-contract-not-human-review',timestamp='2026-10-25')
        case={'case':kind,'proposals':len(bundle['proposals']),'original':h,'preview':changed,
              'bundle':bundle,'history':history,'baseline':diagnostics(h),'after':diagnostics(changed)}
        if kind in ('supported-endpoint-gap','unsupported-gap'):
            footprint={'points':corners}
            case['explicitFixtureFootprintIoU']={'before':quality(h,footprint)['footprintIoU'],
                                               'after':quality(changed,footprint)['footprintIoU']}
        cases.append(case)
    assert [r['proposals'] for r in cases]==[1,0,1,0]
    assert cases[0]['explicitFixtureFootprintIoU']=={'before':0.,'after':1.}
    report={'schema':'ghx.stage5a-owned-geometry-contracts/1','passed':True,'cases':cases,
            'recognitionInferenceUsed':False,'realOriginalDrawings':0,
            'interpretation':'Deliberately injected geometry defects and explicit fixture references; not evidence of real-world recognition improvement.'}
    (output/'results.json').write_text(json.dumps(report,indent=2,allow_nan=False));print('Four controlled geometry contracts passed')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);run(p.parse_args().output)
