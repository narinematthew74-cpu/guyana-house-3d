"""Reviewer-authored oracle plans. No neural inference or training is performed."""
import copy
import json
from pathlib import Path
import pytest
from shapely.geometry import Polygon, mapping, shape
from ghai.schemas import SheetAnnotation
from ghai.normalize import normalize
from ghai.to_house import to_house
from ghai.realworld.stage7b_scene import ArchitecturalScene, SceneObject, Provenance
from ghai.realworld.stage7c_instances import reconstruct_instances
from ghai.nn import runs

ASSET=Path(__file__).resolve().parents[2]/'frontend/src/lib/__tests__/independent-fixtures/independent-plans.json'
DRAWING=json.loads(ASSET.read_text())['sourceDrawing']

def oracle_annotation(mpp):
    objects=[{'id':'perimeter','label':'wall','geometry':{'type':'polyline','points':[[20,20],[630,20],[630,380],[20,380],[20,20]]},'attributes':{'wallType':'exterior','thicknessPx':5}}]
    for region in DRAWING['regions']:
        if region['kind']=='legitimate':objects.append({'id':region['id'],'label':'room','geometry':{'type':'polygon','points':region['polygon']},'attributes':{'name':region['name']}})
    ann=SheetAnnotation.model_validate({'houseId':'independent-source','documentId':'independent-source-L0','level':'L0','image':{'file':'independent-synthetic.png','width':660,'height':400},'taxonomyVersion':'1.0.0','producedBy':{'kind':'human','name':'independent synthetic author'},'metresPerPixel':mpp,'objects':objects})
    return ann

@pytest.mark.parametrize('mpp,expected_exported',[(.01,3),(.02,4),(.04,4)])
def test_oracle_rooms_expose_existing_physical_area_filter_without_fabricating_recovery(mpp,expected_exported):
    ann=oracle_annotation(mpp)
    plan=normalize([ann],now='2026-11-09T00:00:00Z')
    result=to_house(plan,now='2026-11-09T00:00:00Z')
    assert len(plan.rooms)==DRAWING['groundTruthSemanticRooms']==4
    assert len(result.house['rooms'])==expected_exported
    assert any('too small' in w.lower() for w in result.warnings)==(mpp==.01)
    assert not any('ink' in r['name'].lower() for r in result.house['rooms'])
    # This is a documented limitation, not a requirement that the current fix recovers it.

@pytest.mark.parametrize('mpp',[.01,.02,.04])
def test_oracle_tiny_legitimate_space_and_noise_both_survive_as_unresolved_evidence(mpp):
    provenance=Provenance(kind='model',source_id='independent-authored-candidates',model_sha256='no-neural-inference',license='synthetic regression only',evidence_refs=['independent-plans.json'])
    nodes=[SceneObject(id=r['id'],kind='room',taxonomy_id='room.unknown',geometry=mapping(Polygon(r['polygon'])),frame_id='authored-pixels',provenance=provenance,attributes={'wallBoundarySupport':.9}) for r in DRAWING['regions']]
    scene=ArchitecturalScene(source_id='independent-authored-candidates',image_sha256='authored-not-inferred',frame_id='authored-pixels',image_size=(660,400),source_to_house={},nodes=nodes)
    baseline={'house':{'walls':[],'openings':[],'rooms':[{'id':r['id'],'name':r['name'],'polygon':[[x*mpp,y*mpp] for x,y in r['polygon']]} for r in DRAWING['regions'] if r['id'] not in ('cleaner-cubby','ink-noise')]},'context':{'mpp':mpp,'origin':[0,0],'matrix':[[1,0,0],[0,1,0],[0,0,1]]}}
    frozen=copy.deepcopy(baseline)
    result=reconstruct_instances(scene,baseline)
    assert baseline==frozen and result.structural_house==baseline['house']
    assert len(result.entities)==3 and len(result.candidates)==5
    for id_ in ['cleaner-cubby','ink-noise']:
        candidate=next(c for c in result.candidates if c.id==id_)
        assert candidate.status=='review'
        assert candidate.evidence['assignmentReason']=='no-surviving-baseline-room'
        assert shape(candidate.geometry.model_dump()).equals(Polygon(next(r['polygon'] for r in DRAWING['regions'] if r['id']==id_)))
        assert not any(id_ in e.source_candidate_ids for e in result.entities)


