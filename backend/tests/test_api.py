import json

from fastapi.testclient import TestClient

from app.main import DATA_DIR, app

client = TestClient(app)


def test_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_list_houses():
    res = client.get("/api/houses")
    assert res.status_code == 200
    assert res.json() == [{"id": "sample", "name": "Sample Georgetown Bungalow"}]


def test_sample_house_matches_source_json():
    res = client.get("/api/houses/sample")
    assert res.status_code == 200
    with open(DATA_DIR / "sample-house.json", encoding="utf-8") as f:
        source = json.load(f)
    assert res.json() == source


def test_sample_house_references_are_consistent():
    house = client.get("/api/houses/sample").json()
    wall_ids = {w["id"] for w in house["walls"]}
    assert all(o["wallId"] in wall_ids for o in house["openings"])
    assert any(o["type"] == "door" for o in house["openings"])
    assert len(house["rooms"]) >= 2


def test_unknown_house_is_404():
    res = client.get("/api/houses/does-not-exist")
    assert res.status_code == 404


def test_list_projects():
    res = client.get("/api/projects")
    assert res.status_code == 200
    assert res.json() == [{"id": "sample", "name": "Sample Georgetown Bungalow"}]


def test_sample_project_has_site_and_house():
    res = client.get("/api/projects/sample")
    assert res.status_code == 200
    project = res.json()
    assert set(project) >= {"schemaVersion", "id", "name", "site", "house"}
    # The embedded house is exactly the house endpoint's payload.
    assert project["house"] == client.get("/api/houses/sample").json()
    site = project["site"]
    assert len(site["lot"]["polygon"]) >= 3
    assert site["apron"]["width"] >= 0
    assert all(len(w["points"]) >= 2 for w in site["walkways"])


def test_unknown_project_is_404():
    assert client.get("/api/projects/nope").status_code == 404


def test_site_model_accepts_yard_features():
    from app.models import SiteModel

    site = SiteModel.model_validate(
        {
            "lot": {"polygon": [[0, 0], [15.24, 0], [15.24, 30.48], [0, 30.48]]},
            "ground": {"finish": "grass"},
            "apron": {"width": 0.6},
            "walkways": [{"id": "w", "points": [[3, 0], [3, 5]], "width": 1.2, "finish": "pavers-brick-charcoal"}],
            "groundLevel": -0.15,
            "pavements": [{"id": "drive", "polygon": [[10, 0], [13, 0], [13, 6], [10, 6]], "finish": "concrete"}],
            "fences": [
                {
                    "id": "front",
                    "style": "block-grill",
                    "points": [[0, 0], [15.24, 0]],
                    "height": 1.8,
                    "color": "#ece5d6",
                    "accentColor": "#1f2326",
                }
            ],
            "gates": [{"id": "g", "style": "grill-double", "fenceId": "front", "offset": 11.5, "width": 3.6, "color": "#1f2326"}],
            "drain": {
                "kind": "concrete",
                "line": [[-40, -1.1], [55, -1.1]],
                "width": 0.6,
                "depth": 0.9,
                "bridges": [{"id": "b", "offset": 51.5, "width": 4.0}],
            },
            "street": {"width": 6},
        }
    )
    assert site.fences[0].style == "block-grill"
    assert site.drain.bridges[0].width == 4.0


def test_site_model_accepts_location_placement_and_demo_parcel():
    from app.models import SiteModel

    site = SiteModel.model_validate(
        {
            "lot": {"polygon": [[0, 0], [15.24, 0], [15.24, 30.48], [0, 30.48]]},
            "ground": {"finish": "grass"},
            "apron": {"width": 0.6},
            "walkways": [],
            "groundLevel": -0.15,
            "location": {"crs": "EPSG:4326", "origin": {"lat": 6.8045, "lon": -58.1553}, "elevation": None},
            "orientation": {"frontBearing": 20, "source": "demo"},
            "housePlacement": {"position": [1.52, 6.1], "rotation": 90},
            "terrain": {"provider": "flat"},
            "parcel": {
                "id": "DEMO-001",
                "status": "demo",
                "label": "DEMO-001",
                "source": {"name": "Development test data"},
                "frontage": 15.24,
                "depth": 30.48,
            },
        }
    )
    assert site.location.origin.lat == 6.8045
    assert site.parcel.status == "demo"


def test_site_model_rejects_bad_geography():
    import pytest
    from pydantic import ValidationError

    from app.models import SiteModel

    base = {
        "lot": {"polygon": [[0, 0], [10, 0], [10, 10]]},
        "ground": {"finish": "grass"},
        "apron": {"width": 0},
        "walkways": [],
        "groundLevel": 0,
    }
    with pytest.raises(ValidationError):
        SiteModel.model_validate({**base, "location": {"crs": "EPSG:4326", "origin": {"lat": 95, "lon": 0}}})
    with pytest.raises(ValidationError):
        SiteModel.model_validate({**base, "orientation": {"frontBearing": 360, "source": "survey"}})
    # A parcel can't claim to be official without authoritative source metadata.
    with pytest.raises(ValidationError):
        SiteModel.model_validate(
            {**base, "parcel": {"id": "X", "status": "official", "label": "X", "source": {"name": "someone"}}}
        )


