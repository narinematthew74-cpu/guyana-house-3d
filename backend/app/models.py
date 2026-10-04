"""Pydantic mirror of the frontend project model (frontend/src/lib/*.ts).

The TypeScript types are the canonical contract; these models mirror them.
See docs/CONTRACT.md. The drift test (tests/test_contract.py) loads the
shared fixtures in /contract and fails if any field is dropped, renamed or
rejected here; contract/project.schema.json is generated from these models
(`python -m app.schema`).

Unknown fields are kept (extra="allow"), matching the frontend loader,
which keeps fields it doesn't know so newer files survive a round trip.
"""

from typing import Literal, Optional, Union

from pydantic import BaseModel as _PydanticBaseModel
from pydantic import ConfigDict, Field, model_validator


class BaseModel(_PydanticBaseModel):
    """Every contract model: unknown fields are preserved, not silently dropped."""

    model_config = ConfigDict(extra="allow")

Vec2 = tuple[float, float]


class Defaults(BaseModel):
    wallHeight: float = Field(gt=0)
    wallThickness: float = Field(gt=0)


class Wall(BaseModel):
    id: str
    start: Vec2
    end: Vec2
    exterior: bool
    thickness: Optional[float] = Field(default=None, gt=0)
    height: Optional[float] = Field(default=None, gt=0)


class Opening(BaseModel):
    id: str
    wallId: str
    type: Literal["door", "window"]
    offset: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    sillHeight: Optional[float] = Field(default=None, ge=0)
    swing: Optional[Literal[-1, 0, 1]] = None


class Room(BaseModel):
    id: str
    name: str
    polygon: list[Vec2] = Field(min_length=3)


class Roof(BaseModel):
    type: Literal["gable"]
    pitchDeg: float = Field(gt=0, lt=80)
    overhang: float = Field(ge=0)
    ridgeAxis: Literal["x", "z", "auto"]


class Spawn(BaseModel):
    position: Vec2
    yawDeg: float


class HouseSource(BaseModel):
    """Provenance of an imported house (SVG import, or a NormalizedPlan from the AI pipeline);
    absent for hand-written houses."""

    kind: Literal["svg-import", "normalized-plan"]
    fileName: Optional[str] = None
    contentHash: str
    importedAt: str
    metresPerUnit: float = Field(gt=0)
    scaleBasis: Literal["declared", "dimensions", "manual"]
    assumptions: list[str]


class UpperFloor(BaseModel):
    """A floor above the ground floor (frontend/src/lib/houseModel.ts UpperFloor)."""

    id: str
    name: str
    elevation: float = Field(gt=0)
    wallHeight: Optional[float] = Field(default=None, gt=0)
    walls: list[Wall]
    openings: list[Opening]
    rooms: list[Room]


class Stair(BaseModel):
    """A straight flight between two floors ("ground" or an upper floor's id)."""

    id: str
    # `from` is a Python keyword: the field is named from_ and serialised as "from".
    from_: str = Field(alias="from")
    to: str
    start: Vec2
    end: Vec2
    width: float = Field(gt=0)
    risers: Optional[int] = Field(default=None, ge=2)

    model_config = ConfigDict(extra="allow", populate_by_name=True, serialize_by_alias=True)


class Column(BaseModel):
    id: str
    floor: Optional[str] = None
    position: Vec2
    size: float = Field(gt=0)
    height: Optional[float] = Field(default=None, gt=0)


class HouseModel(BaseModel):
    schemaVersion: Literal[1]
    id: str
    name: str
    units: Literal["meters"]
    defaults: Defaults
    walls: list[Wall]
    openings: list[Opening]
    rooms: list[Room]
    roof: Roof
    spawn: Optional[Spawn] = None
    source: Optional[HouseSource] = None
    upperFloors: Optional[list[UpperFloor]] = None
    stairs: Optional[list[Stair]] = None
    columns: Optional[list[Column]] = None


