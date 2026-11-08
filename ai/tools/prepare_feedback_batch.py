"""Build a private immutable training batch from trusted intake and full masks."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ghai.feedback_batch import prepare_batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intakes", required=True, type=Path)
    parser.add_argument("--decisions", required=True, type=Path)
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--masks", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    read = lambda p: json.loads(p.read_text(encoding="utf-8"))
    records, decisions = read(args.intakes), read(args.decisions)
    records = records if isinstance(records, list) else records["records"]
    decisions = decisions if isinstance(decisions, list) else decisions["decisions"]
    manifest = prepare_batch(records, decisions, read(args.ledger), read(args.masks), args.output, mask_root=args.masks.parent)
    # Commit frozen claims for the next batch only after the complete immutable
    # batch succeeds. A temporary sibling + replace prevents a partial JSON ledger.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.ledger.parent,
            prefix="feedback-ledger-", suffix=".tmp", delete=False) as file:
        json.dump(manifest["splitLedger"], file, sort_keys=True, allow_nan=False)
        temporary = Path(file.name)
    try:
        os.replace(temporary, args.ledger)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps({"batchSha256": manifest["batchSha256"], "examples": len(manifest["examples"]), "output": str(args.output)}))


if __name__ == "__main__":
    main()
