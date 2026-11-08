"""Offline contracts only; no acquisition, optimizer or application-data mutation."""
from pathlib import Path
import hashlib
import json
import sys
import zipfile

import pytest
import numpy as np

TOOLS=Path(__file__).resolve().parents[2]/'tools'
sys.path.insert(0,str(TOOLS))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from runtime_identity import write,verify
from stage5b_acquire import safe_member
from ghai.realworld.cubicasa import parse


def runtime(tmp_path):
    root=tmp_path/'runtime';root.mkdir()
    contents={'frontend/server.js':'server','frontend/.next/BUILD_ID':'build-a',
              'ai/ghai/nn/infer.py':'current inference','ai/ghai/to_house.py':'current reconstruction',
              'ai/runs/selected/model.pt':'immutable fake checkpoint, not loaded',
              'python/python.exe':'test stub','node/node.exe':'test stub'}
    for name,value in contents.items():
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value)
    model={'runId':'selected','sha256':hashlib.sha256((root/'ai/runs/selected/model.pt').read_bytes()).hexdigest()}
    (root/'manifest.json').write_text(json.dumps({'model':model}))
    (root/'ai/runs/active-model.json').write_text(json.dumps(model))
    return root


def test_runtime_identity_attests_frontend_python_and_model(tmp_path):
    root=runtime(tmp_path);result=write(root)
    assert result['passed'] and result['frontendBuild']=='build-a' and verify(root)==result


@pytest.mark.parametrize('changed',['ai/ghai/nn/infer.py','ai/ghai/to_house.py','frontend/.next/BUILD_ID','ai/runs/selected/model.pt','frontend/server.js'])
def test_stale_or_mixed_payload_rejected(tmp_path,changed):
    root=runtime(tmp_path);write(root);(root/changed).write_text('stale')
    with pytest.raises(ValueError):verify(root)


def test_extra_stale_runtime_file_rejected(tmp_path):
    root=runtime(tmp_path);write(root);(root/'ai/ghai/removed_module.py').write_text('obsolete')
    with pytest.raises(ValueError,match='file set'):verify(root)


def test_normal_next_route_cache_does_not_hide_stale_application_code(tmp_path):
    root=runtime(tmp_path);before=write(root)
    cache=root/'frontend/.next/server/route-cache/APP_ROUTE/favicon.ico.body'
    cache.parent.mkdir(parents=True);cache.write_bytes(b'generated favicon response')
    assert verify(root)==before
    stale=root/'frontend/.next/server/app/stale.js'
    stale.parent.mkdir(parents=True);stale.write_text('obsolete compiled route')
    with pytest.raises(ValueError,match='file set'):verify(root)


@pytest.mark.parametrize('folder',['architecture','pilots','preparation','realworld'])
def test_experimental_modules_do_not_enter_desktop(tmp_path,folder):
    root=runtime(tmp_path);(root/'ai/ghai'/folder).mkdir()
    with pytest.raises(ValueError,match='Research'):write(root)


@pytest.mark.parametrize('name',['../escape.png','C:/escape.png','/absolute.svg','safe/../../escape','safe\\escape'])
def test_unsafe_archive_paths_rejected(tmp_path,name):
    with pytest.raises(ValueError):safe_member(tmp_path,zipfile.ZipInfo(name))


def test_archive_symlink_rejected(tmp_path):
    info=zipfile.ZipInfo('link');info.external_attr=(0o120777<<16)
    with pytest.raises(ValueError):safe_member(tmp_path,info)


def test_native_cubicasa_coordinates_ignore_svg_viewport_resize():
    text='<svg width="1000" height="1000" viewBox="0 0 1000 1000"><g id="Wall" class="Wall External"><polygon points="10,10 40,10 40,15 10,15"/></g></svg>'
    objects,metadata=parse(text,'a',100,100)
    assert objects[0].geometry.points[0]==[10,10]
    assert objects[0].attributes['wallRole']=='exterior'
    assert not metadata['classIssues']['wall']