def test_project_document_with_finishes_yard_and_surroundings():
    from app.models import ProjectDocument

    project = client.get("/api/projects/sample").json()
    project["finishes"] = {"materials": {"walls": "acrylic-pastel-blue", "floor": "ceramic-grey-40", "roof": "painted-red"}}
    project["yard"] = {
        "lot": "sample",
        "frontFence": "zinc-sheet",
        "boundaryFence": "chain-link",
        "wallColor": "#ece5d6",
        "gate": "grill-double",
        "steelColor": "#1f2326",
        "drain": "concrete",
        "driveway": "concrete",
        "paths": "pavers-brick-charcoal",
    }
    project["site"]["surroundings"] = {
        "source": "openstreetmap",
        "licence": "ODbL-1.0",
        "attribution": "Surroundings © OpenStreetMap contributors (ODbL)",
        "retrievedAt": "2026-09-24T12:00:00.000Z",
        "radius": 150,
        "basis": {"origin": {"lat": 6.8045, "lon": -58.1553}, "frontBearing": 20},
        "buildings": [{"id": "way/1", "footprint": [[20, 5], [30, 5], [30, 15]], "height": 6, "heightSource": "estimate"}],
        "roads": [{"id": "way/6", "kind": "residential", "width": 6, "points": [[-50, -8], [60, -8]]}],
        "hiddenInLot": 0,
    }
    doc = ProjectDocument.model_validate(
        {"kind": "guyana-house-3d/project", "projectSchemaVersion": 1, "savedAt": "2026-09-24T12:00:00.000Z", "project": project}
    )
    assert doc.project.finishes.materials.walls == "acrylic-pastel-blue"
    assert doc.project.site.surroundings.buildings[0].heightSource == "estimate"


def test_project_document_rejects_other_versions():
    import pytest
    from pydantic import ValidationError

    from app.models import ProjectDocument

    project = client.get("/api/projects/sample").json()
    with pytest.raises(ValidationError):
        ProjectDocument.model_validate({"kind": "guyana-house-3d/project", "projectSchemaVersion": 3, "project": project})


def _test_parcel_site():
    return {
        "lot": {"polygon": [[-8.5, 0], [8.5, 0], [10.5, 18], [5.5, 31], [-7.5, 29]]},
        "ground": {"finish": "grass"},
        "apron": {"width": 0.6},
        "walkways": [],
        "groundLevel": -0.15,
        "location": {"crs": "EPSG:4326", "origin": {"lat": 6.80415, "lon": -58.154548}},
        "orientation": {"frontBearing": 14.5, "source": "user"},
        "parcel": {
            "id": "TEST-GJ-001",
            "status": "test",
            "label": "TEST-GJ-001",
            "source": {"name": "guyana-house-3d TEST parcels (made up)"},
            "provenance": {"provider": "test-geojson", "dataset": "TEST", "sourceId": "TEST-GJ-001", "authoritative": False},
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[-58.15462, 6.80417], [-58.15447, 6.80413], [-58.15449, 6.80397], [-58.15457, 6.80387], [-58.15462, 6.80417]]],
            },
            "calculated": {
                "areaM2": 509.1,
                "perimeterM": 90.2,
                "centroid": {"lat": 6.80403, "lon": -58.15454},
                "bbox": {"south": 6.80387, "west": -58.15462, "north": 6.80417, "east": -58.15447},
                "approxWidthM": 18.4,
                "approxDepthM": 31.5,
                "parts": 1,
                "holes": 0,
            },
            "supplied": {},
            "part": 0,
            "frontEdge": 0,
        },
        "terrain": {
            "provider": "dem",
            "source": "terrain-tiles",
            "zoom": 15,
            "resolution": 4,
            "grid": {"minX": -90, "minZ": -80, "maxX": 90, "maxZ": 110, "cols": 2, "rows": 2, "heights": [1.2, 1.4, 1.1, 1.3]},
            "referenceElevation": 1.25,
            "basis": {"origin": {"lat": 6.80415, "lon": -58.154548}, "frontBearing": 14.5},
            "provenance": {
                "provider": "terrain-tiles",
                "dataset": "Terrain Tiles",
                "retrievedAt": "2026-09-24T12:00:00Z",
                "licence": "Public domain",
                "attribution": "USGS",
                "authoritative": False,
                "accuracy": "coarse",
            },
        },
    }


def test_site_model_accepts_geo_parcel_and_dem_terrain():
    from app.models import SiteModel

    site = SiteModel.model_validate(_test_parcel_site())
    assert site.parcel.status == "test"
    assert site.parcel.geometry.type == "Polygon"
    assert site.terrain.provider == "dem"
    assert site.orientation.source == "user"


def test_parcel_and_terrain_provenance_rules():
    import pytest
    from pydantic import ValidationError

    from app.models import SiteModel

    claim = _test_parcel_site()
    claim["parcel"]["provenance"]["authoritative"] = True  # a test parcel can't claim authority
    with pytest.raises(ValidationError):
        SiteModel.model_validate(claim)
    open_ring = _test_parcel_site()
    open_ring["parcel"]["geometry"]["coordinates"][0].pop()
    with pytest.raises(ValidationError):
        SiteModel.model_validate(open_ring)
    bad_grid = _test_parcel_site()
    bad_grid["terrain"]["grid"]["heights"] = [1, 2]
    with pytest.raises(ValidationError):
        SiteModel.model_validate(bad_grid)
    dem_claim = _test_parcel_site()
    dem_claim["terrain"]["provenance"]["authoritative"] = True
    with pytest.raises(ValidationError):
        SiteModel.model_validate(dem_claim)
