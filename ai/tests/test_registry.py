"""Registry format, rights rules, cross-record checks (pydantic only)."""

import json

import pytest
from conftest import SOURCE, house_record, put
from pydantic import ValidationError

from ghai.schemas import HousePlan, Source, SplitLock


def test_valid_house_record():
    h = HousePlan.model_validate(house_record())
    assert h.houseId == "HP-000001" and h.documentCount == 1 and h.redaction_done


@pytest.mark.parametrize(
    "over,msg",
    [
        ({"houseId": "house-1"}, "houseId"),
        ({"houseId": "HP-1"}, "houseId"),
        ({"permissionStatus": "granted_verbal", "permissionVerified": False}, "written permission"),
        ({"permissionStatus": "requested", "permissionVerified": False, "commercialUseAllowed": False}, "a request is not a grant"),
        ({"permissionVerified": False}, "permissionVerified must be true"),
        ({"sourceType": "synthetic", "permissionStatus": "not_needed_synthetic"}, "SYN- ids"),
        ({"permissionStatus": "not_needed_own_work"}, "own_work"),
        ({"country": "GY", "region": "Kitty, Lot 12"}, "region for GY"),
        ({"country": "Guyana"}, "country"),
        ({"documentCount": 3}, "documentCount"),
        ({"documentTypes": ["elevation"]}, "documentTypes"),
        ({"checksum": "0" * 64}, "checksum"),
        ({"storeys": 0}, "storeys"),
        ({"ownerPhone": "555"}, "Extra inputs"),
    ],
)
def test_house_rules(over, msg):
    with pytest.raises(ValidationError) as e:
        HousePlan.model_validate(house_record(**over))
    assert msg in str(e.value)


def test_documents_are_grouped_and_identified_by_house():
    r = house_record(n_docs=3)
    h = HousePlan.model_validate(r)
    assert [d.documentId for d in h.documents] == ["HP-000001-D01", "HP-000001-D02", "HP-000001-D03"]
    bad = house_record(n_docs=2)
    bad["documents"][1]["documentId"] = "HP-000002-D02"
    with pytest.raises(ValidationError, match="start with the house id"):
        HousePlan.model_validate(bad)
    dup = house_record(n_docs=2)
    dup["documents"][1]["sha256"] = dup["documents"][0]["sha256"]
    with pytest.raises(ValidationError, match="listed twice"):
        HousePlan.model_validate(dup)


def test_split_needs_rights_redaction_and_intake():
    HousePlan.model_validate(house_record(split="test"))
    with pytest.raises(ValidationError, match="training permission"):
        HousePlan.model_validate(house_record(split="train", trainingUseAllowed=False, commercialUseAllowed=False))
    r = house_record(split="validation")
    r["documents"][0]["redaction"] = {"status": "contains_personal_data"}
    with pytest.raises(ValidationError, match="redact"):
        HousePlan.model_validate(r)
    with pytest.raises(ValidationError, match="passed intake"):
        HousePlan.model_validate(house_record(split="train", intakeStatus="blocked"))


def test_accepted_needs_review_quality_and_rights():
    good_q = {"geometry": 0.9, "objects": 0.9, "text": 0.9, "dimensions": 0.9, "consistency": 0.9, "overall": 0.9}
    r = house_record(annotation={"status": "accepted", "taxonomyVersion": "1.1.0", "annotators": ["AB"], "reviewers": ["CD"], "quality": good_q})
    r["documents"][0]["annotationFile"] = "houses/HP-000001/annotations/HP-000001-D01.ghx.json"
    HousePlan.model_validate(r)
    same = json.loads(json.dumps(r))
    same["annotation"]["reviewers"] = ["AB"]
    with pytest.raises(ValidationError, match="not the annotator"):
        HousePlan.model_validate(same)
    low = json.loads(json.dumps(r))
    low["annotation"]["quality"]["overall"] = 0.6
    with pytest.raises(ValidationError, match="quality gate"):
        HousePlan.model_validate(low)
    part = json.loads(json.dumps(r))
    part["annotation"]["quality"]["dimensions"] = 0.2
    with pytest.raises(ValidationError, match="dimensions quality"):
        HousePlan.model_validate(part)
    with pytest.raises(ValidationError, match="rejectedReason"):
        HousePlan.model_validate(house_record(annotation={"status": "rejected"}))


def test_sources_follow_the_same_rights_rules():
    Source.model_validate(SOURCE)
    with pytest.raises(ValidationError, match="written permission"):
        Source.model_validate({**SOURCE, "permissionStatus": "granted_verbal"})
    with pytest.raises(ValidationError, match="sourceId"):
        Source.model_validate({**SOURCE, "sourceId": "SRC-1"})


def test_registry_cross_checks(reg):
    put(reg, house_record("HP-000001"))
    assert reg.validate().ok
    # rights may not exceed the source's agreement
    reg.save_source(Source.model_validate({**SOURCE, "sourceId": "SRC-0002", "commercialUseAllowed": False, "license": "research only"}))
    put(reg, house_record("HP-000002", sourceId="SRC-0002"))
    # unknown features, missing source
    put(reg, house_record("HP-000003", features=["mansion"]))
    put(reg, house_record("HP-000004", sourceId="SRC-0009"))
    errs = " | ".join(reg.validate().errors)
    assert "HP-000002: commercialUseAllowed is true but source SRC-0002" in errs
    assert "HP-000003: unknown features" in errs
    assert "HP-000004: source SRC-0009 is not registered" in errs


def test_same_file_in_two_houses_is_an_error(reg):
    a = put(reg, house_record("HP-000001"))
    b = house_record("HP-000002")
    b["documents"][0]["sha256"] = a.documents[0].sha256
    from ghai.schemas import house_checksum

    b["checksum"] = house_checksum([a.documents[0].sha256])
    put(reg, b)
    assert any("same file is in houses HP-000001, HP-000002" in e for e in reg.validate().errors)
    put(reg, {**b, "split": "excluded"})
    assert reg.validate().ok


def test_same_provider_reference_twice(reg):
    put(reg, house_record("HP-000001", sourceReference="JOB-17"))
    put(reg, house_record("HP-000002", sourceReference="JOB-17"))
    assert any("same source reference" in e for e in reg.validate().errors)


def test_ids_are_claimed_uniquely(reg):
    a, b = reg.claim_house_id(), reg.claim_house_id()
    assert (a, b) == ("HP-000001", "HP-000002")
    reg.release_house_id(a)
    assert reg.claim_house_id() == "HP-000003"  # never reuse a number below the highest


def test_saving_revalidates(reg):
    h = put(reg, house_record())
    with pytest.raises(ValidationError):
        reg.save_house(h.model_copy(update={"documentCount": 5}))


def test_real_and_synthetic_registries_are_separate(tmp_path):
    from ghai.registry import Registry

    real, syn = Registry(tmp_path), Registry(tmp_path, synthetic=True)
    assert syn.root == tmp_path / "synthetic" and syn.claim_house_id() == "SYN-000001"
    put(real, house_record())
    real.save_source(Source.model_validate(SOURCE))
    assert real.validate().ok


def test_split_lock_schema():
    lock = SplitLock()
    assert lock.ratios == {"train": 0.75, "validation": 0.125, "test": 0.125}
