"""Public-dataset registry, licence profiles, adapters, validation, leakage control and the
segmentation-to-HouseModel chain. PyTorch tests are at the end (skipped without torch)."""

import json

import pytest
from conftest import AI
from public_fixtures import resplan_plan, write_cubicasa, write_floorplanqa, write_resplan

from ghai.datasets import registry as R
from ghai.datasets.example import TrainingExample


# --- registry & licences (pydantic only) -----------------------------------------------------------


def test_committed_public_registry_is_valid_and_conservative():
    reg = R.load()
    by = {d.id: d for d in reg.datasets}
    # restricted / derived-from-restricted datasets are never commercial
    for i in ("cubicasa5k", "floorplan-vlm", "floorplanqa-hssd", "floorplancad", "rplan"):
        assert by[i].group == "research_only" and not by[i].shippable
    assert by["floorplan-vlm"].upstreamDataset == "CubiCasa5K" and by["floorplan-vlm"].derivativeStatus == "derived_from_restricted"
    assert "cubicasa5k" in by["floorplan-vlm"].sameImagesAs
    # unclear licences are never commercial
    assert all(d.group == "research_only" for d in reg.datasets if d.commercialUse == "unclear")
    # ResPlan: commercial licence, but its upstream question is recorded, not hidden
    assert by["resplan"].group == "commercial_compatible" and by["resplan"].reviewFlags
    for d in reg.datasets:
        assert d.license and d.sourceUrl and d.licenseCheckedOn and d.author


def test_registry_rejects_inconsistent_entries():
    base = R.load().get("cubicasa5k").model_dump()
    with pytest.raises(ValueError):
        R.PublicDataset.model_validate({**base, "group": "commercial_compatible"})
    vlm = R.load().get("floorplan-vlm").model_dump()
    with pytest.raises(ValueError):  # a CC BY label downstream cannot make CubiCasa data commercial
        R.PublicDataset.model_validate({**vlm, "commercialUse": "allowed", "group": "commercial_compatible"})
    with pytest.raises(ValueError):
        R.PublicDataset.model_validate({**vlm, "derivativeStatus": "derived", "upstreamDataset": None})


def test_profiles_never_include_restricted_data_by_default():
    reg = R.load()
    default = [d.id for d in R.datasets_for(reg, R.DEFAULT_PROFILE)]
    assert default == ["resplan"]
    allowed = {d.id for d in R.datasets_for(reg, "all-allowed")}
    assert allowed == {"resplan", "floorplanqa-synthetic", "ghai-synthetic"}
    research = [d.id for d in R.datasets_for(reg, "research_only")]
    assert "cubicasa5k" in research and "floorplan-vlm" not in research  # same drawings: only one of the two
    with pytest.raises(ValueError):
        R.datasets_for(reg, "commercial_compatible", ["cubicasa5k"])  # asking cannot widen a profile
    lin = R.lineage(R.datasets_for(reg, "research_only"))
    assert lin["licenceClass"] == "research_only"
    assert R.lineage(R.datasets_for(reg, "commercial_compatible"))["licenceClass"] == "commercial_compatible"


def test_download_refuses_research_only_without_consent(tmp_path):
    from ghai.datasets.download import DownloadRefused, download

    with pytest.raises(DownloadRefused):
        download(R.load().get("cubicasa5k"), tmp_path)
    with pytest.raises(DownloadRefused):
        download(R.load().get("swiss-dwellings"), tmp_path)  # registry entry only, no adapter yet


# --- adapters --------------------------------------------------------------------------------------


def test_resplan_adapter_maps_every_key_and_keeps_unknown_ones():
    from ghai.datasets.resplan_adapter import plan_to_example

    p = resplan_plan(3)
    p["garden_shed"] = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
    ex = plan_to_example("3", p, "train")
    assert ex.units == "m" and "plausible" in ex.unitsBasis
    assert {o.cls for o in ex.objects} == {"wall", "room", "door", "window", None}
    assert {o.sourceLabel for o in ex.unmapped()} == {"inner", "garden_shed"}
    assert [o.attributes for o in ex.doors if o.sourceLabel == "front_door"][0]["isEntrance"] is True
    assert {o.attributes["roomType"] for o in ex.rooms} == {"living", "bedroom", "kitchen"}
    assert ex.metadata["source"]["unitType"] == "2BR"
    rels = {(r.type, r.via) for r in ex.relationships}
    assert sum(1 for t, _ in rels if t == "connects") == 3  # 2 interior doors + front door
    assert any(r.target == "exterior" for r in ex.relationships if r.type == "connects")
    assert all(o.sourceDataset == "resplan" and o.sourceId == "3" for o in ex.objects)


