"""No training/downloads: original-source intake and reversible geometry contracts."""
import copy
import json

import numpy as np
import pytest

from ghai.architecture.reasoning import propose, preview, diagnostics, canonical
from ghai.architecture.intake import ingest


def house():
    corners = [[0,0],[4,0],[4,3],[0,3]]
    h = {'schemaVersion':1,'defaults':{'wallHeight':3.,'wallThickness':.2},
         'walls':[{'id':f'w{i}','start':p,'end':corners[(i+1)%4], 'thickness':.2,
                   'exterior':True,'material':'preserve-me'} for i,p in enumerate(corners)],
         'openings':[], 'rooms':[{'id':'r1','polygon':corners}],
         'roof':{'pitchDeg':25,'overhang':.3},'history':{'user':'original'}}
    h['walls'][0]['end'] = [3.94,0]
    return h


def evidence(ink=True):
    return {'gray':np.full((400,500),0 if ink else 255,np.uint8),
            'originM':[.2,.2], 'metresPerPixel':.01}


def test_supported_endpoint_preview_is_deterministic_immutable_and_reversible():
    h = house(); saved = copy.deepcopy(h)
    b = propose(h,evidence(),scale_status='declared')
    assert len(b['proposals']) == 1 and b==propose(h,evidence(),scale_status='declared')
    p = b['proposals'][0]
    assert p['status']=='pending-review' and p['evidence']['calibratedProbability'] is None
    result, log = preview(h,b,[p['id']],reviewer='contract-test',timestamp='2026-10-25')
    assert h==saved and result['walls'][0]['end']==[4,0] and result['walls'][1:]==h['walls'][1:]
    assert result['history']==h['history'] and result['walls'][0]['material']=='preserve-me'
    assert result['rooms']==h['rooms'] and log['status']=='preview-only' and not log['trainingAuthorized']
    assert diagnostics(result)['quality']['endpointConnectivityFraction'] > diagnostics(h)['quality']['endpointConnectivityFraction']
    assert preview(h,b,[],reviewer='test',timestamp='now')[0]==h


@pytest.mark.parametrize('reason',['no-image','blank-image','unknown-scale','off-frame','big-gap','recognized-opening'])
def test_no_supported_evidence_means_no_invented_connection(reason):
    h=house(); e=evidence(); status='declared'
    if reason=='no-image':e=None
    if reason=='blank-image':e=evidence(False)
    if reason=='unknown-scale':status='unknown'
    if reason=='off-frame':e['originM']=[100,100]
    if reason=='big-gap':h['walls'][0]['end']=[3.7,0]
    if reason=='recognized-opening':h['openings']=[{'id':'d1','wallId':'w0','type':'door','offset':3.64,'width':.5,'height':2.}]
    assert not propose(h,e,scale_status=status)['proposals']


def test_room_and_crossing_and_duplicate_diagnostics_do_not_repair_shape():
    h=house(); h['walls'].append({**h['walls'][1],'id':'duplicate'})
    h['walls'].extend([{'id':'a','start':[1,1],'end':[3,1],'exterior':False,'thickness':.2},
                       {'id':'b','start':[2,.5],'end':[2,2],'exterior':False,'thickness':.2}])
    h['rooms'][0]['polygon']=[[0,0],[2,2],[0,2],[2,0]]
    saved=copy.deepcopy(h)
    types={i['type'] for i in diagnostics(h)['issues']}
    assert {'duplicate-wall','interior-crossing-review','invalid-room-boundary'} <= types
    assert h==saved


def test_bound_openings_keep_world_position_and_properties_after_endpoint_edit():
    h=house(); h['walls'][0]['start']=[.06,0]; h['walls'][0]['end']=[4,0]
    h['openings']=[{'id':'d1','wallId':'w0','type':'door','offset':1.94,'width':.8,'height':2.,'custom':'keep'}]
    b=propose(h,evidence(),scale_status='manual')
    result,_=preview(h,b,[p['id'] for p in b['proposals']],reviewer='test',timestamp='now')
    assert result['openings'][0]['offset']==pytest.approx(2.)
    assert result['openings'][0]['custom']=='keep' and result['openings'][0]['wallId']=='w0'


def test_unique_source_anchor_can_reassociate_orphan_without_new_detection():
    h=house(); h['openings']=[{'id':'d1','wallId':'missing','type':'door','offset':2.,'width':.8,'height':2.}]
    anchors={'d1':{'centreM':[2,0], 'axis':[1,0], 'sourceObjectId':'source-door'}}
    b=propose(h,None,anchors,scale_status='declared')
    assert len(b['proposals'])==1 and b['proposals'][0]['type']=='associate-existing-opening'
    result,_=preview(h,b,[b['proposals'][0]['id']],reviewer='test',timestamp='now')
    assert result['openings'][0]['wallId']=='w0' and len(result['openings'])==1


def test_ambiguous_opening_support_is_withheld():
    h=house(); h['walls'].append({**h['walls'][0],'id':'parallel','start':[0,.04],'end':[4,.04]})
    h['openings']=[{'id':'d','wallId':'missing','type':'door','offset':2.,'width':.8,'height':2.}]
    b=propose(h,None,{'d':{'centreM':[2,.02],'axis':[1,0],'sourceObjectId':'s'}},scale_status='declared')
    assert not b['proposals'] and any('Ambiguous' in x['reason'] for x in b['withheld'])


