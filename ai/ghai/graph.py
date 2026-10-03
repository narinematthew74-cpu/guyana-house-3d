"""Architectural relationship graph (deterministic geometry engine; no learning, no guessing).

Derived from NormalizedPlan geometry, per sheet:

    door/window/opening  LOCATED_ON   wall     (item centre inside the wall band)
    wall                 BOUNDS       room     (room edge runs along a wall face)
    room                 CONTAINS     door/window/opening  (the item sits on that room's bounding stretch of wall)
    room                 CONNECTS     room | "exterior"    via door/opening
    room, stair          BELONGS_TO   level
    text                 DIMENSION_MEASURES dimension      (dimension text next to its line)
    room_label           LABELS       room

All derived edges carry origin="derived"; edges an annotator drew keep origin="annotated" and
take precedence. Use `Graph(plan)` to query it.
"""

from __future__ import annotations

import math

from . import geometry as geo
from .schemas import NormalizedPlan, Relationship

EXTERIOR = "exterior"
PARALLEL_DEG = 6.0


def _dir(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    return (dx / L, dy / L, L) if L > 0 else (0.0, 0.0, 0.0)


def located_on(walls, items) -> list[Relationship]:
    out = []
    for it in items:
        x0, y0, x1, y1 = it.box
        c = ((x0 + x1) / 2, (y0 + y1) / 2)
        best = None
        for w in walls:
            if w.level != it.level or w.sheet != it.sheet or not w.centerline:
                continue
            reach = (w.thicknessPx or 0) / 2 + max(x1 - x0, y1 - y0) / 2
            for a, b in zip(w.centerline, w.centerline[1:]):
                t, d, length = geo.project_on_segment(c, a, b)
                if -reach * 0.25 <= t <= length + reach * 0.25 and d <= max(reach, 4):
                    if best is None or d < best[0]:
                        best = (d, w.id)
        if best:
            out.append(Relationship(type="located_on", source=it.id, target=best[1]))
    return out


def _bounding_spans(walls, rooms) -> dict[tuple[str, str], tuple[float, float]]:
    """(wallId, roomId) → (t0, t1): the stretch of the wall's centre-line that the room's edge runs along."""
    spans: dict[tuple[str, str], tuple[float, float]] = {}
    for r in rooms:
        ring = r.polygon
        for i in range(len(ring)):
            p, q = ring[i], ring[(i + 1) % len(ring)]
            ex, ey, elen = _dir(p, q)
            if elen < 3:
                continue
            for w in walls:
                if w.sheet != r.sheet or w.level != r.level or not w.centerline or len(w.centerline) < 2:
                    continue
                a, b = w.centerline[0], w.centerline[-1]
                wx, wy, wlen = _dir(a, b)
                if wlen == 0:
                    continue
                if abs(ex * wy - ey * wx) > math.sin(math.radians(PARALLEL_DEG)):
                    continue
                t_mid, d, _ = geo.project_on_segment(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), a, b)
                half = (w.thicknessPx or 4) / 2
                if d > half + max(3.0, half):
                    continue
                tp = (p[0] - a[0]) * wx + (p[1] - a[1]) * wy
                tq = (q[0] - a[0]) * wx + (q[1] - a[1]) * wy
                t0, t1 = max(0.0, min(tp, tq)), min(wlen, max(tp, tq))
                if t1 - t0 < max(5.0, 0.2 * min(elen, wlen)):
                    continue
                key = (w.id, r.id)
                old = spans.get(key)
                spans[key] = (min(old[0], t0), max(old[1], t1)) if old else (t0, t1)
    return spans


def opening_boxes(plan: NormalizedPlan) -> list:
    """Generic `opening` shapes as objects with a box (like doors and windows)."""
    from types import SimpleNamespace

    out = []
    for o in plan.openings:
        xs = [p[0] for p in o.geometry.points]
        ys = [p[1] for p in o.geometry.points]
        out.append(SimpleNamespace(id=o.id, box=[min(xs), min(ys), max(xs), max(ys)], level=o.level, sheet=o.sheet))
    return out


def derive(plan: NormalizedPlan) -> list[Relationship]:
    """All derived relationships for a plan (annotated ones are not repeated)."""
    walls = plan.walls
    wall_by_id = {w.id: w for w in walls}
    rels: list[Relationship] = []
    annotated_loc = {r.source: r.target for r in plan.relationships if r.type == "located_on"}
    items = [x for x in plan.doors + plan.windows + opening_boxes(plan) if x.id not in annotated_loc]
    rels += located_on(walls, items)
    loc = {**{r.source: r.target for r in rels}, **annotated_loc}
    spans = _bounding_spans(walls, plan.rooms)
    for (wid, rid) in sorted(spans):
        rels.append(Relationship(type="bounds", source=wid, target=rid))
    # contains / connects
    openings = [(d, True) for d in plan.doors] + [(w, False) for w in plan.windows] + [(o, True) for o in opening_boxes(plan)]
    for item, passable in openings:
        wid = loc.get(item.id)
        if not wid or wid not in wall_by_id:
            continue
        w = wall_by_id[wid]
        a, b = w.centerline[0], w.centerline[-1]
        x0, y0, x1, y1 = item.box
        t, _, _ = geo.project_on_segment(((x0 + x1) / 2, (y0 + y1) / 2), a, b)
        rooms = sorted(rid for (ww, rid), (t0, t1) in spans.items() if ww == wid and t0 - 2 <= t <= t1 + 2)
        for rid in rooms:
            rels.append(Relationship(type="contains", source=rid, target=item.id))
        if passable:
            if len(rooms) >= 2:
                for i in range(len(rooms)):
                    for j in range(i + 1, len(rooms)):
                        rels.append(Relationship(type="connects", source=rooms[i], target=rooms[j], via=item.id))
            elif len(rooms) == 1:
                rels.append(Relationship(type="connects", source=rooms[0], target=EXTERIOR, via=item.id))
    for r in plan.rooms:
        rels.append(Relationship(type="belongs_to", source=r.id, target=r.level))
    for s in plan.stairs:
        rels.append(Relationship(type="belongs_to", source=s.id, target=s.level))
    return rels


class Graph:
    """Read-only queries over a NormalizedPlan's relationships."""

    def __init__(self, plan: NormalizedPlan):
        self.plan = plan
        self.rels = plan.relationships

    def _t(self, kind, source=None, target=None):
        return [r for r in self.rels if r.type == kind and (source is None or r.source == source) and (target is None or r.target == target)]

    def rooms_on(self, level: str) -> list[str]:
        return sorted(r.source for r in self._t("belongs_to", target=level) if any(x.id == r.source for x in self.plan.rooms))

    def walls_of(self, room: str) -> list[str]:
        return sorted(r.source for r in self._t("bounds", target=room))

    def openings_of(self, room: str) -> list[str]:
        return sorted(r.target for r in self._t("contains", source=room))

    def neighbours(self, room: str) -> list[tuple[str, str]]:
        """(other room or 'exterior', via door) pairs."""
        out = [(r.target, r.via) for r in self._t("connects", source=room)]
        out += [(r.source, r.via) for r in self._t("connects", target=room)]
        return sorted(out)

    def wall_of(self, item: str) -> str | None:
        r = self._t("located_on", source=item)
        return r[0].target if r else None

    def stair_levels(self, stair: str) -> list[str]:
        return sorted(r.target for r in self._t("stair_connects_levels", source=stair))

    def summary(self) -> dict:
        from collections import Counter

        return dict(Counter(r.type for r in self.rels))