def test_resplan_units_are_not_assumed():
    from ghai.datasets.resplan_adapter import plan_to_example

    p = resplan_plan(1)
    scaled = json.loads(json.dumps(p).replace('"wall_depth": 0.2', '"wall_depth": 20'))
    for k in ("wall", "living", "bedroom", "kitchen"):
        g = scaled[k]
        def mul(c):
            return [mul(x) for x in c] if isinstance(c[0], list) else [v * 100 for v in c]
        g["coordinates"] = mul(g["coordinates"])
    assert plan_to_example("1", scaled).units == "unknown"


def _scaled_plan(seed, k=20.0, stated=True):
    p = resplan_plan(seed)

    def mul(c):
        return [mul(x) for x in c] if isinstance(c[0], list) else [v * k for v in c]

    for key, g in p.items():
        if isinstance(g, dict) and "coordinates" in g:
            g["coordinates"] = mul(g["coordinates"])
    p["wall_depth"] = 0.2 * k
    if stated:
        W = max(pt[0] for pt in p["wall"]["coordinates"][0][0]) / k
        H = max(pt[1] for pt in p["wall"]["coordinates"][0][0]) / k
        p["area"] = (W - 0.4) * (H - 0.4)  # the inner outline in m²
    return p


def test_resplan_scale_estimated_from_stated_area():
    from ghai.datasets.resplan_adapter import plan_to_example

    ex = plan_to_example("1", _scaled_plan(1))
    assert ex.units == "m" and ex.unitsBasis.startswith("estimated")
    assert ex.metadata["scaleEstimate"]["status"] == "estimated"
    assert ex.metadata["wallDepth"] == pytest.approx(0.2, rel=1e-3)
    assert plan_to_example("1", _scaled_plan(1, stated=False)).units == "unknown"  # no stated area: no guess


def test_refresh_metadata_keeps_pictures_and_adds_scale(tmp_path):
    pytest.importorskip("cv2")
    import pickle

    from ghai.datasets.prepare import load_prepared, prepare, refresh_metadata

    d = R.load().get("resplan")
    raw = R.raw_dir(tmp_path, d)
    write_resplan(raw, n=12, duplicate_into_test=False)
    pkl = raw / "ResPlan_unzipped" / "ResPlan.pkl"
    unscaled = [_scaled_plan(i, stated=False) for i in range(12)]
    pkl.write_bytes(pickle.dumps(unscaled))
    prepare(d, tmp_path, size=128, log=lambda m: None)
    _, before = load_prepared(tmp_path, d)
    assert all(e.metresPerPixel is None for e in before)
    pkl.write_bytes(pickle.dumps([_scaled_plan(i) for i in range(12)]))
    rec = refresh_metadata(d, tmp_path, log=lambda m: None)
    _, after = load_prepared(tmp_path, d)
    assert rec["examplesWithScale"] == 12
    for a, b in zip(before, after):
        assert a.split == b.split and a.metadata["fingerprint"] == b.metadata["fingerprint"]
        assert b.metresPerPixel and b.units == "m"
        pa = a.walls[0].geometry.points
        pb = b.walls[0].geometry.points
        assert all(abs(x[0] - y[0]) < 0.05 and abs(x[1] - y[1]) < 0.05 for x, y in zip(pa, pb))  # same pixels, same orientation


def test_resplan_pickle_loader_refuses_code(tmp_path):
    import pickle

    from ghai.datasets.resplan_adapter import load_pickle

    class Evil:
        def __reduce__(self):
            return (print, ("pwned",))

    f = tmp_path / "x.pkl"
    f.write_bytes(pickle.dumps([Evil()]))
    with pytest.raises(pickle.UnpicklingError):
        load_pickle(f)
    f.write_bytes(pickle.dumps([resplan_plan(0)]))
    assert load_pickle(f)[0]["wall_depth"] == 0.2


def test_resplan_splits_match_by_id_or_position(tmp_path):
    from ghai.datasets.resplan_adapter import adapt

    write_resplan(tmp_path, n=20)
    exs = list(adapt(tmp_path, log=lambda m: None))
    s = {e.sourceId: e.split for e in exs}
    assert s["0"] == "train" and s["15"] == "validation" and s["19"] == "test" and s["20"] == "test"
    sub = list(adapt(tmp_path, limit_per_split={"train": 3}, log=lambda m: None))
    assert sum(1 for e in sub if e.split == "train") == 3


def test_floorplanqa_adapter_separates_licence_groups(tmp_path):
    from ghai.datasets.floorplanqa_adapter import adapt

    write_floorplanqa(tmp_path)
    syn = list(adapt(tmp_path, "floorplanqa-synthetic"))
    hssd = list(adapt(tmp_path, "floorplanqa-hssd"))
    assert len(syn) == 3 and len(hssd) == 2
    assert {e.datasetGroup for e in syn} == {"synthetic"} and {e.datasetGroup for e in hssd} == {"research_only"}
    ex = syn[0]
    assert ex.units == "m" and ex.documentKind == "room_layout"
    assert len(ex.walls) == 4 and len(ex.doors) == 1 and len(ex.windows) == 1
    assert [o.sourceLabel for o in ex.unmapped()] == ["bed"]  # furniture kept, not discarded
    assert any(r.type == "contains" for r in ex.relationships)


