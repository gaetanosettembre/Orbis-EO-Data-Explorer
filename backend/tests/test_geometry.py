import numpy as np
import pytest
from shapely.geometry import Point, shape

from orbis.geometry import (
    GeometryError,
    bbox_of,
    crosses_antimeridian,
    footprint_from_grid,
    grid_boundary,
    polygon_from_corners,
    polygon_from_ring,
)
from prisma_fixtures import swath_grid


def _edges(a):
    return a[0, :], a[:, -1], a[-1, :], a[:, 0]


def test_grid_boundary_is_closed_ring_of_edge_points():
    lat, lon = swath_grid(10.0, 45.0, size=5)
    ring = grid_boundary(_edges(lat), _edges(lon))
    assert len(ring) == 4 * (5 - 1) + 1  # every edge point once, plus the closing point
    assert tuple(ring[0]) == tuple(ring[-1]) == (lon[0, 0], lat[0, 0])


def test_footprint_contains_grid_and_is_simplified():
    lat, lon = swath_grid(10.0, 45.0, size=400)
    geom = footprint_from_grid(_edges(lat), _edges(lon))
    poly = shape(geom)
    assert geom["type"] == "Polygon"
    assert len(geom["coordinates"][0]) <= 100
    assert poly.is_valid
    assert poly.buffer(1e-6).contains(Point(10.0, 45.0))
    assert poly.exterior.is_ccw  # RFC 7946 orientation


def test_wiggly_boundary_is_capped_at_100_vertices():
    t = np.linspace(0, 2 * np.pi, 2000, endpoint=False)
    r = 1 + 0.2 * np.sin(37 * t)
    ring = np.column_stack([10 + r * np.cos(t), 45 + r * np.sin(t)])
    geom = polygon_from_ring(ring)
    assert len(geom["coordinates"][0]) <= 100


def test_fill_values_and_nans_are_dropped():
    lat, lon = swath_grid(10.0, 45.0, size=20)
    lat[0, :3] = 0.0
    lon[0, :3] = 0.0
    lat[5, -1] = np.nan
    geom = footprint_from_grid(_edges(lat), _edges(lon))
    xs = [c[0] for c in geom["coordinates"][0]]
    assert min(xs) > 9  # no (0, 0) vertex survived


def test_antimeridian_crossing_is_split():
    lat, lon = swath_grid(179.95, -16.5, size=30, half_extent=0.2)
    lon = ((lon + 180) % 360) - 180
    assert crosses_antimeridian(grid_boundary(_edges(lat), _edges(lon))[:, 0])
    geom = footprint_from_grid(_edges(lat), _edges(lon))
    assert geom["type"] == "MultiPolygon"
    for part in geom["coordinates"]:
        xs = [c[0] for c in part[0]]
        assert max(xs) - min(xs) < 1  # no part spans the globe
    west, south, east, north = bbox_of(geom)
    assert west > east  # STAC convention for antimeridian bboxes
    assert west > 179 and east < -179
    assert south < -16.5 < north


def test_bbox_of_simple_polygon():
    geom = polygon_from_corners([(10, 45), (11, 45), (11, 46), (10, 46)])
    assert bbox_of(geom) == (10, 45, 11, 46)


def test_corners_in_any_order():
    geom = polygon_from_corners([(10, 45), (11, 46), (11, 45), (10, 46)])  # bow-tie order
    assert shape(geom).area == pytest.approx(1.0)


@pytest.mark.parametrize(
    "ring",
    [
        np.array([[0.0, 0.0], [0.0, 0.0], [0.0, 0.0], [0.0, 0.0]]),  # all fill values
        np.array([[1.0, 1.0], [2.0, 2.0], [3.0, 3.0]]),  # collinear
        np.array([[np.nan, 1.0], [2.0, np.nan]]),
    ],
)
def test_degenerate_input_raises(ring):
    with pytest.raises(GeometryError):
        polygon_from_ring(ring)
