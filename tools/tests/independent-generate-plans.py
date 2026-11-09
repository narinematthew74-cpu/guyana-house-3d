"""Original deterministic regression drawings; no inference/training data."""
import copy
import json
from pathlib import Path
from html import escape
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'frontend/src/lib/__tests__/independent-fixtures'
OUT.mkdir(parents=True, exist_ok=True)

def level(prefix):
    walls = [dict(id=f'{prefix}-{name}', start=a, end=b, exterior=True) for name,a,b in [
        ('south',[0,0],[14,0]), ('east',[14,0],[14,9]), ('north',[14,9],[0,9]), ('west',[0,9],[0,0])]]
    walls += [dict(id=f'{prefix}-partition',start=[5,0],end=[5,9],exterior=False)]
    rooms = [dict(id=f'{prefix}-studio',name='Studio',polygon=[[0,0],[5,0],[5,9],[0,9]]),dict(id=f'{prefix}-living',name='Living + veranda',polygon=[[5,0],[14,0],[14,6],[11,6],[11,9],[5,9]])]
    return dict(walls=walls, rooms=rooms, openings=[])
old = dict(schemaVersion=1,id='tamarind-original',name='Synthetic Tamarind / original',units='meters',defaults=dict(wallHeight=3.1,wallThickness=.18),roof=dict(type='gable',pitchDeg=24,overhang=.55,ridgeAxis='x'),**level('g'))
old['openings']=[dict(id='g-entry',wallId='g-south',type='door',offset=2.25,width=.9,height=2.15,swing=-1),dict(id='g-window',wallId='g-north',type='window',offset=5.5,width=1.5,height=1.15,sillHeight=1.05)]
upper=dict(id='upper',name='Upper gallery',elevation=3.2,**level('u'))
upper['openings']=[dict(id='u-entry',wallId='u-south',type='door',offset=2.75,width=1.05,height=2.2),dict(id='u-window',wallId='u-east',type='window',offset=4.25,width=1.5,height=1.1,sillHeight=1.15)]
old['upperFloors']=[upper]
new=copy.deepcopy(old)
new.update(id='tamarind-revision',name='Synthetic Tamarind / revised')
new['openings'][0].update(offset=3.1,width=1.2)
new['rooms'][0]['name']='Revised studio'
new['upperFloors'][0]['rooms'][1]['name']='Revised living + veranda'
intervals=[
 dict(id='nested-mixed', first=dict(type='window',offset=7,width=4,height=1.1,sillHeight=1), second=dict(type='door',offset=7.25,width=.75,height=2.2), valid=False),
 dict(id='partial-mixed',first=dict(type='window',offset=5,width=2.5,height=1.1,sillHeight=1),second=dict(type='door',offset=6.5,width=1.5,height=2.2),valid=False),
 dict(id='touching',first=dict(type='window',offset=5,width=2,height=1.1,sillHeight=1),second=dict(type='door',offset=6.5,width=1,height=2.2),valid=True),
 dict(id='separated',first=dict(type='window',offset=3,width=1.5,height=1.1,sillHeight=1),second=dict(type='door',offset=10.25,width=1.25,height=2.2),valid=True),
 dict(id='zero-width',first=dict(type='window',offset=3,width=1.5,height=1.1,sillHeight=1),second=dict(type='door',offset=10,width=0,height=2.2),valid=False),
 dict(id='negative-height',first=dict(type='window',offset=3,width=1.5,height=-.2,sillHeight=1),second=dict(type='door',offset=10,width=1,height=2.2),valid=False),
 dict(id='negative-width',first=dict(type='window',offset=3,width=-1,height=1.1,sillHeight=1),second=dict(type='door',offset=10,width=1,height=2.2),valid=False),
 dict(id='zero-height',first=dict(type='window',offset=3,width=1.5,height=0,sillHeight=1),second=dict(type='door',offset=10,width=1,height=2.2),valid=False),
]
regions=[
 dict(id='hall-L',kind='legitimate',name='L-shaped hall',polygon=[[40,40],[360,40],[360,120],[200,120],[200,260],[40,260]]),
 dict(id='bedroom',kind='legitimate',name='Bedroom',polygon=[[380,40],[580,40],[580,220],[380,220]]),
 dict(id='cleaner-cubby',kind='legitimate',name='Small cleaner cubby',polygon=[[380,240],[420,240],[420,280],[380,280]]),
 dict(id='veranda',kind='legitimate',name='Open veranda',polygon=[[40,300],[580,300],[580,360],[40,360]]),
 dict(id='ink-noise',kind='noise',name='Ink mark, not a room',polygon=[[610,330],[614,330],[614,334],[610,334]]),
]
data=dict(schema='independent.synthetic-plans/1',scope='Original synthetic regression assets only; not training data or measured real-plan accuracy.',original=old,revised=new,intervalCases=intervals,sourceDrawing=dict(width=660,height=400,regions=regions,scales=[.01,.02,.04],groundTruthSemanticRooms=4,noiseIds=['ink-noise'],notes='Changing supplied scale tests physical-area filtering; unsupported small regions must stay reviewable, not automatically certified as rooms.'))
(OUT/'independent-plans.json').write_text(json.dumps(data,indent=2)+'\n')

