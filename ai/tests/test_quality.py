"""Quality system: annotation workflow states, quality scores and gate, house checks, image checks."""

import pytest
from conftest import house_record, put, tiny_png

from ghai.dataset import write_annotation
from ghai.dedupe import sha256_file
from ghai.quality import StatusError, annotation_quality, check_document, house_issues, quality_report, set_status


def _annotated_house(reg, converted, keep=None):
    """HP-000001 with the two-storey fixture annotations attached to its two floor plans."""
    r = house_record("HP-000001", n_docs=2)
    r["documents"][1].update(kind="floor_plan", level="L1")
    r["documentTypes"] = ["floor_plan"]
    for doc, ann in zip(r["documents"], converted.annotations):
        a = ann.model_copy(update={"houseId": "HP-000001", "documentId": doc["documentId"]})
        if keep:
            a = a.model_copy(update={"objects": [o for o in a.objects if o.label in keep]})
        p = reg.root / "houses" / "HP-000001" / "annotations" / f"{doc['documentId']}.ghx.json"
        write_annotation(a, p)
        doc.update(annotationFile=p.relative_to(reg.root).as_posix(), annotationSha256=sha256_file(p),
                   scale={"metresPerPixel": 0.02, "status": "known", "basis": "stated_scale"})
    return put(reg, r)


def test_quality_scores_from_annotations(reg, converted):
    h = _annotated_house(reg, converted)
    q = annotation_quality(reg.root, h)
    assert q.geometry == 1.0 and q.text == 1.0 and q.dimensions == 1.0 and q.consistency == 1.0
    assert 0.7 < q.objects < 0.9  # three required attributes are still 'unknown'
    assert q.passes()[0] and q.overall >= 0.8


def test_incomplete_annotations_fail_the_gate(reg, converted):
    h = _annotated_house(reg, converted, keep={"wall", "door", "window"})
    q = annotation_quality(reg.root, h)
    ok, why = q.passes()
    assert not ok and q.text == 0.0 and q.dimensions == 0.5
    assert any("text quality" in w for w in why)


def test_workflow_happy_path(reg, converted):
    _annotated_house(reg, converted)
    for status, by in (("annotating", "AB"), ("self_reviewed", "AB"), ("expert_reviewed", "CD"), ("accepted", "CD")):
        h = set_status(reg, "HP-000001", status, by)
    assert h.annotation.status == "accepted" and h.annotation.annotators == ["AB"] and h.annotation.reviewers == ["CD"]
    assert [e.status for e in h.annotation.history] == ["annotating", "self_reviewed", "expert_reviewed", "accepted"]
    assert h.annotation.taxonomyVersion and h.annotation.quality.overall >= 0.8
    # re-open for corrections, then reject with a reason
    set_status(reg, "HP-000001", "annotating", "AB")
    with pytest.raises(StatusError, match="why"):
        set_status(reg, "HP-000001", "rejected", "CD")
    h = set_status(reg, "HP-000001", "rejected", "CD", "walls traced on the wrong layer")
    assert h.annotation.rejectedReason == "walls traced on the wrong layer"


def test_workflow_refusals(reg, converted):
    _annotated_house(reg, converted, keep={"wall", "door", "window"})
    with pytest.raises(StatusError, match="cannot go from unannotated to accepted"):
        set_status(reg, "HP-000001", "accepted", "CD")
    set_status(reg, "HP-000001", "annotating", "AB")
    set_status(reg, "HP-000001", "self_reviewed", "AB")
    with pytest.raises(StatusError, match="someone other than the annotator"):
        set_status(reg, "HP-000001", "expert_reviewed", "AB")
    set_status(reg, "HP-000001", "expert_reviewed", "CD")
    with pytest.raises(StatusError, match="quality gate"):
        set_status(reg, "HP-000001", "accepted", "CD")
    assert reg.house("HP-000001").annotation.status == "expert_reviewed"