class Lot(BaseModel):
    polygon: list[Vec2] = Field(min_length=3)
    otherParts: Optional[list[list[Vec2]]] = None
    holes: Optional[list[list[Vec2]]] = None


class Ground(BaseModel):
    finish: Literal["grass", "worn-grass", "white-sand"]


class Apron(BaseModel):
    width: float = Field(ge=0)


SiteSurface = Literal[
    "concrete",
    "pavers-brick-charcoal",
    "pavers-brick-terracotta",
    "pavers-brick-sandstone",
    "pavers-brick-grey",
    "pavers-brick-mauve",
    "pavers-slab-grey",
    "pavers-slab-sandstone",
]


class Walkway(BaseModel):
    id: str
    points: list[Vec2] = Field(min_length=2)
    width: float = Field(gt=0)
    finish: SiteSurface


class Pavement(BaseModel):
    id: str
    polygon: list[Vec2] = Field(min_length=3)
    finish: SiteSurface


class FenceRun(BaseModel):
    id: str
    style: Literal["chain-link", "chain-link-concrete", "block-wall", "block-grill", "steel-grill", "zinc-sheet", "wood-paling"]
    points: list[Vec2] = Field(min_length=2)
    height: float = Field(gt=0, le=4)
    color: str
    accentColor: Optional[str] = None


class Gate(BaseModel):
    id: str
    style: Literal["grill-double", "grill-sliding", "grill-single", "solid-double", "opening"]
    fenceId: str
    offset: float = Field(ge=0)
    width: float = Field(gt=0)
    color: str


class Bridge(BaseModel):
    id: str
    offset: float = Field(ge=0)
    width: float = Field(gt=0)


class FrontDrain(BaseModel):
    kind: Literal["concrete", "earth"]
    line: tuple[Vec2, Vec2]
    width: float = Field(gt=0)
    depth: float = Field(gt=0)
    bridges: list[Bridge]


class Street(BaseModel):
    width: float = Field(gt=0)


