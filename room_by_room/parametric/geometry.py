"""Pure-Python 2D and 3D computational geometry helpers for the parametric compiler.

All coordinates use a right-handed plan coordinate frame in exact millimetres:
- +X points East (right on plan)
- +Y points North (up on plan)
- +Z points Up from finished floor level (0 mm)
- Yaw rotates anticlockwise around +Z from +Y, matching room_assets and FreeCAD.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

Point2D = tuple[float, float]
Polygon2D = list[Point2D]

EPS = 1e-6


def round_pt(pt: Point2D, digits: int = 3) -> Point2D:
    return (round(float(pt[0]), digits), round(float(pt[1]), digits))


def signed_area(poly: Sequence[Point2D]) -> float:
    """Return signed polygon area in mm^2 (positive for anticlockwise winding)."""
    n = len(poly)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return 0.5 * total


def ensure_ccw(poly: Sequence[Point2D]) -> Polygon2D:
    """Return a clean polygon ring in anticlockwise order without duplicate closing vertex."""
    pts = [(float(x), float(y)) for x, y in poly]
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < EPS:
        pts = pts[:-1]
    if signed_area(pts) < 0:
        pts.reverse()
    return pts


def polygon_centroid(poly: Sequence[Point2D]) -> Point2D:
    """Return the area-weighted centroid of a simple polygon."""
    pts = ensure_ccw(poly)
    area2 = 2.0 * signed_area(pts)
    if abs(area2) < EPS:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (sum(xs) / len(xs), sum(ys) / len(ys))
    cx = 0.0
    cy = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        cross = x1 * y2 - x2 * y1
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    return (cx / (3.0 * area2), cy / (3.0 * area2))


def polygon_bounds(pts: Iterable[Point2D]) -> tuple[float, float, float, float]:
    """Return (min_x, min_y, max_x, max_y) across a collection of 2D points."""
    xs: list[float] = []
    ys: list[float] = []
    for x, y in pts:
        xs.append(float(x))
        ys.append(float(y))
    if not xs:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(ys), max(xs), max(ys))


def rect_polygon(x0: float, y0: float, x1: float, y1: float) -> Polygon2D:
    """Return an anticlockwise rectangle polygon."""
    lo_x, hi_x = (float(x0), float(x1)) if x0 <= x1 else (float(x1), float(x0))
    lo_y, hi_y = (float(y0), float(y1)) if y0 <= y1 else (float(y1), float(y0))
    return [(lo_x, lo_y), (hi_x, lo_y), (hi_x, hi_y), (lo_x, hi_y)]


def rotate_vec(vx: float, vy: float, yaw_deg: float) -> Point2D:
    """Rotate a 2D vector anticlockwise by yaw_deg."""
    rad = math.radians(yaw_deg)
    c = math.cos(rad)
    s = math.sin(rad)
    return (vx * c - vy * s, vx * s + vy * c)


def local_to_world(
    centre: Point2D,
    yaw_deg: float,
    lx: float,
    ly: float,
) -> Point2D:
    """Map an item-local point (width along X, front along +Y) to world millimetres."""
    rx, ry = rotate_vec(lx, ly, yaw_deg)
    return (centre[0] + rx, centre[1] + ry)


def oriented_rect_polygon(
    centre: Point2D,
    width_mm: float,
    depth_mm: float,
    yaw_deg: float,
    *,
    extra_front_mm: float = 0.0,
    extra_back_mm: float = 0.0,
) -> Polygon2D:
    """Return an anticlockwise footprint rectangle centred on `centre`.

    Local +Y is the functional front. Optional `extra_front_mm` and `extra_back_mm`
    extend the rectangle forward (+Y) and backward (-Y) for occupied clearance zones.
    """
    hw = width_mm / 2.0
    hd = depth_mm / 2.0
    local_corners = [
        (-hw, -hd - extra_back_mm),
        (hw, -hd - extra_back_mm),
        (hw, hd + extra_front_mm),
        (-hw, hd + extra_front_mm),
    ]
    return [round_pt(local_to_world(centre, yaw_deg, lx, ly)) for lx, ly in local_corners]


def wall_frame_polygon(
    origin_xy: Point2D,
    yaw_deg: float,
    length_mm: float,
    thickness_mm: float,
) -> Polygon2D:
    """Return the 4-corner anticlockwise plan polygon of a FreeCAD-convention wall.

    Local +X runs along `length_mm` and local +Y runs across `thickness_mm`.
    """
    ox, oy = origin_xy
    pts = [
        local_to_world((ox, oy), yaw_deg, 0.0, 0.0),
        local_to_world((ox, oy), yaw_deg, length_mm, 0.0),
        local_to_world((ox, oy), yaw_deg, length_mm, thickness_mm),
        local_to_world((ox, oy), yaw_deg, 0.0, thickness_mm),
    ]
    return [round_pt(p) for p in ensure_ccw(pts)]


def wall_subbox_polygon(
    origin_xy: Point2D,
    yaw_deg: float,
    u0: float,
    u1: float,
    v0: float,
    v1: float,
) -> Polygon2D:
    """Return the plan polygon of a sub-interval [u0, u1] x [v0, v1] inside a wall frame."""
    ox, oy = origin_xy
    pts = [
        local_to_world((ox, oy), yaw_deg, u0, v0),
        local_to_world((ox, oy), yaw_deg, u1, v0),
        local_to_world((ox, oy), yaw_deg, u1, v1),
        local_to_world((ox, oy), yaw_deg, u0, v1),
    ]
    return [round_pt(p) for p in ensure_ccw(pts)]


def compute_wall_solid_segments(
    length_mm: float,
    height_mm: float,
    openings: Sequence[tuple[float, float, float, float]],
) -> list[tuple[float, float, float, float]]:
    """Split a straight wall around rectangular openings into non-overlapping boxes.

    Each opening is `(offset_mm, width_mm, sill_mm, opening_height_mm)`.
    Returns a list of `(u0, u1, z0, z1)` solid wall spans in wall-local coordinates.
    """
    sorted_openings = sorted(openings, key=lambda item: item[0])
    segments: list[tuple[float, float, float, float]] = []
    cursor = 0.0
    for offset, width, sill, rise in sorted_openings:
        if offset > cursor + EPS:
            segments.append((cursor, offset, 0.0, height_mm))
        # Sill below opening (e.g. under a window)
        if sill > EPS:
            segments.append((offset, offset + width, 0.0, sill))
        # Head / lintel above opening
        head = sill + rise
        if head < height_mm - EPS:
            segments.append((offset, offset + width, head, height_mm))
        cursor = max(cursor, offset + width)
    if length_mm > cursor + EPS:
        segments.append((cursor, length_mm, 0.0, height_mm))
    return segments


def subtract_intervals(
    span: tuple[float, float],
    cuts: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Subtract 1D intervals from [start, end] and return non-empty remaining intervals."""
    pieces = [span]
    for c0, c1 in sorted(cuts):
        next_pieces: list[tuple[float, float]] = []
        for p0, p1 in pieces:
            if c1 <= p0 + EPS or c0 >= p1 - EPS:
                next_pieces.append((p0, p1))
            else:
                if c0 > p0 + EPS:
                    next_pieces.append((p0, c0))
                if c1 < p1 - EPS:
                    next_pieces.append((c1, p1))
        pieces = next_pieces
    return [(a, b) for a, b in pieces if b - a > EPS]


