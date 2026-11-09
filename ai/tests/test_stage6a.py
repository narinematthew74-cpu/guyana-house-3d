"""Full-image field-of-view, seam geometry and reversible evidence-preserving repairs."""
import copy
import numpy as np
import pytest
from shapely.ops import unary_union
from ghai.realworld.stage6a_coverage import infer_coverage,windows,edge_weights
from ghai.realworld.stage6a_geometry import normalize_walls,precision_repair,topology
from ghai.realworld.stage5g_geometry import band

POLICY={'maximumSourcePixels':12000000,'maximumTiles':196}
def house(walls,openings=None):return {'walls':walls,'openings':openings or [],'rooms':[]}
def wall(identity,a,b,t=.2,**kw):return {'id':identity,'start':a,'end':b,'thickness':t,'exterior':True,**kw}

@pytest.mark.parametrize('size',[(31,4097),(1400,21),(1025,1025),(90,90)])
def test_all_edge_pixels_covered_and_overlaps_do_not_duplicate_constant_prediction(size):
    h,w=size;gray=np.full((h,w),255,np.uint8)
    def model(_):
        p=np.zeros((32,32,5),np.float32);p[...,1]=1;return p
    result=infer_coverage(gray,model,{'side':256,'overlap':64},32,POLICY)
    assert result['coveredPixels']==h*w and result['minimumObservations']>=1
    assert np.all(result['probabilities'][...,1]==1) and result['sourceCrop'] is None
    assert np.array_equal(gray,np.full((h,w),255,np.uint8))
    assert np.all(result['probabilities'][-1,-1]==[0,1,0,0,0])

def test_pixel_centred_tile_mapping_inverts_at_each_source_corner():
    for tile in windows(1337,2051,{'side':1024,'overlap':256},256):
        transform=np.array(tile['tileToNetwork'])@np.array(tile['sourceToTile']);x,y,X,Y=tile['bounds']
        for p in ([x,y,1],[X-1,Y-1,1]):assert np.allclose(np.linalg.inv(transform)@(transform@p),p)

@pytest.mark.parametrize('rotation',range(4))
def test_real_seam_features_are_neither_lost_nor_duplicated_and_edge_room_survives(rotation):
    import cv2
    image=np.full((512,576),255,np.uint8);image[250:254,:]=0;image[80:200,-3:]=127
    image=np.rot90(image,rotation).copy()
    def identity_model(crop):return np.eye(5,dtype=np.float32)[np.where(crop==0,1,np.where(crop==127,4,0))]
    output=infer_coverage(image,identity_model,{'side':256,'overlap':64},256,POLICY)
    labels=output['probabilities'].argmax(-1)
    assert np.array_equal(labels==1,image==0) and np.array_equal(labels==4,image==127)
    assert cv2.connectedComponents((labels==1).astype(np.uint8))[0]==2

def test_coverage_budget_rejects_without_partially_processing_or_cropping():
    called=[]
    with pytest.raises(ValueError,match='pixel resource bound'):
        infer_coverage(np.zeros((50,50),np.uint8),lambda _:called.append(True),{'side':32,'overlap':0},32,{'maximumSourcePixels':100,'maximumTiles':1})
    assert called==[]

def test_seam_weights_positive_even_at_outermost_room_edges():assert edge_weights(17,43).min()>0

def test_confirmed_source_scale_is_preserved_and_invalid_scale_is_not_guessed():
    from ghai.realworld.stage6a_reconstruction import source_scale
    record={'size':[1000,4000],'declaredScale':{'metresPerPixel':.012345,'status':'confirmed','basis':'Permissioned dimension'}}
    assert source_scale(record)==(.012345,'Permissioned dimension',True)
    assert source_scale({'size':[1000,4000]})[2] is False
    with pytest.raises(ValueError):source_scale({**record,'declaredScale':{'metresPerPixel':0,'status':'confirmed'}})

