"""Duplicate detection: exact, perceptual (resized/compressed/screenshot/rotated/mirrored copies),
metadata, and leakage groups."""

import itertools

import pytest
from conftest import house_record

from ghai import dedupe
from ghai.schemas import HousePlan


def test_hamming_and_sha():
    assert dedupe.hamming("00000000000000ff", "0000000000000000") == 8
    assert dedupe.sha256_bytes(b"x") == dedupe.sha256_bytes(b"x") != dedupe.sha256_bytes(b"y")


def test_exact_and_metadata_matches():
    idx = [("HP-000001", "HP-000001-D01", "a" * 64, None, "SRC-0001|", "plan.png", 100)]
    assert dedupe.find_matches("a" * 64, None, idx)[0].level == "exact_duplicate"
    m = dedupe.find_matches("b" * 64, None, idx, original_filename="plan.png", size=100)
    assert m[0].level == "suspected_duplicate" and m[0].method == "metadata"
    assert dedupe.find_matches("b" * 64, None, idx, original_filename="plan.png", size=99) == []
    assert dedupe.worst([]) == "unique"


def test_leakage_groups_follow_relations_and_duplicate_matches():
    a = HousePlan.model_validate(house_record("HP-000001"))
    b = house_record("HP-000002")
    b["documents"][0]["duplicate"] = {"status": "near_duplicate", "matches": [{"documentId": "HP-000001-D01", "method": "phash", "distance": 3}]}
    c = HousePlan.model_validate(house_record("HP-000003", relatedHouses=[{"houseId": "HP-000004", "relation": "same_design"}]))
    d = HousePlan.model_validate(house_record("HP-000004"))
    e = HousePlan.model_validate(house_record("HP-000005"))
    g = dedupe.leakage_groups([a, HousePlan.model_validate(b), c, d, e])
    assert g["HP-000001"] == g["HP-000002"] != g["HP-000003"]
    assert g["HP-000003"] == g["HP-000004"]
    assert g["HP-000005"] == "HP-000005"


# --- perceptual hashing (needs Pillow + numpy) ---------------------------------------------------


@pytest.fixture(scope="module")
def plans():
    pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    from ghai.synthetic import synthetic_sheet

    return [synthetic_sheet(s)[0] for s in range(1, 21)]


def _variants():
    import io

    import numpy as np
    from PIL import Image, ImageFilter

    def jpeg(i, q):
        b = io.BytesIO()
        i.convert("L").save(b, "JPEG", quality=q)
        return Image.open(io.BytesIO(b.getvalue()))

    def screenshot(i):
        c = Image.new("L", (i.width + 300, i.height + 200), 235)
        c.paste(i, (120, 80))
        return c

    return {
        "renamed/resaved": lambda i: i.copy(),
        "half size": lambda i: i.resize((i.width // 2, i.height // 2)),
        "double size": lambda i: i.resize((i.width * 2, i.height * 2)),
        "jpeg q30": lambda i: jpeg(i, 30),
        "blurred": lambda i: i.filter(ImageFilter.GaussianBlur(1.5)),
        "noisy": lambda i: Image.fromarray(np.clip(np.asarray(i, float) + np.random.default_rng(0).normal(0, 12, (i.height, i.width)), 0, 255).astype("uint8")),
        "faded": lambda i: i.point(lambda v: 150 + v * 0.4),
        "screenshot": screenshot,
        "rotated 90": lambda i: i.rotate(90, expand=True),
        "mirrored": lambda i: i.transpose(Image.FLIP_LEFT_RIGHT),
    }


@pytest.mark.parametrize("name", ["renamed/resaved", "half size", "double size", "jpeg q30", "blurred", "noisy", "faded", "screenshot", "rotated 90", "mirrored"])
def test_copies_are_near_duplicates(plans, name):
    fn = _variants()[name]
    for img in plans[:8]:
        near, dist = dedupe.is_near(dedupe.perceptual_hashes(fn(img)), dedupe.perceptual_hashes(img))
        assert near, f"{name}: distance {dist}"


def test_different_plans_are_not_near_duplicates(plans):
    hs = [dedupe.perceptual_hashes(p) for p in plans]
    for a, b in itertools.combinations(hs, 2):
        assert not dedupe.is_near(a, b)[0]


def test_perceptual_matching_against_an_index(plans):
    import io

    hs = dedupe.perceptual_hashes(plans[0])
    idx = [("HP-000001", "HP-000001-D01", "a" * 64, hs, "SRC-0001|", "x.png", 1)]
    buf = io.BytesIO()
    plans[0].convert("L").resize((300, 330)).save(buf, "JPEG", quality=50)
    from PIL import Image

    copy_h = dedupe.perceptual_hashes(Image.open(io.BytesIO(buf.getvalue())))
    m = dedupe.find_matches("b" * 64, copy_h, idx)
    assert m and m[0].level == "near_duplicate" and m[0].method == "phash"
    other = dedupe.perceptual_hashes(plans[5])
    assert all(x.level != "near_duplicate" for x in dedupe.find_matches("c" * 64, other, idx))


def test_intake_links_near_duplicates_to_keep_them_in_one_split(reg, tmp_path, plans):
    from conftest import form

    from ghai.intake import intake

    a = tmp_path / "a.png"
    plans[0].save(a)
    b = tmp_path / "b.jpg"
    plans[0].convert("L").resize((plans[0].width // 2, plans[0].height // 2)).save(b, quality=60)
    intake(reg, form([a]))
    h2 = intake(reg, form([b])).house
    assert h2.documents[0].duplicate.status == "near_duplicate"
    assert [r.houseId for r in h2.relatedHouses] == ["HP-000001"]
    g = dedupe.leakage_groups(list(reg.houses().values()))
    assert g["HP-000001"] == g["HP-000002"]