def hinged_leaf_geometry(
    hinge_pt: Point2D,
    closed_dir: Point2D,
    swing_dir: Point2D,
    leaf_width_mm: float,
    leaf_thickness_mm: float,
    open_angle_deg: float,
    *,
    arc_steps: int = 24,
) -> tuple[Polygon2D, list[Point2D], Polygon2D]:
    """Compute open leaf polygon, swing arc polyline, and full sweep sector polygon.

    `closed_dir` is the unit vector from hinge towards latch when closed.
    `swing_dir` is the unit vector perpendicular to the wall in the swing direction.
    """
    rad = math.radians(open_angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    dx_open = c * closed_dir[0] + s * swing_dir[0]
    dy_open = c * closed_dir[1] + s * swing_dir[1]
    # Orthogonal leaf thickness direction stays flush inside the opening jamb at 90 deg.
    dx_perp = c * (-swing_dir[0]) + s * closed_dir[0]
    dy_perp = c * (-swing_dir[1]) + s * closed_dir[1]

    hx, hy = hinge_pt
    tip = (hx + leaf_width_mm * dx_open, hy + leaf_width_mm * dy_open)
    tip_t = (tip[0] + leaf_thickness_mm * dx_perp, tip[1] + leaf_thickness_mm * dy_perp)
    hinge_t = (hx + leaf_thickness_mm * dx_perp, hy + leaf_thickness_mm * dy_perp)
    leaf_poly = [round_pt(p) for p in ensure_ccw([hinge_pt, tip, tip_t, hinge_t])]

    arc: list[Point2D] = []
    steps = max(8, int(arc_steps))
    for i in range(steps + 1):
        theta = rad * (i / steps)
        ct, st = math.cos(theta), math.sin(theta)
        px = hx + leaf_width_mm * (ct * closed_dir[0] + st * swing_dir[0])
        py = hy + leaf_width_mm * (ct * closed_dir[1] + st * swing_dir[1])
        arc.append(round_pt((px, py)))

    sector = [round_pt(hinge_pt), *arc]
    swing_zone = [round_pt(p) for p in ensure_ccw(sector)]
    return leaf_poly, arc, swing_zone


def sliding_door_geometry(
    jamb_start: Point2D,
    tangent: Point2D,
    inward_normal: Point2D,
    opening_width_mm: float,
    wall_thickness_mm: float,
    leaf_thickness_mm: float,
    panels: int,
    slide_to: str,
    open_fraction: float,
) -> tuple[list[Polygon2D], list[Polygon2D], Polygon2D]:
    """Compute fixed leaf(s), parked sliding leaf(s), and clear walk-through opening.

    Leaves sit centred inside the wall thickness on twin parallel sliding tracks.
    Returns `(fixed_leaf_polys, moving_leaf_polys, clear_pass_rect)`.
    """
    panel_count = max(2, int(panels))
    panel_w = opening_width_mm / panel_count
    overlap = min(30.0, panel_w * 0.05)
    # Place track midlines inside the wall cavity (offset towards -inward_normal from inner face).
    mid_depth = -wall_thickness_mm / 2.0
    fixed_v = mid_depth - leaf_thickness_mm * 0.65
    moving_v = mid_depth + leaf_thickness_mm * 0.65

    def make_panel(u0: float, u1: float, v_centre: float) -> Polygon2D:
        v0 = v_centre - leaf_thickness_mm / 2.0
        v1 = v_centre + leaf_thickness_mm / 2.0
        pts = []
        for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1)):
            pts.append(
                (
                    jamb_start[0] + u * tangent[0] + v * inward_normal[0],
                    jamb_start[1] + u * tangent[1] + v * inward_normal[1],
                )
            )
        return [round_pt(p) for p in ensure_ccw(pts)]

    # Travel slides the active panel(s) towards `slide_to` behind the fixed panel.
    frac = max(0.0, min(1.0, float(open_fraction)))
    if slide_to == "start":
        fixed_u0, fixed_u1 = 0.0, panel_w
        closed_u0 = panel_w - overlap
        open_u0 = 0.0
        cur_u0 = closed_u0 + frac * (open_u0 - closed_u0)
        cur_u1 = cur_u0 + panel_w
        clear_u0 = max(fixed_u1, cur_u1)
        clear_u1 = opening_width_mm
    else:
        fixed_u0, fixed_u1 = opening_width_mm - panel_w, opening_width_mm
        closed_u0 = opening_width_mm - 2.0 * panel_w + overlap
        open_u0 = opening_width_mm - panel_w
        cur_u0 = closed_u0 + frac * (open_u0 - closed_u0)
        cur_u1 = cur_u0 + panel_w
        clear_u0 = 0.0
        clear_u1 = min(fixed_u0, cur_u0)

    fixed_poly = make_panel(fixed_u0, fixed_u1, fixed_v)
    moving_poly = make_panel(cur_u0, cur_u1, moving_v)

    # Clear passage rectangle across wall thickness for documentation / checks.
    clear_pts = []
    for u, v in (
        (clear_u0, -wall_thickness_mm),
        (clear_u1, -wall_thickness_mm),
        (clear_u1, 0.0),
        (clear_u0, 0.0),
    ):
        clear_pts.append(
            (
                jamb_start[0] + u * tangent[0] + v * inward_normal[0],
                jamb_start[1] + u * tangent[1] + v * inward_normal[1],
            )
        )
    clear_poly = [round_pt(p) for p in ensure_ccw(clear_pts)] if clear_u1 - clear_u0 > EPS else []
    return [fixed_poly], [moving_poly], clear_poly


