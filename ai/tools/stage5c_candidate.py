"""Only evaluate the completed research candidate on the frozen original drawings."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5c_data import WORK,CONVERTED,assert_protected
from ghai.realworld.evaluate import evaluate

if __name__=='__main__':
    assert_protected();candidate=json.loads((WORK/'candidate.json').read_text())
    evaluate(CONVERTED,WORK/'candidate-real-v1',include_pilot=False,profile=True,
             extra_model_dirs=[Path(candidate['directory'])],model_ids=[candidate['runId']])
    assert_protected()
