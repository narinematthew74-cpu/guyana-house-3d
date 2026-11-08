from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import WORK
from ghai.realworld.stage5d_viewer import build
if __name__ == '__main__':
    build(Path(sys.argv[1]) if len(sys.argv)>1 else WORK/'inspection-v1')
    print('Offline object-error viewer prepared')
