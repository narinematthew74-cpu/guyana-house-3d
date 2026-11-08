from pathlib import Path
import argparse
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.cubicasa import validate

if __name__=='__main__':
    p=argparse.ArgumentParser(description='Validate official research-only sources; no training or partition reassignment.')
    p.add_argument('--raw',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--acquisition',type=Path,required=True);p.add_argument('--evaluation-count',type=int,default=64)
    a=p.parse_args();validate(a.raw,a.output,a.acquisition,evaluation_count=a.evaluation_count)
