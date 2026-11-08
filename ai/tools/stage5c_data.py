from pathlib import Path
import argparse
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5c_data import initialize,audit
if __name__=='__main__':
    p=argparse.ArgumentParser(description='Stage 5C source checkpoint/read-only dataset audit; does not train')
    p.add_argument('action',choices=['initialize','audit']);a=p.parse_args()
    initialize() if a.action=='initialize' else audit()
