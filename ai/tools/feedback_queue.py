"""Review exported cloud intake offline; never trains or writes segmentation masks."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ghai.feedback import build_queue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("intakes", type=Path, help="JSON array exported by a trusted database operator")
    parser.add_argument("--decisions", type=Path, help="separate independent curator decisions JSON array")
    parser.add_argument("--ledger", type=Path, required=True, help="persistent house/source split ledger, created if absent")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    read = lambda path: json.loads(path.read_text(encoding="utf-8"))
    report, ledger = build_queue(read(args.intakes), read(args.decisions) if args.decisions else [], read(args.ledger) if args.ledger.exists() else None)
    for path, value in ((args.ledger, ledger), (args.report, report)):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
        temporary.replace(path)
    print(json.dumps(report["counts"]))
    print("Candidate queue only; no training-ready data or model changes.")


if __name__ == "__main__":
    main()
