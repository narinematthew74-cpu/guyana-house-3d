"""Reference eligibility only, never prediction-based test selection."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT,CONVERTED,read,dump,sha
from ghai.realworld.stage7a_evaluation import truth_rooms
from ghai.datasets.example import TrainingExample
W=ROOT/'.verification/stage7c'
if __name__=='__main__':
    reservation=read(W/'final.json');wanted={r['sourceId'] for r in reservation['rows']};rows=[]
    for s in (CONVERTED/'examples.jsonl').open(encoding='utf8'):
        o=json.loads(s)
        if o['sourceId'] not in wanted:continue
        e=TrainingExample.model_validate_json(s);truth,invalid=truth_rooms(e)
        rows.append({'sourceId':e.sourceId,'eligible':not bool(invalid),'invalidObjectIds':invalid,'validGroupedSpaces':len(truth),
            'classEligibility':o['metadata']['classEligible'],'policy':'Any invalid native room polygon excludes room scoring for ALL variants; not replaced; retained for diagnostics.'})
    assert len(rows)==18
    dump(W/'reference-eligibility.json',{'rows':rows,'sourceSha256':sha(CONVERTED/'examples.jsonl'),
        'timing':'Triggered by reference validation failure at reserved case 005. No thresholds or reservation changed; remaining references audited before further inference.'})
    print([(r['sourceId'],r['eligible']) for r in rows])
