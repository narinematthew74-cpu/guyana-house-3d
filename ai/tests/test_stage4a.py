"""Preparation contracts only: never invoke optimizers, downloads or model selection."""
import copy
import hashlib
import json
import xml.etree.ElementTree as ET

import numpy as np
import pytest
from PIL import Image

from ghai.preparation.gates import evaluate
from ghai.preparation.ingest import stage, contained
from ghai.preparation.preprocessing import capture, prepare, restore, CAPTURES
from ghai.datasets.svg_frame import matrix, polygons
from ghai.datasets.cubicasa_adapter import parse_svg, read_splits


def source(tmp_path):
    raw=tmp_path/'raw';raw.mkdir()
    (raw/'rights.txt').write_text('Generated local contract fixture; no external drawing used.')
    image=np.full((64,80),255,np.uint8);image[10:50,10:14]=0
    Image.fromarray(image).save(raw/'a.png')
    data={'images':[{'id':1,'file_name':'a.png','width':80,'height':64}],
          'categories':[{'id':1,'name':'opaque-wall'},{'id':2,'name':'unknown-material'}],
          'annotations':[{'id':10,'image_id':1,'category_id':1,'segmentation':[[10,10,14,10,14,50,10,50]]}]}
    (raw/'annotations.json').write_text(json.dumps(data))
    spec={'dataset':'generated-contract','revision':'1','sourceUrl':'local-generated-fixture',
          'license':'Internal generated test fixture','approvedBy':'Automated fixture',
          'approvedAt':'2026-10-23','permissionEvidence':'rights.txt',
          'permissionSha256':hashlib.sha256((raw/'rights.txt').read_bytes()).hexdigest(),
          'purpose':'benchmark','labelMap':{'opaque-wall':'wall','unknown-material':None},
          'format':'coco-pixel-export','coordinates':'image-pixels','annotationSemantics':'filled wall bands',
          'annotations':'annotations.json','splits':{'1':'validation'},'sourceGroups':{'1':'house-1'}}
    return raw,spec,data


def test_immutable_staging_and_provenance(tmp_path):
    raw,spec,_=source(tmp_path);before={p.name:p.read_bytes() for p in raw.iterdir()}
    report=stage(raw,tmp_path/'v1',spec)
    assert report['sourceUnchanged'] and not report['trainingAuthorized'] and not report['masksProduced']
    assert before=={p.name:p.read_bytes() for p in raw.iterdir()}
    record=json.loads((tmp_path/'v1/examples.jsonl').read_text().strip())
    assert record['objects'][0]['sourceLabel']=='opaque-wall'
    assert record['metadata']['rightsReceipt']==spec
    with pytest.raises(ValueError,match='versioned'):stage(raw,tmp_path/'v1',spec)


def test_test_origin_mirror_cannot_become_training(tmp_path):
    raw,spec,_=source(tmp_path)
    spec['sourceUrl']='https://huggingface.co/datasets/guruprasad-hegde/FloorPlanCAD'
    spec['splits']['1']='train'
    with pytest.raises(ValueError,match='test-origin'):stage(raw,tmp_path/'result',spec)


def test_reserved_evaluation_source_is_rejected_for_training(tmp_path,monkeypatch):
    from ghai.benchmark import manifest
    raw,spec,_=source(tmp_path);spec['splits']['1']='train'
    frozen=tmp_path/'frozen';frozen.mkdir()
    (frozen/'test.json').write_text(json.dumps({'examples':[{'imageSha256':hashlib.sha256((raw/'a.png').read_bytes()).hexdigest(),'dataset':'other','sourceGroup':'test-house'}]}))
    monkeypatch.setattr(manifest,'MANIFESTS',frozen)
    with pytest.raises(ValueError,match='Evaluation leakage'):stage(raw,tmp_path/'result',spec)


@pytest.mark.parametrize('fault',['rights','coordinates','bounds','rle','orphan','class','dimensions','duplicate_id'])
def test_ingest_fails_closed(tmp_path,fault):
    raw,spec,data=source(tmp_path)
    if fault=='rights':spec.pop('approvedBy')
    elif fault=='coordinates':spec['coordinates']='cad-units'
    elif fault=='bounds':data['annotations'][0]['segmentation'][0][0]=-1
    elif fault=='rle':data['annotations'][0]['segmentation']={'counts':'unreviewed','size':[64,80]}
    elif fault=='orphan':data['annotations'][0]['image_id']=999
    elif fault=='class':spec['labelMap']={'other':'wall'}
    elif fault=='dimensions':data['images'][0]['width']=81
    elif fault=='duplicate_id':data['annotations'].append(copy.deepcopy(data['annotations'][0]))
    (raw/'annotations.json').write_text(json.dumps(data))
    with pytest.raises(ValueError):stage(raw,tmp_path/'result',spec)
    assert not (tmp_path/'result').exists()


