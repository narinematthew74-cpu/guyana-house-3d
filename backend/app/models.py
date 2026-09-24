"""Pydantic mirror of the frontend `HouseModel` type (frontend/src/lib/houseModel.ts).

Keep the two in sync: the JSON is the contract between backend and frontend.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field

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


class SiteModel(BaseModel):
    """Mirror of frontend/src/lib/projectModel.ts (same plan frame as the house)."""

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
