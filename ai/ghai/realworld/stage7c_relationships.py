"""Map evidence graph references to semantic identities, without selecting rooms."""
from .stage7b_scene import identity

def remap_relationships(scene,document):
    owners={}
    for e in document.entities:
        if e.status in ('rejected','review'):continue
        for candidate in e.source_candidate_ids:owners.setdefault(candidate,[]).append(e.id)
    room_ids={n.id for n in scene.nodes if n.kind=='room'}
    retained=[];edges={}
    for edge in scene.relationships:
        mapped=[];reason=None
        for key in edge.objects:
            targets=owners.get(key,[]) if key in room_ids else [key]
            if len(targets)!=1:reason='no-unique-active-semantic-owner';break
            mapped.append(targets[0])
        if len(set(mapped))!=len(mapped):reason='relationship-collapses-within-one-semantic-space'
        if reason:
            retained.append({'sourceRelationshipId':edge.id,'reason':reason,'original':edge.model_dump(mode='json')});continue
        key=identity('semantic-relation',document.source_id,[edge.kind,mapped])
        if key not in edges:edges[key]={'id':key,'kind':edge.kind,'objects':mapped,'frameId':document.frame_id,'sourceRelationshipIds':[],
            'reviewStatus':'needs_review','calibratedConfidence':None,'evidence':edge.evidence,'provenance':edge.provenance.model_dump(mode='json')}
        edges[key]['sourceRelationshipIds'].append(edge.id)
    known={n.id for n in scene.nodes if n.kind!='room'}|{e.id for e in document.entities}
    assert all(set(e['objects'])<=known for e in edges.values())
    return {'schema':'ghx.semantic-relations/7c.1','sourceId':document.source_id,'edges':list(edges.values()),'retainedUnresolved':retained,
        'interpretation':'Inherited uncalibrated geometric hypotheses; not ground-truth adjacency. No new physical partitions or automatic room decisions.'}
