"""Image side of the pipeline: synthetic data, preprocessing, baseline train/infer, metrics,
overlays. Needs ai/requirements-cv.txt; skipped when those packages are not installed."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("cv2")
pytest.importorskip("sklearn")
pytest.importorskip("joblib")

from PIL import Image  # noqa: E402

from ghai import metrics  # noqa: E402
from ghai.baseline import CLASSES  # noqa: E402
from ghai.baseline import model as bm  # noqa: E402
from ghai.baseline.features import gt_mask, load_gray  # noqa: E402
from ghai.evaluate import evaluate, predict_sheet  # noqa: E402
from ghai.normalize import normalize  # noqa: E402
from ghai.preprocess import PreprocessError, preprocess, sha256_file  # noqa: E402
from ghai.synthetic import synthetic_sheet  # noqa: E402
from ghai.to_house import to_house  # noqa: E402
from ghai.validate import validate_annotation  # noqa: E402
from ghai.visualize import overlay  # noqa: E402


@pytest.fixture(scope="module")
def trained():
    samples = []
    for seed in range(1, 7):
        img, ann, _ = synthetic_sheet(seed)
        samples.append((load_gray(img), ann))
    return bm.train(samples, per_class=1500, augment_copies=0, data_description={"description": "test"})


def test_synthetic_ground_truth_is_valid_and_converts():
    img, ann, png = synthetic_sheet(3)
    assert validate_annotation(ann).ok
    assert img.size == (ann.image.width, ann.image.height) and png[:4] == b"\x89PNG"
    res = to_house(normalize([ann]))
    assert res.errors == []
    assert synthetic_sheet(3)[2] == png  # deterministic


def test_preprocess_never_touches_the_original(tmp_path):
    src = tmp_path / "orig.png"
    img = Image.new("RGB", (1000, 600), "white")
    img.paste((0, 0, 0), (200, 100, 800, 500))
    img.save(src)
    before = sha256_file(src)
    t = preprocess(src, tmp_path / "work.png", max_side=300, metres_per_pixel=0.01)
    assert sha256_file(src) == before and t.sourceSha256 == before
    out = Image.open(tmp_path / "work.png")
    assert out.mode == "L" and max(out.size) == 300
    assert t.cropOffset == (192, 92)  # blank margin removed (8 px padding kept)
    assert abs(out.size[0] / out.size[1] - t.cropSize[0] / t.cropSize[1]) < 0.01  # aspect kept
    assert t.metresPerPixelOut == pytest.approx(0.01 / t.scale)
    with pytest.raises(PreprocessError, match="overwrite"):
        preprocess(src, src)


def test_pdf_needs_permission(tmp_path):
    pdf = tmp_path / "plan.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    with pytest.raises(PreprocessError, match="permission"):
        preprocess(pdf, tmp_path / "out.png", permitted=False)


def test_ground_truth_mask_classes():
    img, ann, _ = synthetic_sheet(2)
    m = gt_mask(ann)
    assert set(np.unique(m)) == {0, 1, 2, 3}


def test_perfect_prediction_scores_perfectly():
    _, ann, _ = synthetic_sheet(4)
    om = metrics.object_metrics(ann, ann)
    assert all(v["f1"] == 1.0 for v in om.values())
    m = gt_mask(ann)
    pm = metrics.pixel_metrics(m, m, CLASSES)
    assert all(v["iou"] == 1.0 for v in pm.values())
    h = to_house(normalize([ann]))
    gm = metrics.geometry_metrics(h.house, h.house, pred_origin=h.origin_m, gt_origin=h.origin_m)
    assert gm["walls"]["recall"] == 1.0 and gm["walls"]["meanEndpointError_m"] == 0


def test_baseline_predictions_are_reviewable_annotations(trained, tmp_path):
    img, ann, _ = synthetic_sheet(50)
    gray = load_gray(img)
    probs, pred = predict_sheet(trained, gray, house_id=ann.houseId, document_id=ann.documentId, image_file=ann.image.file, metres_per_pixel=ann.metresPerPixel)
    assert probs.shape == (*gray.shape, len(CLASSES))
    assert pred.producedBy["kind"] == "model"
    assert all(o.confidence is not None and 0 <= o.confidence <= 1 and o.reviewStatus == "unreviewed" for o in pred.objects)
    rep = validate_annotation(pred)
    assert rep.ok, rep.errors
    # Types the model cannot see are left unknown, never guessed.
    for o in pred.objects:
        if o.label == "room":
            assert o.attributes["roomType"] == "unknown" and "name" not in o.attributes
    labels = {o.label for o in pred.objects}
    assert {"wall", "room"} <= labels
    bm.save(trained, tmp_path / "m.joblib")
    again = bm.load(tmp_path / "m.joblib")
    assert np.allclose(again.predict_proba(gray), probs)
    assert json.loads((tmp_path / "m.json").read_text())["featureVersion"] == trained.meta["featureVersion"]


def test_evaluation_report_and_overlay(trained, tmp_path):
    samples = [(load_gray(synthetic_sheet(s)[0]), synthetic_sheet(s)[1]) for s in (60, 61)]
    rep = evaluate(trained, samples, data_label="synthetic test", overlay_dir=tmp_path)
    assert rep["sheets"] == 2 and set(rep["objects"]) == {"wall", "door", "window", "room"}
    assert 0 <= rep["pixel"]["wall"]["iou"] <= 1
    assert (tmp_path / "synth-0060-L0.overlay.png").exists()
    im = overlay(samples[0][0] if isinstance(samples[0][0], Image.Image) else Image.fromarray(samples[0][0]), None, samples[0][1], title="gt")
    assert im.mode == "RGB" and im.size[1] == samples[0][1].image.height + 22
