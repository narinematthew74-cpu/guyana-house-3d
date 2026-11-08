from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5c_train import run
if __name__=='__main__':run()
