"""Intake: rights from the form, integrity, duplicates, grouping, originals untouched."""

import copy
import json
import os
import stat

import pytest
from conftest import form, tiny_png

from ghai.dedupe import sha256_file
from ghai.intake import IntakeError, interactive_form, intake


@pytest.fixture
def files(tmp_path):
    d = tmp_path / "incoming"
    d.mkdir()
    out = []
    for i, (w, h) in enumerate([(40, 30), (50, 30), (60, 30)]):
        p = d / f"sheet{i}.png"
        p.write_bytes(tiny_png(w, h))
        out.append(p)
    return out


def test_intake_registers_one_house_with_grouped_documents(reg, files):
    before = {p: p.read_bytes() for p in files}
    f = form(files[:2])
    f["documents"][1].update(kind="elevation", level=None)
    res = intake(reg, f)
    h = res.house
    assert h.houseId == "HP-000001" and h.documentCount == 2 and h.documentTypes == ["elevation", "floor_plan"]
    assert [d.documentId for d in h.documents] == ["HP-000001-D01", "HP-000001-D02"]
    assert {p: p.read_bytes() for p in files} == before  # originals untouched
    for d in h.documents:
        copy_ = reg.root / d.sourceFile
        assert sha256_file(copy_) == d.sha256 and d.originalFilename.startswith("sheet")
        assert not os.stat(copy_).st_mode & stat.S_IWUSR  # the reference copy is read-only
    inv = json.loads((reg.root / "houses" / "HP-000001" / "manifest.json").read_text())
    assert {x["path"] for x in inv["files"]} >= {d.sourceFile for d in h.documents}
    assert (reg.houses_dir / "HP-000001.json").exists() and reg.validate().ok
    assert "House ID:     HP-000001" in res.summary() and "Ready for annotation?" in res.summary()


def test_without_image_libraries_or_checks_the_house_is_not_ready(reg, files, monkeypatch):
    import ghai.intake as intake_mod
    from ghai.schemas import DocQuality

    monkeypatch.setattr(intake_mod, "check_document", lambda *a, **k: DocQuality(status="not_checked"))
    res = intake(reg, form(files[:1]))
    assert res.house.intakeStatus == "blocked" and any("quality not checked" in b for b in res.blockers)


def test_rights_are_never_assumed(reg, files):
    for key in ("permissionStatus", "license", "commercialUseAllowed", "trainingUseAllowed", "acquisitionDate", "country", "sourceId"):
        f = form(files[:1])
        del f[key]
        with pytest.raises(IntakeError, match="never assumed"):
            intake(reg, f)
    with pytest.raises(IntakeError, match="true or false"):
        intake(reg, form(files[:1], trainingUseAllowed="yes"))
    with pytest.raises(IntakeError, match="not registered"):
        intake(reg, form(files[:1], sourceId="SRC-0042"))
    assert reg.houses() == {}


def test_rights_cannot_exceed_the_source(reg, files):
    from conftest import SOURCE

    from ghai.schemas import Source

    reg.save_source(Source.model_validate({**SOURCE, "sourceId": "SRC-0002", "commercialUseAllowed": False, "license": "research"}))
    with pytest.raises(IntakeError, match="exceeds"):
        intake(reg, form(files[:1], sourceId="SRC-0002"))


def test_file_type_by_content_not_extension(reg, tmp_path):
    fake = tmp_path / "plan.png"
    fake.write_text("this is not an image")
    with pytest.raises(IntakeError, match="by content"):
        intake(reg, form([fake]))
    pdf = tmp_path / "cut.pdf"
    pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n")
    with pytest.raises(IntakeError, match="truncated"):
        intake(reg, form([pdf]))
    svg = tmp_path / "evil.svg"
    svg.write_text('<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x "y">]><svg xmlns="http://www.w3.org/2000/svg"/>')
    with pytest.raises(IntakeError, match="DOCTYPE"):
        intake(reg, form([svg]))


def test_corrupted_image_is_refused(reg, tmp_path):
    pytest.importorskip("PIL")
    p = tmp_path / "broken.png"
    p.write_bytes(tiny_png(40, 30)[:40])
    with pytest.raises(IntakeError, match="corrupted"):
        intake(reg, form([p]))
    assert reg.houses() == {} and not (reg.root / "houses" / "HP-000001").exists()


def test_exact_duplicates_are_refused(reg, files, tmp_path):
    intake(reg, form(files[:1]))
    renamed = tmp_path / "renamed-copy.png"
    renamed.write_bytes(files[0].read_bytes())
    with pytest.raises(IntakeError, match="already registered as HP-000001-D01"):
        intake(reg, form([renamed]))
    with pytest.raises(IntakeError, match="listed twice"):
        intake(reg, form([files[1], files[1]]))
    assert list(reg.houses()) == ["HP-000001"]


def test_same_provider_reference_is_refused(reg, files):
    intake(reg, form(files[:1], sourceReference="JOB-17"))
    with pytest.raises(IntakeError, match="already has source reference"):
        intake(reg, form(files[1:2], sourceReference="JOB-17"))


def test_personal_data_blocks_readiness(reg, files):
    f = form(files[:1])
    f["documents"][0]["redaction"] = {"status": "not_reviewed"}
    res = intake(reg, f)
    assert res.house.intakeStatus in ("blocked",) and any("personal data" in b for b in res.blockers)


def test_interactive_form(reg, files):
    answers = iter(["SRC-0001", "", "granted_written", "", "yes", "yes", "2026-09-30", "GY", "east_bank_demerara", "detached_house", "2",
                    "veranda_gallery, exterior_stair", str(files[0]), "floor_plan", "L0", "none_found", str(files[1]), "floor_plan", "L1", "none_found", "", ""])
    f = interactive_form(reg, inp=lambda _prompt: next(answers))
    assert f["region"] == "east_bank_demerara" and f["storeys"] == 2 and f["features"] == ["veranda_gallery", "exterior_stair"]
    assert [d["level"] for d in f["documents"]] == ["L0", "L1"] and f["license"].startswith("Written permission")
    h = intake(reg, copy.deepcopy(f)).house
    assert h.region == "east_bank_demerara" and h.documentCount == 2
