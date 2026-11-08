"""Source-frame geometry checks; no training or inference fixtures."""
import copy
import numpy as np
import pytest
from ghai.realworld.stage6c import align_house,similarity_scale

def house():return {'defaults':{'wallThickness':.4,'wallHeight':2.7},'walls':[{'id':'w','start':[2,4],'end':[10,4],'thickness':.4}],
    'openings':[{'id':'o','wallId':'w','offset':4,'width':2,'height':2,'type':'door','swing':1}], 'rooms':[{'id':'r','polygon':[[2,4],[10,4],[10,8],[2,8]]}]}

@pytest.mark.parametrize('angle',[0,.3,1.57])
def test_similarity_alignment_preserves_corresponding_opening_and_room_geometry(angle):
    h=house();before=copy.deepcopy(h);c,s=np.cos(angle),np.sin(angle);m=np.array([[2*c,-2*s,5],[2*s,2*c,9],[0,0,1]])
    r=align_house(h,m,np.array([1,2]),.1,.1);assert h==before
    assert np.isclose(np.linalg.norm(np.array(r['walls'][0]['end'])-r['walls'][0]['start']),4)
    assert r['openings'][0]['width']==pytest.approx(1,abs=1e-12) and r['openings'][0]['offset']==pytest.approx(2,abs=1e-12) and r['openings'][0]['height']==2
    assert r['openings'][0]['swing']==1 and r['defaults']['wallHeight']==2.7
    assert np.allclose(r['rooms'][0]['polygon'][0],r['walls'][0]['start'])
    a=np.array(r['walls'][0]['start']);b=np.array(r['walls'][0]['end']);centre=a+(b-a)/2
    native=np.linalg.inv(m)@np.array([(6+1)/.1,(4+2)/.1,1]);assert np.allclose(centre,native[:2]*.1)

@pytest.mark.parametrize('m',[[[1,0,0],[0,1,0],[.01,0,1]],[[1,0,0],[0,2,0],[0,0,1]],[[-1,0,0],[0,1,0],[0,0,1]],[[0,0,0],[0,0,0],[0,0,1]]])
def test_ambiguous_or_degenerate_transforms_are_rejected(m):
    with pytest.raises(ValueError):similarity_scale(m)

def test_same_source_frame_and_scale_are_identity():
    h=house();assert align_house(h,np.eye(3),np.zeros(2),.02,.02)==h

def test_nonpositive_scale_rejected():
    with pytest.raises(ValueError):align_house(house(),np.eye(3),np.zeros(2),0,.1)
