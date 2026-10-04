"""Data formats of the AI pipeline (pydantic v2). JSON Schemas in ai/schemas/ are generated from these.

- Dataset registry (ghx.source/1, ghx.house/1): every unique house (HP-000001…) with its documents,
  rights, duplicate status, quality, annotation state and split. A house is the unit of counting and
  of splitting — never an image.
- GuyanaHouse annotation (ghx.annotation/1): human, OCR or model labels on ONE document image, in pixels.
- OCR result (ghx.ocr/1): text found on a document, before it is turned into annotation objects.
- NormalizedPlan (ghx.normalized-plan/1): the architectural reading of a house (all its sheets):
  objects + relationship graph, before validation and conversion to the canonical HouseModel.
- Training manifests (ghx.training-manifest/1): frozen snapshots of exactly what a model learned from.

Unknown values are always explicit (None / "unknown") and are never filled in with guesses.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

Point = List[float]  # [x, y] in pixels (x right, y down) unless stated


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Vocabularies
# ---------------------------------------------------------------------------

SourceType = Literal["licensed_private", "user_provided", "public", "own_work", "synthetic"]
PermissionStatus = Literal["not_requested", "requested", "granted_written", "granted_verbal", "refused", "not_needed_own_work", "not_needed_synthetic"]
RedactionStatus = Literal["not_reviewed", "contains_personal_data", "redacted", "none_found", "not_applicable"]
SheetKind = Literal["floor_plan", "elevation", "section", "roof_plan", "site_plan", "fence_plan", "drainage_plan", "detail", "schedule", "other"]
FileType = Literal["png", "jpg", "tif", "pdf", "svg"]
Split = Literal["train", "validation", "test", "unassigned", "excluded"]
AnnotationStatus = Literal["unannotated", "annotating", "self_reviewed", "expert_reviewed", "accepted", "rejected"]
IntakeStatus = Literal["draft", "ready_for_annotation", "blocked", "excluded"]
BuildingType = Literal["detached_house", "semi_detached", "townhouse", "apartment", "mixed_use", "commercial", "other", "unknown"]
LengthUnit = Literal["mm", "cm", "m", "in", "ft"]

VERIFIED_PERMISSION = ("granted_written", "not_needed_own_work", "not_needed_synthetic")
GRANTED_PERMISSION = ("granted_written", "granted_verbal", "not_needed_own_work", "not_needed_synthetic")
REDACTION_DONE = ("redacted", "none_found", "not_applicable")
TRAINING_SPLITS = ("train", "validation", "test")
# Guyana regions as used in the registry (coarse on purpose: no addresses, no lot numbers).
GY_REGIONS = ("georgetown", "east_coast_demerara", "east_bank_demerara", "west_demerara", "berbice", "essequibo", "linden", "other", "unknown")
HOUSE_ID = re.compile(r"^(HP|SYN)-\d{6}$")
# Acceptance gate for annotation quality (also documented in docs/AI_DATASET.md).
MIN_QUALITY_OVERALL = 0.8
MIN_QUALITY_COMPONENT = 0.5


def house_checksum(document_sha256s: List[str]) -> str:
    """Identity of a house's content: sha256 over its documents' sha256s (order-free)."""
    return hashlib.sha256("\n".join(sorted(document_sha256s)).encode()).hexdigest()


def _rights_problems(source_type: str, permission: str, commercial: bool, training: bool) -> List[str]:
    out = []
    if source_type == "synthetic":
        if permission != "not_needed_synthetic":
            out.append("synthetic data uses permissionStatus 'not_needed_synthetic'")
        return out
    if permission == "not_needed_synthetic":
        out.append("'not_needed_synthetic' is only for synthetic data")
    if permission == "not_needed_own_work" and source_type != "own_work":
        out.append("'not_needed_own_work' requires sourceType 'own_work'")
    if commercial and permission not in ("granted_written", "not_needed_own_work"):
        out.append("commercialUseAllowed=true needs written permission (or own work)")
    if training and permission not in GRANTED_PERMISSION:
        out.append("trainingUseAllowed=true needs permission to be granted (a request is not a grant)")
    return out


# ---------------------------------------------------------------------------
# Sources (who provides plans, under what agreement)
# ---------------------------------------------------------------------------


class Source(_Model):
    """A provider of plans (an owner, a drafting office, our own team). Rights usually come from an
    agreement with a source; each house still records its own rights, which may not exceed these."""

    schema_: Literal["ghx.source/1"] = Field("ghx.source/1", alias="schema")
    sourceId: str = Field(pattern=r"^SRC-\d{4}$")
    sourceType: SourceType
    name: str = Field(description="Short description, initials/role only (no personal contact details).")
    owner: str = Field(description="Rights holder: initials, role or organisation.")
    permissionStatus: PermissionStatus
    permissionEvidence: Optional[str] = Field(None, description="Where the signed agreement is kept (private folder), never its text.")
    license: str
    commercialUseAllowed: bool
    trainingUseAllowed: bool
    redistributionAllowed: bool = False
    agreementDate: Optional[str] = None
    scope: Optional[str] = Field(None, description="Which plans the agreement covers.")
    expires: Optional[str] = None
    notes: Optional[str] = None

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @model_validator(mode="after")
    def _rights(self):
        p = _rights_problems(self.sourceType, self.permissionStatus, self.commercialUseAllowed, self.trainingUseAllowed)
        if p:
            raise ValueError("; ".join(p))
        return self


# ---------------------------------------------------------------------------
# Houses and their documents
# ---------------------------------------------------------------------------


class DocScale(_Model):
    metresPerPixel: Optional[float] = Field(None, gt=0, description="Of the processed image. Null when unknown — never guessed.")
    status: Literal["known", "estimated", "unknown"] = "unknown"
    basis: Literal["stated_scale", "scale_bar", "dimension", "synthetic", "none"] = "none"
    note: Optional[str] = None

    @model_validator(mode="after")
    def _consistent(self):
        if self.status == "unknown" and self.metresPerPixel is not None:
            raise ValueError("scale with a value cannot be 'unknown'")
        if self.status != "unknown" and (self.metresPerPixel is None or self.basis == "none"):
            raise ValueError("a known/estimated scale needs metresPerPixel and a basis")
        return self


class Redaction(_Model):
    status: RedactionStatus = "not_reviewed"
    redactedFile: Optional[str] = None
    redactedSha256: Optional[str] = None
    boxes: List[List[int]] = Field(default_factory=list, description="[x0,y0,x1,y1] boxes blacked out on the copy.")
    by: Optional[str] = None
    at: Optional[str] = None

    @model_validator(mode="after")
    def _file(self):
        if self.status == "redacted" and not self.redactedFile:
            raise ValueError("status 'redacted' needs the redacted copy (redactedFile)")
        return self


class DuplicateMatch(_Model):
    documentId: str
    method: Literal["sha256", "dhash", "phash", "metadata"]
    distance: Optional[int] = Field(None, description="Hamming distance for perceptual hashes (0 = identical).")


class DuplicateInfo(_Model):
    status: Literal["unchecked", "unique", "exact_duplicate", "near_duplicate", "suspected_duplicate", "confirmed_distinct"] = "unchecked"
    matches: List[DuplicateMatch] = Field(default_factory=list)
    checkedAt: Optional[str] = None
    method: Optional[str] = Field(None, description="e.g. 'sha256+dhash+phash (4 rotations)' or 'sha256 only'.")


class DocQuality(_Model):
    status: Literal["not_checked", "pass", "warn", "fail"] = "not_checked"
    issues: List[str] = Field(default_factory=list)
    metrics: Dict[str, Any] = Field(default_factory=dict)
    checkedAt: Optional[str] = None


class PerceptualHash(_Model):
    """64-bit perceptual hashes of the drawing content (margins cropped). `phashVariants` holds the
    pHash of the other 7 orientations (rotated 90/180/270°, mirrored), so rotated scans and mirrored
    versions of the same design still match."""

    dhash: str = Field(pattern=r"^[0-9a-f]{16}$")
    phash: str = Field(pattern=r"^[0-9a-f]{16}$")
    phashVariants: List[str] = Field(default_factory=list)


class Document(_Model):
    """One file (or PDF page) belonging to a house: a floor plan, elevation, section…"""

    documentId: str = Field(pattern=r"^(HP|SYN)-\d{6}-D\d{2}$")
    kind: SheetKind
    level: Optional[str] = Field(None, description="Floor plans: L0 (ground), L1 (first floor)…; roof; site.")
    page: Optional[int] = Field(None, ge=1, description="PDF page (1-based).")
    originalFilename: str
    sourceFile: str = Field(description="Byte-for-byte copy of the original, relative to the dataset root.")
    fileType: FileType
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(ge=0)
    widthPx: Optional[int] = None
    heightPx: Optional[int] = None
    dpi: Optional[float] = Field(None, gt=0, description="Only when known from the file or the scanner.")
    perceptualHash: Optional[PerceptualHash] = None
    scale: DocScale = Field(default_factory=DocScale, description="Scale of the original (and redacted copy) pixels.")
    defaultDimensionUnit: Optional[LengthUnit] = Field(None, description="Only when the drawing states it (e.g. 'ALL DIMENSIONS IN MM').")
    redaction: Redaction = Field(default_factory=Redaction)
    processedFile: Optional[str] = Field(None, description="Working image made from the redacted copy (or the original when nothing needed redacting).")
    processedSha256: Optional[str] = None
    transformFile: Optional[str] = None
    annotationFile: Optional[str] = None
    annotationSha256: Optional[str] = None
    quality: DocQuality = Field(default_factory=DocQuality)
    duplicate: DuplicateInfo = Field(default_factory=DuplicateInfo)

    def training_image(self) -> str:
        """The file annotators and models see: the processed working image, else the redacted copy,
        else the original (only when it needed no redaction)."""
        return self.processedFile or self.redaction.redactedFile or self.sourceFile

    def training_image_sha256(self) -> Optional[str]:
        if self.processedFile:
            return self.processedSha256
        if self.redaction.redactedFile:
            return self.redaction.redactedSha256
        return self.sha256


class QualityScores(_Model):
    geometry: Optional[float] = Field(None, ge=0, le=1)
    objects: Optional[float] = Field(None, ge=0, le=1)
    text: Optional[float] = Field(None, ge=0, le=1)
    dimensions: Optional[float] = Field(None, ge=0, le=1)
    consistency: Optional[float] = Field(None, ge=0, le=1)
    overall: Optional[float] = Field(None, ge=0, le=1)
    computedAt: Optional[str] = None
    method: Optional[str] = None
    details: List[str] = Field(default_factory=list)

    def passes(self) -> tuple[bool, List[str]]:
        why = []
        comps = {k: getattr(self, k) for k in ("geometry", "objects", "text", "dimensions", "consistency")}
        if self.overall is None or any(v is None for v in comps.values()):
            return False, ["quality has not been computed"]
        if self.overall < MIN_QUALITY_OVERALL:
            why.append(f"overall quality {self.overall:.2f} < {MIN_QUALITY_OVERALL}")
        why += [f"{k} quality {v:.2f} < {MIN_QUALITY_COMPONENT}" for k, v in comps.items() if v < MIN_QUALITY_COMPONENT]
        return not why, why


class StatusEvent(_Model):
    status: AnnotationStatus
    at: str
    by: str
    note: Optional[str] = None


class AnnotationInfo(_Model):
    status: AnnotationStatus = "unannotated"
    taxonomyVersion: Optional[str] = Field(None, description="annotation_version: the taxonomy the labels follow.")
    annotators: List[str] = Field(default_factory=list, description="Initials.")
    reviewers: List[str] = Field(default_factory=list, description="Initials of expert reviewers.")
    quality: QualityScores = Field(default_factory=QualityScores)
    rejectedReason: Optional[str] = None
    history: List[StatusEvent] = Field(default_factory=list)


class RelatedHouse(_Model):
    houseId: str
    relation: Literal["same_design", "other_version_of_same_house", "near_duplicate_documents", "exact_duplicate_documents"]
    note: Optional[str] = None


class HousePlan(_Model):
    """One unique house / building project. Everything that must stay together (all sheets of all
    floors, elevations, sections, roof, site, fence plans) is listed in `documents`."""

    schema_: Literal["ghx.house/1"] = Field("ghx.house/1", alias="schema")
    houseId: str = Field(pattern=r"^(HP|SYN)-\d{6}$")
    sourceId: str = Field(pattern=r"^SRC-\d{4}$")
    sourceType: SourceType
    sourceOwner: str = Field(description="Rights holder (initials/role).")
    sourceReference: Optional[str] = Field(None, description="The provider's own reference, to spot the same plan sent twice.")
    permissionStatus: PermissionStatus
    permissionEvidence: Optional[str] = None
    permissionVerified: bool
    license: str
    commercialUseAllowed: bool
    trainingUseAllowed: bool
    redistributionAllowed: bool = False
    acquisitionDate: str
    country: str = Field(pattern=r"^([A-Z]{2}|unknown)$", description="ISO 3166-1 alpha-2, e.g. GY.")
    region: str = "unknown"
    buildingType: BuildingType = "unknown"
    storeys: Optional[int] = Field(None, ge=1, le=20)
    features: List[str] = Field(default_factory=list, description="Observable plan features (taxonomy planFeatures).")
    drawingStyle: List[str] = Field(default_factory=list, description="e.g. cad, hand_drawn, scanned, phone_photo, pdf_vector.")
    documents: List[Document]
    documentCount: int
    documentTypes: List[str]
    checksum: str
    intakeStatus: IntakeStatus = "draft"
    intakeIssues: List[str] = Field(default_factory=list)
    annotation: AnnotationInfo = Field(default_factory=AnnotationInfo)
    split: Split = "unassigned"
    relatedHouses: List[RelatedHouse] = Field(default_factory=list)
    notes: Optional[str] = None
    createdAt: str
    updatedAt: str

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @property
    def synthetic(self) -> bool:
        return self.sourceType == "synthetic"

    @property
    def redaction_done(self) -> bool:
        return all(d.redaction.status in REDACTION_DONE for d in self.documents)

    @model_validator(mode="after")
    def _checks(self):
        errs = _rights_problems(self.sourceType, self.permissionStatus, self.commercialUseAllowed, self.trainingUseAllowed)
        if (self.sourceType == "synthetic") != self.houseId.startswith("SYN-"):
            errs.append("synthetic houses use SYN- ids and real houses HP- ids")
        if self.permissionVerified != (self.permissionStatus in VERIFIED_PERMISSION):
            errs.append(f"permissionVerified must be {str(self.permissionStatus in VERIFIED_PERMISSION).lower()} for '{self.permissionStatus}'")
        if not self.documents:
            errs.append("a house needs at least one document")
        ids = [d.documentId for d in self.documents]
        if len(set(ids)) != len(ids):
            errs.append("document ids must be unique")
        if any(not i.startswith(self.houseId + "-") for i in ids):
            errs.append("document ids must start with the house id")
        shas = [d.sha256 for d in self.documents]
        if len(set(shas)) != len(shas):
            errs.append("the same file is listed twice in this house")
        if self.documentCount != len(self.documents):
            errs.append("documentCount does not match documents")
        if self.documentTypes != sorted({d.kind for d in self.documents}):
            errs.append("documentTypes does not match documents")
        if self.documents and self.checksum != house_checksum(shas):
            errs.append("checksum does not match the documents' sha256 (a file was changed or replaced)")
        if self.country == "GY" and self.region not in GY_REGIONS:
            errs.append(f"region for GY must be one of {', '.join(GY_REGIONS)}")
        if self.split in TRAINING_SPLITS:
            if not self.trainingUseAllowed:
                errs.append("a house without training permission must stay 'unassigned' or 'excluded'")
            if not self.redaction_done:
                errs.append("review/redact personal data on every document before assigning a split")
            if self.intakeStatus != "ready_for_annotation":
                errs.append("only houses that passed intake (ready_for_annotation) get a split")
        a = self.annotation
        if a.status == "accepted":
            ok, why = a.quality.passes()
            if not ok:
                errs.append("accepted annotations must pass the quality gate: " + "; ".join(why))
            if not self.synthetic and (not a.reviewers or not (set(a.reviewers) - set(a.annotators))):
                errs.append("accepted annotations need an expert reviewer who is not the annotator")
            if not a.taxonomyVersion:
                errs.append("accepted annotations must record taxonomyVersion")
            if not self.trainingUseAllowed:
                errs.append("cannot accept annotations for training without training permission")
            if not any(d.kind == "floor_plan" and d.annotationFile for d in self.documents):
                errs.append("accepted houses need at least one annotated floor plan")
        if a.status == "rejected" and not a.rejectedReason:
            errs.append("rejected annotations need a rejectedReason")
        if errs:
            raise ValueError("; ".join(errs))
        return self


class SplitLock(_Model):
    """Assigned splits never change. The test set can never move into training."""

    schema_: Literal["ghx.split-lock/1"] = Field("ghx.split-lock/1", alias="schema")
    ratios: Dict[str, float] = Field(default_factory=lambda: {"train": 0.75, "validation": 0.125, "test": 0.125})
    assignments: Dict[str, Dict[str, str]] = Field(default_factory=dict, description="houseId → {split, at, group}")

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ManifestDocument(_Model):
    documentId: str
    kind: SheetKind
    level: Optional[str] = None
    image: str
    imageSha256: Optional[str] = None
    annotation: str
    annotationSha256: str


class ManifestHouse(_Model):
    houseId: str
    checksum: str
    qualityOverall: Optional[float] = None
    commercialUseAllowed: bool
    documents: List[ManifestDocument]


class TrainingManifest(_Model):
    """A frozen list of exactly which houses/documents/annotation versions a model may use."""

    schema_: Literal["ghx.training-manifest/1"] = Field("ghx.training-manifest/1", alias="schema")
    manifestId: str
    purpose: Literal["training", "final_evaluation"]
    createdAt: str
    registry: str = Field(description="'real' or 'synthetic' — never mixed in one manifest.")
    taxonomyVersion: str
    filters: Dict[str, Any]
    splits: Dict[str, List[ManifestHouse]]
    counts: Dict[str, int]
    excluded: List[Dict[str, str]] = Field(default_factory=list)
    checksum: str = Field(description="sha256 of the sorted houseId:checksum:annotationSha256 lines.")

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @model_validator(mode="after")
    def _purpose(self):
        if self.purpose == "training" and "test" in self.splits:
            raise ValueError("a training manifest must not contain the test split")
        if self.purpose == "final_evaluation" and set(self.splits) != {"test"}:
            raise ValueError("a final-evaluation manifest contains only the test split")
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
    """Relationships an annotator states explicitly (most are derived later by the geometry engine)."""

    type: Literal["located_on", "labels", "dimension_measures", "stair_connects_levels", "same_object_across_sheets"]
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
    houseId: str
    documentId: str
    sheetKind: SheetKind = "floor_plan"
    level: Optional[str] = "L0"
    image: ImageRef
    taxonomyVersion: str
    producedBy: Dict[str, Any] = Field(description="{kind: human|model|ocr|conversion, name, version, tool}. model/ocr output needs confidences.")
    objects: List[AnnotationObject] = Field(default_factory=list)
    relationships: List[AnnotationRelationship] = Field(default_factory=list)
    metresPerPixel: Optional[float] = Field(None, gt=0)
    defaultDimensionUnit: Optional[LengthUnit] = Field(None, description="Only when the sheet states it (e.g. 'ALL DIMENSIONS IN MM').")
    warnings: List[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# ---------------------------------------------------------------------------
# NormalizedPlan (ghx.normalized-plan/1)
# ---------------------------------------------------------------------------


class Scale(_Model):
    metresPerPixel: Optional[float] = Field(None, gt=0)
    status: Literal["known", "estimated", "unknown"]
    basis: Optional[str] = None


class SheetRegistration(_Model):
    """Where this sheet sits relative to the house's ground-floor frame: house metres = sheet metres
    (pixel × metresPerPixel) − offsetM. Declared during review, or found when floors are combined."""

    offsetM: List[float] = Field(min_length=2, max_length=2)
    method: Literal["declared", "same_frame", "outline_corner", "stair", "ground"] = "declared"
    score: Optional[float] = Field(None, ge=0, le=1, description="Share of this floor's outside walls lying on ground-floor walls.")


class PlanSheet(_Model):
    id: str
    kind: SheetKind
    level: Optional[str] = None
    file: Optional[str] = None
    sha256: Optional[str] = None
    widthPx: int
    heightPx: int
    scale: Scale
    registration: Optional[SheetRegistration] = None


class PlanLevel(_Model):
    id: str = Field(description="L0 = ground floor, L1 = first floor above, …; 'roof' for roof plans.")
    name: str
    index: int
    elevationM: Optional[float] = None
    heightM: Optional[float] = None
    documentIds: List[str] = Field(default_factory=list)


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
    """A measured length. value/unit are what the drawing says; valueM only when the unit is known
    (written on the dimension, or stated for the whole sheet) — never assumed."""

    line: List[Point]
    valueText: Optional[str] = None
    value: Optional[float] = None
    unit: Optional[LengthUnit] = None
    valueM: Optional[float] = None
    parse: Literal["parsed", "unit_from_sheet", "no_unit", "unparsed", "missing", "annotated_mm"] = "missing"
    textSource: Literal["annotation", "ocr", "none"] = "none"


class PlanText(ObjectBase):
    box: List[float]
    content: Optional[str] = None
    role: Literal["text", "room_label", "drawing_title", "scale_indicator"] = "text"
    source: Literal["annotation", "ocr"] = "annotation"


class PlanAnnotation(ObjectBase):
    kind: Literal["north_arrow", "scale_indicator", "drawing_title", "architectural_symbol"]
    geometry: Geometry


RELATIONSHIP_TYPES = (
    "located_on",  # door/window/opening → wall it sits in
    "bounds",  # wall → room it encloses
    "contains",  # room → door/window/opening in its boundary
    "connects",  # room → room (or "exterior"), via a door/opening
    "belongs_to",  # room/stair → level
    "labels",  # room_label text → room
    "dimension_measures",  # dimension text → dimension line
    "stair_connects_levels",  # stair → level (one edge per level)
    "level_above",  # upper level → lower level
    "sheet_shows_level",  # document → level
    "same_object_across_sheets",
    "wall_joins_wall",
)


class Relationship(_Model):
    type: Literal[RELATIONSHIP_TYPES]  # type: ignore[valid-type]
    source: str
    target: str
    via: Optional[str] = Field(None, description="For 'connects': the door/opening between the two rooms.")
    confidence: Optional[float] = Field(None, ge=0, le=1)
    origin: Literal["annotated", "derived"] = "derived"


class Confidence(_Model):
    overall: Optional[float] = Field(None, ge=0, le=1)
    method: str = Field(description="How it was computed, e.g. 'human annotation (not scored)', 'mean object confidence'.")


class NormalizedPlan(_Model):
    schema_: Literal["ghx.normalized-plan/1"] = Field("ghx.normalized-plan/1", alias="schema")
    id: str
    source: Dict[str, Any] = Field(description="{houseId, producedBy:{kind,name,version}, taxonomyVersion, createdAt}")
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


class OcrBlock(_Model):
    id: str
    box: List[float] = Field(description="[x0,y0,x1,y1] pixels")
    text: str
    confidence: float = Field(ge=0, le=1)
    classification: Literal["dimension", "room_label", "scale", "title", "level", "note", "unknown"] = "unknown"
    parsed: Dict[str, Any] = Field(default_factory=dict)


class OcrResult(_Model):
    """Raw OCR output for one document image. Converted into `text`/`room_label`/`scale_indicator`
    annotation objects (producedBy kind 'ocr') that go through the same review as everything else."""

    schema_: Literal["ghx.ocr/1"] = Field("ghx.ocr/1", alias="schema")
    houseId: str
    documentId: str
    image: ImageRef
    engine: Dict[str, Any]
    blocks: List[OcrBlock]
    createdAt: str

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


SCHEMA_MODELS = {
    "source": Source,
    "house": HousePlan,
    "split-lock": SplitLock,
    "training-manifest": TrainingManifest,
    "annotation": SheetAnnotation,
    "ocr": OcrResult,
    "normalized-plan": NormalizedPlan,
    "external-dataset": ExternalDataset,
}


def _public_models():
    from .datasets.example import TrainingExample
    from .datasets.registry import PublicRegistry

    return {"training-example": TrainingExample, "public-datasets": PublicRegistry}


SCHEMA_MODELS.update(_public_models())


def dump(model: BaseModel) -> Dict[str, Any]:
    return model.model_dump(mode="json", by_alias=True, exclude_none=False)


AnyPlanObject = Union[PlanWall, PlanRoom, PlanDoor, PlanWindow, PlanStair, PlanShape, PlanDimension, PlanText, PlanAnnotation]
