from pathlib import Path
import argparse
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.evaluate import evaluate

if __name__=='__main__':
    p=argparse.ArgumentParser(description='Frozen official CubiCasa test evaluation; no training or model promotion.')
    p.add_argument('--converted',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--production-only',action='store_true');p.add_argument('--max-seconds',type=int,default=2400)
    p.add_argument('--model-id',action='append')
    a=p.parse_args();evaluate(a.converted,a.output,include_pilot=not a.production_only,max_seconds=a.max_seconds,model_ids=a.model_id)
