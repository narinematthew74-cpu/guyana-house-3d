"""CVAT → GuyanaHouse annotation format.

Input: a "CVAT for images 1.1" XML export (annotations.xml). CVAT is the annotation tool,
not the source of truth: every export is converted into ghx.annotation/1 JSON, validated,
and stored with the dataset. Labels and attributes must come from the taxonomy (use
`python -m ghai cvat-labels` to create the CVAT project's labels). Anything that doesn't
map is reported, never silently dropped.

Coordinates stay in image pixels (CVAT uses x right, y down, like us).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any

from .schemas import AnnotationObject, Geometry, ImageRef, SheetAnnotation
from .taxonomy import UNKNOWN, Taxonomy, load_taxonomy

SHAPE_TAGS = {"polygon": "polygon", "polyline": "polyline", "box": "box", "points": "points"}


@dataclass
class CvatConversion:
    annotations: list[SheetAnnotation] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    skipped: int = 0


def _points(s: str) -> list[list[float]]:
    out = []
    for pair in s.strip().split(";"):
        if not pair:
            continue
        x, y = pair.split(",")
        out.append([round(float(x), 2), round(float(y), 2)])
    return out


def _attr_value(raw: str | None, attr) -> Any:
    if raw is None:
        return None
    v = raw.strip()
    if v == "" or v.lower() == UNKNOWN:
        return UNKNOWN if attr is not None and attr.type == "enum" else None
    if attr is not None and attr.type == "number":
        try:
            return float(v)
        except ValueError:
            return v  # validation will report it
    return v


def convert_cvat_xml(
    xml_text: str,
    plan_id_for: dict[str, dict] | None = None,
    tax: Taxonomy | None = None,
    annotator: str = "cvat",
) -> CvatConversion:
    """Convert every <image> in a CVAT export.

    `plan_id_for` maps an image name (as in the export) to {planId, sheetId, sheetKind, level,
    metresPerPixel}; images not in the map are converted with ids derived from the file name.
    """
    tax = tax or load_taxonomy()
    root = ET.fromstring(xml_text)
    version = (root.findtext("version") or "").strip()
    out = CvatConversion()
    if version and version != "1.1":
        out.problems.append(f"CVAT export version {version}: this converter was written for 1.1 — check the result")
    for img in root.iter("image"):
        name = img.get("name", "")
        meta = (plan_id_for or {}).get(name) or (plan_id_for or {}).get(name.split("/")[-1]) or {}
        stem = name.split("/")[-1].rsplit(".", 1)[0]
        objects: list[AnnotationObject] = []
        n = 0
        for el in img:
            tag = el.tag
            if tag not in SHAPE_TAGS:
                if tag in ("mask", "ellipse", "cuboid", "skeleton", "tag"):
                    out.problems.append(f"{name}: <{tag}> shapes are not used by the taxonomy (object skipped)")
                    out.skipped += 1
                continue
            label_id = el.get("label", "")
            label = tax.label(label_id)
            if label is None:
                out.problems.append(f"{name}: label '{label_id}' is not in taxonomy {tax.version} (object skipped)")
                out.skipped += 1
                continue
            n += 1
            if tag == "box":
                pts = [[float(el.get("xtl")), float(el.get("ytl"))], [float(el.get("xbr")), float(el.get("ybr"))]]
            else:
                pts = _points(el.get("points", ""))
            attrs: dict[str, Any] = {}
            level = None
            for a in el.findall("attribute"):
                aname = a.get("name", "")
                spec = label.attribute(aname)
                if spec is None:
                    out.problems.append(f"{name}: {label_id} attribute '{aname}' is not in the taxonomy (ignored)")
                    continue
                value = _attr_value(a.text, spec)
                if aname == "level":
                    level = None if value in (None, UNKNOWN) else value
                    continue
                if value is not None:
                    attrs[aname] = value
            # Required attributes that CVAT didn't export stay explicitly unknown.
            for spec in label.attributes:
                if spec.required and spec.name not in attrs:
                    attrs[spec.name] = UNKNOWN if spec.type == "enum" else None
            objects.append(
                AnnotationObject(
                    id=f"{label_id}-{n}",
                    label=label_id,
                    geometry=Geometry(type=SHAPE_TAGS[tag], points=pts),
                    attributes=attrs,
                    level=level,
                    occluded=el.get("occluded", "0") == "1",
                )
            )
        out.annotations.append(
            SheetAnnotation(
                planId=meta.get("planId", stem),
                sheetId=meta.get("sheetId", stem),
                sheetKind=meta.get("sheetKind", "floor_plan"),
                level=meta.get("level", "L0"),
                image=ImageRef(file=name, width=int(img.get("width")), height=int(img.get("height")), sha256=meta.get("sha256")),
                taxonomyVersion=tax.version,
                producedBy={"kind": "human", "name": annotator, "tool": "cvat", "format": "CVAT for images 1.1"},
                objects=objects,
                metresPerPixel=meta.get("metresPerPixel"),
            )
        )
    return out


def to_cvat_xml(annotations: list[SheetAnnotation], tax: Taxonomy | None = None, task_name: str = "ghai") -> str:
    """The reverse direction, for loading pre-annotations (e.g. model predictions) into CVAT."""
    tax = tax or load_taxonomy()
    root = ET.Element("annotations")
    ET.SubElement(root, "version").text = "1.1"
    meta = ET.SubElement(root, "meta")
    task = ET.SubElement(meta, "task")
    ET.SubElement(task, "name").text = task_name
    labels = ET.SubElement(task, "labels")
    for l in tax.labels:
        le = ET.SubElement(labels, "label")
        ET.SubElement(le, "name").text = l.id
    for i, ann in enumerate(annotations):
        img = ET.SubElement(root, "image", id=str(i), name=ann.image.file, width=str(ann.image.width), height=str(ann.image.height))
        for o in ann.objects:
            p = o.geometry.points
            if o.geometry.type == "box":
                el = ET.SubElement(img, "box", label=o.label, occluded="0", xtl=f"{p[0][0]:.2f}", ytl=f"{p[0][1]:.2f}", xbr=f"{p[1][0]:.2f}", ybr=f"{p[1][1]:.2f}", z_order="0")
            else:
                el = ET.SubElement(img, o.geometry.type, label=o.label, occluded="0", points=";".join(f"{x:.2f},{y:.2f}" for x, y in p), z_order="0")
            for k, v in o.attributes.items():
                ET.SubElement(el, "attribute", name=k).text = "" if v is None else (f"{v:g}" if isinstance(v, float) else str(v))
            if o.level:
                ET.SubElement(el, "attribute", name="level").text = o.level
    ET.indent(root)
    return ET.tostring(root, encoding="unicode")
