import copy
import hashlib
import json

import pytest
from shapely.geometry import Polygon, box
from shapely import union_all

from ghai.realworld.coverage_room_recovery import propose_pair


def region(identity, label, points, *, kind="box"):
    return {"id": identity, "label": label, "geometry": {"type": kind, "points": points}}


def paired_arms():
    classes = ["background", "wall", "door", "window", "room"]
    config = {"classes": classes, "inputSize": 128}
    config_hash = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    provenance = {"caseId": "room-fixture", "sourceHashKind": "original-file", "sourceSha256": "1" * 64,
                  "protocolSha256": "2" * 64, "sourceSize": [600, 400], "preparedSize": [600, 400],
                  "sourceToPrepared": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "coordinateFrame": "prepared-sheet-pixels",
                  "model": {"kind": "callback", "inputSize": 128, "classes": classes, "config": config,
                            "configSha256": config_hash}}
    wall = region("crop-wall", "wall", [[100, 30], [112, 160]])
    rooms = [region("crop-small", "room", [[20, 40], [100, 150]]),
             region("crop-main", "room", [[112, 40], [400, 240]])]
    parent = region("merged", "room", [[20, 40], [400, 40], [400, 90], [460, 90], [460, 200],
                                       [400, 200], [400, 240], [112, 240], [112, 150], [20, 150]], kind="polygon")
    added_annex = region("annex", "room", [[500, 260], [560, 340]])
    partial_wall = region("full-wall", "wall", [[100, 30], [112, 117]])
    return tuple({"status": "conversion-failed", "provenance": {**copy.deepcopy(provenance), "arm": name},
                  "annotation": {"image": {"width": 600, "height": 400}, "objects": objects},
                  "recognitionTrace": {"processedBounds": bounds}}
                 for name, objects, bounds in (("A", [wall, *rooms], [0, 0, 425, 400]),
                                               ("C", [partial_wall, parent, added_annex], [0, 0, 600, 400])))


def test_recovery_uses_local_partial_wall_and_preserves_added_full_sheet_geometry():
    crop, full = paired_arms()
    original = copy.deepcopy((crop, full))
    result = propose_pair(crop, full)
    proposal, = result["proposals"]
    assert proposal["parentId"] == "merged"
    assert proposal["wallSupport"] == [{"cropWallId": "crop-wall", "targetFraction": .7}]
    assert [part["cropRoomId"] for part in proposal["parts"]] == ["crop-small", "crop-main"]
    pieces = union_all([Polygon(part["geometry"]["points"]) for part in proposal["parts"]])
    assert pieces.covers(box(400, 90, 460, 200))
    assert pieces.intersection(box(100, 40, 112, 150)).area == 0
    assert (crop, full) == original


@pytest.mark.parametrize("fault, reason", [("passage", "aligned-open-passage"), ("remote", "insufficient-aligned-wall-evidence"),
                                           ("open-plan", "insufficient-aligned-wall-evidence")])
def test_abstains_on_known_passage_or_missing_local_separator(fault, reason):
    crop, full = paired_arms()
    objects = full["annotation"]["objects"]
    if fault == "passage":
        objects.append(region("short-open-arch", "opening", [[100, 108], [112, 130]]))
    elif fault == "remote":
        crop["annotation"]["objects"][0]["geometry"]["points"][1][1] = 340
        objects[0]["geometry"]["points"] = [[100, 150], [112, 330]]
    else:
        objects.pop(0)
    result = propose_pair(crop, full)
    assert not result["proposals"] and result["reviews"]["merged"] == reason


@pytest.mark.parametrize("field, value", [("sourceSha256", "3" * 64), ("protocolSha256", "3" * 64),
                                          ("sourceToPrepared", [[1, 0, 10], [0, 1, 0], [0, 0, 1]])])
def test_rejects_incompatible_saved_arm(field, value):
    crop, full = paired_arms()
    full["provenance"][field] = value
    result = propose_pair(crop, full)
    assert result["status"] == "unavailable" and not result["proposals"]
