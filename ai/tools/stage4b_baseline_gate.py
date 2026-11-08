from pathlib import Path
import argparse,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.pilots.baseline import verify
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--actual',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();r=verify(a.actual,a.output);print(json.dumps({'passed':r['passed'],'comparedCases':r['comparedCases'],'errors':r['errors'][:10]},indent=2));sys.exit(0 if r['passed'] else 1)