def test_dimension_and_door_panel_polygons_are_not_extra_detections():
    text='<svg><g id="Door" class="Door Swing"><polygon points="10,10 30,10 30,14 10,14"/><g class="Panel"><polygon points="0,0 0,1 1,1"/></g></g><g class="DimensionMark"><polygon points="0,0 0,1 1,1"/></g></svg>'
    objects,metadata=parse(text,'a',100,100)
    assert len(objects)==1 and objects[0].cls=='door'
    assert 'DimensionMark' in metadata['sourceCategoryCounts']


def test_original_room_subtype_and_localized_name_preserved():
    text='<svg><g class="Space Outdoor"><polygon points="10,10 30,10 30,30 10,30"/><g class="TextLabel NameLabel"><text>ULKOTILA</text></g></g></svg>'
    objects,_=parse(text,'a',100,100);o=objects[0]
    assert o.sourceLabel=='Space Outdoor' and o.attributes['sourceRoomName']=='ULKOTILA'
    assert o.attributes['roomEnclosure']=='outdoor'


def test_unknown_furniture_category_is_retained_without_new_output_class():
    text='<svg><g class="FixedFurniture StrangeAppliance"><polygon points="1,1 2,1 2,2 1,2"/></g></svg>'
    objects,_=parse(text,'a',100,100)
    assert objects[0].cls is None and objects[0].sourceLabel=='FixedFurniture StrangeAppliance'


@pytest.mark.parametrize('fault',['invalid','outside','transformed','missing'])
def test_invalid_annotation_cannot_silently_become_metric_truth(fault):
    polygon='1,1 30,1 30,10 1,10';transform=''
    if fault=='invalid':polygon='0,0 20,20 0,20 20,0'
    if fault=='outside':polygon='-5,1 30,1 30,10 -5,10'
    if fault=='transformed':transform=' transform="translate(1,0)"'
    child='<path d="M 0 0"/>' if fault=='missing' else f'<polygon points="{polygon}"/>'
    _,metadata=parse(f'<svg><g id="Wall"{transform}>{child}</g></svg>','a',100,100)
    assert metadata['classIssues']['wall']


def test_external_entities_and_malformed_numeric_coordinates_rejected():
    with pytest.raises(ValueError):parse('<!DOCTYPE svg><svg/>','a',100,100)
    with pytest.raises(ValueError):parse('<svg><g id="Wall"><polygon points="nan,1 2,3 3,4"/></g></svg>','a',100,100)


def test_projective_box_mapping_preserves_all_four_corners():
    from conftest import human_sheet
    from ghai.realworld.evaluate import map_annotation,transform_points
    ann=human_sheet([{'id':'d','label':'door','geometry':{'type':'box','points':[[10,20],[30,40]]}}])
    transform=np.array([[1,.1,3],[.2,1,7],[.0001,.0002,1.]])
    changed=map_annotation(ann,transform,500,400)
    assert changed.objects[0].geometry.type=='polygon' and len(changed.objects[0].geometry.points)==4
    restored=transform_points(changed.objects[0].geometry.points,np.linalg.inv(transform))
    assert np.allclose(restored,[[10,20],[30,20],[30,40],[10,40]])


def source_example(text):
    from ghai.datasets.example import TrainingExample,ImageInfo
    objects,metadata=parse(text,'a',100,100)
    return TrainingExample(exampleId='a',dataset='cubicasa5k',datasetGroup='research_only',sourceId='a',
        frame='image',units='px',image=ImageInfo(file='unused.png',width=100,height=100,rendered=False),objects=objects,metadata=metadata)


def test_source_multipart_group_counts_as_one_native_object():
    from ghai.realworld.evaluate import native_truth
    ex=source_example('<svg><g id="Door"><polygon points="1,1 3,1 3,3 1,3"/><polygon points="4,1 6,1 6,3 4,3"/></g></svg>')
    assert len(ex.objects)==2 and len(native_truth(ex,'door'))==1


