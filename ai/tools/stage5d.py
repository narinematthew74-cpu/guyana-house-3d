"""Stage 5D read-only diagnostics; no training or deployment commands."""
from pathlib import Path
import argparse
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import WORK, audit, export_objects

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['audit', 'export'])
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    output = args.output or WORK/('evaluation-audit-v1' if args.action == 'audit' else 'objects-v1')
    result = (audit if args.action == 'audit' else export_objects)(output)
    print('Completed', args.action, output, 'without training or production changes')