def test_cannot_start_annotating_before_intake_passes(reg):
    put(reg, house_record("HP-000001", intakeStatus="blocked"))
    with pytest.raises(StatusError, match="intake"):
        set_status(reg, "HP-000001", "annotating", "AB")


def test_self_review_needs_annotated_floor_plans(reg):
    put(reg, house_record("HP-000001"))
    set_status(reg, "HP-000001", "annotating", "AB")
    with pytest.raises(StatusError, match="not annotated yet"):
        set_status(reg, "HP-000001", "self_reviewed", "AB")


def test_house_checks(reg, converted):
    from ghai.schemas import HousePlan

    r = house_record("HP-000001", storeys=2, buildingType="unknown", country="unknown", region="unknown")
    r["documents"][0]["level"] = None
    r["documents"][0]["quality"] = {"status": "not_checked"}
    blockers, warns = house_issues(reg.root, HousePlan.model_validate(r))
    text = " | ".join(blockers + warns)
    assert "quality not checked" in text and "without a level" in text and "scale unknown" in text
    assert "building type unknown" in text and "country unknown" in text
    h = _annotated_house(reg, converted, keep={"wall", "room"})
    _, warns = house_issues(reg.root, h)
    assert any("no dimensions annotated" in w for w in warns)


def test_quality_report_updates_intake_status(reg, converted, monkeypatch):
    import ghai.quality as q
    from ghai.schemas import DocQuality

    monkeypatch.setattr(q, "check_document", lambda *a, **k: DocQuality(status="pass"))
    _annotated_house(reg, converted)
    r = house_record("HP-000002")
    r["documents"][0]["redaction"] = {"status": "contains_personal_data"}
    put(reg, r)
    rep = quality_report(reg)
    rows = {x["houseId"]: x for x in rep["houses"]}
    assert rows["HP-000001"]["intakeStatus"] == "ready_for_annotation"
    assert rows["HP-000002"]["intakeStatus"] == "blocked"
    assert reg.house("HP-000001").annotation.quality.overall is not None
    assert rep["summary"]["blocked"] == 1


# --- image checks (Pillow + numpy) ------------------------------------------------------------------


def _doc(reg, name, data):
    from ghai.schemas import Document

    p = reg.root / "houses" / "HP-000001" / "source" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return Document.model_validate({"documentId": "HP-000001-D01", "kind": "floor_plan", "originalFilename": name, "sourceFile": p.relative_to(reg.root).as_posix(),
                                    "fileType": name.rsplit(".", 1)[1], "sha256": sha256_file(p), "bytes": len(data)})


def test_image_checks(reg):
    pytest.importorskip("numpy")
    from io import BytesIO

    from PIL import Image, ImageDraw

    from ghai.synthetic import synthetic_sheet

    blank = _doc(reg, "blank.png", tiny_png(1500, 1400, 255))
    assert check_document(reg.root, blank, True).status == "fail"
    small = _doc(reg, "small.png", tiny_png(300, 200, 128))
    q = check_document(reg.root, small, True)
    assert q.status == "fail" and any("resolution too low" in i for i in q.issues)
    broken = _doc(reg, "broken.png", tiny_png(40, 30)[:30])
    assert "unreadable" in check_document(reg.root, broken, True).issues[0]
    img = synthetic_sheet(1, px_per_m=100)[0]
    buf = BytesIO()
    img.save(buf, "JPEG", quality=20)
    jq = check_document(reg.root, _doc(reg, "low.jpg", buf.getvalue()), True)
    assert jq.metrics["jpegQuality"] <= 30 and jq.status == "fail"
    good = BytesIO()
    big = Image.new("L", (1600, 1300), 255)
    d = ImageDraw.Draw(big)
    for x in range(100, 1500, 200):
        d.rectangle([x, 100, x + 12, 1200], fill=0)
    big.save(good, "PNG")
    gq = check_document(reg.root, _doc(reg, "good.png", good.getvalue()), True, metres_per_pixel=0.01)
    assert gq.status == "pass", gq.issues
    assert gq.metrics["pxPerMetre"] == 100.0