def test_generic_room_reference_preserves_outdoor_subtype():
    from ghai.realworld.evaluate import truth_rasters
    ex=source_example('<svg><g class="Space Outdoor"><polygon points="10,10 30,10 30,30 10,30"/></g></svg>')
    masks,outdoor=truth_rasters(ex)
    assert outdoor[20,20] and masks['room'][20,20]
    assert ex.objects[0].attributes['roomEnclosure']=='outdoor'


def test_invalid_truth_is_not_silently_buffered_for_matching():
    from ghai.realworld.evaluate import native_truth
    ex=source_example('<svg><g id="Door"><polygon points="0,0 20,20 0,20 20,0"/></g></svg>')
    with pytest.raises(ValueError,match='Invalid native'):native_truth(ex,'door')


def test_invalid_houses_stay_in_reconstruction_denominator():
    from ghai.realworld.evaluate import summarize
    rows=[{'pixel':{c:None for c in ('wall','door','window','room')},
           'nativeInstances':{c:None for c in ('door','window','room')},'houseValid':False,
           'reconstruction':None,'reconstructedWallIoU':0.,'seconds':1.} for _ in range(2)]
    row={**rows[0],'houseValid':True,'reconstructedWallIoU':.6,
         'reconstruction':{'endpointConnectivityFraction':1.,'closedWallEnclosures':1,'openingSupportErrors':[]}}
    summary=summarize([*rows,row])
    assert summary['reconstruction']['houseValidRate']==pytest.approx(1/3)
    assert summary['reconstruction']['wallOccupancyIoU']==pytest.approx(.2)
    assert summary['pixel']['wall']['precision'] is None


def test_exact_preprocessing_capture_restores_functions(tmp_path,monkeypatch):
    import cv2
    from ghai.nn import infer
    from ghai.realworld.evaluate import production
    matrix=np.array([[1.,0,3.1234567],[0,1.,5.7654321]])
    def small(*_args,**_kwargs):
        result=np.zeros((32,32,5),np.float32);result[:,:,1]=1.;return result
    monkeypatch.setattr(infer,'small_probs',small)
    def fake_run(image,run_dir,out_dir,**kwargs):
        gray=np.full((32,32),255,np.uint8);prepared=cv2.warpAffine(gray,matrix,(32,32))
        infer.small_probs(None,prepared,32)
        meta={'cx':0,'cy':0,'f':1.,'rect':None}
        np.savez(out_dir/'image.replay.npz',gray0=prepared,gray=prepared,model_input=prepared,meta=np.array(json.dumps(meta)))
        return {'source':'fake execution contract'}
    monkeypatch.setattr(infer,'run',fake_run)
    original=cv2.warpAffine
    result,pred,seen,transform,_,_=production(Path('image.png'),tmp_path,tmp_path,.02)
    assert np.array_equal(transform[:2],matrix) and cv2.warpAffine is original and infer.small_probs is small
    assert pred.shape==(32,32) and seen.all()


def test_capture_restores_opencv_on_inference_exception(tmp_path,monkeypatch):
    import cv2
    from ghai.nn import infer
    from ghai.realworld.evaluate import production
    original=cv2.warpPerspective
    def fail(*_args,**_kwargs):raise RuntimeError('contract error')
    monkeypatch.setattr(infer,'run',fail)
    with pytest.raises(RuntimeError):production(Path('x.png'),tmp_path,tmp_path,.02)
    assert cv2.warpPerspective is original


def test_failed_inference_counts_misses_instead_of_dropping_reference():
    from ghai.realworld.evaluate import pixel_scores,detection_scores,truth_rasters
    ex=source_example('<svg><g id="Door"><polygon points="10,10 30,10 30,14 10,14"/></g></svg>')
    truth,_=truth_rasters(ex);eligible={'wall':False,'door':True,'window':False,'room':False}
    score=pixel_scores(np.zeros((100,100),np.uint8),truth,eligible)
    assert score['door']['fn']>0 and score['door']['tp']==0
    native=detection_scores(None,ex,eligible)['door']
    assert native['groundTruth']==1 and native['matched']==0 and native['f1']==0