def point_in_polygon(pt: Point2D, poly: Sequence[Point2D]) -> bool:
    """Ray-casting point-in-polygon check (inclusive of boundary within EPS)."""
    x, y = pt
    n = len(poly)
    inside = False
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        # Boundary check
        dx, dy = x2 - x1, y2 - y1
        seg_len2 = dx * dx + dy * dy
        if seg_len2 > EPS:
            t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / seg_len2))
            if math.hypot(x - (x1 + t * dx), y - (y1 + t * dy)) <= 1e-3:
                return True
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-18) + x1):
            inside = not inside
    return inside


def build_walkable_floor_geojson(
    room_polygons: Sequence[Polygon2D],
    throat_polygons: Sequence[Polygon2D],
    wall_polygons: Sequence[Polygon2D],
) -> dict:
    """Construct the continuous walkable floor GeoJSON from rooms + doorway throats - walls.

    Uses Shapely when installed for exact multi-room union and wall subtraction,
    and falls back cleanly to the first room polygon otherwise.
    """
    try:
        from shapely.geometry import Polygon as ShapelyPolygon, mapping
        from shapely.ops import unary_union

        floor_parts = [ShapelyPolygon(p) for p in room_polygons if len(p) >= 3]
        throat_parts = [ShapelyPolygon(p) for p in throat_polygons if len(p) >= 3]
        floor_geom = unary_union(floor_parts + throat_parts)
        if wall_polygons:
            wall_union = unary_union([ShapelyPolygon(p) for p in wall_polygons if len(p) >= 3])
            # Only subtract solid wall parts that aren't part of a doorway throat.
            if throat_parts:
                wall_union = wall_union.difference(unary_union(throat_parts))
            floor_geom = floor_geom.difference(wall_union)
        # Clean tiny numerical artifacts
        floor_geom = floor_geom.buffer(0)
        if floor_geom.is_empty or not floor_geom.is_valid:
            raise ValueError("Computed walkable floor geometry is empty or invalid")
        return mapping(floor_geom)
    except ImportError:
        coords = list(room_polygons[0])
        if coords[0] != coords[-1]:
            coords.append(coords[0])
        return {"type": "Polygon", "coordinates": [[list(p) for p in coords]]}