@pytest.mark.parametrize('rotation',[False,True])
def test_duplicate_partition_quarantine(tmp_path,rotation):
    raw,spec,data=source(tmp_path)
    image=Image.open(raw/'a.png')
    if rotation:image=image.transpose(Image.Transpose.ROTATE_180)
    image.save(raw/'b.png')
    data['images'].append({'id':2,'file_name':'b.png','width':80,'height':64})
    spec['splits']['2']='test';spec['sourceGroups']['2']='house-2'
    (raw/'annotations.json').write_text(json.dumps(data))
    with pytest.raises(ValueError,match='duplicate'):stage(raw,tmp_path/'result',spec)


def test_path_traversal_and_canonical_split_collision(tmp_path):
    with pytest.raises(ValueError):contained(tmp_path,'../escape')
    (tmp_path/'train.txt').write_text('set/a\n');(tmp_path/'test.txt').write_text('set/a\n')
    with pytest.raises(ValueError,match='duplicated'):read_splits(tmp_path)


def test_cross_source_audit_and_annotation_tamper(tmp_path):
    from ghai.preparation.audit import audit
    raw,spec,_=source(tmp_path);stage(raw,tmp_path/'v1',spec)
    spec['dataset']='second-export';spec['splits']['1']='test';stage(raw,tmp_path/'v2',spec)
    result=audit([tmp_path/'v1/manifest.json',tmp_path/'v2/manifest.json'])
    assert not result['passed'] and result['possibleDuplicates'][0]['exact']
    assert not result['trainingAuthorized']
    p=tmp_path/'v1/examples.jsonl';p.write_text(p.read_text()+'\n')
    assert any('digest' in s for s in audit([tmp_path/'v1/manifest.json'])['errors'])


@pytest.mark.parametrize('fault',[None,'unsupported','missing_pair','unknown_label','unresolved_frame'])
def test_cubicasa_strict_local_contract(tmp_path,fault):
    raw,spec,_=source(tmp_path)
    (raw/'train.txt').write_text('');(raw/'test.txt').write_text('');(raw/'val.txt').write_text('set/a\n')
    folder=raw/'set/a';folder.mkdir(parents=True)
    Image.open(raw/'a.png').save(folder/'F1_scaled.png')
    text='<svg viewBox="0 0 80 64"><g id="Wall"><polygon points="10,10 14,10 14,50 10,50"/></g></svg>'
    if fault=='unsupported':text=text.replace('</g>','<path d="M 0 0 L 1 1"/></g>')
    if fault=='unresolved_frame':text=text.replace(' viewBox="0 0 80 64"','')
    (folder/'model.svg').write_text(text)
    spec.update(dataset='cubicasa5k',format='cubicasa5k-svg',labelMap={'Wall':'wall'})
    if fault=='missing_pair':(folder/'F1_scaled.png').unlink()
    if fault=='unknown_label':spec['labelMap']={'Other':None}
    if fault:
        with pytest.raises(ValueError):stage(raw,tmp_path/'staged',spec)
    else:
        assert stage(raw,tmp_path/'staged',spec)['examples']==1


def test_structural_quality_requires_independent_truth():
    from ghai.preparation.reconstruction import quality,correction_effort
    corners=[[0,0],[4,0],[4,3],[0,3]]
    house={'schemaVersion':1,'defaults':{'wallHeight':3.,'wallThickness':.2},
           'walls':[{'id':str(i),'start':p,'end':corners[(i+1)%4],'exterior':True} for i,p in enumerate(corners)],
           'openings':[],'rooms':[],'roof':{'pitchDeg':25,'overhang':.3}}
    q=quality(house)
    assert q['valid'] and q['endpointConnectivityFraction']==1 and q['footprintIoU'] is None
    assert q['geometrySha256']==quality(house)['geometrySha256']
    assert quality(house,{'points':corners})['footprintIoU']==1
    house['walls'].pop()
    assert len(quality(house)['disconnectedEndpoints'])==2
    assert quality(house,{'points':corners})['footprintIoU']==0
    assert correction_effort({})['measuredHumanSeconds'] is None


