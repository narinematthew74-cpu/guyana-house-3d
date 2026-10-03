"""Small pure-Python geometry helpers for adapters (no Shapely needed at import time).

Source geometries are read through ``__geo_interface__`` (GeoJSON-style dicts), which Shapely
objects provide; plain GeoJSON dicts work too.
"""

from __future__ import annotations

import math
from typing import Iterator


def geo_dict(g) -> dict | None:
    if g is None:
        return None
    if isinstance(g, dict) and "type" in g:
        return g
    gi = getattr(g, "__geo_interface__", None)
    return gi if isinstance(gi, dict) else None


def parts(g) -> Iterator[tuple[str, list]]:
    """Yield ("polygon", [exterior, *holes]) / ("line", pts) / ("point", [pt]) for any geometry."""
    d = geo_dict(g)
    if d is None:
        return
    t, c = d.get("type"), d.get("coordinates")
    if t == "Polygon":
        if c and len(c[0]) >= 3:
            yield "polygon", [_pts(r) for r in c]
    elif t == "MultiPolygon":
        for poly in c or []:
            if poly and len(poly[0]) >= 3:
                yield "polygon", [_pts(r) for r in poly]
    elif t == "LineString":
        if c and len(c) >= 2:
            yield "line", _pts(c)
    elif t == "MultiLineString":
        for line in c or []:
            if len(line) >= 2:
                yield "line", _pts(line)
    elif t == "LinearRing":
        if c and len(c) >= 3:
            yield "polygon", [_pts(c)]
    elif t == "Point":
        yield "point", [[float(c[0]), float(c[1])]]
    elif t == "MultiPoint":
        for p in c or []:
            yield "point", [[float(p[0]), float(p[1])]]
    elif t == "GeometryCollection":
        for sub in d.get("geometries", []):
            yield from parts(sub)


def _pts(ring) -> list[list[float]]:
    pts = [[float(p[0]), float(p[1])] for p in ring]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]  # we store rings open
    return pts


def area(ring: list[list[float]]) -> float:
    a = 0.0
    for i in range(len(ring)):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % len(ring)]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2


def centroid(ring: list[list[float]]) -> tuple[float, float]:
    a = cx = cy = 0.0
    for i in range(len(ring)):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % len(ring)]
        f = x0 * y1 - x1 * y0
        a += f
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    if abs(a) < 1e-12:
        return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    return cx / (3 * a), cy / (3 * a)


def inside(pt, ring) -> bool:
    x, y = pt
    c = False
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0 + 1e-300) + x0:
            c = not c
    return c


def in_polygon(pt, rings: list[list[list[float]]]) -> bool:
    return inside(pt, rings[0]) and not any(inside(pt, h) for h in rings[1:])


def bounds(points) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def oriented(points: list[list[float]], default_thickness: float | None = None):
    """Centre, unit direction along the longest side, length, thickness of a rectangle-like
    polygon or a line. Returns (cx, cy, ux, uy, length, thickness)."""
    if len(points) == 2:
        (x0, y0), (x1, y1) = points
        L = math.hypot(x1 - x0, y1 - y0) or 1e-9
        return (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / L, (y1 - y0) / L, L, default_thickness or 0.0
    best = (0.0, 1.0, 0.0)
    for i in range(len(points)):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % len(points)]
        L = math.hypot(x1 - x0, y1 - y0)
        if L > best[0]:
            best = (L, (x1 - x0) / L, (y1 - y0) / L)
    _, ux, uy = best
    # extent along u and along the normal
    cx, cy = centroid(points)
    su = [(p[0] - cx) * ux + (p[1] - cy) * uy for p in points]
    sv = [-(p[0] - cx) * uy + (p[1] - cy) * ux for p in points]
    mid_u, mid_v = (max(su) + min(su)) / 2, (max(sv) + min(sv)) / 2
    cx, cy = cx + mid_u * ux - mid_v * uy, cy + mid_u * uy + mid_v * ux
    return cx, cy, ux, uy, max(su) - min(su), max(sv) - min(sv)


def rect(cx, cy, ux, uy, length, thickness) -> list[list[float]]:
    hx, hy = ux * length / 2, uy * length / 2
    nx, ny = -uy * thickness / 2, ux * thickness / 2
    return [[cx - hx - nx, cy - hy - ny], [cx + hx - nx, cy + hy - ny], [cx + hx + nx, cy + hy + ny], [cx - hx + nx, cy - hy + ny]]
