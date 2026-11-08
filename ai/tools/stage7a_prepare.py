"""Generate research catalog and reserve unseen evaluation sources without inference."""
from pathlib import Path
import sys,json,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,read,dump,sha
from ghai.realworld.stage5e_data import CONVERTED
from ghai.realworld.stage7a_symbols import taxonomy,map_source,FAMILIES
WORK=ROOT/'.verification/stage7a'
def prepare():
    assert not (WORK/'frozen.json').exists(),'Already frozen; never overwrite the evaluated protocol'
    catalog=taxonomy();dump(ROOT/'ai/taxonomy/architectural-symbols.stage7a.v1.json',catalog)
    counts={};object_counts={};seen=set();audited={}
    examples={}
    for line in (CONVERTED/'examples.jsonl').open(encoding='utf8'):
        ex=json.loads(line);examples[ex['sourceId']]=ex
        for label,n in ex['metadata']['sourceCategoryCounts'].items():counts[label]=counts.get(label,0)+n
        for o in ex['objects']:object_counts[o['sourceLabel']]=object_counts.get(o['sourceLabel'],0)+1
    mappings=[{**map_source(label),'sourceGroupCount':n,'convertedPolygonPartCount':object_counts.get(label,0)} for label,n in sorted(counts.items())]
    ids={c['id'] for c in catalog['categories']};assert all(m['target'] in ids for m in mappings)
    dump(ROOT/'ai/taxonomy/cubicasa-stage7a-mapping.v1.json',{'schema':'ghx.source-taxonomy-map/1','taxonomyVersion':catalog['version'],
        'source':'Official CubiCasa5K, preserved Stage5B conversion v2','license':'CC BY-NC-SA 4.0; noncommercial research only',
        'examples':len(examples),'sourceSha256':sha(CONVERTED/'examples.jsonl'),'originalsModified':False,
        'warning':'Source group counts include containers, controls and decorative child groups. Counts are not independent object instances. Mapping does not add production classes or authorize training.',
        'mappings':mappings})
    lines=['# Architectural symbol catalog — Stage 7A','','Research vocabulary; no new model predictions or production classes. '+str(len(catalog['categories']))+' entries in 14 families. Unknown means unresolved, never absent.','',
        '## Coordinate and semantic contract','','Retain original source label, group identity, polygon parts and holes, source image hash, pixel coordinate frame, transforms, floor/view identity, scale status and licensing. Apertures, leaf artwork, spatial use and structural role are separate. Room labels alone do not establish enclosure. Materials, load-bearing roles, roof shape and floor connections require explicit evidence. Confidence is null unless calibrated; raw model scores must be labeled.','']
    for family,(definition,variants,confusions,geometry,conventions) in FAMILIES.items():
        lines += ['## '+family.replace('_',' ').title(),'',definition,'','Variants: unspecified, '+variants.replace('|',', ')+'.','','Conventions: '+conventions+'.','','Common confusions: '+confusions+'.','']
    lines += ['## Regional and source conventions','','Guyanese/Caribbean review should explicitly cover verandas, raised floors and undercrofts, exterior stairs, concrete columns, louver windows, timber partitions, and mixed metric/imperial dimensions. These are vocabulary requirements, not claims of validated regional recognition. No new permissioned regional corpus was available for this stage. Color does not consistently encode classes. Photographed/skewed, scanned, site, roof, elevation and multi-storey sheets require registration and view identification before geometric comparison.','',
        '## CubiCasa mapping','','The adjacent machine-readable mapping inventories every observed source group label, including unsupported decorative and UI groups. Native Door and Window polygons map to apertures, not inferred swing leaves. Outdoor subtypes retain outdoor status. OpenToBelow maps to a void. Placeholder appliances remain unknown. Original geometry stays in the unchanged conversion, referenced by its hash; no annotation is rewritten. Unknown/unspecified subtypes need review. Raw group counts and converted polygon-part counts must not be interpreted as unique architectural object counts.','',
        'Files: `ai/taxonomy/architectural-symbols.stage7a.v1.json`, `ai/taxonomy/cubicasa-stage7a-mapping.v1.json`. Existing `labels.v1.json` is unchanged. Research source rights remain CC BY-NC-SA 4.0; no commercial deployment authorization is inferred.']
    (ROOT/'docs/ARCHITECTURAL_SYMBOL_CATALOG.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    def collect(v):
        if isinstance(v,dict):
            if isinstance(v.get('sourceId'),str):seen.add(v['sourceId'])
            for x in v.values():collect(x)
        elif isinstance(v,list):
            for x in v:collect(x)
    for stage in ['stage5b','stage5c','stage5d','stage5e','stage5f','stage5g','stage6a','stage6b','stage6c']:
        for path in (ROOT/'.verification'/stage).rglob('results.json'):
            collect(read(path));audited[path.relative_to(ROOT).as_posix()]=sha(path)
    for path in [ROOT/'.verification/stage5e/pools.json',ROOT/'.verification/stage6b/unseen-reservation.json']+[ROOT/'.verification/stage5g/prepared-v3'/f'{p}.json' for p in ['validation','evaluation']]:
        collect(read(path));audited[path.relative_to(ROOT).as_posix()]=sha(path)
    objects=[json.loads(s) for s in (ROOT/'.verification/stage5d/objects-v1/objects.jsonl').read_text(encoding='utf8').splitlines()]
    candidates=[o for o in objects if o['officialSplit']=='test' and o['sourceId'] not in seen and not o['knownDuplicateFamily'] and not o['reserved64'] and all(examples[o['sourceId']]['metadata']['classEligible'].values()) and o['image']['width']*o['image']['height']<=12000000]
    selected=[]
    for style in sorted({o['sourceId'].split('/')[0] for o in candidates}):
        group=sorted((o for o in candidates if o['sourceId'].split('/')[0]==style),key=lambda o:hashlib.sha256(('stage7a-unseen-v1:'+o['sourceId']).encode()).hexdigest())
        assert len(group)>=4;selected+=group[:4]
    assert len(selected)==12
    dump(WORK/'reservation.json',{'rows':selected,'priorResultHashes':audited,'excludedPreviouslyObservedSources':len(seen),
        'selection':'Four per native style, official test, metadata SHA256 ordering stage7a-unseen-v1:sourceId; no result-based selection.',
        'trainingAllowed':False,'license':'CC BY-NC-SA 4.0; research only','limitations':'Unseen within existing authorized source, not external-domain or regional generalization; inherited duplicate-family exclusion cannot rule out every unknown near duplicate.'})
    print('Prepared',len(catalog['categories']),'symbols;',len(mappings),'source labels;',len(selected),'unseen drawings')
if __name__=='__main__':prepare()