def test_svg_nested_transforms_and_viewbox():
    svg='<svg viewBox="0 0 100 100"><g id="Wall" transform="translate(10 20)"><g transform="scale(2)"><polygon points="0,0 10,0 10,10 0,10"/><polygon points="20,0 30,0 30,10"/></g></g></svg>'
    result=parse_svg(svg,'test',(200,200))
    assert len(result)==2 and result[0].cls=='wall'
    assert result[0].geometry.points==[[20.,40.],[60.,40.],[60.,80.],[20.,80.]]
    assert np.allclose(matrix('rotate(90 10 20)')@np.array([10,20,1]),[10,20,1])
    with pytest.raises(ValueError):matrix('scale(0)')
    with pytest.raises(ValueError):parse_svg('<!DOCTYPE svg><svg/>','bad')
    with pytest.raises(ValueError):list(polygons(ET.fromstring('<svg><polygon points="1,2 3"/></svg>')))


@pytest.mark.parametrize('name',CAPTURES)
def test_capture_registration_and_source_preservation(name):
    image=np.full((64,80),255,np.uint8);mask=np.zeros_like(image);image[20:40,20:40]=0;mask[20:40,20:40]=1
    before=image.copy();truth=mask.copy()
    work,gt,metadata=capture(image,mask,name,123)
    assert np.array_equal(image,before) and np.array_equal(mask,truth)
    assert work.shape==gt.shape and set(np.unique(gt))<={0,1}
    assert metadata['generated'] and np.array_equal(capture(image,mask,name,123)[0],work)
    if name in ('rotated','photo','high_resolution'):
        assert np.mean((work<128)[gt==1])>.90


def test_restore_scores_cropped_out_labels():
    probs=np.zeros((2,3,5),np.float32);probs[:,:,1]=1
    result=restore(probs,(8,10),(4,3))
    assert np.all(result[3:5,4:7,1]==1)
    assert result[0,0,0]==1 and np.allclose(result.sum(-1),1)
    image=np.ones((32,32),np.uint8)*255;mask=np.zeros_like(image)
    with pytest.raises(ValueError):prepare(image,mask,'unrecognized',256)


def gate_records():
    base={'manifestSha256':'manifest','annotationSha256':'annotations','caseIds':[f'case-{i}' for i in range(20)],
          'houseGroups':{f'case-{i}':f'house-{i}' for i in range(20)},
          'preprocessingVersion':'v1','metricVersion':'v1',
          'metrics':{'wallIoU':.8,'windowIoU':.7,'wallF1':.85,'windowF1':.8,
                     'wallPrecision':.9,'wallRecall':.85,'windowPrecision':.85,'windowRecall':.9,'structuralValidityRate':1.,
                     'validReconstructionRate':1.,'realDrawingMeanIoU':.75,'reviewedCorrectionEventsPerHouse':4}}
    candidate=copy.deepcopy(base)
    candidate.update({k:True for k in ('leakageAuditPassed','independentReviewPassed','licensedSourcesVerified','reproducibilityPassed')})
    candidate.update(realDrawingHouses=20,guyaneseCaribbeanHouses=10,seeds=3,pairedHouseBootstrapGainLower95=.001)
    candidate.update(realHouseIds=[f'house-{i}' for i in range(20)],guyaneseCaribbeanHouseIds=[f'house-{i}' for i in range(10)])
    candidate['metrics']['realDrawingMeanIoU']=.77
    return base,candidate


def test_gates_never_authorize_training_or_promotion():
    base,candidate=gate_records();result=evaluate(base,candidate)
    assert result['evaluationPassed'] and not result['trainingAuthorized'] and not result['promotionAllowed']


def test_house_bootstrap_reproducible_and_paired():
    from ghai.preparation.gates import paired_bootstrap
    a={'a':.7,'b':.8,'c':.9};b={'a':.72,'b':.82,'c':.92}
    assert paired_bootstrap(a,b)==paired_bootstrap(a,b)
    assert paired_bootstrap(a,b)['lower95']>0
    with pytest.raises(ValueError):paired_bootstrap(a,{'different':.8})
    with pytest.raises(ValueError):paired_bootstrap(a,{'a':float('nan'),'b':.8,'c':.9})


@pytest.mark.parametrize('fault',['wall','window','nan','missing','leakage','identity','interval','coverage','effort','duplicate-houses','groups','precision','structure','percent-instead-of-fraction'])
def test_average_gain_cannot_hide_regression_or_incomplete_evidence(fault):
    base,candidate=gate_records()
    if fault=='wall':candidate['metrics']['wallIoU']=.75
    elif fault=='window':candidate['metrics']['windowF1']=.7
    elif fault=='nan':candidate['metrics']['wallIoU']=float('nan')
    elif fault=='missing':del candidate['metrics']['validReconstructionRate']
    elif fault=='leakage':candidate['leakageAuditPassed']=False
    elif fault=='identity':candidate['caseIds']=['other']
    elif fault=='interval':candidate['pairedHouseBootstrapGainLower95']=float('nan')
    elif fault=='coverage':candidate['guyaneseCaribbeanHouses']=0
    elif fault=='effort':candidate['metrics']['reviewedCorrectionEventsPerHouse']=5
    elif fault=='duplicate-houses':candidate['realHouseIds']=['house-0']*20
    elif fault=='groups':del candidate['houseGroups']
    elif fault=='precision':candidate['metrics']['windowPrecision']=.7
    elif fault=='structure':candidate['metrics']['structuralValidityRate']=.9
    elif fault=='percent-instead-of-fraction':candidate['metrics']['wallIoU']=90
    assert not evaluate(base,candidate)['evaluationPassed']