def test_cubicasa_svg_parser():
    from public_fixtures import CUBICASA_SVG

    from ghai.datasets.cubicasa_adapter import parse_svg

    objs = parse_svg(CUBICASA_SVG, "high_quality/1")
    cls = sorted((o.cls or "-", o.sourceLabel) for o in objs)
    assert ("door", "Door") in cls and ("window", "Window") in cls and ("-", "FixedFurniture Toilet") in cls
    assert sum(1 for o in objs if o.cls == "wall") == 5
    assert {o.attributes.get("roomType") for o in objs if o.cls == "room"} == {"bedroom", "kitchen"}


def test_floorplanvlm_record_conversion_keeps_provenance():
    from ghai.datasets.floorplanvlm_adapter import record_to_objects

    rec = {"walls": [{"id": "wall_1", "start": [318, 163], "end": [535, 163], "thickness": 13, "curvature": 0,
                      "openings": [{"type": "window", "center": 50, "width": 58}, {"type": "door", "center": 126, "width": 27}]}],
           "rooms": [{"type": "living_room", "area": 25.5, "points": [[100, 200], [300, 200], [300, 400], [100, 400]]}]}
    objs, _ = record_to_objects(rec, "test-00000#0")
    w = next(o for o in objs if o.cls == "window")
    assert w.geometry.points == [[318 + 21, 163], [318 + 79, 163]] and w.attributes["thicknessPx"] == 13
    assert all(o.sourceDataset == "floorplan-vlm" for o in objs)
    assert next(o for o in objs if o.cls == "room").attributes["roomType"] == "living"


# --- validation & leakage ----------------------------------------------------------------------------


def test_validation_rejects_broken_examples():
    from ghai.datasets.checks import validate
    from ghai.datasets.example import Geom, TrainingObject

    o = TrainingObject(id="a", cls="room", sourceLabel="x", geometry=Geom(kind="polygon", points=[[0, 0], [1, 0], [2, 0]]), sourceDataset="t", sourceId="1")
    ex = TrainingExample(exampleId="t-1", dataset="t", datasetGroup="synthetic", sourceId="1", objects=[o, o])
    errs, _ = validate(ex)
    assert any("duplicate" in e for e in errs) and any("zero-area" in e for e in errs) and any("no walls" in e for e in errs)


def test_group_split_keeps_duplicates_together():
    pytest.importorskip("numpy")
    from ghai.datasets.checks import group_split

    fp = lambda h: {"phash": h, "dhash": "0" * 16, "phashVariants": [h] * 7, "rooms": 3, "roomShare": 0.5}  # noqa: E731
    items = [(f"e{i}", fp(f"{i * 7919:016x}")) for i in range(60)] + [("dup", fp(f"{5 * 7919:016x}"))]
    s = group_split(items)
    assert s["dup"] == s["e5"]
    assert set(s.values()) <= {"train", "validation", "test"}


# --- rendering, preparation, extraction, scoring (numpy + opencv) ------------------------------------


def test_prepare_resplan_end_to_end_removes_cross_split_duplicate(tmp_path):
    pytest.importorskip("cv2")
    from ghai.datasets.prepare import load_prepared, prepare

    d = R.load().get("resplan")
    write_resplan(R.raw_dir(tmp_path, d), n=20)
    rec = prepare(d, tmp_path, size=256, log=lambda m: None)
    assert rec["examples"] == 21 and rec["excluded"] == 0
    meta, exs = load_prepared(tmp_path, d)
    dup = next(e for e in exs if e.sourceId == "20")
    assert dup.split == "excluded" and "near-duplicate of resplan-0" in dup.warnings[-1]
    assert rec["nearDuplicatesRemovedFromEval"] >= 1
    e = next(e for e in exs if e.split == "train")
    assert e.frame == "image" and e.metresPerPixel and e.image.rendered
    base = R.prepared_dir(tmp_path, d)
    assert (base / e.image.file).exists() and (base / "masks" / f"{e.exampleId}.png").exists()
    assert (base / "prepared.json").exists()
    # the raw pickle was only read
    assert (R.raw_dir(tmp_path, d) / "ResPlan_unzipped" / "ResPlan.pkl").exists()


def test_prepare_cubicasa_research_only(tmp_path):
    pytest.importorskip("cv2")
    from ghai.datasets.prepare import load_prepared, prepare

    d = R.load().get("cubicasa5k")
    write_cubicasa(R.raw_dir(tmp_path, d))
    rec = prepare(d, tmp_path, size=128, log=lambda m: None)
    # the fixture uses one drawing for every plan: validation and test copies of it are removed
    assert rec["group"] == "research_only" and rec["bySplit"] == {"train": 2, "excluded": 2} and rec["nearDuplicatesRemovedFromEval"] == 2
    assert "research_only" in str(R.prepared_dir(tmp_path, d))
    _, exs = load_prepared(tmp_path, d)
    assert all(not e.image.rendered for e in exs)


