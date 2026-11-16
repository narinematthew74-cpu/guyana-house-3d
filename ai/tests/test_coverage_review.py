"""Offline review contract/security tests over authored saved geometry only."""
import base64
import copy
import hashlib
from html.parser import HTMLParser
import json

import pytest

from ghai.realworld.coverage_review import ReviewError, generate_review, main, render_review, review_payload


def fixture():
    trace = {"schemaVersion": "ghai.recognition-trace/1", "coordinateFrame": "prepared-sheet-pixels",
             "sourceCoordinateFrame": "exif-oriented-source-pixels", "preparedSize": [240, 160], "sourceSize": [480, 320],
             "sourceToPrepared": [[.5, 0, 0], [0, .5, 0], [0, 0, 1]], "processedBounds": [10, 10, 220, 150],
             "processedSourcePolygon": [[20, 20], [440, 20], [440, 300], [20, 300]], "sourceAreaFraction": .765625,
             "counts": {"rawComponents": 3, "afterMorphology": 2, "afterClosure": 2, "extracted": 2, "normalized": 2, "reconstructed": None},
             "candidates": [{"id": "tiny-room", "stage": "reconstruction", "status": "excluded", "reason": "below-reconstruction-area-limit",
                             "geometryBasis": "component-envelope", "geometry": {"type": "polygon", "points": [[100, 30], [110, 30], [110, 40], [100, 40]]}}],
             "omittedCandidates": 4, "notes": ["Authored display fixture; no neural result."]}
    arm = {"status": "conversion-failed", "metresPerPreparedPixel": None,
           "provenance": {"coordinateFrame": "prepared-sheet-pixels", "sourceSha256": "a"*64, "preparedSize": [240, 160], "sourceSize": [480, 320], "sourceToPrepared": trace["sourceToPrepared"],
                          "outputPaths": {"privateRoot": "/PRIVATE/source"}},
           "annotation": {"image": {"width": 240, "height": 160, "file": "/PRIVATE/drawing.png", "raster": "data:image/png;base64,RASTER_BYTES"},
                          "objects": [{"id": "room-one", "label": "room", "geometry": {"type": "polygon", "points": [[20, 20], [80, 20], [80, 80], [20, 80]]}},
                                      {"id": "wall-one", "label": "wall", "geometry": {"type": "polyline", "points": [[20, 20], [120, 20]]}}]},
           "recognitionTrace": trace, "conversionErrors": ["Scale unavailable in this fixture"],
           "failures": [{"stage": "conversion", "type": "ConversionError", "message": "Scale unavailable in this fixture"}], "warnings": ["Review the saved evidence"]}
    return {"schemaVersion": "ghai.coverage-isolation-report/1", "researchOnly": True, "trainingAllowed": False, "productionChangesAllowed": False,
            "status": "partial", "mode": "oracle", "problems": [], "cases": [
                {"caseId": "paired-synthetic", "familyId": "display-family", "kind": "synthetic-regression", "status": "completed-with-failures", "arms": {"A": arm, "B": copy.deepcopy(arm)},
                 "metrics": {"reference": {"room": {"eligible": True, "declaredComplete": True, "status": "eligible", "count": 2},
                                             "wall": {"eligible": False, "declaredComplete": False, "status": "unknown", "count": None}}}},
                {"caseId": "blocked-synthetic", "familyId": "blocked-family", "kind": "synthetic-regression", "status": "blocked",
                 "arms": {}, "problems": ["Checkpoint unavailable"]}]}


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__(); self.scripts = []; self.styles = []; self.active = None; self.csp = None
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "meta" and values.get("http-equiv") == "Content-Security-Policy": self.csp = values["content"]
        if tag in ("script", "style"):
            target = {"attrs": values, "text": ""}; (self.scripts if tag == "script" else self.styles).append(target); self.active = target
    def handle_data(self, data):
        if self.active is not None: self.active["text"] += data
    def handle_endtag(self, tag):
        if tag in ("script", "style"): self.active = None