def test_environment_archive_hashes_and_complete_inventory(tmp_path,monkeypatch):
    import importlib.util
    import zipfile
    from pathlib import Path
    filename=Path(__file__).resolve().parents[2]/'tools/archive-ai-environment.py'
    spec=importlib.util.spec_from_file_location('archive_test',filename);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    package=type('Distribution',(),{'metadata':{'Name':'fixture-pkg'},'version':'2.0'})()
    monkeypatch.setattr(module.metadata,'distributions',lambda:[package])
    wheels=tmp_path/'wheels';wheels.mkdir();lock=tmp_path/'lock.txt'
    with pytest.raises(ValueError,match='Incomplete'):module.archive(wheels,lock)
    wheel=wheels/'fixture_pkg-2.0-py3-none-any.whl'
    with zipfile.ZipFile(wheel,'w') as z:
        z.writestr('fixture_pkg-2.0.dist-info/METADATA','Name: fixture-pkg\nVersion: 2.0\n')
        z.writestr('vendor/other-1.dist-info/METADATA','Name: other\nVersion: 1\n')
    module.archive(wheels,lock)
    assert f'fixture-pkg==2.0 --hash=sha256:{hashlib.sha256(wheel.read_bytes()).hexdigest()}' in lock.read_text()
    assert json.loads((wheels/'sha256.json').read_text())[wheel.name]==hashlib.sha256(wheel.read_bytes()).hexdigest()


def test_published_development_report_remains_blocked(tmp_path,monkeypatch):
    import importlib.util
    from pathlib import Path
    filename=Path(__file__).resolve().parents[1]/'tools/stage4a_publish.py'
    spec=importlib.util.spec_from_file_location('publish_test',filename);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    monkeypatch.setattr(module,'ROOT',tmp_path)
    for folder in ('ai/runs','ai/benchmarks/manifests','.verification/stage4a/history'):(tmp_path/folder).mkdir(parents=True)
    (tmp_path/'ai/runs/active-model.json').write_text('{"runId":"selected"}')
    (tmp_path/'ai/benchmarks/manifests/stage2-v1.json').write_text('{"schema":"ghx.benchmark-manifest/1","dataset":{"id":"resplan"},"examples":[],"syntheticDiagnostics":[]}')
    (tmp_path/'.verification/stage4a/history/history.json').write_text('{"trainingPerformed":false}')
    source_dir=tmp_path/'source';source_dir.mkdir()
    pixel={c:{'iou':.8,'dice':.9,'precision':.9,'recall':.9} for c in ('wall','window')}
    generated=source_dir/'generated-sources';generated.mkdir();pixels=np.zeros((8,8),np.uint8);Image.fromarray(pixels).save(generated/'synth-400001.png')
    report={'models':{'selected':'a','candidate':'b'},'sources':[{'id':'case','group':'house'},
            {'id':'ghai-synthetic-400001','group':'400001','kind':'synthetic','imageSha256':hashlib.sha256(pixels.tobytes()).hexdigest()}],
            'aggregates':[{'model':m,'kind':'real_geometry_rendered','method':'production','pixel':pixel,'validReconstructionFraction':1} for m in ('selected','candidate')],
            'rows':[],'errors':[]}
    (source_dir/'results.json').write_text(json.dumps(report));(source_dir/'summary.md').write_text('Generated contract fixture')
    module.publish(source_dir,tmp_path/'published')
    gate=json.loads((tmp_path/'published/current-data-gates.json').read_text())
    assert not gate['evaluationPassed'] and not gate['trainingAuthorized'] and not gate['promotionAllowed']
    assert (source_dir/'inspection.html').exists()
    from ghai.benchmark.manifest import assert_training_disjoint
    from types import SimpleNamespace
    ex=SimpleNamespace(exampleId='ghai-synthetic-400001',dataset='ghai-synthetic',sourceId='400001',metadata={})
    with pytest.raises(ValueError,match='Benchmark leakage'):
        assert_training_disjoint([(generated/'synth-400001.png',None,ex)],manifests=tmp_path/'ai/benchmarks/manifests')