def test_oracle_extraction_round_trips_to_a_house():
    pytest.importorskip("cv2")
    import numpy as np

    from ghai.datasets.render import draw_plan, rasterize_mask, to_image_frame
    from ghai.datasets.resplan_adapter import plan_to_example
    from ghai.nn.evaluate import Aggregate, score_example
    from ghai.nn.extract import one_hot

    ex = to_image_frame(plan_to_example("5", resplan_plan(5), "validation"), 256)
    img, style = draw_plan(ex)
    m = rasterize_mask(ex)
    assert img.shape == (256, 256) and set(np.unique(m)) <= {0, 1, 2, 3, 4}
    assert (m == 2).sum() > 0 and (m == 3).sum() > 0
    agg = Aggregate()
    out = score_example(one_hot(m) * 0.9 + 0.02, m, ex, agg)
    s = agg.summary()
    assert s["pixel"]["mean"]["iou"] == 1.0
    assert s["objectsVsOracle"]["door"]["recall"] == 1.0 and s["apAt50"]["door"]["ap"] == 1.0
    assert s["structured"]["houseModelBuilt"] == 1.0 and s["geometry"]["wallRecallWithin0.3m"] == 1.0
    assert s["rooms"]["meanBestIoUWithDatasetRooms"] > 0.8
    assert {o.label for o in out["pred"].objects} == {"wall", "door", "window", "room"}


def test_overlay_panel_shapes():
    pytest.importorskip("cv2")
    import numpy as np

    from ghai.nn import viz

    g = np.full((64, 64), 255, np.uint8)
    m = np.zeros((64, 64), np.uint8)
    m[10:12] = 1
    p = viz.panel(g, m, m, None, "t")
    assert p.shape[1] == 64 * 4 + 12 and p.shape[2] == 3


def test_research_data_never_lands_in_git():
    ignore = (AI / "datasets" / ".gitignore").read_text(encoding="utf-8")
    assert ignore.splitlines()[2].strip() == "*"
    assert "!public" not in ignore
    runs_ignore = (AI / "runs" / ".gitignore").read_text(encoding="utf-8")
    assert runs_ignore.splitlines()[0].strip() == "*"


# --- PyTorch (skipped unless ai/requirements-train.txt is installed) ---------------------------------


def test_unet_shapes():
    torch = pytest.importorskip("torch")
    from ghai.nn.model import UNet, n_params

    m = UNet(base=8)
    y = m(torch.zeros(2, 1, 64, 64))
    assert tuple(y.shape) == (2, 5, 64, 64) and n_params(m) > 1000


def test_train_selftest_end_to_end(tmp_path, monkeypatch):
    pytest.importorskip("torch")
    pytest.importorskip("cv2")
    from ghai.cli import main

    monkeypatch.setattr("tempfile.mkdtemp", lambda prefix="": str(tmp_path))
    assert main(["train-selftest"]) == 0
    run = next((tmp_path / "runs").glob("R*"))
    rec = json.loads((run / "run.json").read_text())
    assert rec["status"] == "evaluated" and rec["counts"]["train"] == 24 and rec["lineage"]["licenceClass"] == "commercial_compatible"
    assert any((run / "visualizations" / "validation").glob("*.png"))
    with pytest.raises(SystemExit, match="REFUSED"):  # the test split needs --final (and is logged)
        main(["--root", str(tmp_path), "evaluate", "--run", str(run), "--split", "test"])


def test_upload_preparation_flattens_paper_and_thickens_line_drawn_walls():
    """Found on the first real upload: grey textured paper and walls drawn as 2 px lines (the
    model was trained on white paper and ~4 px walls at its input)."""
    pytest.importorskip("cv2")
    import cv2
    import numpy as np

    from ghai.nn.infer import prepare_input

    rng = np.random.default_rng(0)
    page = np.clip(rng.normal(205, 6, (400, 560)), 0, 255).astype(np.uint8)  # grey textured paper
    for x0, y0, x1, y1 in ((60, 50, 500, 50), (60, 350, 500, 350), (60, 50, 60, 350), (500, 50, 500, 350), (280, 50, 280, 350)):
        cv2.line(page, (x0, y0), (x1, y1), 25, 2)
    cv2.ellipse(page, (150, 350), (40, 40), 0, 180, 270, 120, 1)  # a thin door swing
    crop, off, d = prepare_input(page, 256)
    assert np.percentile(crop, 50) == 255  # paper is white now
    assert 30 <= off[0] <= 60 and 20 <= off[1] <= 50  # cropped to the drawing
    assert "thickened" in d
    col = crop[:, 280 - off[0] - 10 : 280 - off[0] + 10]
    assert (col.min(axis=0) == 0).sum() >= 5  # the 2 px partition is now a wall band
    _, _, d2 = prepare_input(page, 256, adapt=False)
    assert "thickened" not in d2


