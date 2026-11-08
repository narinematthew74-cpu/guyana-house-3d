import copy
import numpy as np
import pytest
from ghai.realworld.stage7a_rooms import discover,project_rooms
from ghai.realworld.stage7a_symbols import taxonomy,map_source

def probs(mask):return np.eye(5,dtype=np.float32)[mask]
def field():
    m=np.zeros((80,100),np.uint8);m[5:75,5:95]=4;return m

def test_room_bridge_separates_only_with_boundary_evidence():
    m=field();m[5:75,49:51]=1;m[37:42,49:51]=2
    r=discover(probs(m));assert len(r['candidates'])==2
    assert all(c['confidence'] is None and c['reviewStatus']=='needs_review' for c in r['candidates'])
    assert len(discover(probs(field()))['candidates'])==1

def test_narrow_structural_gap_and_wide_unknown_transition():
    m=field();m[5:75,49:51]=1;m[39:41,49:51]=4
    assert len(discover(probs(m))['candidates'])==2
    m[30:50,49:51]=4
    assert len(discover(probs(m))['candidates'])==1

def test_edges_and_disconnected_islands_preserved():
    m=np.zeros((90,120),np.uint8);m[:20,:20]=4;m[70:,100:]=4
    r=discover(probs(m));assert len(r['candidates'])==2
    assert all('touches-source-edge' in c['reviewReasons'] for c in r['candidates'])

def test_holes_are_retained_not_silently_filled():
    m=field();m[30:50,30:50]=0;r=discover(probs(m))
    assert r['candidates'][0]['geometry']['holes'] and not r['candidates'][0]['representable']

def test_small_rooms_are_reviewable_and_projection_preserves_structure():
    m=np.zeros((40,40),np.uint8);m[5:10,5:10]=4;r=discover(probs(m))
    assert len(r['candidates'])==1 and r['diagnostics']['legacyAreaEligibleComponents']==0
    h={'rooms':[{'id':'manual','polygon':[[0,0],[1,0],[0,1]]}],'walls':[{'id':'w'}],'openings':[{'id':'o'}],'settings':{'scale':.01}}
    before=copy.deepcopy(h)
    with pytest.raises(ValueError):project_rooms(h,{'mpp':.01,'origin':[0,0]},r)
    a=project_rooms(h,{'mpp':.01,'origin':[0,0]},r,automatic=True)
    assert h==before and a['originalRooms']==before['rooms'] and a['house']['walls']==h['walls'] and a['house']['openings']==h['openings']
    assert a==project_rooms(h,{'mpp':.01,'origin':[0,0]},discover(probs(m)),automatic=True)
    assert a['house']['rooms'][0]['polygon'][0]==[.05,.05]

@pytest.mark.parametrize('p',[np.zeros((0,3,5)),np.zeros((3,3,5)),np.full((3,3,5),np.nan),np.ones((3,3,4))])
def test_invalid_probability_fields_refused(p):
    with pytest.raises(ValueError):discover(p)

def test_taxonomy_unique_and_conservative_mapping():
    cats=taxonomy()['categories'];ids={c['id'] for c in cats}
    assert len(ids)==len(cats) and len(cats)>200
    cases={'Space Bedroom Guest':'room.bedroom','Space Outdoor Veranda Glazed':'open_area.veranda','Door Swing Beside':'opening.door_aperture',
      'Window Regular':'opening.window_aperture','Space OpenToBelow':'structure.void','FixedFurniture PlaceForFireplace':'unknown','ResizeLeftControl':'unknown'}
    for source,target in cases.items():
        m=map_source(source);assert m['target']==target and target in ids and m['sourceLabel']==source and m['trainingAuthorized'] is False

@pytest.mark.parametrize('factor',[1,2,3])
def test_multiple_room_scale_variants(factor):
    m=field();m[5:75,49:51]=1;m[39:41,49:51]=2
    assert len(discover(probs(np.repeat(np.repeat(m,factor,0),factor,1)))['candidates'])==2
