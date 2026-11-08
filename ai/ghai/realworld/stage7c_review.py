"""Transactional review of disposable research documents, never production projects."""
import copy,datetime,json,math
from pathlib import Path
from shapely.geometry import shape,mapping,LineString
from shapely.ops import split
from shapely import union_all
from .stage7c_instances import InstanceDocument,SpatialEntity,surfaces_for
from .stage7b_scene import identity

def start(document):
    return {'schema':'ghx.research-review/7c.1','document':document.model_dump(mode='json'),'undo':[],'redo':[],'audit':[],
            'stage3ReviewStore':None,'trainingApproved':False}

def apply(state,action,ids=(),line=None,stage3_store=None):
    out=copy.deepcopy(state);doc=InstanceDocument.model_validate(out['document']);now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    if action in ('undo','redo'):
        source,dest=('undo','redo') if action=='undo' else ('redo','undo')
        if not out[source]:raise ValueError('No history available')
        out[dest].append({'document':out['document'],'stage3ReviewStore':out['stage3ReviewStore']})
        prior=out[source].pop();out.update(prior)
    else:
        if action not in ('confirm','reject','split','merge','open_space'):raise ValueError('Unsupported review action')
        ids=list(dict.fromkeys(ids));by_id={e.id:e for e in [*doc.entities,*doc.candidates]}
        if not ids or not set(ids)<=set(by_id):raise ValueError('Select existing regions')
        selected=[by_id[i] for i in ids]
        if action!='merge' and len(selected)!=1:raise ValueError('Select one region')
        if action=='merge' and len(selected)<2:raise ValueError('Select at least two regions')
        geoms=[shape(e.geometry.model_dump()) for e in selected]
        if any(not g.is_valid for g in geoms):raise ValueError('Invalid geometry retained; edit source coordinates first')
        outputs=[]
        if action=='split':
            if not line or len(line)!=2:raise ValueError('Draw a two-point split line')
            if any(len(p)!=2 or any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in p) for p in line):raise ValueError('Finite two-dimensional split points required')
            cutter=LineString(line)
            if cutter.is_empty or cutter.length==0:raise ValueError('Nonzero split line required')
            parts=[]
            for p in ([geoms[0]] if geoms[0].geom_type=='Polygon' else geoms[0].geoms):parts+=list(split(p,cutter).geoms)
            original_parts=1 if geoms[0].geom_type=='Polygon' else len(geoms[0].geoms)
            if len(parts)<=original_parts:raise ValueError('Line must cross a region; no fabricated partition')
            outputs=parts
        elif action=='merge':outputs=[union_all(geoms)]
        elif action!='reject':outputs=geoms
        # Rejected originals remain in the history; candidate evidence never disappears.
        for e in doc.entities:
            if e.id in ids:e.status='rejected';e.history.append({'action':action,'at':now})
        for e in doc.candidates:
            if e.id in ids:e.history.append({'action':action,'at':now});e.status='rejected' if action=='reject' else 'review'
        for i,g in enumerate(outputs):
            old=selected[0];same=action in ('confirm','open_space') and old in doc.entities
            key=old.id if same else identity('review-room',doc.source_id,[ids,action,len(out['audit']),i])
            prov=old.provenance.model_copy(update={'kind':'user_correction','correction_id':identity('event',doc.source_id,[len(out['audit']),action,ids]),'evidence_refs':ids})
            new=SpatialEntity(id=key,kind='ArchitecturalSpace' if action=='open_space' else 'ArchitecturalRoom',geometry=mapping(g),
                source_candidate_ids=sorted({c for e in selected for c in e.source_candidate_ids}),provenance=prov,frame_id=doc.frame_id,status='confirmed',
                name='Reviewed open space' if action=='open_space' else 'Reviewed room',history=[*old.history,{'action':action,'at':now}],
                evidence={'userReviewed':True,'physicalWallsCreated':False,'parentIds':ids})
            if same:doc.entities=[new if e.id==key else e for e in doc.entities]
            else:doc.entities.append(new)
        doc.surfaces=[s for e in doc.entities for s in surfaces_for(e)]
        doc=InstanceDocument.model_validate(doc.model_dump())
        assert doc.structural_house==state['document']['structural_house']
        out['undo'].append({'document':out['document'],'stage3ReviewStore':out['stage3ReviewStore']});out['redo']=[]
        out['document']=doc.model_dump(mode='json');out['stage3ReviewStore']=copy.deepcopy(stage3_store)
    InstanceDocument.model_validate(out['document'])
    out['audit'].append({'action':action,'ids':list(ids),'at':now,'trainingApproved':False})
    return out

def save_new(path,state):
    """Explicit snapshot; refuse overwriting existing evidence or accepting project formats."""
    if state.get('schema')!='ghx.research-review/7c.1' or state.get('trainingApproved') is not False:raise ValueError('Research-only review required')
    InstanceDocument.model_validate(state['document'])
    encoded=json.dumps(state,allow_nan=False)
    with Path(path).open('x',encoding='utf8') as f:f.write(encoded)

def load(path):
    s=json.loads(Path(path).read_text(encoding='utf8'))
    if s.get('schema')!='ghx.research-review/7c.1' or s.get('trainingApproved') is not False:raise ValueError('Not a research review')
    InstanceDocument.model_validate(s['document']);return s