def test_rendered_training_style_is_left_alone():
    pytest.importorskip("cv2")
    from ghai.datasets.render import draw_plan, to_image_frame
    from ghai.datasets.resplan_adapter import plan_to_example
    from ghai.nn.infer import prepare_input

    img, _ = draw_plan(to_image_frame(plan_to_example("2", resplan_plan(2)), 512))
    _, _, d = prepare_input(img, 256)
    assert "thickened" not in d


def test_scale_from_stated_overall_width():
    from ghai.nn.infer import scale_from_width
    from ghai.schemas import SheetAnnotation

    from conftest import obj

    ann = SheetAnnotation.model_validate({"houseId": "h", "documentId": "d", "image": {"file": "x.png", "width": 600, "height": 400},
                                          "taxonomyVersion": "1.1.0", "producedBy": {"kind": "model"},
                                          "objects": [obj("w1", "wall", "polygon", [[100, 50], [500, 50], [500, 58], [100, 58]])]})
    mpp, note = scale_from_width(ann, "40ft")
    assert mpp == pytest.approx(12.192 / 400) and "40ft" in note
    assert scale_from_width(ann, "40")[0] is None  # a bare number has no unit: no guess


def _gap_plan():
    """Line-drawing-like plan: outer box, a partition with a door gap (+ swing arc) and a lower
    partition with a plain gap; the segmentation sees the gaps as room (like real uploads)."""
    import cv2
    import numpy as np

    H, W = 220, 300
    m = np.zeros((H, W), np.uint8)
    m[20:200, 20:280] = 4
    for x0, y0, x1, y1 in ((20, 20, 280, 26), (20, 194, 280, 200), (20, 20, 26, 200), (274, 20, 280, 200)):
        m[y0:y1, x0:x1] = 1
    m[26:80, 147:153] = 1  # partition (vertical), door gap 80..110
    m[110:194, 147:153] = 1
    m[120:126, 26:60] = 1  # horizontal partition in the left room with a plain gap 60..95
    m[120:126, 95:147] = 1
    gray = np.full((H, W), 255, np.uint8)
    gray[m == 1] = 0
    cv2.ellipse(gray, (153, 80), (30, 30), 0, 0, 90, 0, 1)  # swing of the door
    return m, gray


def test_doorway_gaps_become_doors_or_openings_and_split_rooms():
    pytest.importorskip("cv2")
    from ghai.nn.extract import extract, one_hot
    from ghai.validate import validate_annotation

    m, gray = _gap_plan()
    kw = dict(house_id="g", document_id="g-L0", image_file="g.png", metres_per_pixel=0.03)
    plain = extract(one_hot(m), **kw)
    assert sum(1 for o in plain.objects if o.label == "room") == 1  # without the drawing: one merged room
    ann = extract(one_hot(m), gray=gray, **kw)
    labels = [o.label for o in ann.objects]
    assert labels.count("door") == 1 and labels.count("opening") == 1
    assert labels.count("room") == 3
    door = next(o for o in ann.objects if o.label == "door")
    (x0, y0), (x1, y1) = door.geometry.points
    assert 145 <= x0 <= 153 and 76 <= y0 <= 82 and 106 <= y1 <= 112
    assert validate_annotation(ann).ok
    from ghai.normalize import normalize
    from ghai.to_house import to_house, validate_house

    h = to_house(normalize([ann]))
    assert validate_house(h.house) == [] and any(o["type"] == "door" for o in h.house["openings"])


def test_dimension_lines_outside_the_building_are_not_walls():
    pytest.importorskip("cv2")
    import numpy as np

    from ghai.nn.extract import extract, one_hot

    m, gray = _gap_plan()
    m2 = np.zeros((260, 300), np.uint8)
    m2[:220] = m
    g2 = np.full((260, 300), 255, np.uint8)
    g2[:220] = gray
    m2[226:230, 20:281] = 1  # a dimension line 1 m below the house, mis-read as wall
    g2[226:230, 20:281] = 0
    kw = dict(house_id="g", document_id="g-L0", image_file="g.png", metres_per_pixel=0.03)
    ann = extract(one_hot(m2), gray=g2, **kw)
    assert not any(o.label == "wall" and min(p[1] for p in o.geometry.points) > 210 for o in ann.objects)
    assert any("outside the building" in w for w in ann.warnings)
    plain = extract(one_hot(m2), **kw)  # rendered-data evaluation path is unchanged
    assert any(o.label == "wall" and min(p[1] for p in o.geometry.points) > 210 for o in plain.objects)


