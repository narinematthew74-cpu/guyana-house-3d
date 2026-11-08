import copy
import pytest
from shapely.geometry import box,shape
from test_stage7c import fixture
from ghai.realworld.stage7c_instances import reconstruct_instances,InstanceDocument
from ghai.realworld.stage7c_review import start,apply,save_new,load

def state():
    s,b=fixture([box(0,0,10,10)]);return start(reconstruct_instances(s,b))

@pytest.mark.parametrize('action',['confirm','reject','open_space'])
def test_review_identity_history_and_undo(action,tmp_path):
    s=state();key=s['document']['entities'][0]['id'];before=copy.deepcopy(s)
    changed=apply(s,action,[key],stage3_store={'examples':[{'test':'review event'}]})
    assert s==before and changed['document']['structural_house']==s['document']['structural_house']
    undone=apply(changed,'undo');assert undone['document']==s['document']
    redone=apply(undone,'redo');assert redone['document']==changed['document']
    p=tmp_path/'research.json';save_new(p,redone);assert load(p)==redone
    with pytest.raises(FileExistsError):save_new(p,redone)

def test_split_then_merge_preserves_area_and_walls():
    s=state();key=s['document']['entities'][0]['id'];split=apply(s,'split',[key],line=[[5,-1],[5,11]])
    live=[e for e in split['document']['entities'] if e['status']=='confirmed'];assert len(live)==2
    assert sum(shape(e['geometry']).area for e in live)==100
    merged=apply(split,'merge',[e['id'] for e in live]);live=[e for e in merged['document']['entities'] if e['status']=='confirmed']
    assert len(live)==1 and shape(live[0]['geometry']).area==100
    assert merged['document']['structural_house']==s['document']['structural_house']

def test_failed_split_is_atomic():
    s=state();before=copy.deepcopy(s)
    with pytest.raises(ValueError):apply(s,'split',[s['document']['entities'][0]['id']],line=[[30,30],[40,40]])
    assert s==before

def test_confirm_retained_candidate_keeps_original_evidence():
    s=state();key=s['document']['candidates'][0]['id'];c=apply(s,'confirm',[key])
    assert c['document']['candidates'][0]['geometry']==s['document']['candidates'][0]['geometry']
    assert any(e['provenance']['kind']=='user_correction' for e in c['document']['entities'])
    assert c['trainingApproved'] is False

def test_reviewed_output_not_regenerated_by_render():
    s=state();c=apply(s,'open_space',[s['document']['entities'][0]['id']]);d=InstanceDocument.model_validate(c['document'])
    assert d.entities[0].kind=='ArchitecturalSpace' and d.entities[0].status=='confirmed'
    assert d.entities[0].id==s['document']['entities'][0]['id']

def test_nonfinite_review_cannot_leave_partial_snapshot(tmp_path):
    s=state();s['stage3ReviewStore']={'bad':float('nan')};p=tmp_path/'bad.json'
    with pytest.raises(ValueError):save_new(p,s)
    assert not p.exists()
    with pytest.raises(ValueError):apply(state(),'split',[state()['document']['entities'][0]['id']],line=[[float('nan'),0],[1,1]])