def payload(html):
    doc = Document(html)
    return json.loads(next(script["text"] for script in doc.scripts if script["attrs"].get("id") == "evidence-data"))


def test_preserves_failed_and_blocked_cases_unknown_truth_scale_and_all_recorded_geometry():
    value = review_payload(fixture())
    assert len(value["cases"]) == 2 and value["cases"][1]["status"] == "blocked"
    arm = value["cases"][0]["arms"]["A"]
    assert arm["status"] == "conversion-failed" and arm["scale"] is None
    assert arm["conversionErrors"] == ["Scale unavailable in this fixture"]
    assert arm["trace"]["counts"]["reconstructed"] is None and arm["trace"]["omittedCandidates"] == 4
    assert arm["objects"][0]["geometry"]["points"] == [[20, 20], [80, 20], [80, 80], [20, 80]]
    assert value["cases"][0]["truth"]["room"]["eligible"] is True
    assert value["cases"][0]["truth"]["window"] == {"eligible": False, "declaredComplete": False, "status": "unknown", "count": None}
    html = render_review(fixture())
    assert "/PRIVATE/" not in html and "RASTER_BYTES" not in html
    assert value["sourceRastersIncluded"] is False


def test_source_attachment_requires_a_common_original_file_and_keeps_it_out_of_the_html():
    report = fixture()
    arms = report["cases"][0]["arms"]
    for arm in arms.values():
        arm["provenance"]["sourceHashKind"] = "original-file"
    rendered = render_review(report)
    data = payload(rendered)
    alias = hashlib.sha256(("a" * 64).encode("ascii")).hexdigest()
    assert data["cases"][0]["sourceAttachment"] == {"key": "source-" + alias, "size": [480, 320]}
    assert data["cases"][0]["arms"]["A"]["annotationRecorded"] is True
    assert "sourceAttachment" not in data["cases"][1]
    assert "img-src blob:" in Document(rendered).csp
    assert "connect-src 'none'" in Document(rendered).csp
    assert all(value not in rendered for value in ("a" * 64, "RASTER_BYTES", "/PRIVATE/"))

    arms["B"]["provenance"]["sourceSha256"] = "b" * 64
    conflicting = render_review(report)
    assert "sourceAttachment" not in payload(conflicting)["cases"][0]
    assert "img-src 'none'" in Document(conflicting).csp
    assert 'id="source-file"' not in conflicting

    arms["B"]["provenance"].update(sourceSha256="a" * 64, sourceHashKind="decoded-gray-array")
    assert "sourceAttachment" not in review_payload(report)["cases"][0]


def test_html_is_immutable_deterministic_lf_utf8_and_verifiable_across_paths(tmp_path):
    source = tmp_path / "source.json"; source.write_text(json.dumps(fixture()))
    a, b = tmp_path / "a.html", tmp_path / "b.html"
    receipt = generate_review(source, a); generate_review(source, b)
    assert a.read_bytes() == b.read_bytes() == render_review(fixture()).encode("utf-8")
    assert b"\r\n" not in a.read_bytes()
    assert receipt["sha256"] == hashlib.sha256(a.read_bytes()).hexdigest()
    assert receipt["caseCount"] == 2 and receipt["armCount"] == 2
    before = a.read_bytes()
    with pytest.raises(FileExistsError): generate_review(source, a)
    assert a.read_bytes() == before
    empty = tmp_path / "existing-empty.html"; empty.touch()
    with pytest.raises(FileExistsError): generate_review(source, empty)
    assert empty.exists() and empty.stat().st_size == 0


