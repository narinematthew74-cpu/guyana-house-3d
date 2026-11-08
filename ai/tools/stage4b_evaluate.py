from pathlib import Path
import argparse,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.pilots.evaluate import evaluate
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--session',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--models',nargs='+')
    a=p.parse_args();evaluate(a.data,a.session,a.output,model_ids=a.models)
