import sys
from pathlib import Path

import pytest

AI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AI))
FIXTURES = AI / "tests" / "fixtures"
NOW = "2026-09-29T00:00:00+00:00"
SHEETS = {
    "demo-0001-L0.png": {"houseId": "demo-0001", "documentId": "demo-0001-L0", "level": "L0", "metresPerPixel": 0.02},
    "demo-0001-L1.png": {"houseId": "demo-0001", "documentId": "demo-0001-L1", "level": "L1", "metresPerPixel": 0.02},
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
        "houseId": "t-0001",
        "documentId": "t-0001-L0",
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


# --- registry helpers (pydantic only) ----------------------------------------------------

def tiny_png(w=3, h=2, value=255) -> bytes:
    """A valid greyscale PNG without Pillow."""
    import struct
    import zlib

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + bytes([value]) * w for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


SOURCE = {
    "sourceId": "SRC-0001", "sourceType": "user_provided", "name": "Owner R.S.", "owner": "R.S.", "permissionStatus": "granted_written",
    "license": "Written permission: training and commercial use", "commercialUseAllowed": True, "trainingUseAllowed": True,
}


def form(files, **over):
    f = {
        "sourceId": "SRC-0001", "permissionStatus": "granted_written", "license": "Written permission: training and commercial use",
        "commercialUseAllowed": True, "trainingUseAllowed": True, "acquisitionDate": "2026-09-30", "country": "GY", "region": "georgetown",
        "storeys": 1, "buildingType": "detached_house",
        "documents": [{"file": str(p), "kind": "floor_plan", "level": "L0", "redaction": {"status": "none_found"}} for p in files],
    }
    f.update(over)
    return f


def house_record(hid="HP-000001", n_docs=1, **over) -> dict:
    """A valid house record (no files needed) for schema/registry/split tests."""
    import hashlib

    from ghai.schemas import house_checksum

    docs = []
    for i in range(1, n_docs + 1):
        sha = hashlib.sha256(f"{hid}-{i}".encode()).hexdigest()
        docs.append({"documentId": f"{hid}-D{i:02d}", "kind": "floor_plan" if i == 1 else "elevation", "level": "L0" if i == 1 else None,
                     "originalFilename": f"{hid}-{i}.png", "sourceFile": f"houses/{hid}/source/{hid}-D{i:02d}.png", "fileType": "png", "sha256": sha, "bytes": 10,
                     "redaction": {"status": "none_found"}, "quality": {"status": "pass"}, "duplicate": {"status": "unique"}})
    r = {
        "houseId": hid, "sourceId": "SRC-0001", "sourceType": "user_provided", "sourceOwner": "R.S.", "permissionStatus": "granted_written", "permissionVerified": True,
        "license": "Written permission: training and commercial use", "commercialUseAllowed": True, "trainingUseAllowed": True, "acquisitionDate": "2026-09-30",
        "country": "GY", "region": "georgetown", "buildingType": "detached_house", "storeys": 1, "documents": docs, "documentCount": len(docs),
        "documentTypes": sorted({d["kind"] for d in docs}), "checksum": house_checksum([d["sha256"] for d in docs]), "intakeStatus": "ready_for_annotation",
        "createdAt": NOW, "updatedAt": NOW,
    }
    r.update(over)
    return r


@pytest.fixture
def reg(tmp_path):
    from ghai.registry import Registry
    from ghai.schemas import Source

    r = Registry(tmp_path / "data")
    r.save_source(Source.model_validate(SOURCE))
    return r


def put(reg, rec):
    from ghai.dataset import write_json
    from ghai.schemas import HousePlan

    h = HousePlan.model_validate(rec)
    write_json(reg.houses_dir / f"{h.houseId}.json", h.model_dump(by_alias=True))
    return h