def test_safe_json_script_data_cannot_break_out_or_trigger_nested_template_substitution():
    report = fixture(); malicious = '</script><script>alert("x")</script>&\u2028__REVIEW_JS__'
    report["cases"][0]["arms"]["A"]["recognitionTrace"]["candidates"][0]["reason"] = malicious
    report["cases"][0]["caseId"] = '<img src="https://example.invalid/private">'
    html = render_review(report); parsed = Document(html)
    assert len(parsed.scripts) == 2 and len(parsed.styles) == 1
    assert '</script><script>alert' not in html and '<img src="https:' not in html
    recovered = payload(html)
    assert recovered["cases"][0]["arms"]["A"]["trace"]["candidates"][0]["reason"] == malicious
    assert recovered["cases"][0]["caseId"] == report["cases"][0]["caseId"]


def test_local_private_diagnostic_text_is_retained_with_an_explicit_privacy_note():
    report = fixture(); report["problems"] = ["Missing local file C:\\private\\weights.pt"]
    html = render_review(report)
    assert payload(html)["problems"] == report["problems"]
    assert "Local warning/error text may include private paths or details" in html


def test_overlay_source_identity_is_opaque_shared_only_when_verified_and_bundle_compatible():
    report = fixture(); value = review_payload(report); arms = value["cases"][0]["arms"]
    expected = "source-"+hashlib.sha256(("a"*64).encode("ascii")).hexdigest()
    assert arms["A"]["sourceKey"] == arms["B"]["sourceKey"] == expected
    assert "a"*64 not in json.dumps(value)
    report["cases"][0]["arms"]["B"]["provenance"]["sourceSha256"] = "b"*64
    different = review_payload(report)["cases"][0]["arms"]
    assert different["A"]["sourceKey"] != different["B"]["sourceKey"]
    p = report["cases"][0]["arms"]["A"]["provenance"]
    del p["sourceSha256"]; p["reviewSourceId"] = expected
    assert review_payload(report)["cases"][0]["arms"]["A"]["sourceKey"] is None
    report["reviewPolicy"] = {"name": "GEOMETRY-ONLY REVIEW", "privateDerivedGeometry": True, "anonymous": False,
                              "sourceRastersIncluded": False, "rawFilesIncluded": False, "freeTextIncluded": False}
    assert review_payload(report)["cases"][0]["arms"]["A"]["sourceKey"] == expected
    del p["reviewSourceId"]
    assert review_payload(report)["cases"][0]["arms"]["A"]["sourceKey"] is None


def test_csp_matches_exact_inline_assets_and_disallows_network_and_dynamic_code():
    doc = Document(render_review(fixture()))
    js = next(script["text"] for script in doc.scripts if script["attrs"].get("type") != "application/json")
    for text in (js, doc.styles[0]["text"]):
        digest = base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
        assert "'sha256-" + digest + "'" in doc.csp
    assert "default-src 'none'" in doc.csp and "connect-src 'none'" in doc.csp
    for forbidden in ("fetch(", "XMLHttpRequest", "WebSocket", "eval(", "new Function", ".innerHTML", "document.write", "http://", "https://"):
        # The SVG namespace is an identifier, never a network request.
        assert forbidden not in js.replace("http://www.w3.org/2000/svg", "svg-namespace")


@pytest.mark.parametrize("fault", ["schema", "nonresearch", "duplicate-case", "unknown-arm", "nonfinite", "outside", "box", "too-many-points", "singular", "horizon", "registration-conflict", "trace-frame", "negative-count"])
def test_rejects_malformed_bounded_report_evidence(fault):
    report = fixture(); arm = report["cases"][0]["arms"]["A"]
    if fault == "schema": report["schemaVersion"] = "future"
    elif fault == "nonresearch": report["researchOnly"] = False
    elif fault == "duplicate-case": report["cases"].append(copy.deepcopy(report["cases"][0]))
    elif fault == "unknown-arm": report["cases"][0]["arms"]["D"] = copy.deepcopy(arm)
    elif fault == "nonfinite": arm["annotation"]["objects"][0]["geometry"]["points"][0][0] = float("inf")
    elif fault == "outside": arm["annotation"]["objects"][0]["geometry"]["points"][0][0] = 241
    elif fault == "box": arm["annotation"]["objects"][0]["geometry"] = {"type": "box", "points": [[20, 20], [10, 10]]}
    elif fault == "too-many-points": arm["annotation"]["objects"][0]["geometry"]["points"] = [[20, 20]] * 1001
    elif fault == "singular": arm["provenance"]["sourceToPrepared"] = [[0, 0, 0]] * 3
    elif fault == "horizon":
        arm["provenance"]["sourceToPrepared"] = [[1, 0, 0], [0, 1, 0], [.02, 0, 1]]
        arm["recognitionTrace"] = None
    elif fault == "registration-conflict": arm["provenance"]["sourceToPrepared"] = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    elif fault == "trace-frame": arm["recognitionTrace"]["preparedSize"] = [200, 160]
    elif fault == "negative-count": arm["recognitionTrace"]["counts"]["extracted"] = -1
    with pytest.raises(ReviewError): render_review(report)


