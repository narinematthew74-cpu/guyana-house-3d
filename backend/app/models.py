"""Pydantic mirror of the frontend `HouseModel` type (frontend/src/lib/houseModel.ts).

Keep the two in sync: the JSON is the contract between backend and frontend.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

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


class Lot(BaseModel):
    polygon: list[Vec2] = Field(min_length=3)


class Ground(BaseModel):
    finish: Literal["grass"]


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
    style: Literal["chain-link", "block-wall", "block-grill", "steel-grill", "zinc-sheet", "wood-paling"]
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
    source: Literal["assumed", "demo", "survey"]


class HousePlacement(BaseModel):
    """House plan frame -> site frame. Rotation is degrees clockwise seen from above."""

    position: Vec2
    rotation: float


class TerrainSpec(BaseModel):
    provider: Literal["flat"]


class ParcelSource(BaseModel):
    name: str = Field(min_length=1)
    url: Optional[str] = None
    licence: Optional[str] = None
    retrievedAt: Optional[str] = None


class ParcelInfo(BaseModel):
    """Where a lot boundary came from. Only authoritative data may be "official"."""

    id: str = Field(min_length=1)
    status: Literal["demo", "official"]
    label: str
    source: ParcelSource
    frontage: Optional[float] = Field(default=None, gt=0)
    depth: Optional[float] = Field(default=None, gt=0)
    notes: Optional[str] = None

    @model_validator(mode="after")
    def official_needs_source(self) -> "ParcelInfo":
        if self.status == "official" and not (self.source.url and self.source.retrievedAt):
            raise ValueError("an official parcel needs source.url and source.retrievedAt")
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


class ProjectFile(BaseModel):
    """A project as stored on disk: the site plus a reference to its house."""

    schemaVersion: Literal[1]
    id: str
    name: str
    houseId: str
    site: SiteModel


class ProjectModel(BaseModel):
    """A project as served to the frontend: ProjectModel { site, house }."""

    schemaVersion: Literal[1]
    id: str
    name: str
    site: SiteModel
    house: HouseModel
    finishes: Optional[Finishes] = None
    yard: Optional[YardOptions] = None


class ProjectDocument(BaseModel):
    """A saved/exported project file (frontend/src/lib/projectDocument.ts)."""

    kind: Literal["guyana-house-3d/project"]
    projectSchemaVersion: Literal[1]
    savedAt: Optional[str] = None
    project: ProjectModel
