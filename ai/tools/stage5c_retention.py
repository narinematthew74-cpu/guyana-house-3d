"""Reuse the fixed rendered/synthetic evaluator; never invokes training."""
from pathlib import Path
import argparse
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5c_data import ROOT,WORK,assert_protected,dump
from ghai.pilots.evaluate import evaluate

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path);a=p.parse_args()
    initial=assert_protected();parent=ROOT/'ai/experiments/stage5c';parent.mkdir(parents=True,exist_ok=True)
    if a.candidate:
        path=a.candidate.resolve();record=json.loads((path/'run.json').read_text())
        assert path.parent==parent and record['researchOnly'] and not record['promotionAllowed']
        session={'experiments':[{'id':path.name,'modelSha256':record['modelSha256']}],'stopped':None}
        name='retention-candidate-session.json';output=WORK/'candidate-retention-v1';ids=[path.name]
    else:
        session={'experiments':[],'stopped':None};name='retention-baseline-session.json'
        output=WORK/'baseline-retention-v1';ids=[initial['selected']['runId']]
    if (parent/name).exists():raise FileExistsError('Session already frozen')
    dump(parent/name,session)
    evaluate(ROOT/'.verification/stage4b/data-audit/data.json',parent/name,output,model_ids=ids)
    assert_protected()