def test_preserves_raw_self_crossing_annotation_as_evidence_instead_of_repairing_it():
    report = fixture(); points = [[20, 20], [80, 80], [80, 20], [20, 80]]
    report["cases"][0]["arms"]["A"]["annotation"]["objects"][0]["geometry"]["points"] = points
    assert payload(render_review(report))["cases"][0]["arms"]["A"]["objects"][0]["geometry"]["points"] == points


@pytest.mark.parametrize("field", ["metrics", "reference", "arms", "provenance", "failures", "truth-class"])
def test_malformed_optional_records_are_rejected_instead_of_crashing_or_appearing_unknown(field):
    report = fixture(); case = report["cases"][0]; arm = case["arms"]["A"]
    if field == "metrics": case["metrics"] = "malformed"
    elif field == "reference": case["metrics"]["reference"] = []
    elif field == "arms": case["arms"] = []
    elif field == "provenance": arm["provenance"] = []
    elif field == "failures": arm["failures"] = {}
    elif field == "truth-class": case["metrics"]["reference"]["room"] = []
    with pytest.raises(ReviewError): render_review(report)


def test_sanitized_failure_counts_work_without_free_text_or_original_provenance():
    report = fixture(); arm = report["cases"][0]["arms"]["A"]
    arm.pop("warnings"); arm["warningCount"] = 3
    arm.pop("conversionErrors"); arm["conversionErrorCount"] = 2
    arm["failures"] = [{"stage": "conversion", "type": "ConversionError"}]
    report["cases"][0]["problems"] = []; report["cases"][0]["problemCount"] = 2
    value = payload(render_review(report))["cases"][0]
    assert value["problemCount"] == 2 and value["arms"]["A"]["warningCount"] == 3
    assert value["arms"]["A"]["conversionErrorCount"] == 2
    assert value["arms"]["A"]["failures"] == ["conversion: ConversionError"]


def test_json_limits_duplicate_keys_and_nonfinite_literals_are_rejected_before_output(tmp_path, monkeypatch):
    import ghai.realworld.coverage_review as module
    source, target = tmp_path / "bad.json", tmp_path / "review.html"
    for text in ('{"schemaVersion":"one","schemaVersion":"two"}', '{"bad":NaN}', '{"bad":1e999}'):
        source.write_text(text)
        with pytest.raises(ReviewError): generate_review(source, target)
        assert not target.exists()
    monkeypatch.setattr(module, "MAX_REPORT_BYTES", 16)
    source.write_bytes(b" " * 17)
    with pytest.raises(ReviewError, match="exceeds"): generate_review(source, target)


def test_cli_creates_review_and_preserves_blocked_report_state(tmp_path, capsys):
    source = tmp_path / "report.json"; target = tmp_path / "review.html"
    report = fixture(); report["status"] = "blocked"; report["cases"] = []
    source.write_text(json.dumps(report))
    assert main(["--report", str(source), "--out", str(target)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "created"
    assert payload(target.read_text())["status"] == "blocked"
    assert main(["--report", str(source), "--out", str(target)]) == 2
