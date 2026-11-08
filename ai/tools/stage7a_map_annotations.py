"""Create a separate, research-only taxonomy view; leave native files untouched."""
from pathlib import Path
import sys,json,collections
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read,dump,sha
from ghai.realworld.stage7a_symbols import map_source,taxonomy
WORK=ROOT/'.verification/stage7a'
if __name__=='__main__':
    source=CONVERTED/'examples.jsonl';validation=read(CONVERTED/'validation.json')
    assert validation['passed'] and sha(source)==validation['examplesSha256']
    output=WORK/'mapped-annotations.jsonl';ids={c['id'] for c in taxonomy()['categories']};splits=collections.Counter();classes=collections.Counter();count=0
    with output.open('x',encoding='utf8') as target:
        for line in source.open(encoding='utf8'):
            ex=json.loads(line);objects=[]
            for obj in ex['objects']:
                mapped=map_source(obj['sourceLabel']);assert mapped['target'] in ids
                # Reuse geometry verbatim, including multipart identity, holes and original pixel coordinates.
                objects.append({'id':obj['id'],'taxonomyId':mapped['target'],'sourceLabel':obj['sourceLabel'],
                    'originalClass':obj['cls'],'geometry':obj['geometry'],'attributes':obj['attributes'],
                    'mappingBasis':mapped['basis'],'reviewStatus':'needs_review','confidence':None})
                classes[mapped['target']]+=1
            row={'schema':'ghx.stage7a-mapped-annotation/1','taxonomyVersion':'7a.1','exampleId':ex['exampleId'],'sourceId':ex['sourceId'],
                'split':ex['split'],'datasetGroup':'research_only','trainingAuthorized':False,'commercialUse':'not_allowed',
                'license':ex['metadata']['license'],'image':ex['image'],'sourceImageSha256':ex['metadata']['sourceImageSha256'],
                'sourceAnnotationSha256':ex['metadata']['annotationSha256'],'sourceJsonlSha256':validation['examplesSha256'],
                'coordinatePolicy':ex['metadata']['coordinatePolicy'],'physicalScale':'unknown','objects':objects}
            target.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n');splits[ex['split']]+=1;count+=1
    # Independent streamed round trip verifies complete coverage and unchanged geometry, attributes and split identity.
    with source.open(encoding='utf8') as left,output.open(encoding='utf8') as right:
        from itertools import zip_longest
        for raw,mapped in zip_longest(left,right):
            assert raw is not None and mapped is not None
            a,b=json.loads(raw),json.loads(mapped);assert a['sourceId']==b['sourceId'] and a['split']==b['split']
            assert len(a['objects'])==len(b['objects'])
            for x,y in zip(a['objects'],b['objects']):
                for field in ('id','sourceLabel','geometry','attributes'):assert x[field]==y[field]
    assert sha(source)==validation['examplesSha256']
    dump(WORK/'mapping-validation.json',{'passed':True,'examples':count,'objectParts':sum(classes.values()),'splits':dict(splits),
        'taxonomyIds':dict(classes),'sourceSha256':validation['examplesSha256'],'outputSha256':sha(output),
        'originalGeometryAndAttributesPreserved':True,'trainingAuthorized':False,'originalsModified':False,
        'note':'Existing validated 4976-example conversion only. Rejected or supplementary examples remain excluded. This is a semantic view, not new recognition or a training dataset.'})
    print('Mapped and round-trip verified',count,'examples and',sum(classes.values()),'polygon parts')
