"""Unified training example (ghx.training-example/1).

Every public dataset keeps its own raw format on disk, untouched. An adapter reads it and emits
TrainingExamples: one floor (or one room layout) with its objects in OUR taxonomy, each object
remembering where it came from (dataset, source id, original label). Nothing in a source is
silently dropped: a source category we have no class for is kept with ``cls=None`` and its
``sourceLabel``.

Coordinates are in the example's own frame, stated by ``frame``:
- ``"source"``: the dataset's coordinates (``units`` says what they are: m, px, or unknown);
- ``"image"``: pixels of ``image`` (x right, y down).
Rendering/rasterising (ghai.datasets.render) produces image-frame copies; the source-frame
example is what ``examples.jsonl`` stores.

Room/wall/door/window/… lists are views over ``objects`` (``ex.walls``, ``ex.rooms``…), so there is
one copy of each object.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

# Classes a TrainingExample object may have (subset of taxonomy labels v1).
STRUCTURAL = ("wall", "opening", "column", "beam", "slab")
ARCHITECTURAL = ("room", "door", "window", "stair", "railing")
ANNOTATION = ("dimension", "text", "room_label")
CLASSES = STRUCTURAL + ARCHITECTURAL + ANNOTATION

# Pixel classes of the segmentation model (mask values).
SEG_CLASSES = ("background", "wall", "door", "window", "room")
SEG = {c: i for i, c in enumerate(SEG_CLASSES)}

GeometryKind = Literal["polygon", "polyline", "box", "point"]
DatasetGroup = Literal["commercial_compatible", "research_only", "synthetic"]
SplitName = Literal["train", "validation", "test", "excluded", "unassigned"]
DocumentKind = Literal["floor_plan", "elevation", "section", "roof_plan", "site_plan", "fence_plan", "drainage_plan", "room_layout", "other"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Geom(_M):
    kind: GeometryKind
    # polygon: one ring [[x,y],…] (not closed); holes in `holes`. polyline: ordered points.
    # box: [[x0,y0],[x1,y1]]. point: [[x,y]].
    points: List[List[float]]
    holes: List[List[List[float]]] = Field(default_factory=list)


class TrainingObject(_M):
    id: str
    cls: Optional[str] = Field(None, description="our class (see CLASSES), or None when the source category has no equivalent yet")
    sourceLabel: str = Field(description="the category exactly as the source names it")
    geometry: Geom
    attributes: Dict[str, Any] = Field(default_factory=dict)
    sourceDataset: str
    sourceId: str
    confidence: Optional[float] = Field(None, ge=0, le=1, description="only for model/derived objects; dataset ground truth has none")
    derived: bool = Field(False, description="True when the adapter computed this object (e.g. a wall split out of a union polygon) rather than the source stating it")


class TrainingRelationship(_M):
    type: str  # connects | adjacent | contains | located_on | via_window | … (source names kept)
    source: str
    target: str
    via: Optional[str] = None
    origin: Literal["dataset", "derived"] = "dataset"
    attributes: Dict[str, Any] = Field(default_factory=dict)


class ImageInfo(_M):
    file: str  # relative to the prepared folder (or absolute for raw raster datasets)
    width: int
    height: int
    rendered: bool = Field(description="True when we drew the image from vector data; False for a real raster drawing from the dataset")


class TrainingExample(_M):
    schema_: Literal["ghx.training-example/1"] = Field("ghx.training-example/1", alias="schema")
    exampleId: str
    dataset: str  # registry id, e.g. "resplan"
    datasetGroup: DatasetGroup
    sourceId: str  # the id/index inside the source dataset
    documentKind: DocumentKind = "floor_plan"
    level: Optional[str] = None
    split: SplitName = "unassigned"
    splitSource: Optional[str] = Field(None, description="'canonical' (from the dataset) or 'group-hash' (ours, duplicate-aware)")
    frame: Literal["source", "image"] = "source"
    units: Literal["m", "px", "unknown"] = "unknown"
    unitsBasis: Optional[str] = None
    metresPerPixel: Optional[float] = Field(None, gt=0, description="image frame only, when the source scale is known")
    image: Optional[ImageInfo] = None
    objects: List[TrainingObject] = Field(default_factory=list)
    relationships: List[TrainingRelationship] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    def of(self, cls: str) -> list[TrainingObject]:
        return [o for o in self.objects if o.cls == cls]

    @property
    def walls(self): return self.of("wall")  # noqa: E704
    @property
    def rooms(self): return self.of("room")  # noqa: E704
    @property
    def doors(self): return self.of("door")  # noqa: E704
    @property
    def windows(self): return self.of("window")  # noqa: E704
    @property
    def stairs(self): return self.of("stair")  # noqa: E704
    @property
    def dimensions(self): return self.of("dimension")  # noqa: E704
    @property
    def text(self): return self.of("text") + self.of("room_label")  # noqa: E704

    def unmapped(self) -> list[TrainingObject]:
        return [o for o in self.objects if o.cls is None]


def dumps(ex: TrainingExample) -> str:
    return json.dumps(ex.model_dump(by_alias=True, exclude_none=True), separators=(",", ":"))


def write_jsonl(path: Path, examples: Iterable[TrainingExample]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for ex in examples:
            f.write(dumps(ex) + "\n")
            n += 1
    tmp.replace(path)
    return n


def read_jsonl(path: Path) -> Iterator[TrainingExample]:
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield TrainingExample.model_validate_json(line)


def bbox(points: list[list[float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def polygon_area(points: list[list[float]]) -> float:
    a = 0.0
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2
