"""ResPlan adapter: ResPlan.pkl (+ split.json) → TrainingExamples (source frame).

ResPlan stores each plan as a dict of Shapely geometries keyed by category (``wall``, ``door``,
``front_door``, ``window``, ``living``, ``kitchen``, ``bedroom``, ``bathroom``, ``balcony``,
``storage``, ``stair``, ``inner``, …) plus scalars such as ``wall_depth``. We read every key:
known categories map to our classes; any other geometry is kept with ``cls=None`` and its
original key as ``sourceLabel``; scalar values go to ``metadata.source``.

The raw pickle is never modified. Loading it needs ``shapely`` (the pickle contains Shapely
objects); we unpickle with an allow-list of classes so a tampered file cannot run code.

Units: ResPlan describes metric coordinates, but we do not assume it — ``units`` is set to "m"
only when the plan's own numbers are plausible in metres (median room area 2–60 and wall depth
0.05–0.6), else "unknown".
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import Iterable, Iterator

from . import geo
from .example import Geom, TrainingExample, TrainingObject, TrainingRelationship

DATASET = "resplan"

ROOM_TYPES = {
    "living": "living",
    "kitchen": "kitchen",
    "bedroom": "bedroom",
    "bathroom": "bathroom",
    "balcony": "other",
    "storage": "storage",
    "dining": "dining",
    "corridor": "corridor",
    "hall": "corridor",
    "laundry": "laundry",
    "toilet": "toilet",
    "office": "office",
    "garage": "garage",
}
# key → (our class, extra attributes)
CLASS_MAP = {
    "wall": ("wall", {}),
    "door": ("door", {}),
    "front_door": ("door", {"isEntrance": True}),
    "window": ("window", {}),
    "stair": ("stair", {}),
    "stairs": ("stair", {}),
}
NOT_GEOMETRY_OK = {"wall_depth", "id", "unitType", "area", "net_area", "graph"}


class _SafeUnpickler(pickle.Unpickler):
    """Only the classes a geometry pickle legitimately needs."""

    ALLOWED_PREFIXES = ("shapely.", "numpy.", "networkx.", "collections", "copyreg", "_codecs")
    ALLOWED_BUILTINS = {"dict", "list", "tuple", "set", "frozenset", "int", "float", "str", "bytes", "bytearray", "complex", "bool", "NoneType", "object", "slice", "range"}

    def find_class(self, module, name):
        if module == "builtins" and name in self.ALLOWED_BUILTINS:
            return super().find_class(module, name)
        if module.startswith(self.ALLOWED_PREFIXES) or module in ("shapely", "numpy", "networkx", "collections"):
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"refusing to load {module}.{name} from the dataset pickle (not a geometry/data class)")


def load_pickle(path: Path):
    with open(path, "rb") as f:
        return _SafeUnpickler(f).load()


def find_files(raw: Path) -> tuple[Path, Path | None]:
    pkl = next(iter(sorted(raw.rglob("*.pkl"))), None)
    if pkl is None:
        raise FileNotFoundError(f"ResPlan.pkl not found under {raw} (download ResPlan.zip and unzip it there)")
    split = next(iter(sorted(raw.rglob("split.json"))), None)
    return pkl, split


def read_splits(path: Path | None, n: int) -> dict[str, str]:
    """{sourceId: train|validation|test|excluded}. Unknown formats raise rather than guess."""
    if path is None:
        return {}
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    names = {"train": "train", "val": "validation", "valid": "validation", "validation": "validation", "test": "test", "augmented": "excluded", "aug": "excluded"}
    out: dict[str, str] = {}
    if isinstance(raw, dict) and all(isinstance(v, list) for v in raw.values()):
        for k, ids in raw.items():
            s = names.get(k.lower())
            if s is None:
                raise ValueError(f"split.json: unknown split name '{k}'")
            for i in ids:
                out[str(i)] = s
    elif isinstance(raw, dict):  # {id: split}
        for i, k in raw.items():
            s = names.get(str(k).lower())
            if s is None:
                raise ValueError(f"split.json: unknown split name '{k}'")
            out[str(i)] = s
    else:
        raise ValueError("split.json: unrecognised format")
    return out


def _plans(data) -> Iterator[tuple[str, str, dict]]:
    """(id, position, plan) — the plan's own id when it has one, else its position."""
    if isinstance(data, dict) and not any(k in data for k in ("wall", "door")):
        items = data.items()
    else:
        items = enumerate(data if isinstance(data, list) else [data])
    for i, plan in items:
        if isinstance(plan, dict):
            sid = plan.get("id", i)
            yield str(int(sid) if isinstance(sid, float) else sid), str(i), plan


