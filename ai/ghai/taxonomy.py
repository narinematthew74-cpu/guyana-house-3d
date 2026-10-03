"""The versioned label taxonomy (ai/taxonomy/labels.vN.json)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

TAXONOMY_DIR = Path(__file__).resolve().parents[1] / "taxonomy"
CURRENT_VERSION = "1.1.0"
UNKNOWN = "unknown"


@dataclass(frozen=True)
class Attribute:
    name: str
    type: str  # enum | number | text
    required: bool
    values: tuple[str, ...] = ()
    min: float | None = None
    max: float | None = None
    unit: str | None = None

    def check(self, value: Any) -> str | None:
        """Why `value` is not acceptable, or None. None / "unknown" are always acceptable (flagged elsewhere)."""
        if value is None or value == UNKNOWN or value == "":
            return None
        if self.type == "enum":
            return None if value in self.values else f"'{value}' is not one of {', '.join(self.values)}"
        if self.type == "number":
            try:
                v = float(value)
            except (TypeError, ValueError):
                return f"'{value}' is not a number"
            if v != v or v in (float("inf"), float("-inf")):
                return "not a finite number"
            if self.min is not None and v < self.min:
                return f"{v} is below the minimum {self.min} {self.unit or ''}".strip()
            if self.max is not None and v > self.max:
                return f"{v} is above the maximum {self.max} {self.unit or ''}".strip()
            return None
        return None if isinstance(value, str) else "must be text"


@dataclass(frozen=True)
class Label:
    id: str
    group: str
    geometry: tuple[str, ...]
    attributes: tuple[Attribute, ...]
    definition: str
    examples: tuple[str, ...] = ()
    edge_cases: tuple[str, ...] = ()
    do_not_label: tuple[str, ...] = ()

    def attribute(self, name: str) -> Attribute | None:
        return next((a for a in self.attributes if a.name == name), None)


@dataclass(frozen=True)
class Taxonomy:
    name: str
    version: str
    labels: tuple[Label, ...]
    plan_features: tuple[str, ...]

    def label(self, label_id: str) -> Label | None:
        return next((l for l in self.labels if l.id == label_id), None)

    @property
    def label_ids(self) -> list[str]:
        return [l.id for l in self.labels]


def _version_file(version: str) -> Path:
    major = version.split(".")[0]
    return TAXONOMY_DIR / f"labels.v{major}.json"


@lru_cache(maxsize=4)
def compatible(annotation_version: str, taxonomy_version: str = CURRENT_VERSION) -> bool:
    """An annotation is valid under a taxonomy of the same major version and an equal or newer
    minor version (minor versions only add optional attributes, values and features)."""
    try:
        a = [int(x) for x in annotation_version.split(".")[:2]]
        t = [int(x) for x in taxonomy_version.split(".")[:2]]
    except ValueError:
        return False
    return a[0] == t[0] and a[1] <= t[1]


def load_taxonomy(version: str = CURRENT_VERSION) -> Taxonomy:
    raw = json.loads(_version_file(version).read_text(encoding="utf-8"))
    if raw["version"] != version:
        raise ValueError(f"Taxonomy file has version {raw['version']}, not {version}")
    labels = []
    for l in raw["labels"]:
        attrs = tuple(
            Attribute(
                name=a["name"],
                type=a["type"],
                required=bool(a.get("required")),
                values=tuple(a.get("values", ())),
                min=a.get("min"),
                max=a.get("max"),
                unit=a.get("unit"),
            )
            for a in l["attributes"]
        )
        labels.append(Label(l["id"], l["group"], tuple(l["geometry"]), attrs, l["definition"], tuple(l.get("examples", ())), tuple(l.get("edgeCases", ())), tuple(l.get("doNotLabel", ()))))
    return Taxonomy(raw["taxonomy"], raw["version"], tuple(labels), tuple(raw["planFeatures"]["values"]))


def taxonomy_problems(raw: dict) -> list[str]:
    """Structural checks on a taxonomy file (used by the tests and when adding a version)."""
    p: list[str] = []
    ids = [l.get("id") for l in raw.get("labels", [])]
    if len(ids) != len(set(ids)):
        p.append("label ids must be unique")
    for l in raw.get("labels", []):
        if l.get("group") not in ("structural", "architectural", "annotation"):
            p.append(f"{l.get('id')}: unknown group {l.get('group')}")
        if not l.get("geometry") or any(g not in ("polygon", "polyline", "box", "points") for g in l["geometry"]):
            p.append(f"{l.get('id')}: bad geometry types")
        for key in ("definition", "examples", "edgeCases", "doNotLabel"):
            if not l.get(key):
                p.append(f"{l.get('id')}: needs {key}")
        names = [a["name"] for a in l.get("attributes", [])]
        if len(names) != len(set(names)):
            p.append(f"{l.get('id')}: attribute names must be unique")
        for a in l.get("attributes", []):
            if a["type"] == "enum" and UNKNOWN not in a.get("values", []):
                p.append(f"{l['id']}.{a['name']}: enum attributes must allow '{UNKNOWN}'")
    return p


def cvat_label_config(tax: Taxonomy | None = None) -> list[dict]:
    """The label constructor JSON to paste into a CVAT project ("Raw" labels editor)."""
    tax = tax or load_taxonomy()
    cvat_type = {"polygon": "polygon", "polyline": "polyline", "box": "rectangle", "points": "points"}
    out = []
    colors = ["#e6194b", "#3cb44b", "#ffe119", "#4363d8", "#f58231", "#911eb4", "#46f0f0", "#f032e6", "#bcf60c", "#fabebe",
              "#008080", "#e6beff", "#9a6324", "#800000", "#aaffc3", "#808000", "#000075", "#808080", "#ffd8b1", "#000000"]
    for i, l in enumerate(tax.labels):
        attrs = []
        for a in l.attributes:
            if a.type == "enum":
                attrs.append({"name": a.name, "mutable": False, "input_type": "select", "default_value": UNKNOWN, "values": list(a.values)})
            elif a.type == "number":
                # CVAT number attributes need "min;max;step"; free text keeps "unknown" possible.
                attrs.append({"name": a.name, "mutable": False, "input_type": "text", "default_value": "", "values": [""]})
            else:
                attrs.append({"name": a.name, "mutable": False, "input_type": "text", "default_value": "", "values": [""]})
        out.append({"name": l.id, "color": colors[i % len(colors)], "type": "any" if len(l.geometry) > 1 else cvat_type[l.geometry[0]], "attributes": attrs})
    return out


def taxonomy_markdown(tax: Taxonomy | None = None) -> str:
    """docs/AI_LABEL_TAXONOMY.md, generated from the taxonomy file so the two never drift."""
    tax = tax or load_taxonomy()
    out = [
        "# AI label taxonomy",
        "",
        f"<!-- Generated by `python -m ghai taxonomy --markdown ../docs/AI_LABEL_TAXONOMY.md` from ai/taxonomy/labels.v{tax.version.split('.')[0]}.json. Do not edit by hand. -->",
        "",
        f"Taxonomy **{tax.name}**, version **{tax.version}**. Labels are what annotators draw on a drawing sheet",
        "(in CVAT) and what models predict. Coordinates are image pixels, x right, y down.",
        "",
        "## Rules for every label",
        "",
        "- **Unknown is an answer.** Every choice list has `unknown`. If the drawing doesn't show it, choose `unknown` / leave the",
        "  number empty. Never guess a value to fill a field: unknowns are routed to review, guesses become wrong training data.",
        "- **Required** attributes must be set or explicitly `unknown`; the validator lists unknown required values as *needs review*.",
        "- **Label what is drawn**, not what the building probably has. Nothing is inferred from other sheets while annotating.",
        "- **Personal data:** never transcribe names, addresses, phone numbers, signatures or stamps. Title blocks are not annotated beyond `drawing_title`.",
        "- **Level:** the sheet's level is set once per sheet (L0 = ground floor, L1 = first floor above…). Use the per-object `level` only for",
        "  objects that belong to another level (e.g. an upper-floor outline drawn dashed on the ground-floor plan).",
        "- **Versioning:** the meaning of a label or value never changes within a version. Changes create `labels.v2.json` plus a migration,",
        "  and every annotation records the `taxonomyVersion` it follows.",
        "",
        "Geometry types: **polygon** (closed area), **polyline** (open line), **box** (two corners: top-left, bottom-right), **points**.",
        "",
    ]
    groups = {"structural": "Structural", "architectural": "Architectural", "annotation": "Annotation (drawing information)"}
    for g, title in groups.items():
        out += [f"## {title}", ""]
        for l in tax.labels:
            if l.group != g:
                continue
            out += [f"### `{l.id}`", "", l.definition, "", f"**Geometry:** {', '.join(l.geometry)}", ""]
            req = [a for a in l.attributes if a.required]
            opt = [a for a in l.attributes if not a.required]

            def fmt(a):
                if a.type == "enum":
                    return f"`{a.name}` — one of {', '.join(f'`{v}`' for v in a.values)}"
                return f"`{a.name}` — {a.type}"

            out.append("**Required attributes:** " + ("; ".join(fmt(a) for a in req) if req else "none"))
            out.append("")
            out.append("**Optional attributes:** " + ("; ".join(fmt(a) for a in opt) if opt else "none"))
            out += ["", "**Examples**", ""] + [f"- {x}" for x in l.examples]
            out += ["", "**Edge cases**", ""] + [f"- {x}" for x in l.edge_cases]
            out += ["", "**Do NOT label as this**", ""] + [f"- {x}" for x in l.do_not_label] + [""]
    out += [
        "## Plan features (per plan, in the manifest — not drawn)",
        "",
        "Observable local characteristics recorded in a manifest entry's `localFeatures` when the drawings clearly show them.",
        "They describe what is drawn, not assumptions about Guyanese houses in general.",
        "",
    ] + [f"- `{f}`" for f in tax.plan_features] + [""]
    return "\n".join(out)
