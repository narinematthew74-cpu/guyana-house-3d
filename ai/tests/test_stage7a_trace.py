"""Deterministic room-loss diagnostics, separate from real-drawing evaluation."""
import numpy as np
import pytest
from conftest import human_sheet,obj,NOW
from ghai.normalize import normalize
from ghai.to_house import to_house
from ghai.realworld.stage7a_rooms import trace_annotation,discover

def test_three_room_annotations_can_become_one_due_to_unverified_scale():
    objects=[obj('large','room','polygon',[[10,10],[110,10],[110,110],[10,110]],roomType='unknown'),
        obj('small1','room','polygon',[[120,10],[140,10],[140,30],[120,30]],roomType='unknown'),
        obj('small2','room','polygon',[[150,10],[170,10],[170,30],[150,30]],roomType='unknown'),
        obj('wall','wall','polygon',[[5,5],[180,5],[180,10],[5,10]],wallType='exterior')]
    ann=human_sheet(objects,metresPerPixel=.02);house=to_house(normalize([ann],now=NOW),now=NOW).house
    trace=trace_annotation(ann,house)
    assert trace['extractedRooms']==trace['normalizedRooms']==3 and trace['reconstructedRooms']==1
    assert set(trace['belowReconstructionHalfSquareMetre'])=={'small1','small2'}
    larger=ann.model_copy(update={'metresPerPixel':.05})
    assert len(to_house(normalize([larger],now=NOW),now=NOW).house['rooms'])==3

def test_missing_boundaries_are_reported_as_one_region_not_invented_rooms():
    mask=np.zeros((100,120),np.uint8);mask[5:95,5:115]=4
    # A room name or desired count cannot be supplied to force arbitrary subdivision.
    r=discover(np.eye(5,dtype=np.float32)[mask])
    assert r['diagnostics']['rawRoomComponents']==1 and len(r['candidates'])==1

@pytest.mark.parametrize('angle',[0,.4,1.2])
def test_room_projection_round_trips_source_frame(angle):
    from ghai.realworld.stage7a_evaluation import source_rooms
    c,s=np.cos(angle),np.sin(angle);matrix=np.array([[2*c,-2*s,10],[2*s,2*c,20],[0,0,1]])
    original=np.array([[1,2],[10,2],[10,20],[1,20]])
    prepared=(np.c_[original,np.ones(4)]@matrix.T)[:,:2]
    out={'house':{'rooms':[{'id':'r','polygon':(prepared*.03-[2,3]).tolist()}]},'context':{'matrix':matrix.tolist(),'mpp':.03,'origin':[2,3]}}
    assert np.allclose(source_rooms(out)[0][1],original)
