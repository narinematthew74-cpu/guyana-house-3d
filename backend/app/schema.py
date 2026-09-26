"""Machine-readable contract: the JSON Schema of a saved project document.

    python -m app.schema           # create contract/project.schema.json if missing, else check it is current
    python -m app.schema --write   # (re)write it after changing app/models.py

The schema is generated from the Pydantic models (app/models.py), which mirror
the canonical TypeScript types. tests/test_contract.py fails when the
committed file is out of date. See docs/CONTRACT.md.
"""

import json
import sys
from pathlib import Path

from .models import ProjectDocument

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "contract" / "project.schema.json"


def project_document_schema() -> dict:
    schema = ProjectDocument.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$comment"] = "Generated from backend/app/models.py by `python -m app.schema --write`. Do not edit by hand."
    return schema


def render() -> str:
    return json.dumps(project_document_schema(), indent=2, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--write" in argv or not SCHEMA_PATH.exists():
        SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
        SCHEMA_PATH.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {SCHEMA_PATH}")
        return 0
    if SCHEMA_PATH.read_text(encoding="utf-8") != text:
        print(f"{SCHEMA_PATH} is out of date; run: python -m app.schema --write")
        return 1
    print(f"{SCHEMA_PATH} is current")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
