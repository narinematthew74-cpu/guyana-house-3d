import json

from conftest import AI

from ghai.taxonomy import UNKNOWN, cvat_label_config, load_taxonomy, taxonomy_markdown, taxonomy_problems

RAW = json.loads((AI / "taxonomy" / "labels.v1.json").read_text(encoding="utf-8"))


def test_taxonomy_file_is_well_formed():
    assert taxonomy_problems(RAW) == []
    tax = load_taxonomy()
    assert tax.version == RAW["version"] == "1.1.0"
    for required in ("wall", "opening", "column", "beam", "slab", "room", "floor", "ceiling", "door", "window", "stair", "railing",
                     "dimension", "text", "room_label", "north_arrow", "scale_indicator", "drawing_title", "architectural_symbol"):
        assert tax.label(required) is not None, required


def test_every_choice_list_allows_unknown_and_every_label_is_documented():
    for l in load_taxonomy().labels:
        assert l.definition and l.examples and l.edge_cases and l.do_not_label, l.id
        for a in l.attributes:
            if a.type == "enum":
                assert UNKNOWN in a.values, f"{l.id}.{a.name}"


def test_problems_are_reported():
    bad = json.loads(json.dumps(RAW))
    bad["labels"][0]["attributes"][0]["values"] = ["exterior"]
    bad["labels"][1]["examples"] = []
    bad["labels"].append(dict(bad["labels"][0]))
    probs = taxonomy_problems(bad)
    assert any("must allow 'unknown'" in p for p in probs)
    assert any("needs examples" in p for p in probs)
    assert any("unique" in p for p in probs)


def test_attribute_checks():
    wall = load_taxonomy().label("wall")
    assert wall.attribute("wallType").check("exterior") is None
    assert wall.attribute("wallType").check(UNKNOWN) is None
    assert wall.attribute("wallType").check("brick") is not None
    assert wall.attribute("thickness_mm").check(150.0) is None
    assert wall.attribute("thickness_mm").check(float("nan")) is not None
    assert wall.attribute("thickness_mm").check("thick") is not None


def test_plan_features_cover_local_characteristics():
    feats = set(load_taxonomy().plan_features)
    assert {"veranda_gallery", "raised_foundation", "exterior_stair", "bottom_house_open", "front_drain", "drain_bridge", "fence", "gate",
            "carport", "garage", "tropical_yard", "zinc_roof", "concrete_construction", "timber_construction"} <= feats


def test_minor_versions_are_backwards_compatible():
    from ghai.taxonomy import compatible

    assert compatible("1.0.0", "1.1.0") and compatible("1.1.0", "1.1.0")
    assert not compatible("1.2.0", "1.1.0") and not compatible("2.0.0", "1.1.0") and not compatible("x", "1.1.0")
    dim = load_taxonomy().label("dimension")
    assert dim.attribute("value").type == "number" and "ft" in dim.attribute("unit").values and dim.attribute("value_mm") is not None


def test_cvat_config_matches_taxonomy():
    cfg = cvat_label_config()
    assert [c["name"] for c in cfg] == load_taxonomy().label_ids
    committed = json.loads((AI / "cvat" / "labels.json").read_text(encoding="utf-8"))
    assert committed == cfg, "ai/cvat/labels.json is stale: run python -m ghai cvat-labels"
    wall = cfg[0]
    sel = next(a for a in wall["attributes"] if a["name"] == "wallType")
    assert sel["input_type"] == "select" and sel["default_value"] == UNKNOWN


def test_generated_doc_is_current():
    doc = (AI.parent / "docs" / "AI_LABEL_TAXONOMY.md").read_text(encoding="utf-8")
    assert doc == taxonomy_markdown(), "docs/AI_LABEL_TAXONOMY.md is stale: run python -m ghai taxonomy --markdown ../docs/AI_LABEL_TAXONOMY.md"