class LatLon(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class SiteLocation(BaseModel):
    """WGS84 position of the site frame's origin (see docs/COORDINATES.md)."""

    crs: Literal["EPSG:4326"]
    origin: LatLon
    elevation: Optional[float] = None


class SiteOrientation(BaseModel):
    """Compass direction the lot's street frontage faces, degrees clockwise from true north."""

    frontBearing: float = Field(ge=0, lt=360)
    source: Literal["assumed", "demo", "survey", "user"]


class HousePlacement(BaseModel):
    """House plan frame -> site frame. Rotation is degrees clockwise seen from above."""

    position: Vec2
    rotation: float


class FlatTerrain(BaseModel):
    provider: Literal["flat"]


class DemGrid(BaseModel):
    minX: float
    minZ: float
    maxX: float
    maxZ: float
    cols: int = Field(ge=2)
    rows: int = Field(ge=2)
    heights: list[float]

    @model_validator(mode="after")
    def sizes_match(self) -> "DemGrid":
        if len(self.heights) != self.cols * self.rows:
            raise ValueError("heights must have cols x rows values")
        if not (self.maxX > self.minX and self.maxZ > self.minZ):
            raise ValueError("grid bounds are empty")
        return self


class DemProvenance(BaseModel):
    provider: str
    dataset: str
    retrievedAt: str
    licence: str
    attribution: str
    authoritative: Literal[False]
    accuracy: str


class DemBasis(BaseModel):
    origin: LatLon
    frontBearing: float


class DemTerrain(BaseModel):
    """A DEM grid sampled around the site (site-frame metres; absolute elevations)."""

    provider: Literal["dem"]
    source: Literal["terrain-tiles"]
    zoom: int
    resolution: float = Field(gt=0)
    grid: DemGrid
    referenceElevation: float
    basis: "DemBasis"
    provenance: DemProvenance


TerrainSpec = Union[FlatTerrain, DemTerrain]


class ParcelSource(BaseModel):
    name: str = Field(min_length=1)
    url: Optional[str] = None
    licence: Optional[str] = None
    retrievedAt: Optional[str] = None


class Provenance(BaseModel):
    provider: str
    dataset: str
    sourceId: Optional[str] = None
    retrievedAt: Optional[str] = None
    version: Optional[str] = None
    licence: Optional[str] = None
    attribution: Optional[str] = None
    authoritative: bool
    url: Optional[str] = None


LonLat = tuple[float, float]


class GeoPolygon(BaseModel):
    """GeoJSON Polygon in WGS84 [longitude, latitude]; rings closed."""

    type: Literal["Polygon"]
    coordinates: list[list[LonLat]] = Field(min_length=1)

    @model_validator(mode="after")
    def rings_closed(self) -> "GeoPolygon":
        for ring in self.coordinates:
            if len(ring) < 4 or ring[0] != ring[-1]:
                raise ValueError("each ring needs >= 4 positions and must be closed")
            if any(abs(lon) > 180 or abs(lat) > 90 for lon, lat in ring):
                raise ValueError("coordinates must be WGS84 longitude/latitude")
        return self


class GeoMultiPolygon(BaseModel):
    type: Literal["MultiPolygon"]
    coordinates: list[list[list[LonLat]]] = Field(min_length=1)

    @model_validator(mode="after")
    def polygons_valid(self) -> "GeoMultiPolygon":
        for poly in self.coordinates:
            GeoPolygon(type="Polygon", coordinates=poly)
        return self


AreaGeometry = Union[GeoPolygon, GeoMultiPolygon]


class Bbox(BaseModel):
    south: float
    west: float
    north: float
    east: float


class ParcelMeasures(BaseModel):
    """Calculated by the app from the geometry — never official."""

    areaM2: float = Field(gt=0)
    perimeterM: float = Field(gt=0)
    centroid: LatLon
    bbox: Bbox
    approxWidthM: float
    approxDepthM: float
    parts: int = Field(ge=1)
    holes: int = Field(ge=0)


class SuppliedMeasures(BaseModel):
    parcelNumber: Optional[str] = None
    areaM2: Optional[float] = Field(default=None, gt=0)
    frontageM: Optional[float] = Field(default=None, gt=0)
    depthM: Optional[float] = Field(default=None, gt=0)


class ParcelInfo(BaseModel):
    """Where a lot boundary came from. Only authoritative data may be "official"."""

    id: str = Field(min_length=1)
    status: Literal["official", "user", "drawn", "test", "demo"]
    label: str
    source: ParcelSource
    frontage: Optional[float] = Field(default=None, gt=0)
    depth: Optional[float] = Field(default=None, gt=0)
    notes: Optional[str] = None
    # Milestone 7: geographic parcels
    provenance: Optional[Provenance] = None
    geometry: Optional[AreaGeometry] = None
    calculated: Optional[ParcelMeasures] = None
    supplied: Optional[SuppliedMeasures] = None
    part: Optional[int] = Field(default=None, ge=0)
    frontEdge: Optional[int] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def official_needs_source(self) -> "ParcelInfo":
        if self.status == "official" and not (
            self.source.url and self.source.retrievedAt and self.provenance and self.provenance.authoritative
        ):
            raise ValueError("an official parcel needs source.url, source.retrievedAt and authoritative provenance")
        if self.status != "official" and self.provenance and self.provenance.authoritative:
            raise ValueError("only an official parcel can have authoritative provenance")
        return self


class SurroundingBuilding(BaseModel):
    id: str
    footprint: list[Vec2] = Field(min_length=3)
    height: float = Field(gt=0)
    heightSource: Literal["height-tag", "levels-tag", "estimate"]


class SurroundingRoad(BaseModel):
    id: str
    kind: str
    name: Optional[str] = None
    width: float = Field(gt=0)
    points: list[Vec2] = Field(min_length=2)


class SurroundingsBasis(BaseModel):
    origin: LatLon
    frontBearing: float


class Surroundings(BaseModel):
    """Neighbouring buildings/roads from OpenStreetMap (ODbL), in site-frame metres."""

    source: Literal["openstreetmap"]
    licence: Literal["ODbL-1.0"]
    attribution: str
    retrievedAt: str
    radius: float = Field(gt=0)
    basis: SurroundingsBasis
    buildings: list[SurroundingBuilding]
    roads: list[SurroundingRoad]
    hiddenInLot: int = Field(ge=0)


class SiteModel(BaseModel):
    """Mirror of frontend/src/lib/projectModel.ts (site frame; see docs/COORDINATES.md)."""

    lot: Lot
    ground: Ground
    apron: Apron
    walkways: list[Walkway]
    groundLevel: float = Field(le=0)
    pavements: Optional[list[Pavement]] = None
    fences: Optional[list[FenceRun]] = None
    gates: Optional[list[Gate]] = None
    drain: Optional[FrontDrain] = None
    street: Optional[Street] = None
    location: Optional[SiteLocation] = None
    orientation: Optional[SiteOrientation] = None
    housePlacement: Optional[HousePlacement] = None
    terrain: Optional[TerrainSpec] = None
    parcel: Optional[ParcelInfo] = None
    # Derived by the yard layout (notes such as "gate moved to fit"); optional.
    yardNotes: Optional[list[str]] = None
    surroundings: Optional[Surroundings] = None


class MaterialSelection(BaseModel):
    """Catalogue ids (frontend/src/lib/materials.ts), not texture data."""

    walls: str
    floor: str
    roof: str


class Finishes(BaseModel):
    materials: MaterialSelection


class YardOptions(BaseModel):
    """Yard preset choices; fences, gates, drain etc. are derived from them."""

    lot: str
    frontFence: str
    boundaryFence: str
    wallColor: str
    gate: str
    steelColor: str
    drain: str
    driveway: str
    paths: str
    # Added with the yard & site tools; older files omit them (defaults apply).
    fenceHeight: Optional[str] = None
    yardSlab: Optional[str] = None
    pathWidth: Optional[str] = None
    sidePath: Optional[str] = None


class ProjectFile(BaseModel):
    """A project as stored on disk: the site plus a reference to its house."""

    schemaVersion: Literal[1]
    id: str
    name: str
    houseId: str
    site: SiteModel


class ProjectBrief(BaseModel):
    projectType: Literal["single-storey", "two-storey", "three-storey", "multi-storey", "other"]


class DrawingSheet(BaseModel):
    """Metadata of one sheet in the drawing package (never the file itself)."""

    id: str
    category: Literal["floor-plan", "elevation", "section", "roof-plan", "site-plan", "fence-plan", "drainage-plan", "other"]
    level: Optional[Literal["ground", "first", "second", "additional"]] = None
    fileName: Optional[str] = None
    format: Literal["svg", "pdf", "png", "jpg"]
    addedAt: str
    contentHash: Optional[str] = None
    usedFor: Optional[Literal["house"]] = None


class DrawingPackage(BaseModel):
    sheets: list[DrawingSheet]


class ProjectModel(BaseModel):
    """A project as served to the frontend: ProjectModel { site, house }."""

    schemaVersion: Literal[1]
    id: str
    name: str
    site: SiteModel
    house: HouseModel
    finishes: Optional[Finishes] = None
    yard: Optional[YardOptions] = None
    brief: Optional[ProjectBrief] = None
    drawings: Optional[DrawingPackage] = None


class ProjectDocument(BaseModel):
    """A saved/exported project file (frontend/src/lib/projectDocument.ts)."""

    kind: Literal["guyana-house-3d/project"]
    projectSchemaVersion: Literal[1, 2]
    savedAt: Optional[str] = None
    project: ProjectModel