def test_phone_photo_of_a_sheet_is_straightened():
    pytest.importorskip("cv2")
    import cv2
    import numpy as np

    from ghai.nn.infer import rectify_page

    sheet = np.full((300, 400), 245, np.uint8)
    cv2.rectangle(sheet, (40, 40), (360, 260), 0, 6)
    cv2.line(sheet, (200, 40), (200, 260), 0, 4)
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [399, 0], [399, 299], [0, 299]]), np.float32([[120, 90], [700, 140], [660, 560], [90, 520]]))
    photo = cv2.warpPerspective(sheet, M, (800, 640), borderValue=70)  # sheet on a darker table, at an angle
    flat, info = rectify_page(photo)
    assert info and info["action"].startswith("perspective")
    assert np.abs(cv2.resize(flat, (400, 300)).astype(int) - sheet).mean() < 12
    plain = np.full((300, 400), 250, np.uint8)  # a screenshot / scan: untouched
    cv2.rectangle(plain, (40, 40), (360, 260), 0, 6)
    assert rectify_page(plain)[1] is None


def test_photographed_sheet_keeps_its_true_proportions():
    """Regression (RP-005): edge lengths squash the far side of a tilted sheet, so a 36x30 ft house
    came out 7.7 m deep instead of 9.1 m. The camera geometry recovers the real width/height."""
    pytest.importorskip("cv2")
    import cv2
    import numpy as np

    from ghai.nn.infer import rectify_page, sheet_aspect

    w, h, W, H, fpx = 500, 400, 1000, 800, 900.0
    corners = np.array([[-w / 2, -h / 2, 0], [w / 2, -h / 2, 0], [w / 2, h / 2, 0], [-w / 2, h / 2, 0]], float)
    for rot in ([0.45, 0.0, 0.03], [-0.2, 0.4, 0.0], [0.3, -0.15, 0.05]):
        R, _ = cv2.Rodrigues(np.array(rot))
        P = (R @ corners.T).T + [0, 0, 850.0]
        q = np.float32(np.c_[fpx * P[:, 0] / P[:, 2] + W / 2, fpx * P[:, 1] / P[:, 2] + H / 2])
        ratio, how = sheet_aspect(q, W, H)
        assert how == "camera geometry" and abs(ratio - w / h) < 0.01 * w / h, (rot, ratio)
        sheet = np.full((h, w), 245, np.uint8)
        cv2.rectangle(sheet, (40, 40), (w - 40, h - 40), 0, 6)
        M = cv2.getPerspectiveTransform(np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]]), q)
        flat, info = rectify_page(cv2.warpPerspective(sheet, M, (W, H), borderValue=70))
        assert info and abs(flat.shape[1] / flat.shape[0] - w / h) < 0.03 * w / h, (rot, flat.shape)
    # square-on (parallel edges): the plain ratio is already right
    q = np.float32([[100, 100], [700, 100], [700, 580], [100, 580]])
    assert abs(sheet_aspect(q, 800, 680)[0] - 600 / 480) < 1e-6


def _hollow_plan():
    """CAD-style sheet: double-line walls, a title block and dimension text away from the house."""
    import cv2
    import numpy as np

    img = np.full((900, 1200), 255, np.uint8)
    for (x0, y0, x1, y1) in ((100, 100, 900, 125), (100, 675, 900, 700), (100, 100, 125, 700), (875, 100, 900, 700), (480, 125, 497, 675)):
        cv2.rectangle(img, (x0, y0), (x1, y1), 0, 3)  # two lines per wall, white between
    cv2.rectangle(img, (920, 760), (1180, 880), 0, 3)  # title block
    cv2.putText(img, "GROUND FLOOR PLAN", (930, 820), cv2.FONT_HERSHEY_SIMPLEX, 0.6, 0, 2)
    return img


def _hatched_plan_with_windows():
    """CAD sheet: hatched double-line walls, two windows (frame + two glass lines along the wall)
    in exterior walls, a kitchen counter drawn against the top wall from inside."""
    import cv2
    import numpy as np

    W, H = 1000, 800
    mask = np.zeros((H, W), np.uint8)
    cv2.rectangle(mask, (100, 100), (900, 700), 1, -1)
    cv2.rectangle(mask, (124, 124), (876, 676), 0, -1)
    cv2.rectangle(mask, (480, 124), (496, 676), 1, -1)  # interior wall
    windows = [("h", 112, 250, 400), ("v", 112, 300, 450)]
    for axis, c, a, b in windows:  # cut the wall where the windows go
        if axis == "h":
            mask[c - 12 : c + 12, a:b] = 0
        else:
            mask[a:b, c - 12 : c + 12] = 0
    img = np.full((H, W), 255, np.uint8)
    hatch = np.full((H, W), 255, np.uint8)
    for k in range(-H, W, 10):
        cv2.line(hatch, (k, 0), (k + H, H), 150, 1)
    img[mask == 1] = hatch[mask == 1]
    cs, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(img, cs, -1, 0, 3)
    for axis, c, a, b in windows:
        if axis == "h":
            cv2.rectangle(img, (a, c - 12), (b, c + 12), 0, 2)
            for f in (-4, 4):
                cv2.line(img, (a, c + f), (b, c + f), 0, 1)
        else:
            cv2.rectangle(img, (c - 12, a), (c + 12, b), 0, 2)
            for f in (-4, 4):
                cv2.line(img, (c + f, a), (c + f, b), 0, 1)
    cv2.rectangle(img, (560, 128), (860, 180), 110, 2)  # counter against the top wall
    return img