def _units(rooms_areas: list[float], wall_depth) -> tuple[str, str]:
    if not rooms_areas:
        return "unknown", "no rooms to check the scale against"
    s = sorted(rooms_areas)
    med = s[len(s) // 2]
    wd_ok = wall_depth is None or (isinstance(wall_depth, (int, float)) and 0.05 <= float(wall_depth) <= 0.6)
    if 2 <= med <= 60 and wd_ok:
        return "m", f"median room area {med:.1f} and wall depth {wall_depth} are plausible in metres"
    return "unknown", f"median room area {med:.3g} / wall depth {wall_depth} not plausible in metres"


def _scale_from_stated_area(plan: dict, objs, wall_depth):
    """ResPlan's README says metres, but the released geometry is in another unit (room areas in
    the thousands, wall depth ≈ 3–5). Each plan states its floor ``area`` in m², so the plan's
    own scale is sqrt(area / area of its ``inner`` outline). Accepted only if the resulting wall
    thickness is plausible (0.05–0.6 m); the result is an ESTIMATE (recorded as such)."""
    stated = plan.get("area")
    inner = [o for o in objs if o.sourceLabel == "inner" and o.geometry.kind == "polygon"]
    if not isinstance(stated, (int, float)) or stated <= 0 or not inner:
        return objs, wall_depth, None
    a = sum(geo.area(o.geometry.points) - sum(geo.area(h) for h in o.geometry.holes) for o in inner)
    if a <= 0:
        return objs, wall_depth, None
    mpu = (float(stated) / a) ** 0.5
    if not isinstance(wall_depth, (int, float)) or not 0.05 <= float(wall_depth) * mpu <= 0.6:
        return objs, wall_depth, None
    out = []
    for o in objs:
        g = o.geometry
        out.append(o.model_copy(update={"geometry": Geom(kind=g.kind, points=[[p[0] * mpu, p[1] * mpu] for p in g.points],
                                                          holes=[[[p[0] * mpu, p[1] * mpu] for p in r] for r in g.holes])}))
    info = {"metresPerUnit": round(mpu, 6), "status": "estimated",
            "basis": f"estimated: plan's stated area {float(stated):.1f} m² / inner outline area -> {mpu:.4f} m per unit (wall {float(wall_depth) * mpu:.2f} m)"}
    return out, float(wall_depth) * mpu, info


def plan_to_example(sid: str, plan: dict, split: str = "unassigned") -> TrainingExample:
    objs: list[TrainingObject] = []
    meta_src: dict = {}
    warnings: list[str] = []
    n = 0
    wall_depth = plan.get("wall_depth")
    for key, value in plan.items():
        if geo.geo_dict(value) is None:
            if key == "graph":
                meta_src["hasGraph"] = True
            elif isinstance(value, (int, float, str, bool)) or value is None:
                meta_src[key] = value
            elif key not in NOT_GEOMETRY_OK:
                meta_src[key] = f"<{type(value).__name__}>"
            continue
        if key in CLASS_MAP:
            cls, extra = CLASS_MAP[key]
        elif key in ROOM_TYPES:
            cls, extra = "room", {"roomType": ROOM_TYPES[key], "name": key}
        else:
            cls, extra = None, {}
        for kind, pts in geo.parts(value):
            n += 1
            if kind == "polygon":
                g = Geom(kind="polygon", points=pts[0], holes=pts[1:])
            elif kind == "line":
                g = Geom(kind="polyline", points=pts)
            else:
                g = Geom(kind="point", points=pts)
            if cls in ("room", "stair") and kind != "polygon":
                warnings.append(f"{key}: {kind} geometry kept as source label only")
                objs.append(TrainingObject(id=f"o{n}", cls=None, sourceLabel=key, geometry=g, sourceDataset=DATASET, sourceId=sid))
                continue
            objs.append(TrainingObject(id=f"o{n}", cls=cls, sourceLabel=key, geometry=g, attributes=dict(extra), sourceDataset=DATASET, sourceId=sid))
    areas = [geo.area(o.geometry.points) for o in objs if o.cls == "room"]
    units, basis = _units(areas, wall_depth)
    scale_info = None
    if units == "unknown":
        objs, wall_depth, scale_info = _scale_from_stated_area(plan, objs, wall_depth)
        if scale_info:
            units, basis = "m", scale_info["basis"]
            meta_src["sourceUnitsPerMetre"] = round(1 / scale_info["metresPerUnit"], 4)
    ex = TrainingExample(
        exampleId=f"resplan-{sid}", dataset=DATASET, datasetGroup="commercial_compatible", sourceId=sid, documentKind="floor_plan", level="L0",
        split=split, splitSource="canonical" if split != "unassigned" else None, units=units, unitsBasis=basis, objects=objs,
        metadata={"source": meta_src, "wallDepth": wall_depth, **({"scaleEstimate": scale_info} if scale_info else {})}, warnings=warnings,
    )
    ex.relationships = derive_connections(ex, wall_depth)
    return ex


def derive_connections(ex: TrainingExample, wall_depth=None) -> list[TrainingRelationship]:
    """Door → the spaces on either side (room or 'exterior'); window → its room. Derived by
    probing just beyond each side of the opening (origin='derived')."""
    rooms = [(o.id, [o.geometry.points, *o.geometry.holes]) for o in ex.rooms]
    rels: list[TrainingRelationship] = []

    def space_at(pt):
        for rid, rings in rooms:
            if geo.in_polygon(pt, rings):
                return rid
        return "exterior"

    for o in ex.doors + ex.windows:
        pts = o.geometry.points
        if len(pts) < 2:
            continue
        cx, cy, ux, uy, L, T = geo.oriented(pts, wall_depth)
        reach = max(T, float(wall_depth or 0), L * 0.15) * 0.75 + 1e-6
        nx, ny = -uy, ux
        a = space_at((cx + nx * reach, cy + ny * reach))
        b = space_at((cx - nx * reach, cy - ny * reach))
        if o.cls == "door":
            if a != b:
                rels.append(TrainingRelationship(type="connects", source=a, target=b, via=o.id, origin="derived"))
        else:
            for s in {a, b} - {"exterior"}:
                rels.append(TrainingRelationship(type="via_window", source=s, target="exterior" if "exterior" in (a, b) else (b if s == a else a), via=o.id, origin="derived"))
    return rels


def assign(plans: list[tuple[str, str, dict]], splits: dict[str, str]) -> tuple[list[tuple[str, dict, str]], str]:
    """Match split.json entries to plans by the plan's id, else by position (whichever matches more)."""
    by_id = sum(1 for sid, _, _ in plans if sid in splits)
    by_pos = sum(1 for _, pos, _ in plans if pos in splits)
    use_pos = by_pos > by_id
    out = [(sid, plan, splits.get(pos if use_pos else sid, "unassigned")) for sid, pos, plan in plans]
    matched = by_pos if use_pos else by_id
    return out, f"split.json matched {matched}/{len(plans)} plans by {'position' if use_pos else 'plan id'}"


def _order(sid: str) -> str:
    import hashlib

    return hashlib.sha1(f"resplan:{sid}".encode()).hexdigest()


def adapt(raw: Path, limit_per_split: dict[str, int] | None = None, include_augmented: bool = False, log=print) -> Iterable[TrainingExample]:
    """limit_per_split takes a deterministic pseudo-random subset of each split (by hash of the id),
    never the first N (the file order may be grouped by source)."""
    pkl, split_file = find_files(raw)
    data = load_pickle(pkl)
    plans = list(_plans(data))
    splits = read_splits(split_file, len(plans))
    if not splits:
        log("ResPlan: split.json not found -> examples left unassigned (duplicate-aware group split will be used)")
    assigned, how = assign(plans, splits)
    if splits:
        log(f"ResPlan: {how}")
    if include_augmented:
        assigned = [(sid, p, "train" if s == "excluded" else s) for sid, p, s in assigned]
    if limit_per_split:
        keep: list = []
        for name in sorted({s for _, _, s in assigned}):
            rows = sorted((r for r in assigned if r[2] == name), key=lambda r: _order(r[0]))
            keep += rows[: limit_per_split.get(name, len(rows))]
        assigned = keep
    for sid, plan, s in assigned:
        yield plan_to_example(sid, plan, s)
