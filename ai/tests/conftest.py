import sys
from pathlib import Path

import pytest

AI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AI))
FIXTURES = AI / "tests" / "fixtures"
NOW = "2026-09-29T00:00:00+00:00"
SHEETS = {
    "demo-0001-L0.png": {"planId": "demo-0001", "sheetId": "demo-0001-L0", "level": "L0", "metresPerPixel": 0.02},
    "demo-0001-L1.png": {"planId": "demo-0001", "sheetId": "demo-0001-L1", "level": "L1", "metresPerPixel": 0.02},
}


@pytest.fixture
def cvat_xml() -> str:
    return (FIXTURES / "cvat_two_storey.xml").read_text(encoding="utf-8")


@pytest.fixture
def converted(cvat_xml):
    from ghai.cvat import convert_cvat_xml

    return convert_cvat_xml(cvat_xml, SHEETS)


@pytest.fixture
def plan(converted):
    from ghai.normalize import normalize

    return normalize(converted.annotations, "demo-0001", now=NOW)


def human_sheet(objects, width=500, height=400, **kw):
    from ghai.schemas import SheetAnnotation

    base = {
        "planId": "t-0001",
        "sheetId": "t-0001-L0",
        "image": {"file": "t.png", "width": width, "height": height},
        "taxonomyVersion": "1.0.0",
        "producedBy": {"kind": "human", "name": "test"},
        "objects": objects,
        "metresPerPixel": 0.02,
    }
    base.update(kw)
    return SheetAnnotation.model_validate(base)


def obj(id_, label, gtype, points, **attrs):
    return {"id": id_, "label": label, "geometry": {"type": gtype, "points": points}, "attributes": attrs}
