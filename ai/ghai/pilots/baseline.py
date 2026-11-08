"""Strict semantic replay gate; differences in execution time never stand in for accuracy."""
import json
from pathlib import Path
from .data import ROOT,sha


def verify(actual,output):
    expected=ROOT/'.verification/stage4a/preprocessing-v1/results.json'
    a=json.loads(Path(actual).read_text());b=json.loads(expected.read_text());errors=[]
    if a['models']!=b['models'] or a['selectedModel']!=b['selectedModel']:errors.append('Model hashes or selection differ')
    if a['sources']!=b['sources']:errors.append('Evaluation source identities differ')
    if a['errors'] or len(a['rows'])!=352:errors.append('Incomplete/failed baseline cases')
    old={r['key']:r for r in b['rows']};new={r['key']:r for r in a['rows']}
    if set(old)!=set(new):errors.append('Evaluation case identities differ')
    for key in sorted(set(old)&set(new)):
        x,y=old[key],new[key]
        if x['confusion']!=y['confusion']:errors.append(f'Pixel confusion differs: {key}')
        # Stage 4A added a structural pass flag after the first run. Compare every
        # recorded original reconstruction field; permit additive diagnostics only.
        for field,value in x['reconstruction'].items():
            if y['reconstruction'].get(field)!=value:errors.append(f'Reconstruction differs: {key}/{field}')
        if x['actions']!=y['actions'] or x['captureTransform']!=y['captureTransform']:
            errors.append(f'Preprocessing differs: {key}')
    state=json.loads((ROOT/'.verification/stage4b/initial-state.json').read_text())
    for name,checksum in state['protected'].items():
        if sha(ROOT/name)!=checksum:errors.append(f'Protected input changed: {name}')
    result={'schema':'ghx.stage4b-baseline-gate/1','passed':not errors,'errors':errors,
            'comparedCases':len(new),'expectedSha256':sha(expected),'actualSha256':sha(Path(actual)),
            'expectedPath':str(expected),'actualPath':str(actual),'selected':state['selected'],
            'selectedMetrics':[r for r in a['aggregates'] if r['model']==a['selectedModel']],
            'comparison':'Exact case IDs, source identities, confusion counts, original reconstruction fields and preprocessing actions. Wall time excluded.'}
    Path(output).write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result
