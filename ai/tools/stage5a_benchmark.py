from pathlib import Path
import argparse
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.architecture.benchmark import run

if __name__=='__main__':
    p=argparse.ArgumentParser(description='Geometry-only research comparison; no training or production changes.')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--oracle-count',type=int,default=12)
    a=p.parse_args();run(a.output,oracle_count=a.oracle_count)