@pytest.mark.parametrize('fault',['stale','tampered','unknown','duplicate-selection'])
def test_review_preconditions(fault):
    h=house(); b=propose(h,evidence(),scale_status='declared'); ids=[b['proposals'][0]['id']]
    if fault=='stale':h['roof']['pitchDeg']=30
    if fault=='tampered':b['proposals'][0]['updates'][0]['after']['end']=[10,10]
    if fault=='unknown':ids=['unknown']
    if fault=='duplicate-selection':ids*=2
    with pytest.raises(ValueError):preview(h,b,ids,reviewer='test',timestamp='now')


@pytest.mark.parametrize('fault',['nonfinite','duplicate','zero'])
def test_invalid_coordinates_and_ids_rejected(fault):
    h=house()
    if fault=='nonfinite':h['walls'][0]['start']=[float('nan'),0]
    if fault=='duplicate':h['walls'][1]['id']='w0'
    if fault=='zero':h['walls'][0]['end']=h['walls'][0]['start']
    with pytest.raises(ValueError):propose(h)


def test_multifloor_requires_explicit_per_floor_mapping():
    h=house(); h['upperFloors']=[{'id':'first','elevation':3.,'walls':[], 'openings':[], 'rooms':[]}]
    assert not propose(h,evidence(),scale_status='declared')['proposals']


def test_existing_normalized_scale_known_is_supported_without_claiming_scale_accuracy():
    h=house(); b=propose(h,evidence(),scale_status='known')
    assert len(b['proposals'])==1 and b['scaleStatus']=='known'


def test_pending_bundle_does_not_alias_original_objects_or_module_policy():
    h=house(); original=copy.deepcopy(h); b=propose(h,evidence(),scale_status='known')
    b['proposals'][0]['updates'][0]['before']['start'][0]=123
    b['policy']['maxEndpointMoveM']=100
    assert h==original
    assert propose(h,evidence(),scale_status='known')['policy']['maxEndpointMoveM']==.08


def intake_source(tmp_path):
    from test_stage4a import source
    raw,spec,data=source(tmp_path)
    spec.update(sourceKind='synthetic-contract-fixture',permittedUses=['benchmark'],commercialUse='allowed',
                familyReviewBy='fixture-author',globalBuildingFamilies={'house-1':'global-family-a'},
                labelCoverage={'wall':{'coverage':'complete','representation':'filled-polygon'}})
    return raw,spec,data


def test_intake_reuses_adapter_and_freezes_originals(tmp_path):
    raw,spec,_=intake_source(tmp_path);saved={p.name:p.read_bytes() for p in raw.iterdir()}
    result=ingest(raw,tmp_path/'v1',spec)
    assert result['passed'] and result['independentRealOriginalCount']==0 and not result['trainingAuthorized']
    row=json.loads((tmp_path/'v1/examples.jsonl').read_text())
    assert row['metadata']['metricEligibility']['wall']['pixelMetrics']
    assert saved=={p.name:p.read_bytes() for p in raw.iterdir()}


@pytest.mark.parametrize('fault',['kind','uses','family','coverage','license','geometry'])
def test_intake_fails_without_rights_geometry_or_semantic_review(tmp_path,fault):
    raw,spec,data=intake_source(tmp_path)
    if fault=='kind':spec.pop('sourceKind')
    if fault=='uses':spec['permittedUses']=[]
    if fault=='family':spec['globalBuildingFamilies']={}
    if fault=='coverage':spec['labelCoverage']={}
    if fault=='license':spec.pop('license')
    if fault=='geometry':
        data['annotations'][0]['segmentation'][0]=[0,0,20,20,0,20,20,0]
        (raw/'annotations.json').write_text(json.dumps(data))
    with pytest.raises(ValueError):ingest(raw,tmp_path/'bad',spec)
    assert not (tmp_path/'bad').exists() and not list(tmp_path.glob('stage5a-intake-*'))


def test_boxes_do_not_authorize_segmentation_metrics(tmp_path):
    raw,spec,data=intake_source(tmp_path)
    data['annotations'][0].pop('segmentation');data['annotations'][0]['bbox']=[10,10,4,40]
    (raw/'annotations.json').write_text(json.dumps(data))
    spec['labelCoverage']['wall']['representation']='bounding-box'
    ingest(raw,tmp_path/'boxes',spec)
    row=json.loads((tmp_path/'boxes/examples.jsonl').read_text())
    assert not row['metadata']['metricEligibility']['wall']['pixelMetrics']


def test_global_family_collision_across_different_dataset_names_fails(tmp_path):
    from PIL import Image
    raw,spec,data=intake_source(tmp_path)
    ingest(raw,tmp_path/'v1',spec)
    # Different visible raster avoids relying on pHash; the global family alone must block.
    rng=np.random.default_rng(21); Image.fromarray(rng.integers(0,255,(64,80),dtype=np.uint8)).save(raw/'a.png')
    spec['dataset']='another-source';spec['splits']['1']='test'
    with pytest.raises(ValueError,match='Global building family'):
        ingest(raw,tmp_path/'v2',spec,[tmp_path/'v1/manifest.json'])


def test_nonidentity_exif_cannot_silently_misalign_annotations(tmp_path):
    from PIL import Image
    raw,spec,data=intake_source(tmp_path)
    with Image.open(raw/'a.png') as im:
        exif=Image.Exif();exif[274]=3;im.save(raw/'oriented.png',exif=exif)
    data['images'][0]['file_name']='oriented.png';(raw/'annotations.json').write_text(json.dumps(data))
    with pytest.raises(ValueError,match='EXIF'):ingest(raw,tmp_path/'bad',spec)