def record(root,name,license_class):
    folder=root/name;folder.mkdir()
    (folder/'run.json').write_text(json.dumps({'status':'evaluated','lineage':{'licenceClass':license_class}}))
    (folder/'model.pt').write_bytes(('inert independent selection fixture '+name).encode())
    return folder


def test_missing_pin_refuses_newer_research_run_and_leaves_all_files_unchanged(tmp_path,monkeypatch):
    monkeypatch.setattr(runs,'RUNS_DIR',tmp_path);monkeypatch.delenv('GHAI_MODEL_RUN',raising=False)
    record(tmp_path,'R20250101-release','commercial_compatible')
    record(tmp_path,'R20261109-experiment','research_only')
    before={p.relative_to(tmp_path):p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    with pytest.raises(FileNotFoundError):runs.resolve_inference()
    assert {p.relative_to(tmp_path):p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}==before


def test_explicit_override_and_tampered_pin_never_silently_select_another_run(tmp_path,monkeypatch):
    monkeypatch.setattr(runs,'RUNS_DIR',tmp_path);monkeypatch.delenv('GHAI_MODEL_RUN',raising=False)
    release=record(tmp_path,'R20250101-release','commercial_compatible')
    experiment=record(tmp_path,'R20261109-experiment','research_only')
    runs.select_model(release.name);pin=(tmp_path/'active-model.json').read_bytes()
    assert runs.resolve_inference(experiment.name)==experiment
    assert (tmp_path/'active-model.json').read_bytes()==pin
    (release/'model.pt').write_bytes(b'corrupt checkpoint fixture')
    with pytest.raises(ValueError,match='changed'):runs.resolve_inference()
    assert (tmp_path/'active-model.json').read_bytes()==pin


def independent_trace_payload():
    """Real pipeline instrumentation over authored labels, not predicted images."""
    import hashlib
    from ghai.recognition_trace import extraction_trace, record_candidate, build_trace, validate_trace
    ann=oracle_annotation(.01);plan=normalize([ann],now='2026-11-09T00:00:00Z');decisions=[]
    converted=to_house(plan,now='2026-11-09T00:00:00Z',room_trace=decisions)
    assert not converted.errors
    extracted=extraction_trace();extracted.update(rawComponents=4,afterMorphology=4,afterClosure=4)
    for i,r in enumerate((r for r in DRAWING['regions'] if r['kind']=='legitimate'),1):
        xs,ys=zip(*r['polygon'])
        record_candidate(extracted,i,[min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)],stage='extraction',reason='extracted',points=r['polygon'],source_object_id=r['id'])
    trace=build_trace(extracted,ann,plan,decisions,meta={'cx':0,'cy':0,'f':1,'sourceSize':[660,400],'sourceToPrepared':[[1,0,0],[0,1,0],[0,0,1]]},prepared_shape=(400,660),crop_shape=(400,660),reconstructed_count=len(converted.house['rooms']))
    validate_trace(trace)
    sheet={'documentId':ann.documentId,'sourceDocument':'independent synthetic oracle-room plan','sourceHash':hashlib.sha256(ASSET.read_bytes()).hexdigest(),'sourcePage':1,'sourceView':'L0','coordinateFrame':'prepared-sheet-pixels','width':660,'height':400,'modelVersion':'authored-labels-no-neural-model','pipelineVersion':'independent-oracle/1','objects':[{'id':o.id,'label':o.label,'confidence':None,'geometry':o.geometry.model_dump(),'attributes':o.attributes} for o in ann.objects],'reconstruction':converted.review_frames[0],'recognitionTrace':trace}
    return {'scope':'Injected authored labels and trace; no neural model, no real-plan accuracy claim.','house':converted.house,'review':{'schemaVersion':1,'sheets':[sheet],'examples':[]}}


def test_actual_python_trace_matches_saved_cross_language_oracle_fixture():
    payload=independent_trace_payload();trace=payload['review']['sheets'][0]['recognitionTrace']
    assert trace['counts']['extracted']==trace['counts']['normalized']==4
    assert trace['counts']['reconstructed']==3
    tiny=next(c for c in trace['candidates'] if c['sourceObjectId']=='cleaner-cubby')
    assert tiny['status']=='excluded' and tiny['reason']=='below-reconstruction-area-limit'
    assert payload==json.loads((ASSET.parent/'independent-recognition-trace.json').read_text())