def test_windows_in_cad_walls_stay_open_when_the_walls_are_filled():
    """Regression (real-plan eval 2026-10-03): filling double-line walls also filled every window
    (0-1 of 9 found on the GH3D test plans). Glass lines along an exterior wall keep it open;
    hatching, interior walls and furniture drawn against a wall are still filled."""
    pytest.importorskip("cv2")
    from ghai.nn.infer import prepare_input

    crop, off, d = prepare_input(_hatched_plan_with_windows(), 256)
    assert "filledDoubleWalls" in d

    def at(x, y):
        return int(crop[y - off[1], x - off[0]])

    assert at(325, 112) > 200 and at(112, 375) > 200  # windows: open between the glass lines
    assert at(650, 112) < 100 and at(112, 600) < 100  # plain exterior walls: filled
    assert at(488, 400) < 100  # interior wall: filled
    assert at(700, 112) < 100  # wall behind the counter: filled, not taken for a window
    assert at(700, 160) == 255  # inside the counter: untouched


def _test_plan_oracle(tmp_path, *, opening_called_door: bool):
    """The GH3D test plan (tools/make_test_plan.py) drawn, plus a perfect model output for it: the
    extraction rules alone must then recover the plan exactly."""
    import sys

    import numpy as np
    from PIL import Image, ImageDraw

    sys.path.insert(0, str(AI / "tools"))
    import make_test_plan as T

    from ghai.nn.extract import SEG, extract
    from ghai.nn.infer import load_gray

    g = load_gray(T.draw(tmp_path))
    H, W = g.shape
    lab = np.zeros((H, W), np.uint8)
    house = Image.new("L", (W, H), 0)
    ImageDraw.Draw(house).rectangle([T.P(0, 0), T.P(T.W_FT, T.D_FT)], fill=255)
    lab[np.asarray(house) > 0] = SEG["room"]
    m, _ = T.wall_mask((W, H))
    lab[np.asarray(m) > 0] = SEG["wall"]

    def box(axis, c, a, b, t):
        (x0, y0), (x1, y1) = (T.P(a, c - t / 2), T.P(b, c + t / 2)) if axis == "h" else (T.P(c - t / 2, a), T.P(c + t / 2, b))
        return int(x0), int(y0), int(x1), int(y1)

    for _, axis, c, a, b, *_ in T.DOORS:
        x0, y0, x1, y1 = box(axis, c, a, b, T.thickness_at(axis, c))
        lab[y0:y1, x0:x1] = SEG["door"]
    for _, axis, c, a, b in T.OPENINGS:
        x0, y0, x1, y1 = box(axis, c, a, b, T.INT)
        lab[y0:y1, x0:x1] = SEG["door"] if opening_called_door else SEG["room"]
    for axis, c, a, b in T.WINDOWS:
        x0, y0, x1, y1 = box(axis, c, a, b, T.EXT)
        lab[y0:y1, x0:x1] = SEG["window"]
    probs = np.eye(5, dtype=np.float32)[lab] * 0.9 + 0.02
    return T, extract(probs, house_id="tp", document_id="tp-L0", image_file="tp.png", metres_per_pixel=0.3048 / T.PX, gray=g)


@pytest.mark.parametrize("opening_called_door", [True, False])
def test_test_plan_rules_recover_doors_openings_and_rooms(tmp_path, opening_called_door):
    """Regression (real-plan eval 2026-10-03): rooms merged through an open passage (4/7 rooms) and
    open passages / door fragments were counted as doors (10-11/7). A door is a doorway with its
    swing arc drawn; one without is an open passage (no wall over it in 3D) that still separates
    rooms. With a perfect model output, the rules must give the plan's own counts and a valid house."""
    pytest.importorskip("cv2")
    from ghai.normalize import normalize
    from ghai.to_house import to_house, validate_house

    T, ann = _test_plan_oracle(tmp_path, opening_called_door=opening_called_door)
    count = {}
    for o in ann.objects:
        count[o.label] = count.get(o.label, 0) + 1
    assert count.get("door") == len(T.DOORS) and count.get("window") == len(T.WINDOWS), count
    assert count.get("room") == len(T.ROOMS) and count.get("opening") == len(T.OPENINGS), count
    h = to_house(normalize([ann], house_id="tp", scale_basis="manual"))
    assert not validate_house(h.house)
    assert sum(o["type"] == "door" for o in h.house["openings"]) == len(T.DOORS)
    xs = [p[0] for w in h.house["walls"] for p in (w["start"], w["end"])]
    assert abs((max(xs) - min(xs)) - T.W_FT * 0.3048) < 0.03 * T.W_FT * 0.3048


