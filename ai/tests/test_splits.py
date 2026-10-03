"""House-level splitting: eligibility, groups, target shares, locking, leakage detection."""

import pytest
from conftest import house_record, put

from ghai.splits import assign_splits, eligible, split_summary


def test_only_eligible_houses_get_a_split(reg):
    put(reg, house_record("HP-000001"))
    put(reg, house_record("HP-000002", trainingUseAllowed=False, commercialUseAllowed=False))
    r = house_record("HP-000003")
    r["documents"][0]["redaction"] = {"status": "not_reviewed"}
    put(reg, r)
    put(reg, house_record("HP-000004", intakeStatus="blocked"))
    notes = assign_splits(reg)
    h = reg.houses()
    assert h["HP-000001"].split in ("train", "validation", "test")
    assert [h[x].split for x in ("HP-000002", "HP-000003", "HP-000004")] == ["unassigned"] * 3
    joined = " ".join(notes)
    assert "no training permission" in joined and "personal data" in joined and "intake status is blocked" in joined
    assert eligible(h["HP-000001"]) == (True, "")
    assert eligible(h["HP-000002"]) == (False, "no training permission")


def test_all_documents_of_a_house_share_its_split(reg):
    put(reg, house_record("HP-000001", n_docs=4))
    assign_splits(reg)
    h = reg.house("HP-000001")
    assert h.documentCount == 4 and h.split != "unassigned"  # the split is a property of the house, not of images


def test_target_shares_and_determinism(tmp_path):
    from conftest import SOURCE

    from ghai.registry import Registry
    from ghai.schemas import Source

    def build(root):
        reg = Registry(root)
        reg.save_source(Source.model_validate(SOURCE))
        for i in range(1, 401):
            put(reg, house_record(f"HP-{i:06d}", storeys=1 + i % 2))
        assign_splits(reg)
        return {k: v.split for k, v in reg.houses().items()}

    a = build(tmp_path / "a")
    b = build(tmp_path / "b")
    assert a == b  # same registry → same splits
    c = split_summary({k: type("H", (), {"split": v}) for k, v in a.items()})
    assert (c["train"], c["validation"], c["test"]) == (300, 50, 50)


def test_locked_splits_never_move_and_groups_stay_together(reg):
    for i in range(1, 9):
        put(reg, house_record(f"HP-{i:06d}"))
    assign_splits(reg)
    before = {k: v.split for k, v in reg.houses().items()}
    test_house = next(k for k, v in before.items() if v == "test") if "test" in before.values() else None
    # A new house that is the same design as an already-split house joins that house's split.
    anchor = test_house or "HP-000001"
    put(reg, house_record("HP-000009", relatedHouses=[{"houseId": anchor, "relation": "same_design"}]))
    for i in range(10, 30):
        put(reg, house_record(f"HP-{i:06d}"))
    assign_splits(reg)
    after = {k: v.split for k, v in reg.houses().items()}
    assert all(after[k] == v for k, v in before.items())
    assert after["HP-000009"] == after[anchor]
    lock = reg.lock()
    assert all(lock.assignments[k]["split"] == v for k, v in after.items())
    assert reg.validate().ok


def test_moving_a_test_house_into_training_is_detected(reg):
    for i in range(1, 12):
        put(reg, house_record(f"HP-{i:06d}"))
    assign_splits(reg)
    test_id = next(k for k, v in reg.houses().items() if v.split == "test")
    h = reg.house(test_id)
    put(reg, h.model_dump(by_alias=True) | {"split": "train"})
    assert any("splits never move" in e for e in reg.validate().errors)
    # re-running assignment does not "repair" it by moving the lock either
    assign_splits(reg)
    assert reg.lock().assignments[test_id]["split"] == "test"


def test_leakage_across_splits_is_reported(reg):
    for i in range(1, 12):
        put(reg, house_record(f"HP-{i:06d}"))
    assign_splits(reg)
    h = reg.houses()
    tr = next(k for k, v in h.items() if v.split == "train")
    te = next(k for k, v in h.items() if v.split == "test")
    rec = h[tr].model_dump(by_alias=True)
    rec["relatedHouses"] = [{"houseId": te, "relation": "same_design", "note": "found later"}]
    put(reg, rec)
    errs = reg.validate().errors
    assert any("data leakage" in e and tr in e and te in e for e in errs)
    notes = assign_splits(reg)
    assert any("LEAKAGE" in n for n in notes)


def test_exact_duplicate_houses_are_not_split(reg):
    r = house_record("HP-000001")
    r["documents"][0]["duplicate"] = {"status": "exact_duplicate", "matches": [{"documentId": "HP-000009-D01", "method": "sha256", "distance": 0}]}
    put(reg, r)
    assign_splits(reg)
    assert reg.house("HP-000001").split == "unassigned"


@pytest.mark.parametrize("storeys,country", [(1, "GY"), (2, "GY"), (None, "TT")])
def test_strata(storeys, country):
    from conftest import house_record as hr

    from ghai.schemas import HousePlan
    from ghai.splits import stratum

    s = stratum(HousePlan.model_validate(hr(storeys=storeys, country=country, region="unknown")))
    assert s.startswith("GY|" if country == "GY" else "other|")
