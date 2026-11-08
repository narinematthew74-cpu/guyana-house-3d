"""Offline Stage 5A tools. No train, download, model-selection or production-apply command."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest='command', required=True)
    ingest = commands.add_parser('ingest')
    ingest.add_argument('--raw', type=Path, required=True)
    ingest.add_argument('--receipt', type=Path, required=True)
    ingest.add_argument('--output', type=Path, required=True)
    ingest.add_argument('--references', type=Path, nargs='*', default=[])
    inspect = commands.add_parser('inspect')
    inspect.add_argument('--house', type=Path, required=True)
    inspect.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if args.command == 'ingest':
        from ghai.architecture.intake import ingest
        result = ingest(args.raw, args.output, json.loads(args.receipt.read_text(encoding='utf-8')), args.references)
    else:
        from ghai.architecture.reasoning import propose
        if args.output.exists():
            raise FileExistsError('Use a new inspection output')
        result = propose(json.loads(args.house.read_text(encoding='utf-8')))
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(result,indent=2,allow_nan=False), encoding='utf-8')
    print(json.dumps(result,indent=2,allow_nan=False))


if __name__ == '__main__':
    main()
