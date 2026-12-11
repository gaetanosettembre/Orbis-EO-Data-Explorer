"""Mission-agnostic footprint helpers (EPSG:4326, GeoJSON output)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, Polygon, box, mapping
from shapely.geometry.polygon import orient

from orbis.models import Bbox

MAX_VERTICES = 100
_EDGE_SAMPLES = 256  # points kept per grid edge before simplification


class GeometryError(ValueError):
    """Raised when coordinates cannot produce a valid footprint."""


def grid_boundary(lat_edges: Sequence[np.ndarray], lon_edges: Sequence[np.ndarray]) -> np.ndarray:
    """Join the four edges of a lat/lon grid into a closed ring of (lon, lat) points.

    Edges must be given as (top, right, bottom, left) where top/bottom run along increasing
    column index and left/right along increasing row index, i.e. exactly as sliced with
    ``a[0, :]``, ``a[:, -1]``, ``a[-1, :]``, ``a[:, 0]``.
    """
    top, right, bottom, left = (np.asarray(e, dtype="float64") for e in lat_edges)
    ltop, lright, lbottom, lleft = (np.asarray(e, dtype="float64") for e in lon_edges)
    lat = np.concatenate([top, right[1:], bottom[::-1][1:], left[::-1][1:]])
    lon = np.concatenate([ltop, lright[1:], lbottom[::-1][1:], lleft[::-1][1:]])
    return np.column_stack([lon, lat])


def _clean(points: np.ndarray) -> np.ndarray:
    lon, lat = points[:, 0], points[:, 1]
    ok = np.isfinite(lon) & np.isfinite(lat)
    ok &= (np.abs(lat) <= 90) & (np.abs(lon) <= 360)
    ok &= ~((lon == 0) & (lat == 0))  # typical HDF5 fill value pair
    return points[ok]


def _subsample(points: np.ndarray, max_points: int) -> np.ndarray:
    if len(points) <= max_points:
        return points
    idx = np.linspace(0, len(points) - 1, max_points).round().astype(int)
    return points[np.unique(idx)]


def crosses_antimeridian(lons: np.ndarray) -> bool:
    """True when consecutive points jump by more than 180° in longitude."""
    lons = np.asarray(lons, dtype="float64")
    if len(lons) < 2:
        return False
    jumps = np.abs(np.diff(np.append(lons, lons[0])))
    return bool(np.any(jumps > 180))


def _simplify(poly: Polygon, max_vertices: int) -> Polygon:
    if len(poly.exterior.coords) <= max_vertices:
        return poly
    minx, miny, maxx, maxy = poly.bounds
    tolerance = max(maxx - minx, maxy - miny) / 10_000
    simplified = poly
    for _ in range(30):
        simplified = poly.simplify(tolerance, preserve_topology=True)
        if len(simplified.exterior.coords) <= max_vertices:
            break
        tolerance *= 2
    return simplified


def polygon_from_ring(points: np.ndarray, max_vertices: int = MAX_VERTICES) -> dict[str, Any]:
    """Build a GeoJSON Polygon/MultiPolygon from a ring of (lon, lat) points.

    Handles antimeridian crossing by splitting at ±180°.
    """
    pts = _clean(np.asarray(points, dtype="float64"))
    pts = _subsample(pts, _EDGE_SAMPLES * 4)
    if len(pts) < 3:
        raise GeometryError("not enough valid points for a polygon")

    lons = ((pts[:, 0] + 180) % 360) - 180  # normalise to [-180, 180)
    crossing = crosses_antimeridian(lons)
    if crossing:
        lons = np.where(lons < 0, lons + 360, lons)  # work in [0, 360)
    ring = np.column_stack([lons, pts[:, 1]])

    poly = shapely.make_valid(Polygon(ring))
    if not isinstance(poly, Polygon):
        polys = [g for g in getattr(poly, "geoms", []) if isinstance(g, Polygon)]
        if not polys:
            raise GeometryError("footprint is degenerate")
        poly = max(polys, key=lambda g: g.area)
    if poly.is_empty or poly.area == 0:
        raise GeometryError("footprint has zero area")
    poly = _simplify(poly, max_vertices)

    if not crossing:
        return mapping(orient(poly, sign=1.0))

    east = poly.intersection(box(0, -90, 180, 90))
    west = shapely.affinity.translate(poly.intersection(box(180, -90, 360, 90)), xoff=-360)
    parts: list[Polygon] = []
    for part in (east, west):
        if isinstance(part, Polygon) and not part.is_empty:
            parts.append(orient(part, sign=1.0))
        elif hasattr(part, "geoms"):
            parts.extend(orient(g, sign=1.0) for g in part.geoms if isinstance(g, Polygon))
    if len(parts) == 1:
        return mapping(parts[0])
    return mapping(MultiPolygon(parts))


def footprint_from_grid(lat_edges: Sequence[np.ndarray], lon_edges: Sequence[np.ndarray]) -> dict:
    return polygon_from_ring(grid_boundary(lat_edges, lon_edges))


def bbox_of(geometry: dict[str, Any]) -> Bbox:
    """Bounding box of a GeoJSON geometry; west > east when it crosses the antimeridian."""
    coords: list[tuple[float, float]] = []
    if geometry["type"] == "Polygon":
        rings = [geometry["coordinates"][0]]
    elif geometry["type"] == "MultiPolygon":
        rings = [p[0] for p in geometry["coordinates"]]
    else:
        raise GeometryError(f"unsupported geometry type {geometry['type']}")
    for ring in rings:
        coords.extend((float(x), float(y)) for x, y in ring)
    lons = np.array([c[0] for c in coords])
    lats = np.array([c[1] for c in coords])
    south, north = float(lats.min()), float(lats.max())
    if geometry["type"] == "MultiPolygon" and lons.min() <= -179.999 and lons.max() >= 179.999:
        shifted = np.where(lons < 0, lons + 360, lons)
        west, east = float(shifted.min()), float(shifted.max()) - 360
        return (west, south, east, north)
    return (float(lons.min()), south, float(lons.max()), north)


def polygon_from_corners(corners: Sequence[tuple[float, float]]) -> dict[str, Any]:
    """Polygon from corner points (lon, lat) given in ring order (e.g. UL, UR, LR, LL).

    The order is normalised by sorting around the centroid, so callers do not need to
    know the orientation of the product grid.
    """
    pts = np.asarray(corners, dtype="float64")
    if len(pts) < 3:
        raise GeometryError("need at least three corners")
    centre = pts.mean(axis=0)
    angles = np.arctan2(pts[:, 1] - centre[1], pts[:, 0] - centre[0])
    return polygon_from_ring(pts[np.argsort(angles)])