W,H=1540,1120
im=Image.new('RGB',(W,H),'#f8fafc'); draw=ImageDraw.Draw(im)
fontPath='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
fonts={n:ImageFont.truetype(fontPath,n) for n in [15,18,22,30]}
svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><rect width="100%" height="100%" fill="#f8fafc"/>']
def line(points,color='#334155',width=3):
    draw.line(points,fill=color,width=width)
    svg.append(f'<polyline points="{" ".join(f"{x},{y}" for x,y in points)}" fill="none" stroke="{color}" stroke-width="{width}"/>')
def text(x,y,s,size=18,color='#0f172a'):
    draw.text((x,y),s,font=fonts[size],fill=color)
    svg.append(f'<text x="{x}" y="{y+size}" font-family="DejaVu Sans, sans-serif" font-size="{size}" fill="{color}">{escape(s)}</text>')
def polygon(points,color):
    draw.polygon(points,fill=color,outline='#64748b',width=2)
    svg.append(f'<polygon points="{" ".join(f"{x},{y}" for x,y in points)}" fill="{color}" stroke="#64748b" stroke-width="2"/>')
text(30,18,'Independent synthetic regression plans',30)
text(30,58,'Ground truth is authored geometry. These drawings do not establish AI recognition accuracy.',18)
for x,house,title in [(40,old,'Original ground floor'),(800,new,'Revised ground floor')]:
    text(x,100,title,22)
    scale=43; oy=150
    for i,r in enumerate(house['rooms']):
        pts=[(x+a*scale,oy+b*scale) for a,b in r['polygon']]
        polygon(pts,['#dbeafe','#dcfce7'][i]);text(x+15+i*240,oy+120,r['name'],18)
    for w in house['walls']:line([(x+a*scale,oy+b*scale) for a,b in [w['start'],w['end']]],width=5)
    for o in house['openings']:
        w=next(w for w in house['walls'] if w['id']==o['wallId']); dx=w['end'][0]-w['start'][0];dy=w['end'][1]-w['start'][1];L=(dx*dx+dy*dy)**.5
        pts=[(x+(w['start'][0]+dx*t/L)*scale,oy+(w['start'][1]+dy*t/L)*scale) for t in [o['offset']-o['width']/2,o['offset']+o['width']/2]]
        line(pts,'#059669' if o['type']=='door' else '#2563eb',10)
    text(x,548,'14 m × 9 m footprint; source JSON includes an upper floor.',15)
text(40,595,'Upper-floor interval cases on a 14 m wall',22)
for i,c in enumerate(intervals):
    x=45+(i%2)*760;y=645+(i//2)*60
    text(x,y-10,c['id']+(' · valid' if c['valid'] else ' · reject'),15)
    base=x+215
    line([(base,y+20),(base+460,y+20)],'#94a3b8',2)
    for j,k in enumerate(['first','second']):
        o=c[k];a=o['offset']-o['width']/2;b=o['offset']+o['width']/2
        line([(base+a/14*460,y+16+j*9),(base+b/14*460,y+16+j*9)],'#2563eb' if o['type']=='window' else '#059669',7)
text(40,905,'Independent room candidates at m/px = 0.01, 0.02, 0.04',22)
for i,r in enumerate(regions):
    pts=[(55+x*.43,955+y*.33) for x,y in r['polygon']]
    polygon(pts,'#fecaca' if r['kind']=='noise' else ['#dbeafe','#dcfce7','#fef3c7','#e9d5ff'][i])
text(390,960,'Truth: hall, bedroom, small cleaner cubby, open veranda = 4 spaces.',18)
text(390,994,'The separate red ink mark is noise. Both tiny candidates remain evidence.',18)
text(390,1028,'Scale changes expose the existing 0.5 m² export filter; no recognizer is run.',18)
svg.append('</svg>')
(OUT/'independent-plan-sheet.svg').write_text('\n'.join(svg))
im.save(OUT/'independent-plan-sheet.png')
print(OUT)
# A distinct layer-labelled drawing intended for the actual deterministic importer.
import_svg='''<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -1 16 11" data-plan-units="m">
<title>Independent Tamarind three-room T-plan</title>
<g id="walls" fill="none" stroke="#172554" stroke-width="0.2">
<rect x="0.1" y="0.1" width="13.8" height="8.8"/>
<line x1="5" y1="0.1" x2="5" y2="8.9"/>
<line x1="5" y1="4.8" x2="13.9" y2="4.8"/>
</g>
<g id="text" fill="#172554" font-size="0.4">
<text x="1.3" y="4.5">STUDIO</text><text x="8" y="2.5">KITCHEN</text><text x="8" y="7">BEDROOM</text>
</g></svg>'''
(OUT/'independent-import-plan.svg').write_text(import_svg)
data['deterministicSvgTruth']=dict(file='independent-import-plan.svg',exteriorBounds=[0,0,14,9],rooms=['STUDIO','KITCHEN','BEDROOM'],scaleMetresPerUnit=1)
(OUT/'independent-plans.json').write_text(json.dumps(data,indent=2)+'\n')
# Refresh the cross-language contract with actual instrumentation over authored labels.
import sys
sys.path[:0]=[str(ROOT/'ai'),str(ROOT/'ai/tests')]
from test_independent_plans import independent_trace_payload
(OUT/'independent-recognition-trace.json').write_text(json.dumps(independent_trace_payload(),indent=2)+'\n')