def test_saved_model_output_replays_the_whole_chain_without_torch(tmp_path):
    """Every inference saves the model's own output (.replay.npz); replaying it re-runs extraction,
    scale, NormalizedPlan, HouseModel and overlay without torch or the checkpoint, so rule changes
    can be measured on exactly the output real plans got."""
    pytest.importorskip("cv2")
    import json

    import cv2
    import numpy as np

    from ghai.nn.extract import SEG
    from ghai.nn.infer import replay

    gray = np.full((256, 320), 255, np.uint8)
    cv2.rectangle(gray, (20, 20), (300, 236), 0, 6)
    cv2.line(gray, (160, 20), (160, 236), 0, 6)
    lab = np.zeros((256, 320), np.uint8)
    lab[20:237, 20:301] = SEG["room"]
    lab[(gray < 128)] = SEG["wall"]
    S = 320  # model output is for the image padded to a square, at the model's input size
    sq = np.zeros((S, S), np.uint8)
    sq[32:288, :] = lab
    small = cv2.resize(sq, (64, 64), interpolation=cv2.INTER_NEAREST)
    p_small = (np.eye(5, dtype=np.float32)[small] * 0.9 + 0.02).astype(np.float16)
    meta = {"runId": "R-test", "lineage": {"licenceClass": "synthetic", "datasets": ["synthetic"]}, "imageName": "h.png", "imagePath": "h.png",
            "imageSha256": "0" * 64, "diag": {}, "rect": None, "cx": 0, "cy": 0, "f": 1.0}
    npz = tmp_path / "h.replay.npz"
    np.savez_compressed(npz, p_small=p_small, gray0=gray, model_input=gray, gray=gray, meta=np.array(json.dumps(meta)))
    res = replay(npz, tmp_path / "out", width="10m")
    assert res["objects"].get("wall", 0) >= 4 and res["objects"].get("room") == 2
    assert res["house"]["ok"], res["house"]
    assert (tmp_path / "out" / "h.overlay.png").exists() and (tmp_path / "out" / "h.result.json").exists()


def test_short_wall_pieces_touching_nothing_are_labels_not_walls():
    """Regression (RP-006 photo, 10/7 rooms): bold room names became short wall pieces in the middle
    of rooms, and the gaps from them to the room's walls were read as doorways, slicing rooms up."""
    from ghai.nn.extract import _drop_floating

    t = 10.0
    room = [(0, 0, 400, 10), (0, 300, 400, 310), (0, 0, 10, 310), (390, 0, 400, 310), (200, 10, 210, 60)]  # 4 walls + a stub on the top wall
    label = (150, 150, 210, 158)  # "BEDROOM 1" taken for a wall
    kept = _drop_floating(room + [label], t)
    assert label not in kept and all(w in kept for w in room)


def test_door_swing_needs_an_arc():
    pytest.importorskip("cv2")
    import cv2
    import numpy as np

    from ghai.nn.extract import door_swing

    ink = np.zeros((300, 300), np.uint8)
    cv2.ellipse(ink, (100, 150), (80, 80), 0, -90, 0, 1, 2)  # quarter arc hinged at (100,150), 80 px door
    box = [100, 145, 180, 155]
    assert door_swing(ink > 0, box, "h") > 0.8
    text = np.zeros((300, 300), np.uint8)
    cv2.putText(text, "HALL", (110, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 1, 3)  # a label next to a passage
    assert door_swing(text > 0, box, "h") < 0.5


def test_crooked_scan_is_straightened():
    pytest.importorskip("cv2")
    import cv2

    from ghai.nn.infer import deskew

    img = _hatched_plan_with_windows()
    M = cv2.getRotationMatrix2D((500, 400), 1.4, 1.0)
    tilted = cv2.warpAffine(img, M, (1000, 800), borderValue=255)
    out, info = deskew(tilted)
    assert info and abs(info["angle"] + 1.4) < 0.15, info
    assert deskew(img)[1] is None  # already straight: untouched


def test_cad_style_double_line_walls_are_filled_and_the_sheet_cropped_to_the_house():
    pytest.importorskip("cv2")
    from ghai.nn.infer import prepare_input

    img = _hollow_plan()
    crop, off, d = prepare_input(img, 256)
    assert d.get("cropTo", "").startswith("building")
    assert off[0] < 100 and off[1] < 100 and off[0] + crop.shape[1] < 920  # title block left out
    assert "filledDoubleWalls" in d and "thickened" not in d
    y = 112 - off[1]  # middle of the top wall: now solid
    assert crop[y, 300 - off[0]] < 128
    assert crop[400 - off[1], 300 - off[0]] == 255  # rooms stay white
    _, _, raw = prepare_input(img, 256, adapt=False)
    assert "filledDoubleWalls" not in raw
