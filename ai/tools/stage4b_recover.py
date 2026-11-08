from pathlib import Path
import argparse,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.pilots.recover import recover
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--session-directory',type=Path,required=True);a=p.parse_args();r=recover(a.session_directory);print(json.dumps({k:r.get(k) for k in ('id','status','error','recoveredForEvaluation','modelSha256')},indent=2))
