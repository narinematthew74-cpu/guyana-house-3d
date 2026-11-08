"""Explicit offline staging and gate inspection; deliberately no training command."""
import argparse
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);commands=p.add_subparsers(dest='command',required=True)
    s=commands.add_parser('ingest');s.add_argument('--raw',type=Path,required=True);s.add_argument('--output',type=Path,required=True);s.add_argument('--receipt',type=Path,required=True)
    g=commands.add_parser('gates');g.add_argument('--baseline',type=Path,required=True);g.add_argument('--candidate',type=Path,required=True);g.add_argument('--output',type=Path,required=True)
    d=commands.add_parser('audit');d.add_argument('--manifests',type=Path,nargs='+',required=True);d.add_argument('--output',type=Path,required=True)
    r=commands.add_parser('reconstruction');r.add_argument('--house',type=Path,required=True);r.add_argument('--footprint',type=Path);r.add_argument('--review',type=Path);r.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.command=='ingest':
        from .ingest import stage
        result=stage(a.raw,a.output,json.loads(a.receipt.read_text(encoding='utf-8')))
    elif a.command=='gates':
        from .gates import evaluate
        result=evaluate(json.loads(a.baseline.read_text()),json.loads(a.candidate.read_text()))
        a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2))
    elif a.command=='audit':
        from .audit import audit
        result=audit(a.manifests)
        a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2))
    else:
        from .reconstruction import quality,correction_effort
        result=quality(json.loads(a.house.read_text()),json.loads(a.footprint.read_text()) if a.footprint else None)
        if a.review:result['correctionEffort']=correction_effort(json.loads(a.review.read_text()))
        a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2,allow_nan=False))
    print(json.dumps(result,indent=2,allow_nan=False))
    return 0 if result.get('evaluationPassed',result.get('passed',result.get('valid',True))) else 1


if __name__=='__main__':raise SystemExit(main())
