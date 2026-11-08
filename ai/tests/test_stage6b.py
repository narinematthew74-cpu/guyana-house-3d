"""No fitting: evidence-preserving refinement and full-source blending contracts."""
import copy,json
from pathlib import Path
import numpy as np
import pytest
from shapely.geometry import box
from ghai.realworld.stage6b_continuity import refine,support,openings_preserved
from ghai.realworld.stage6b_blend import blend
from ghai.realworld.stage6a_coverage import infer_coverage

P=json.loads((Path(__file__).parents[1]/'experiments/stage6b/protocol-v1.json').read_text())
PROFILE=P['continuityCandidates'][2];POLICY=P['continuityPolicy']
CTX={'matrix':np.eye(3).tolist(),'origin':[0,0],'mpp':.1}
def fixture():
    h={'schemaVersion':1,'defaults':{'wallHeight':3,'wallThickness':.2},'roof':{'pitchDeg':25,'overhang':.3},
       'walls':[{'id':i,'start':a,'end':b,'thickness':.2,'exterior':True} for i,a,b in [('a',[1.,2.],[4.,2.]),('b',[4.1,2.],[8.,2.])]],'openings':[],'rooms':[]}
    gray=np.zeros((100,100),np.uint8);probs=np.zeros((100,100,5),np.float32);probs[...,1]=1
    return h,gray,probs
def run(h,g,p,**kw):return refine(h,CTX,g,p,[],PROFILE,POLICY,automatic_ids=[w['id'] for w in h['walls']],**kw)

def test_supported_gap_reversible_deterministic_and_idempotent():
    h,g,p=fixture();before=copy.deepcopy(h);a=run(h,g,p);b=run(h,g,p)
    assert a==b and h==before and a['changed'] and len(a['house']['walls'])==1
    assert run(a['house'],g,p)['house']==a['house']
    assert any(e.get('status')=='applied' for e in a['ledger'])

@pytest.mark.parametrize('failure',['white','low-wall','opening','offset-parallel','thickness','manual'])
def test_unsupported_or_protected_gap_is_not_closed(failure):
    h,g,p=fixture()
    if failure=='white':g[:]=255
    if failure=='low-wall':p[:]=[1,0,0,0,0]
    if failure=='opening':p[:]=[0,.7,.3,0,0]
    if failure=='offset-parallel':h['walls'][1]['start'][1]+=.01;h['walls'][1]['end'][1]+=.01
    if failure=='thickness':h['walls'][1]['thickness']=.3
    r=refine(h,CTX,g,p,[],PROFILE,POLICY) if failure=='manual' else run(h,g,p)
    assert r['house']==h

def test_reviewable_aperture_prevents_gap_closing():
    h,g,p=fixture()
    r=support([4,2],[4.1,2],.2,CTX,g,p,[box(39,18,42,22)],PROFILE,POLICY)
    assert not r['passed'] and 'opening' in r['reason']

def test_existing_opening_properties_position_and_rooms_preserved():
    h,g,p=fixture();h['openings']=[{'id':'o','wallId':'b','offset':2.,'width':.8,'height':2.,'type':'door','swing':1}]
    h['rooms']=[{'id':'r','name':'room','polygon':[[1,3],[3,3],[3,5],[1,5]]}]
    r=run(h,g,p);assert r['changed'] and openings_preserved(h,r['house']) and r['house']['rooms']==h['rooms']

def test_endpoint_extends_only_to_existing_junction():
    h,g,p=fixture();h['walls'][1].update(start=[4.1,1],end=[4.1,3]);r=run(h,g,p)
    assert r['changed'] and r['house']['walls'][0]['end']==[4.1,2.]

def test_invalid_geometry_rolls_back_with_identity_ids():
    h,g,p=fixture();h['roof']['pitchDeg']=0;r=run(h,g,p)
    assert r['house']==h and r['wallIdMap']=={'a':['a'],'b':['b']} and r['ledger'][-1]['status']=='rolled-back'

def test_fallback_does_not_consult_evaluation_scores_or_identity():
    from ghai.realworld.stage6b_selection import choose
    h,_,_=fixture();a={'house':h,'sourceId':'a','reconstructionMetrics':{'wallOccupancyIoU':1.}}
    b=copy.deepcopy(a);c=copy.deepcopy(a);c['reconstructionMetrics']['wallOccupancyIoU']=0
    before=choose(a,b,c,'guarded-variant-comparison');c['sourceId']='unseen';c['reconstructionMetrics']['wallOccupancyIoU']=1.
    assert choose(a,b,c,'guarded-variant-comparison')==before

@pytest.mark.parametrize('mode',['sine','uniform','centre-owner'])
def test_all_blends_cover_edge_rooms_and_preserve_constant_field(tmp_path,mode):
    small=[]
    def predict(crop):
        v=np.zeros((*crop.shape,5),np.float32);v[...,4]=1;small.append(v);return v
    r=infer_coverage(np.zeros((45,79),np.uint8),predict,{'side':32,'overlap':8},32,{'maximumSourcePixels':10000,'maximumTiles':100})
    np.savez(tmp_path/'tiles.npz',**{f'tile{i}':v for i,v in enumerate(small)})
    p,d=blend(tmp_path/'tiles.npz',r,mode)
    assert d['coveredPixels']==45*79 and np.all(p[...,4]==1) and d['modelCalls']==0
    if mode=='sine':assert np.array_equal(p,r['probabilities'])
