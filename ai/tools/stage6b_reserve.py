"""Reserve unseen official test sources by metadata hash, before parameter freeze."""
from pathlib import Path
import sys,json,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage6b import *
from ghai.realworld.stage5e_data import CONVERTED
if __name__=='__main__':
    assert not (WORK/'frozen.json').exists();seen=set();audited={}
    def collect(v):
        if isinstance(v,dict):
            if isinstance(v.get('sourceId'),str):seen.add(v['sourceId'])
            for x in v.values():collect(x)
        elif isinstance(v,list):
            for x in v:collect(x)
    # Results contain actually evaluated examples; avoid inventory/readiness lists of all 5,000 sources.
    for stage in ['stage5b','stage5c','stage5d','stage5e','stage5f','stage5g','stage6a']:
        for path in (ROOT/'.verification'/stage).rglob('results.json'):
            collect(read(path));audited[path.relative_to(ROOT).as_posix()]=sha(path)
    for phase in ['validation','evaluation']:collect(read(PREPARED/(phase+'.json')))
    pools=read(ROOT/'.verification/stage5e/pools.json');collect(pools)
    objects=[json.loads(s) for s in (ROOT/'.verification/stage5d/objects-v1/objects.jsonl').read_text(encoding='utf8').splitlines()]
    examples={json.loads(s)['sourceId']:json.loads(s) for s in (CONVERTED/'examples.jsonl').read_text(encoding='utf8').splitlines()}
    candidates=[o for o in objects if o['officialSplit']=='test' and o['sourceId'] not in seen and not o['knownDuplicateFamily'] and not o['reserved64'] and all(examples[o['sourceId']]['metadata']['classEligible'].values()) and o['image']['width']*o['image']['height']<=12000000]
    selected=[]
    for style in sorted({o['sourceId'].split('/')[0] for o in candidates}):
        group=sorted((o for o in candidates if o['sourceId'].split('/')[0]==style),key=lambda o:hashlib.sha256(('stage6b-unseen-v1:'+o['sourceId']).encode()).hexdigest())
        assert len(group)>=4;selected+=group[:4]
    assert len(selected)==12
    dump(WORK/'unseen-reservation.json',{'rows':selected,'priorResultHashes':audited,'excludedPreviouslyObservedSources':len(seen),
        'selection':'Four per style; SHA256 stage6b-unseen-v1:sourceId, official test, all classes eligible, known duplicate families excluded. Metadata-only selection before freeze.',
        'license':'CC BY-NC-SA 4.0; research only','trainingAllowed':False,'finalTestManifestModified':False,
        'limitation':'Unseen means absent from archived prior result source IDs, not a newly acquired external domain. Duplicate audit is the existing validated source-family audit; unknown duplicates remain possible.'})
    print('Reserved',len(selected),'previously unevaluated sources; audited',len(audited),'prior results')