def test_ground_truth_control_uses_full_source_frame_and_original_exterior_annotation():
    from shapely.geometry import box,mapping
    from ghai.realworld.stage6a_truth import full_source_record
    record={'size':[100,100],'declaredScale':{'metresPerPixel':.01,'status':'confirmed'},
        'context':{'matrix':[[1,0,-10],[0,1,-20],[0,0,1]],'origin':[100,100]},
        'baselineHouse':house([]),'groundTruthWalls':{'ledger':[{'sourceId':'g1','sourceGroupKey':'svg.wall',
            'sourceGeometry':mapping(box(0,0,100,2)),'wall':{'exterior':False}}]}}
    reference={'image':{'width':100,'height':100},'objects':[
        {'id':'g1','cls':'wall','attributes':{'wallRole':'exterior'}},
        {'id':'room','cls':'room','attributes':{},'geometry':{'points':[[1,3],[99,3],[99,99],[1,99]],'holes':[]}}]}
    result,_=full_source_record(record,reference)
    assert result['context']['matrix']==np.eye(3).tolist() and result['context']['origin']==[0,0]
    assert result['verifiedWallHouse']['walls'][0]['exterior'] is True
    assert result['verifiedWallHouse']['rooms'][0]['polygon'][-1]==[.01,.99]
    assert record['context']['origin']==[100,100]

def test_collinear_overlaps_preserve_exact_band_union_and_provenance():
    h=house([wall('a',[0,0],[4,0]),wall('b',[2,0],[6,0])]);before=copy.deepcopy(h)
    result=normalize_walls(h,automatic_ids=['a','b'])
    assert h==before and len(result['house']['walls'])==1
    assert unary_union([band(w) for w in h['walls']]).symmetric_difference(unary_union([band(w) for w in result['house']['walls']])).area<1e-12
    assert result['wallIdMap']['a']==result['wallIdMap']['b'] and result['ledger'][0]['reversible']

def test_transitively_connected_intervals_normalize_without_inventing_gap():
    h=house([wall('a',[0,0],[1,0]),wall('b',[3,0],[4,0]),wall('c',[1,0],[3,0])])
    assert len(normalize_walls(h,automatic_ids=['a','b','c'])['house']['walls'])==1

@pytest.mark.parametrize('second',[
    wall('b',[4.01,0],[6,0]),wall('b',[2,.01],[6,.01]),
    wall('b',[2,0],[6,0],height=4),wall('b',[2,0],[6,0],exterior=False)])
def test_gaps_parallel_bands_and_distinct_properties_are_not_silently_merged(second):
    h=house([wall('a',[0,0],[4,0]),second]);assert normalize_walls(h,automatic_ids=['a','b'])['house']==h

def test_user_approved_geometry_is_protected_by_default():
    h=house([wall('a',[0,0],[4,0]),wall('b',[2,0],[6,0])]);assert normalize_walls(h)['house']==h

def test_existing_opening_rebound_to_same_world_position_after_union():
    o={'id':'user-door','wallId':'b','offset':1.,'width':.8,'type':'door','height':2.3,'sillHeight':0}
    h=house([wall('a',[0,0],[4,0]),wall('b',[2,0],[6,0])],[o]);r=normalize_walls(h,automatic_ids=['a','b'])
    assert len(r['house']['walls'])==1 and r['house']['openings'][0]['offset']==3.
    assert r['house']['openings'][0]['height']==2.3 and h['openings'][0]==o

def test_handed_door_on_reversed_axis_is_retained_for_review_without_guessing_swing():
    o={'id':'door','wallId':'b','offset':1.,'width':.8,'type':'door','swing':-1}
    h=house([wall('a',[0,0],[4,0]),wall('b',[6,0],[2,0])],[o])
    r=normalize_walls(h,automatic_ids=['a','b'])
    assert r['house']==h and r['ledger'][0]['status']=='review'

def test_numerical_span_repair_is_bounded_explicit_and_preserves_material_errors():
    w=wall('w',[.607,7.052],[1.293,7.052]);o={'id':'o','wallId':'w','offset':.343,'width':.686}
    h=house([w],[o]);assert precision_repair(h)['house']==h
    r=precision_repair(h,automatic_opening_ids={'o'});assert r['ledger'][0]['maximumOriginalExcessM']<1e-9
    assert r['house']['openings'][0]['offset']+r['house']['openings'][0]['width']/2<=.6859999999999999
    bad=house([w],[{**o,'offset':.35}]);assert precision_repair(bad,automatic_opening_ids={'o'})['house']==bad

def test_intersections_record_T_and_cross_junctions_without_moving_walls():
    h=house([wall('a',[0,0],[4,0]),wall('b',[2,-2],[2,2]),wall('c',[3,0],[3,2])]);before=copy.deepcopy(h)
    graph=topology(h);assert len(graph['junctions'])==2 and h==before and not graph['wallMutationPerformed']

