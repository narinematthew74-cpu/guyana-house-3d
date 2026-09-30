"""Data formats of the AI pipeline (pydantic v2). JSON Schemas in ai/schemas/ are generated from these.

- Dataset manifest + provenance: what each plan is and whether we may use it.
- GuyanaHouse annotation (ghx.annotation/1): human or model labels on ONE sheet image, in pixels.
- NormalizedPlan (ghx.normalized-plan/1): the architectural understanding of a plan (all its sheets),
  before validation and conversion to the canonical HouseModel.

Unknown values are always explicit (None / "unknown") and are never filled in with guesses.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

Point = List[float]  # [x, y] in pixels (x right, y down) unless stated


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Provenance and manifest
# ---------------------------------------------------------------------------

SourceType = Literal["licensed_private", "user_provided", "public", "synthetic"]
PermissionStatus = Literal["not_requested", "requested", "granted_written", "granted_verbal", "refused", "not_needed_own_work", "not_needed_synthetic"]
AnonymizationStatus = Literal["not_reviewed", "contains_personal_data", "redacted", "none_found", "not_applicable"]
SheetKind = Literal["floor_plan", "elevation", "section", "roof_plan", "site_plan", "fence_plan", "drainage_plan", "other"]
Split = Literal["train", "validation", "test", "unassigned", "excluded"]
AnnotationStatus = Literal["unannotated", "in_progress", "annotated", "reviewed", "rejected"]


VERIFIED_PERMISSION = ("granted_written", "not_needed_own_work", "not_needed_synthetic")


class Provenance(_Model):
    """Where a plan came from and what we are allowed to do with it. Every real plan needs this."""

    source: str = Field(description="Where the file came from (e.g. 'Emailed by the owner', 'Drawn by our team').")
    ownerOrProvider: str = Field(description="Person or organisation who holds the rights (initials/role are enough; no addresses).")
    permissionStatus: PermissionStatus
    permissionEvidence: Optional[str] = Field(None, description="Where the written permission is kept (file name / email date), never the permission text itself if it contains personal data.")
    license: str = Field(description="Licence or agreement name, e.g. 'Written permission — internal training only', 'CC BY 4.0', 'Own work'.")
    commercialUseAllowed: bool
    trainingUseAllowed: bool
    redistributionAllowed: bool = False
    dateAcquired: str = Field(description="ISO date.")
    originalFilename: Optional[str] = None
    anonymizationStatus: AnonymizationStatus
    personalDataRemoved: bool = False
    notes: Optional[str] = None


class SheetFile(_Model):
    """One drawing sheet (page) of a plan."""

    id: str
    kind: SheetKind
    level: Optional[str] = Field(None, description="Level shown, for floor plans: L0 (ground), L1, L2…")
    file: str = Field(description="Path relative to the dataset root (raw/…), never inside Git.")
    fileType: Literal["png", "jpg", "pdf", "svg"]
    sha256: str
    page: Optional[int] = Field(None, description="PDF page (1-based).")
    widthPx: Optional[int] = None
    heightPx: Optional[int] = None
    metresPerPixel: Optional[float] = Field(None, gt=0, description="Known scale of the preprocessed image; null when unknown.")
    scaleBasis: Optional[Literal["stated_scale", "dimension", "scale_bar", "synthetic"]] = None


class ManifestEntry(_Model):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
    sourceType: SourceType
    sourceDescription: str
    # Headline rights fields (the dataset spec asks for these on every entry). They must agree
    # with `provenance`, which holds the detail; the validator enforces that.
    license: str
    commercialUseAllowed: bool
    permissionVerified: bool = Field(description="True only when permission is documented (written), own work, or synthetic.")
    provenance: Provenance
    fileType: Literal["png", "jpg", "pdf", "svg"]
    buildingType: Literal["detached_house", "semi_detached", "townhouse", "apartment", "mixed_use", "commercial", "other", "unknown"]
    storeys: Optional[int] = Field(None, ge=1, le=20)
    hasFloorPlan: bool
    hasElevation: bool
    hasSection: bool
    hasRoofPlan: bool
    hasSitePlan: bool
    country: Optional[str] = None
    region: Optional[str] = None
    localFeatures: List[str] = Field(default_factory=list, description="Observable features (taxonomy planFeatures), e.g. veranda_gallery, exterior_stair.")
    drawingStyle: List[str] = Field(default_factory=list, description="e.g. hand_drawn, cad, scanned, photo, hatched_walls, single_line_walls.")
    sheets: List[SheetFile] = Field(default_factory=list)
    annotationStatus: AnnotationStatus
    annotationVersion: Optional[str] = Field(None, description="Taxonomy version the annotation follows.")
    split: Split

    @model_validator(mode="after")
    def _rights(self):
        p = self.provenance
        if self.license != p.license:
            raise ValueError("license must match provenance.license")
        if self.commercialUseAllowed != p.commercialUseAllowed:
            raise ValueError("commercialUseAllowed must match provenance.commercialUseAllowed")
        verified = p.permissionStatus in VERIFIED_PERMISSION
        if self.permissionVerified != verified:
            raise ValueError(f"permissionVerified must be {str(verified).lower()} for permissionStatus '{p.permissionStatus}'")
        if self.sourceType == "synthetic":
            if p.permissionStatus != "not_needed_synthetic":
                raise ValueError("synthetic plans use permissionStatus 'not_needed_synthetic'")
            return self
        if p.commercialUseAllowed and p.permissionStatus not in ("granted_written", "not_needed_own_work"):
            raise ValueError("commercialUseAllowed=true needs written permission (or own work)")
        if p.trainingUseAllowed and p.permissionStatus in ("not_requested", "requested", "refused"):
            raise ValueError("trainingUseAllowed=true needs permission to be granted")
        if self.split in ("train", "validation", "test"):
            if not p.trainingUseAllowed:
                raise ValueError("a plan without training permission must stay in split 'unassigned' or 'excluded'")
            if p.anonymizationStatus in ("not_reviewed", "contains_personal_data"):
                raise ValueError("review / redact personal data before assigning a train/validation/test split")
        return self


class Manifest(_Model):
    schema_: Literal["ghx.manifest/1"] = Field("ghx.manifest/1", alias="schema")
    dataset: str
    description: str
    taxonomyVersion: str
    entries: List[ManifestEntry]

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @model_validator(mode="after")
    def _unique(self):
        ids = [e.id for e in self.entries]
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            raise ValueError(f"duplicate plan ids: {', '.join(sorted(dup))}")
        return self


class ExternalDataset(_Model):
    """A third-party dataset we know about, with its licence as checked (research use vs production)."""

    name: str
    url: str
    license: str
    licenseCheckedOn: str
    licenseSource: str
    commercialUseAllowed: bool
    allowedUse: List[Literal["research", "baseline_comparison", "method_study", "production_training"]]
    inProductionDataset: bool = False
    notes: Optional[str] = None

    @model_validator(mode="after")
    def _production(self):
        if "production_training" in self.allowedUse and not self.commercialUseAllowed:
            raise ValueError(f"{self.name}: production_training needs a licence that allows commercial use")
        if self.inProductionDataset and "production_training" not in self.allowedUse:
            raise ValueError(f"{self.name}: cannot be in the production dataset without production_training use")
        return self


# ---------------------------------------------------------------------------
# GuyanaHouse annotation format (per sheet image, pixels)
# ---------------------------------------------------------------------------

GeometryType = Literal["polygon", "polyline", "box", "points"]


class Geometry(_Model):
    type: GeometryType
    points: List[Point] = Field(description="polygon/polyline/points: [[x,y],…]; box: [[x0,y0],[x1,y1]].")


ReviewStatus = Literal["unreviewed", "needs_review", "accepted", "corrected", "rejected"]


class AnnotationObject(_Model):
    id: str
    label: str
    geometry: Geometry
    attributes: Dict[str, Any] = Field(default_factory=dict)
    level: Optional[str] = Field(None, description="Overrides the sheet level (rare).")
    confidence: Optional[float] = Field(None, ge=0, le=1, description="Model confidence; null for human annotation.")
    reviewStatus: ReviewStatus = "unreviewed"
    occluded: bool = False
    note: Optional[str] = None


class AnnotationRelationship(_Model):
    type: Literal["door_in_wall", "window_in_wall", "opening_in_wall", "room_label_in_room", "dimension_measures", "stair_connects_levels", "same_object_across_sheets"]
    source: str
    target: str
    confidence: Optional[float] = Field(None, ge=0, le=1)


class ImageRef(_Model):
    file: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    sha256: Optional[str] = None


class SheetAnnotation(_Model):
    schema_: Literal["ghx.annotation/1"] = Field("ghx.annotation/1", alias="schema")
    planId: str
    sheetId: str
    sheetKind: SheetKind = "floor_plan"
    level: Optional[str] = "L0"
    image: ImageRef
    taxonomyVersion: str
    producedBy: Dict[str, Any] = Field(description="{kind: human|model|conversion, name, version, tool}")
    objects: List[AnnotationObject] = Field(default_factory=list)
    relationships: List[AnnotationRelationship] = Field(default_factory=list)
    metresPerPixel: Optional[float] = Field(None, gt=0)
    warnings: List[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# ---------------------------------------------------------------------------
# NormalizedPlan (ghx.normalized-plan/1)
# ---------------------------------------------------------------------------


class Scale(_Model):
    metresPerPixel: Optional[float] = Field(None, gt=0)
    status: Literal["known", "estimated", "unknown"]
    basis: Optional[str] = None


class PlanSheet(_Model):
    id: str
    kind: SheetKind
    level: Optional[str] = None
    file: Optional[str] = None
    sha256: Optional[str] = None
    widthPx: int
    heightPx: int
    scale: Scale


class PlanLevel(_Model):
    id: str = Field(description="L0 = ground floor, L1 = first floor above, …; 'roof' for roof plans.")
    name: str
    index: int
    elevationM: Optional[float] = None
    heightM: Optional[float] = None
    sheetIds: List[str] = Field(default_factory=list)


class ObjectBase(_Model):
    id: str
    sheet: str
    level: str
    confidence: Optional[float] = Field(None, ge=0, le=1)
    reviewStatus: ReviewStatus = "unreviewed"
    attributes: Dict[str, Any] = Field(default_factory=dict)
    unknown: List[str] = Field(default_factory=list, description="Required attributes whose value is not known yet (need review).")
    sourceIds: List[str] = Field(default_factory=list, description="Annotation object ids this came from.")


class PlanWall(ObjectBase):
    polygon: Optional[List[Point]] = None
    centerline: Optional[List[Point]] = None
    thicknessPx: Optional[float] = None
    wallType: str = "unknown"


class PlanRoom(ObjectBase):
    polygon: List[Point]
    name: Optional[str] = None
    roomType: str = "unknown"


class PlanDoor(ObjectBase):
    box: List[float] = Field(description="[x0,y0,x1,y1] pixels")
    polygon: Optional[List[Point]] = None
    doorType: str = "unknown"


class PlanWindow(ObjectBase):
    box: List[float]
    polygon: Optional[List[Point]] = None
    windowType: str = "unknown"


class PlanStair(ObjectBase):
    polygon: List[Point]
    stairType: str = "unknown"
    fromLevel: Optional[str] = None
    toLevel: Optional[str] = None


class PlanShape(ObjectBase):
    """Columns, beams, generic openings, slabs, railings, floors, ceilings: label + geometry."""

    label: str
    geometry: Geometry


class PlanDimension(ObjectBase):
    line: List[Point]
    valueText: Optional[str] = None
    valueM: Optional[float] = None


class PlanText(ObjectBase):
    box: List[float]
    content: Optional[str] = None
    role: Literal["text", "room_label", "drawing_title", "scale_indicator"] = "text"


class PlanAnnotation(ObjectBase):
    kind: Literal["north_arrow", "scale_indicator", "drawing_title", "architectural_symbol"]
    geometry: Geometry


class Relationship(_Model):
    type: Literal[
        "door_in_wall", "window_in_wall", "opening_in_wall", "room_label_in_room", "dimension_measures",
        "stair_connects_levels", "level_above", "sheet_shows_level", "same_object_across_sheets", "wall_joins_wall",
    ]
    source: str
    target: str
    confidence: Optional[float] = Field(None, ge=0, le=1)
    origin: Literal["annotated", "derived"] = "derived"


class Confidence(_Model):
    overall: Optional[float] = Field(None, ge=0, le=1)
    method: str = Field(description="How it was computed, e.g. 'human annotation (not scored)', 'mean object confidence'.")


class NormalizedPlan(_Model):
    schema_: Literal["ghx.normalized-plan/1"] = Field("ghx.normalized-plan/1", alias="schema")
    id: str
    source: Dict[str, Any] = Field(description="{planId, producedBy:{kind,name,version}, taxonomyVersion, createdAt}")
    canvas: Dict[str, Any] = Field(default_factory=lambda: {"units": "px", "yAxis": "down"})
    sheets: List[PlanSheet]
    levels: List[PlanLevel]
    walls: List[PlanWall] = Field(default_factory=list)
    rooms: List[PlanRoom] = Field(default_factory=list)
    doors: List[PlanDoor] = Field(default_factory=list)
    windows: List[PlanWindow] = Field(default_factory=list)
    stairs: List[PlanStair] = Field(default_factory=list)
    columns: List[PlanShape] = Field(default_factory=list)
    beams: List[PlanShape] = Field(default_factory=list)
    openings: List[PlanShape] = Field(default_factory=list)
    slabs: List[PlanShape] = Field(default_factory=list)
    railings: List[PlanShape] = Field(default_factory=list)
    floors: List[PlanShape] = Field(default_factory=list)
    ceilings: List[PlanShape] = Field(default_factory=list)
    dimensions: List[PlanDimension] = Field(default_factory=list)
    text: List[PlanText] = Field(default_factory=list)
    annotations: List[PlanAnnotation] = Field(default_factory=list)
    relationships: List[Relationship] = Field(default_factory=list)
    confidence: Confidence
    warnings: List[str] = Field(default_factory=list)
    reviewStatus: Literal["unreviewed", "in_review", "approved", "rejected"] = "unreviewed"

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


SCHEMA_MODELS = {"manifest": Manifest, "annotation": SheetAnnotation, "normalized-plan": NormalizedPlan, "external-dataset": ExternalDataset}


def dump(model: BaseModel) -> Dict[str, Any]:
    return model.model_dump(mode="json", by_alias=True, exclude_none=False)


AnyPlanObject = Union[PlanWall, PlanRoom, PlanDoor, PlanWindow, PlanStair, PlanShape, PlanDimension, PlanText, PlanAnnotation]
