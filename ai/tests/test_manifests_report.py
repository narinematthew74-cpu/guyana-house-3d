"""Training manifests (accepted-only, test held out) and the dataset report."""

import pytest
from conftest import house_record, put
from pydantic import ValidationError

from ghai.manifests import build
from ghai.report import dataset_report, report_markdown
from ghai.schemas import TrainingManifest
from ghai.splits import assign_splits

GOOD_Q = {"geometry": 0.9, "objects": 0.9, "text": 0.9, "dimensions": 0.9, "consistency": 0.9, "overall": 0.9}


def _accepted(hid, **over):
    r = house_record(hid, annotation={"status": "accepted", "taxonomyVersion": "1.1.0", "annotators": ["AB"], "reviewers": ["CD"], "quality": GOOD_Q}, **over)
    r["documents"][0].update(annotationFile=f"houses/{hid}/annotations/{hid}-D01.ghx.json", annotationSha256="e" * 64)
    return r


@pytest.fixture
def populated(reg):
    for i in range(1, 25):
        hid = f"HP-{i:06d}"
        if i % 6 == 0:
            put(reg, house_record(hid, annotation={"status": "annotating", "annotators": ["AB"]}))
        elif i % 7 == 0:
            put(reg, _accepted(hid, commercialUseAllowed=False, license="research only"))
        else:
            put(reg, _accepted(hid, features=["veranda_gallery"] if i % 2 else []))
    assign_splits(reg)
    return reg


def test_training_manifest_holds_only_accepted_train_and_validation(populated):
    tm, fe = build(populated)
    houses = populated.houses()
    in_tm = {h.houseId for s in tm.splits.values() for h in s}
    in_fe = {h.houseId for h in fe.splits["test"]}
    assert set(tm.splits) == {"train", "validation"} and set(fe.splits) == {"test"}
    assert all(houses[h].split in ("train", "validation") and houses[h].annotation.status == "accepted" for h in in_tm)
    assert all(houses[h].split == "test" for h in in_fe)
    assert not in_tm & in_fe
    assert any("only accepted houses train" in e["reason"] for e in tm.excluded + fe.excluded)
    assert (populated.manifests_dir / f"{tm.manifestId}.json").exists()
    tm2, _ = build(populated, write=False)
    assert tm2.checksum == tm.checksum  # same data → same fingerprint


def test_commercial_filter(populated):
    tm, fe = build(populated, commercial_only=True, write=False)
    ids = {h.houseId for s in [*tm.splits.values(), fe.splits["test"]] for h in s}
    assert all(populated.house(h).commercialUseAllowed for h in ids)
    assert any(e["reason"] == "not commercially usable" for e in tm.excluded + fe.excluded)


def test_manifest_schema_keeps_test_out_of_training(populated):
    tm, fe = build(populated, write=False)
    bad = tm.model_dump(by_alias=True)
    bad["splits"]["test"] = fe.model_dump(by_alias=True)["splits"]["test"]
    with pytest.raises(ValidationError, match="must not contain the test split"):
        TrainingManifest.model_validate(bad)
    bad2 = fe.model_dump(by_alias=True)
    bad2["splits"]["train"] = []
    with pytest.raises(ValidationError, match="only the test split"):
        TrainingManifest.model_validate(bad2)


def test_dataset_report(populated):
    rep = dataset_report(populated.data_root)
    r = rep["real"]
    assert r["uniqueHouses"] == 24 and r["accepted"] == 20 and r["annotating"] == 4
    s = r["splits"]
    assert s["train"] + s["validation"] + s["test"] == 24
    assert r["country"] == {"GY": 24} and r["features"]["veranda_gallery"] > 0
    assert rep["targets"]["minimumProductionHouses"] == 1000 and rep["targets"]["acceptedToMinimum"] == 980
    assert rep["targets"]["stageReached"] == 1
    assert rep["synthetic"]["houses"] == 0
    md = report_markdown(rep)
    for needle in ("Total unique houses | 24", "Accepted | 20", "Training split", "Validation split", "Test split", "Storeys", "Document types", "Region", "Building type", "Licence", "Synthetic plans (separate)"):
        assert needle in md


def test_report_counts_houses_not_images(reg):
    put(reg, house_record("HP-000001", n_docs=5))
    rep = dataset_report(reg.data_root)
    assert rep["real"]["uniqueHouses"] == 1 and rep["real"]["documents"] == 5