def test_thick_wall_T_contact_is_valid_without_extending_centerlines():
    from ghai.realworld.stage6a_validation import band_contacts
    h=house([wall('a',[0,0],[4,0]),wall('b',[2,.1],[2,3])]);before=copy.deepcopy(h)
    result=band_contacts(h)
    assert result['connectedBandComponents']==1 and result['volumeContactsWithoutCenterlineIntersection']==1
    assert h==before and result['connectivityAccuracy'] is None

def test_separate_parallel_walls_are_not_called_connected_by_band_audit():
    from ghai.realworld.stage6a_validation import band_contacts
    result=band_contacts(house([wall('a',[0,0],[4,0]),wall('b',[0,.3],[4,.3])]))
    assert result['connectedBandComponents']==2 and result['contacts']==[]

def test_adjacent_opening_roundoff_requires_automatic_ids_and_preserves_real_errors():
    from ghai.realworld.stage6a_validation import repair_adjacent_roundoff
    h=house([wall('w',[0,0],[1,0])],[{'id':'a','wallId':'w','offset':.2,'width':.2},{'id':'b','wallId':'w','offset':.35,'width':.1}])
    assert repair_adjacent_roundoff(h)['house']==h
    r=repair_adjacent_roundoff(h,automatic_opening_ids={'a','b'});a,b=r['house']['openings']
    assert r['ledger'] and a['offset']+a['width']/2<b['offset']-b['width']/2
    bad=copy.deepcopy(h);bad['openings'][1]['offset']=.34
    assert repair_adjacent_roundoff(bad,automatic_opening_ids={'a','b'})['house']==bad

@pytest.mark.parametrize('angle',[0,30,90,173])
def test_rotated_narrow_thick_wall_union_stays_in_original_evidence(angle):
    t=np.radians(angle);rotation=np.array([[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]])
    for thickness in (.02,.8):
        a,b,c,d=(np.array(p)@rotation for p in ([0,0],[4,0],[2,0],[6,0]))
        h=house([wall('a',a.tolist(),b.tolist(),thickness),wall('b',c.tolist(),d.tolist(),thickness)])
        r=normalize_walls(h,automatic_ids=['a','b'])
        assert len(r['house']['walls'])==1
        assert unary_union([band(w) for w in h['walls']]).symmetric_difference(unary_union([band(w) for w in r['house']['walls']])).area<1e-8

def test_multiple_rooms_edge_structure_and_corner_opening_reuse_existing_engine_safely(monkeypatch):
    from ghai.realworld import stage6a_reconstruction
    from ghai.realworld.stage6a_reconstruction import annotation,reconstruct
    from ghai import to_house as engine
    from test_stage5f import profile

    # This is an authored-mask geometry test, not neural inference or a replay of
    # historical calibration. Inject its provenance/configuration dependencies
    # instead of requiring private local runtime files or writing a model pin.
    def synthetic_metadata(path):
        if path.name == 'active-model.json':
            return {'runId': 'synthetic-mask-geometry-control'}
        if path.name == 'frozen-calibration.json':
            return {'configuration': {'geometryProfile': profile()}}
        raise AssertionError(f'Unexpected fixture metadata read: {path}')

    monkeypatch.setattr(stage6a_reconstruction, 'read', synthetic_metadata)
    mask=np.zeros((128,256),np.uint8);mask[2:126,2:254]=4
    mask[2:5,2:254]=1;mask[123:126,2:254]=1;mask[2:126,2:5]=1;mask[2:126,251:254]=1
    mask[2:126,83:86]=1;mask[2:126,167:170]=1;mask[2:5,2:11]=2;mask[123:126,200:220]=3
    record={'id':'owned-procedural','sourceId':'owned-procedural','size':[256,128],'context':{}}
    original=(engine._snap_axes,engine._join_walls,engine.MIN_WALL_M,engine._r)
    ann,_=annotation(np.eye(5,dtype=np.float32)[mask],np.where(mask==1,0,255).astype(np.uint8),record,True)
    output=reconstruct(ann,record,True)
    assert original==(engine._snap_axes,engine._join_walls,engine.MIN_WALL_M,engine._r)
    assert len(output['house']['rooms'])>=3 and not output['errors']
    assert any(p['label']=='door' for p in output['proposals'])
    assert output['house']==reconstruct(ann,record,True)['house']
    assert any(r.get('status')=='review' for r in output['ledger']) # Corner detection retained, never trimmed to fit.
