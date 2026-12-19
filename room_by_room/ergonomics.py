"""Automated ergonomic and building-code advisory auditor for Room by Room.

Validates and compiles a declarative `house_spec` v1 dictionary via
`room_by_room.parametric.schema.parse_house_spec`, runs ten concrete,
millimetre-grounded geometric checks (using Shapely when available with an
exact pure-Python fallback), computes a deterministic livability score (0 to
100), and renders a publication-grade SVG scorecard in the Room by Room brand
palette.
"""

from __future__ import annotations

import math
from typing import Any, Sequence
from xml.sax.saxutils import escape

from room_by_room import units as units_mod
from room_by_room.parametric import geometry as geom
from room_by_room.parametric.schema import (
    CompiledHouse,
    FurnitureModel,
    OpeningModel,
    RoomModel,
    parse_house_spec,
)

# Room by Room brand palette
PAPER = "#f6f3eb"
PAPER_CARD = "#fbf9f4"
FOREST = "#163c32"
INK = "#1f332c"
MUTED_INK = "#4c5f58"
PASS_GREEN = "#205d48"
AMBER = "#c88a3b"
RUST = "#a6462b"
SAGE = "#8fa396"

ERGONOMICS_CAVEAT = (
    "Advisory ergonomic pre-check based on modelled dimensions; verify site "
    "measurements and local Building Regulations / IRC / ADA requirements with "
    "qualified professionals."
)

# Assets that sit on the floor as rugs or hang overhead/on walls and do not
# represent floor-standing collision volumes.
NON_FLOOR_STANDING_ASSETS: set[str] = {
    "rug",
    "pendant",
    "roller_blind",
    "wall_mirror",
    "framed_artwork",
    "wall_lamp",
    "skylight",
    "kitchen_wall_unit",
    "curtain_pair",
}

TUCKABLE_SEAT_ASSETS: set[str] = {
    "dining_chair",
    "bar_stool",
    "office_chair",
    "bench",
}

TUCK_TARGET_TABLE_ASSETS: set[str] = {
    "dining_table",
    "round_dining_table",
    "desk",
    "kitchen_island",
    "patio_table",
}

KITCHEN_UNIT_ASSETS: set[str] = {
    "kitchen_run",
    "kitchen_base_unit",
    "kitchen_tall_unit",
    "kitchen_sink_unit",
    "range_cooker",
    "cooker",
    "hob",
    "fridge",
    "fridge_freezer",
    "dishwasher",
}

SINK_ASSETS: set[str] = {"kitchen_sink_unit", "kitchen_run"}
COOKER_ASSETS: set[str] = {"range_cooker", "cooker", "hob"}
FRIDGE_ASSETS: set[str] = {"fridge_freezer", "fridge"}
SOFA_ASSETS: set[str] = {"sofa_three_seat", "sofa_two_seat", "corner_sofa"}
BED_ASSETS: set[str] = {"double_bed", "single_bed", "bunk_bed"}
BATHROOM_FIXTURE_ASSETS: set[str] = {
    "toilet",
    "bathtub",
    "walk_in_shower",
    "vanity_unit",
}

CHECK_WEIGHTS: dict[str, float] = {
    "furniture_overlaps": 16.0,
    "door_clear_width": 12.0,
    "door_swing_clearance": 14.0,
    "kitchen_work_triangle": 8.0,
    "kitchen_aisle_clearance": 10.0,
    "dining_chair_pullback": 10.0,
    "living_coffee_table_reach": 8.0,
    "bedroom_bed_access": 10.0,
    "bathroom_clearances": 12.0,
    "glazing_ratio_and_overheating": 8.0,
}


def _shapely_available() -> bool:
    try:
        import shapely.geometry  # noqa: F401
        return True
    except ImportError:
        return False


def _is_floor_standing(item: FurnitureModel) -> bool:
    """Return True if a furniture item occupies floor-standing collision volume."""
    if not item.route_obstacle:
        return False
    if item.asset in NON_FLOOR_STANDING_ASSETS:
        return False
    if item.elevation_mm >= 1200.0:
        return False
    return True


def _is_sofa(item: FurnitureModel) -> bool:
    return item.asset in SOFA_ASSETS or item.asset.startswith("sofa_")


# ---------------------------------------------------------------------------
# Pure-Python 2D computational geometry primitives (plus optional Shapely)
# ---------------------------------------------------------------------------


def _bbox_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    margin: float = 0.0,
) -> bool:
    return not (
        a[2] + margin < b[0]
        or b[2] + margin < a[0]
        or a[3] + margin < b[1]
        or b[3] + margin < a[1]
    )


def _point_to_segment_dist(
    pt: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> float:
    px, py = pt
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    seg_len2 = dx * dx + dy * dy
    if seg_len2 <= geom.EPS:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _point_to_polygon_boundary_dist(
    pt: tuple[float, float],
    poly: Sequence[tuple[float, float]],
) -> float:
    n = len(poly)
    if n < 2:
        return float("inf")
    best = float("inf")
    for i in range(n):
        d = _point_to_segment_dist(pt, poly[i], poly[(i + 1) % n])
        if d < best:
            best = d
    return best


def _orient(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(
    a: tuple[float, float],
    b: tuple[float, float],
    p: tuple[float, float],
) -> bool:
    return (
        min(a[0], b[0]) - geom.EPS <= p[0] <= max(a[0], b[0]) + geom.EPS
        and min(a[1], b[1]) - geom.EPS <= p[1] <= max(a[1], b[1]) + geom.EPS
    )


def _segments_intersect(
    a1: tuple[float, float],
    a2: tuple[float, float],
    b1: tuple[float, float],
    b2: tuple[float, float],
) -> bool:
    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)
    if (o1 > geom.EPS and o2 < -geom.EPS or o1 < -geom.EPS and o2 > geom.EPS) and (
        o3 > geom.EPS and o4 < -geom.EPS or o3 < -geom.EPS and o4 > geom.EPS
    ):
        return True
    if abs(o1) <= geom.EPS and _on_segment(a1, a2, b1):
        return True
    if abs(o2) <= geom.EPS and _on_segment(a1, a2, b2):
        return True
    if abs(o3) <= geom.EPS and _on_segment(b1, b2, a1):
        return True
    if abs(o4) <= geom.EPS and _on_segment(b1, b2, a2):
        return True
    return False


def _convex_clip_area_pure(
    subject: Sequence[tuple[float, float]],
    clip: Sequence[tuple[float, float]],
) -> float:
    """Exact intersection area of two CCW convex polygons via Sutherland-Hodgman."""
    output = list(geom.ensure_ccw(subject))
    clip_pts = geom.ensure_ccw(clip)
    if len(output) < 3 or len(clip_pts) < 3:
        return 0.0

    def inside(pt: tuple[float, float], cp1: tuple[float, float], cp2: tuple[float, float]) -> bool:
        return _orient(cp1, cp2, pt) >= -geom.EPS

    def intersection(
        s: tuple[float, float],
        e: tuple[float, float],
        cp1: tuple[float, float],
        cp2: tuple[float, float],
    ) -> tuple[float, float]:
        dcx, dcy = cp1[0] - cp2[0], cp1[1] - cp2[1]
        dpx, dpy = s[0] - e[0], s[1] - e[1]
        n1 = cp1[0] * cp2[1] - cp1[1] * cp2[0]
        n2 = s[0] * e[1] - s[1] * e[0]
        denom = dcx * dpy - dcy * dpx
        if abs(denom) <= 1e-12:
            return e
        return ((n1 * dpx - n2 * dcx) / denom, (n1 * dpy - n2 * dcy) / denom)

    n_clip = len(clip_pts)
    for i in range(n_clip):
        cp1 = clip_pts[i]
        cp2 = clip_pts[(i + 1) % n_clip]
        input_list = output
        output = []
        if not input_list:
            return 0.0
        s = input_list[-1]
        for e in input_list:
            if inside(e, cp1, cp2):
                if not inside(s, cp1, cp2):
                    output.append(intersection(s, e, cp1, cp2))
                output.append(e)
            elif inside(s, cp1, cp2):
                output.append(intersection(s, e, cp1, cp2))
            s = e
    if len(output) < 3:
        return 0.0
    return abs(geom.signed_area(output))


def _polygon_intersection_area(
    poly_a: Sequence[tuple[float, float]],
    poly_b: Sequence[tuple[float, float]],
    *,
    use_shapely: bool = True,
) -> float:
    """Return 2D intersection area in mm^2 between two polygons."""
    if len(poly_a) < 3 or len(poly_b) < 3:
        return 0.0
    if not _bbox_overlap(geom.polygon_bounds(poly_a), geom.polygon_bounds(poly_b), margin=1.0):
        return 0.0
    if use_shapely:
        try:
            from shapely.geometry import Polygon as ShapelyPolygon

            pa = ShapelyPolygon(poly_a).buffer(0)
            pb = ShapelyPolygon(poly_b).buffer(0)
            if pa.is_empty or pb.is_empty:
                return 0.0
            return float(pa.intersection(pb).area)
        except ImportError:
            pass
    return _convex_clip_area_pure(poly_a, poly_b)


def _polygon_min_distance(
    poly_a: Sequence[tuple[float, float]],
    poly_b: Sequence[tuple[float, float]],
    *,
    use_shapely: bool = True,
) -> float:
    """Return exact minimum Euclidean distance (mm) between two polygons (0.0 if overlapping)."""
    if len(poly_a) < 3 or len(poly_b) < 3:
        return float("inf")
    if use_shapely:
        try:
            from shapely.geometry import Polygon as ShapelyPolygon

            pa = ShapelyPolygon(poly_a).buffer(0)
            pb = ShapelyPolygon(poly_b).buffer(0)
            return float(pa.distance(pb))
        except ImportError:
            pass

    # Pure-Python exact polygon-to-polygon minimum distance
    na, nb = len(poly_a), len(poly_b)
    for i in range(na):
        for j in range(nb):
            if _segments_intersect(poly_a[i], poly_a[(i + 1) % na], poly_b[j], poly_b[(j + 1) % nb]):
                return 0.0
    if geom.point_in_polygon(poly_a[0], poly_b) or geom.point_in_polygon(poly_b[0], poly_a):
        return 0.0

    best = float("inf")
    for pt in poly_a:
        d = _point_to_polygon_boundary_dist(pt, poly_b)
        if d < best:
            best = d
    for pt in poly_b:
        d = _point_to_polygon_boundary_dist(pt, poly_a)
        if d < best:
            best = d
    return best


def _world_to_local(
    centre: tuple[float, float],
    yaw_deg: float,
    pt: tuple[float, float],
) -> tuple[float, float]:
    """Inverse of `geom.local_to_world`: map world mm to furniture-local (lx, ly)."""
    dx = pt[0] - centre[0]
    dy = pt[1] - centre[1]
    return geom.rotate_vec(dx, dy, -yaw_deg)


def _clip_segment_x(
    p0: tuple[float, float],
    p1: tuple[float, float],
    x_min: float,
    x_max: float,
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """Clip a 2D segment to the vertical band x in [x_min, x_max]."""
    x0, y0 = p0
    x1, y1 = p1
    if max(x0, x1) < x_min - geom.EPS or min(x0, x1) > x_max + geom.EPS:
        return None
    dx = x1 - x0
    dy = y1 - y0
    if abs(dx) <= 1e-12:
        if x_min - geom.EPS <= x0 <= x_max + geom.EPS:
            return (p0, p1)
        return None

    t0, t1 = 0.0, 1.0
    for edge_val, is_min in ((x_min, True), (x_max, False)):
        t = (edge_val - x0) / dx
        if is_min:
            if dx > 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
        else:
            if dx > 0:
                t1 = min(t1, t)
            else:
                t0 = max(t0, t)
    if t0 > t1 + 1e-12:
        return None
    t0 = max(0.0, min(1.0, t0))
    t1 = max(0.0, min(1.0, t1))
    return ((x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy))


def _strip_clearance_from_face(
    origin: tuple[float, float],
    axis_u: tuple[float, float],
    axis_v: tuple[float, float],
    u_min: float,
    u_max: float,
    obstacles: Sequence[tuple[str, Sequence[tuple[float, float]]]],
) -> tuple[float | None, str | None]:
    """Exact minimum clearance along `+axis_v` from the face strip `u in [u_min, u_max], v = 0`.

    `axis_u` is a unit vector along the face; `axis_v` is the outward unit
    normal into the tested clearance zone. Returns `(distance_mm, blocker_label)`.
    """
    ox, oy = origin
    ux, uy = axis_u
    vx, vy = axis_v

    best_dist: float | None = None
    best_blocker: str | None = None

    for label, poly in obstacles:
        if len(poly) < 3:
            continue
        local_poly = [
            ((px - ox) * ux + (py - oy) * uy, (px - ox) * vx + (py - oy) * vy)
            for px, py in poly
        ]
        # Quick reject if entirely behind the face or outside the U strip
        us = [p[0] for p in local_poly]
        vs = [p[1] for p in local_poly]
        if max(vs) < -1.0 or max(us) < u_min - geom.EPS or min(us) > u_max + geom.EPS:
            continue

        # Check if obstacle already straddles the face v = 0 inside [u_min, u_max]
        for frac in (0.05, 0.25, 0.5, 0.75, 0.95):
            sample_u = u_min + frac * (u_max - u_min)
            if geom.point_in_polygon((sample_u, 1.0), local_poly):
                return (0.0, label)

        n = len(local_poly)
        cand: float | None = None
        for i in range(n):
            clipped = _clip_segment_x(local_poly[i], local_poly[(i + 1) % n], u_min, u_max)
            if clipped is None:
                continue
            (_, va), (_, vb) = clipped
            if va < -1.0 and vb < -1.0:
                continue
            if (va <= 1.0 <= vb) or (vb <= 1.0 <= va):
                dist_edge = 0.0
            else:
                dist_edge = max(0.0, min(va, vb))
            if cand is None or dist_edge < cand:
                cand = dist_edge

        if cand is not None and (best_dist is None or cand < best_dist):
            best_dist = cand
            best_blocker = label

    return (round(best_dist, 1) if best_dist is not None else None, best_blocker)


def _item_face_frame(
    item: FurnitureModel,
    face: str,
    *,
    inset_mm: float = 20.0,
    span_slice: tuple[float, float] | None = None,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float], float, float]:
    """Return `(origin, axis_u, axis_v, u_min, u_max)` for a face of `item`.

    `face` is one of `"front"` (+Y), `"back"` (-Y), `"right"` (+X), `"left"` (-X).
    `span_slice`, when given as `(lo_frac, hi_frac)` in `[0, 1]`, restricts the
    face strip along `axis_u` (e.g. excluding the headboard zone of a bed).
    """
    w, d, _ = item.size_mm
    right_vec = geom.rotate_vec(1.0, 0.0, item.yaw_deg)
    front_vec = geom.rotate_vec(0.0, 1.0, item.yaw_deg)

    if face == "front":
        origin = geom.local_to_world(item.centre_mm, item.yaw_deg, 0.0, d / 2.0)
        axis_u = right_vec
        axis_v = front_vec
        span = w
    elif face == "back":
        origin = geom.local_to_world(item.centre_mm, item.yaw_deg, 0.0, -d / 2.0)
        axis_u = right_vec
        axis_v = (-front_vec[0], -front_vec[1])
        span = w
    elif face == "right":
        origin = geom.local_to_world(item.centre_mm, item.yaw_deg, w / 2.0, 0.0)
        axis_u = front_vec
        axis_v = right_vec
        span = d
    elif face == "left":
        origin = geom.local_to_world(item.centre_mm, item.yaw_deg, -w / 2.0, 0.0)
        axis_u = front_vec
        axis_v = (-right_vec[0], -right_vec[1])
        span = d
    else:
        raise ValueError(f"Unknown face {face!r}")

    eff_inset = min(inset_mm, span * 0.15)
    if span_slice is not None:
        lo_f, hi_f = span_slice
        u_min = -span / 2.0 + lo_f * span
        u_max = -span / 2.0 + hi_f * span
    else:
        u_min = -span / 2.0 + eff_inset
        u_max = span / 2.0 - eff_inset
    return (origin, axis_u, axis_v, u_min, u_max)


def _max_inscribed_turning_circle(
    room_poly: Sequence[tuple[float, float]],
    obstacle_polys: Sequence[Sequence[tuple[float, float]]],
    *,
    use_shapely: bool = True,
) -> tuple[float, tuple[float, float] | None, str]:
    """Find the largest unobstructed turning circle diameter (mm) inside `room_poly`.

    Uses exact Shapely negative-buffer binary search when available, and falls
    back to a multi-resolution pure-Python distance-field grid search otherwise.
    Returns `(diameter_mm, centre_mm, engine_used)`.
    """
    x0, y0, x1, y1 = geom.polygon_bounds(room_poly)
    max_possible_r = 0.5 * min(x1 - x0, y1 - y0)
    if max_possible_r <= 1.0:
        return (0.0, None, "pure_python")

    if use_shapely:
        try:
            from shapely.geometry import Polygon as ShapelyPolygon
            from shapely.ops import unary_union

            floor = ShapelyPolygon(room_poly).buffer(0)
            if obstacle_polys:
                obs = [ShapelyPolygon(p).buffer(0) for p in obstacle_polys if len(p) >= 3]
                if obs:
                    floor = floor.difference(unary_union(obs)).buffer(0)
            if floor.is_empty:
                return (0.0, None, "shapely")

            lo, hi = 0.0, max_possible_r
            best_pt: tuple[float, float] | None = None
            for _ in range(18):
                mid = 0.5 * (lo + hi)
                eroded = floor.buffer(-mid)
                if not eroded.is_empty:
                    lo = mid
                    rp = eroded.representative_point()
                    best_pt = (round(float(rp.x), 1), round(float(rp.y), 1))
                else:
                    hi = mid
            return (round(lo * 2.0, 1), best_pt, "shapely")
        except ImportError:
            pass

    # Pure-Python multi-resolution grid-sampling fallback
    obs_bounds = [geom.polygon_bounds(p) for p in obstacle_polys if len(p) >= 3]
    valid_obs = [p for p in obstacle_polys if len(p) >= 3]

    def clearance_at(px: float, py: float) -> float:
        if not geom.point_in_polygon((px, py), room_poly):
            return -1.0
        for poly, bb in zip(valid_obs, obs_bounds):
            if bb[0] <= px <= bb[2] and bb[1] <= py <= bb[3]:
                if geom.point_in_polygon((px, py), poly):
                    return -1.0
        best = _point_to_polygon_boundary_dist((px, py), room_poly)
        for poly, bb in zip(valid_obs, obs_bounds):
            # Lower bound via bounding box distance for speed
            dx = max(bb[0] - px, 0.0, px - bb[2])
            dy = max(bb[1] - py, 0.0, py - bb[3])
            if math.hypot(dx, dy) >= best:
                continue
            d = _point_to_polygon_boundary_dist((px, py), poly)
            if d < best:
                best = d
        return best

    # Coarse grid (100 mm step)
    step = 100.0
    candidates: list[tuple[float, float, float]] = []
    nx = max(2, int(math.ceil((x1 - x0) / step)))
    ny = max(2, int(math.ceil((y1 - y0) / step)))
    for ix in range(1, nx):
        px = x0 + ix * ((x1 - x0) / nx)
        for iy in range(1, ny):
            py = y0 + iy * ((y1 - y0) / ny)
            r = clearance_at(px, py)
            if r > 0.0:
                candidates.append((r, px, py))

    if not candidates:
        return (0.0, None, "pure_python")

    candidates.sort(key=lambda item: item[0], reverse=True)
    best_r, best_x, best_y = candidates[0]

    # Refine around top 6 coarse peaks (25 mm then 6 mm)
    for refine_radius, refine_step in ((90.0, 22.5), (24.0, 6.0)):
        seeds = candidates[:6] if refine_radius > 50.0 else [(best_r, best_x, best_y)]
        next_cands: list[tuple[float, float, float]] = []
        for _, sx, sy in seeds:
            steps_n = int(round(refine_radius / refine_step))
            for ix in range(-steps_n, steps_n + 1):
                px = sx + ix * refine_step
                if not (x0 < px < x1):
                    continue
                for iy in range(-steps_n, steps_n + 1):
                    py = sy + iy * refine_step
                    if not (y0 < py < y1):
                        continue
                    r = clearance_at(px, py)
                    if r > best_r:
                        best_r, best_x, best_y = r, px, py
                    if r > 0.0:
                        next_cands.append((r, px, py))
        if next_cands:
            next_cands.sort(key=lambda item: item[0], reverse=True)
            candidates = next_cands

    return (round(best_r * 2.0, 1), (round(best_x, 1), round(best_y, 1)), "pure_python")


# ---------------------------------------------------------------------------
# Individual ergonomic & building-code checks
# ---------------------------------------------------------------------------


def _is_normal_chair_table_tuck(
    a: FurnitureModel,
    b: FurnitureModel,
    overlap_area_mm2: float,
) -> bool:
    """Allow realistic under-table seating tuck (up to 220 mm under a tabletop)."""
    if a.asset in TUCKABLE_SEAT_ASSETS and b.asset in TUCK_TARGET_TABLE_ASSETS:
        seat, table = a, b
    elif b.asset in TUCKABLE_SEAT_ASSETS and a.asset in TUCK_TARGET_TABLE_ASSETS:
        seat, table = b, a
    else:
        return False
    # Seat cushion must plausibly slide beneath the table underside
    if table.size_mm[2] < 650.0:
        return False
    seat_area = seat.size_mm[0] * seat.size_mm[1]
    max_tuck_area = 220.0 * max(seat.size_mm[0], seat.size_mm[1])
    return overlap_area_mm2 <= min(max_tuck_area, 0.45 * seat_area)


def _check_furniture_overlaps(
    house: CompiledHouse,
    *,
    use_shapely: bool,
) -> dict[str, Any]:
    floor_items = [f for f in house.furniture if _is_floor_standing(f)]
    if len(floor_items) < 2:
        return {
            "id": "furniture_overlaps",
            "title": "Floor-standing furniture collisions",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": "0 collisions between floor-standing items",
            "finding": "Fewer than two floor-standing furniture items are modelled.",
            "recommendation": "No action required.",
            "details": {"floor_item_count": len(floor_items), "collisions": []},
            "_pass_fraction": 1.0,
        }

    collisions: list[dict[str, Any]] = []
    tucked_pairs: list[dict[str, Any]] = []
    for i in range(len(floor_items)):
        a = floor_items[i]
        for j in range(i + 1, len(floor_items)):
            b = floor_items[j]
            if a.room_id != b.room_id:
                continue
            area = _polygon_intersection_area(a.footprint_mm, b.footprint_mm, use_shapely=use_shapely)
            if area <= 100.0:
                continue
            if _is_normal_chair_table_tuck(a, b, area):
                tucked_pairs.append(
                    {
                        "items": [a.id, b.id],
                        "names": [a.name, b.name],
                        "overlap_area_cm2": round(area / 100.0, 1),
                    }
                )
                continue
            min_edge = max(1.0, min(a.size_mm[0], a.size_mm[1], b.size_mm[0], b.size_mm[1]))
            est_depth_mm = round(area / min_edge, 1)
            collisions.append(
                {
                    "room_id": a.room_id,
                    "items": [a.id, b.id],
                    "names": [a.name, b.name],
                    "overlap_area_mm2": round(area, 1),
                    "overlap_area_cm2": round(area / 100.0, 1),
                    "approx_overlap_mm": est_depth_mm,
                }
            )

    if collisions:
        worst = max(collisions, key=lambda c: c["overlap_area_mm2"])
        pair_text = "; ".join(f"{c['names'][0]} vs {c['names'][1]} ({c['overlap_area_cm2']:.1f} cm2)" for c in collisions[:3])
        return {
            "id": "furniture_overlaps",
            "title": "Floor-standing furniture collisions",
            "status": "fail",
            "measured_mm": worst["approx_overlap_mm"],
            "measured_value": f"{len(collisions)} collision(s)",
            "measured_formatted": f"{len(collisions)} collision(s), max {worst['overlap_area_cm2']:.1f} cm2",
            "target": "0 collisions between floor-standing items",
            "finding": f"Detected {len(collisions)} floor-standing footprint overlap(s): {pair_text}.",
            "recommendation": "Reposition or resize the clashing furniture items so 2D footprints do not intersect.",
            "details": {
                "floor_item_count": len(floor_items),
                "collisions": collisions,
                "tucked_seating_pairs": tucked_pairs,
            },
            "_pass_fraction": 0.0,
        }

    tuck_note = (
        f" ({len(tucked_pairs)} normal seated under-table tuck(s) permitted)"
        if tucked_pairs
        else ""
    )
    return {
        "id": "furniture_overlaps",
        "title": "Floor-standing furniture collisions",
        "status": "pass",
        "measured_mm": 0.0,
        "measured_value": "0 collisions",
        "measured_formatted": "0 collisions",
        "target": "0 collisions between floor-standing items",
        "finding": f"All {len(floor_items)} floor-standing items have clean non-overlapping 2D footprints{tuck_note}.",
        "recommendation": "No layout clash to resolve.",
        "details": {
            "floor_item_count": len(floor_items),
            "collisions": [],
            "tucked_seating_pairs": tucked_pairs,
        },
        "_pass_fraction": 1.0,
    }


def _effective_door_clear_width_mm(op: OpeningModel) -> float:
    """Compute effective walk-through clear width for a door opening in millimetres."""
    if op.door_type == "sliding":
        panels = max(2, int(op.panels))
        panel_w = op.width_mm / panels
        overlap = min(30.0, panel_w * 0.05)
        frac = max(0.0, min(1.0, op.open_fraction))
        # Match room_by_room.parametric.geometry.sliding_door_geometry
        return round(max(0.0, overlap + frac * (panel_w - overlap)), 1)
    return round(float(op.width_mm), 1)


def _check_door_clear_width(house: CompiledHouse) -> dict[str, Any]:
    doors = [op for op in house.openings if op.kind == "door"]
    if not doors:
        return {
            "id": "door_clear_width",
            "title": "Door clear opening width",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": ">= 762 mm habitable / >= 850 mm accessible",
            "finding": "No door openings are modelled in this specification.",
            "recommendation": "Add door openings to audit clear doorway widths.",
            "details": {"doors": [], "meets_accessible_width": False},
            "_pass_fraction": 1.0,
        }

    records: list[dict[str, Any]] = []
    for op in doors:
        clear_mm = _effective_door_clear_width_mm(op)
        records.append(
            {
                "id": op.id,
                "name": op.name,
                "room_id": op.room_id,
                "door_type": op.door_type,
                "nominal_width_mm": round(op.width_mm, 1),
                "clear_width_mm": clear_mm,
                "meets_habitable": clear_mm >= 762.0,
                "meets_accessible": clear_mm >= 850.0,
            }
        )

    narrowest = min(records, key=lambda r: r["clear_width_mm"])
    min_mm = narrowest["clear_width_mm"]
    below_habitable = [r for r in records if not r["meets_habitable"]]
    below_accessible = [r for r in records if not r["meets_accessible"]]
    meets_acc = len(below_accessible) == 0
    formatted_min = units_mod.format_length(min_mm, house.units, compact=True)

    if below_habitable:
        names = ", ".join(f"{r['name']} ({r['clear_width_mm']:.0f} mm)" for r in below_habitable)
        pass_frac = (len(records) - len(below_habitable)) / len(records)
        return {
            "id": "door_clear_width",
            "title": "Door clear opening width",
            "status": "fail",
            "measured_mm": min_mm,
            "measured_value": f"{min_mm:.0f} mm",
            "measured_formatted": formatted_min,
            "target": ">= 762 mm habitable / >= 850 mm accessible",
            "finding": f"Door(s) narrower than the 762 mm habitable minimum: {names}.",
            "recommendation": "Widen affected door opening(s) to at least 762 mm (or 850+ mm for Part M / ADA step-free accessibility).",
            "details": {"doors": records, "meets_accessible_width": False},
            "_pass_fraction": pass_frac,
        }

    if not meets_acc:
        names = ", ".join(f"{r['name']} ({r['clear_width_mm']:,.0f} mm)" for r in below_accessible)
        verb = "sits" if len(below_accessible) == 1 else "sit"
        door_phrase = "The modelled door meets" if len(records) == 1 else f"All {len(records)} doors meet"
        return {
            "id": "door_clear_width",
            "title": "Door clear opening width",
            "status": "advisory",
            "measured_mm": min_mm,
            "measured_value": f"{min_mm:,.0f} mm",
            "measured_formatted": formatted_min,
            "target": ">= 762 mm habitable / >= 850 mm accessible",
            "finding": (
                f"{door_phrase} the 762 mm habitable minimum (narrowest {narrowest['name']} "
                f"at {min_mm:,.0f} mm), but {names} {verb} below the 850 mm Part M / ADA accessible target."
            ),
            "recommendation": "Consider widening primary doors to 850-920 mm if step-free or wheelchair accessibility is required.",
            "details": {"doors": records, "meets_accessible_width": False},
            "_pass_fraction": 1.0,
        }

    door_phrase_pass = "The modelled door exceeds" if len(records) == 1 else f"All {len(records)} doors exceed"
    return {
        "id": "door_clear_width",
        "title": "Door clear opening width",
        "status": "pass",
        "measured_mm": min_mm,
        "measured_value": f"{min_mm:,.0f} mm",
        "measured_formatted": formatted_min,
        "target": ">= 762 mm habitable / >= 850 mm accessible",
        "finding": (
            f"{door_phrase_pass} the 850 mm Part M / ADA accessible clear-width benchmark "
            f"(narrowest {narrowest['name']} at {min_mm:,.0f} mm)."
        ),
        "recommendation": "Verify frame rebates, door stops and hardware projections on site to retain clear width.",
        "details": {"doors": records, "meets_accessible_width": True},
        "_pass_fraction": 1.0,
    }


def _check_door_swing_clearance(
    house: CompiledHouse,
    *,
    use_shapely: bool,
) -> dict[str, Any]:
    hinged_doors = [
        op
        for op in house.openings
        if op.kind == "door" and op.door_type in {"hinged", "double_hinged"}
    ]
    if not hinged_doors:
        return {
            "id": "door_swing_clearance",
            "title": "Hinged door swing clearance",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": "0 sweep intersections with floor-standing furniture",
            "finding": "No hinged doors are modelled in this specification.",
            "recommendation": "No action required.",
            "details": {"hinged_doors": [], "blocked_swings": []},
            "_pass_fraction": 1.0,
        }

    floor_items = [f for f in house.furniture if _is_floor_standing(f)]
    blocked: list[dict[str, Any]] = []
    door_reports: list[dict[str, Any]] = []
    min_gap_mm: float | None = None

    for op in hinged_doors:
        zones = list(op.swing_zone_polygons_mm)
        if not zones:
            # Synthesise nominal 90 deg sweep if door was modelled closed with 0 deg open angle
            swing_dir = op.inward_normal if op.swing == "inward" else (-op.inward_normal[0], -op.inward_normal[1])
            wt = op.wall_thickness_mm
            far_start = (op.jamb_start_mm[0] - op.inward_normal[0] * wt, op.jamb_start_mm[1] - op.inward_normal[1] * wt)
            far_end = (op.jamb_end_mm[0] - op.inward_normal[0] * wt, op.jamb_end_mm[1] - op.inward_normal[1] * wt)
            face_start = op.jamb_start_mm if op.swing == "inward" else far_start
            face_end = op.jamb_end_mm if op.swing == "inward" else far_end
            if op.door_type == "hinged":
                h_pt = face_start if op.hinge == "start" else face_end
                c_dir = op.tangent if op.hinge == "start" else (-op.tangent[0], -op.tangent[1])
                _, _, zone = geom.hinged_leaf_geometry(h_pt, c_dir, swing_dir, op.width_mm, op.leaf_thickness_mm, 90.0)
                zones = [zone]
            else:
                half_w = op.width_mm / 2.0
                for h_pt, c_dir in ((face_start, op.tangent), (face_end, (-op.tangent[0], -op.tangent[1]))):
                    _, _, zone = geom.hinged_leaf_geometry(h_pt, c_dir, swing_dir, half_w, op.leaf_thickness_mm, 90.0)
                    zones.append(zone)

        door_hits: list[dict[str, Any]] = []
        door_min_dist: float | None = None
        for zone in zones:
            for item in floor_items:
                area = _polygon_intersection_area(zone, item.footprint_mm, use_shapely=use_shapely)
                if area > 100.0:
                    door_hits.append(
                        {
                            "door_id": op.id,
                            "door_name": op.name,
                            "item_id": item.id,
                            "item_name": item.name,
                            "overlap_area_cm2": round(area / 100.0, 1),
                        }
                    )
                    door_min_dist = 0.0
                elif op.swing == "inward" and item.room_id == op.room_id:
                    d = _polygon_min_distance(zone, item.footprint_mm, use_shapely=use_shapely)
                    if door_min_dist is None or d < door_min_dist:
                        door_min_dist = round(d, 1)

        blocked.extend(door_hits)
        if door_min_dist is not None and (min_gap_mm is None or door_min_dist < min_gap_mm):
            min_gap_mm = door_min_dist
        door_reports.append(
            {
                "id": op.id,
                "name": op.name,
                "swing": op.swing,
                "blocked": bool(door_hits),
                "nearest_clearance_mm": door_min_dist,
            }
        )

    if blocked:
        hit_summary = "; ".join(
            f"{h['door_name']} strikes {h['item_name']} ({h['overlap_area_cm2']:.1f} cm2)"
            for h in blocked[:3]
        )
        clear_doors = sum(1 for d in door_reports if not d["blocked"])
        return {
            "id": "door_swing_clearance",
            "title": "Hinged door swing clearance",
            "status": "fail",
            "measured_mm": 0.0,
            "measured_value": f"{len(blocked)} clash(es)",
            "measured_formatted": f"0 mm ({len(blocked)} sweep clash)",
            "target": "0 sweep intersections with floor-standing furniture",
            "finding": f"Hinged door sweep collides with floor-standing furniture: {hit_summary}.",
            "recommendation": "Move obstructing furniture clear of the full 90 deg door sweep, reverse the hinge/swing, or switch to a sliding/pocket leaf.",
            "details": {"hinged_doors": door_reports, "blocked_swings": blocked},
            "_pass_fraction": clear_doors / len(door_reports),
        }

    measured_val = min_gap_mm if min_gap_mm is not None else 900.0
    measured_fmt = (
        f"Clear ({units_mod.format_length(min_gap_mm, house.units, compact=True)} margin)"
        if min_gap_mm is not None
        else "Clear (outward swings)"
    )
    return {
        "id": "door_swing_clearance",
        "title": "Hinged door swing clearance",
        "status": "pass",
        "measured_mm": min_gap_mm,
        "measured_value": f"{min_gap_mm:.0f} mm margin" if min_gap_mm is not None else "clear",
        "measured_formatted": measured_fmt,
        "target": "0 sweep intersections with floor-standing furniture",
        "finding": (
            f"All {len(hinged_doors)} hinged door sweep(s) clear floor-standing furniture"
            + (f" with at least {min_gap_mm:.0f} mm to spare." if min_gap_mm is not None else ".")
        ),
        "recommendation": "Confirm doorstop positions and handle projection so opened leaves do not clip adjoining finishes.",
        "details": {"hinged_doors": door_reports, "blocked_swings": []},
        "_pass_fraction": 1.0,
    }


def _check_kitchen_work_triangle(house: CompiledHouse) -> dict[str, Any]:
    sinks = [f for f in house.furniture if f.asset in SINK_ASSETS]
    cookers = [f for f in house.furniture if f.asset in COOKER_ASSETS]
    fridges = [f for f in house.furniture if f.asset in FRIDGE_ASSETS]

    if not (sinks and cookers and fridges):
        return {
            "id": "kitchen_work_triangle",
            "title": "Kitchen work triangle",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": "Perimeter 3,600-7,900 mm; each leg 1,200-2,700 mm",
            "finding": "Separate sink, cooker and fridge stations are not all individually modelled.",
            "recommendation": "Model distinct sink, cooker and fridge items to evaluate the kitchen work triangle.",
            "details": {
                "has_sink": bool(sinks),
                "has_cooker": bool(cookers),
                "has_fridge": bool(fridges),
            },
            "_pass_fraction": 1.0,
        }

    # Prefer a triple sharing the same room; fall back to closest combination.
    best_triple: tuple[FurnitureModel, FurnitureModel, FurnitureModel] | None = None
    best_key: tuple[int, float] | None = None
    for s in sinks:
        for c in cookers:
            if c.id == s.id:
                continue
            for r in fridges:
                if r.id in {s.id, c.id}:
                    continue
                distinct_rooms = len({s.room_id, c.room_id, r.room_id})
                d1 = math.hypot(s.front_midpoint_mm[0] - c.front_midpoint_mm[0], s.front_midpoint_mm[1] - c.front_midpoint_mm[1])
                d2 = math.hypot(c.front_midpoint_mm[0] - r.front_midpoint_mm[0], c.front_midpoint_mm[1] - r.front_midpoint_mm[1])
                d3 = math.hypot(r.front_midpoint_mm[0] - s.front_midpoint_mm[0], r.front_midpoint_mm[1] - s.front_midpoint_mm[1])
                perim = d1 + d2 + d3
                key = (distinct_rooms, perim)
                if best_key is None or key < best_key:
                    best_key = key
                    best_triple = (s, c, r)

    if best_triple is None:
        return {
            "id": "kitchen_work_triangle",
            "title": "Kitchen work triangle",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": "Perimeter 3,600-7,900 mm; each leg 1,200-2,700 mm",
            "finding": "Insufficient distinct kitchen work stations modelled.",
            "recommendation": "No action required.",
            "details": {},
            "_pass_fraction": 1.0,
        }

    sink, cooker, fridge = best_triple
    leg_sc = round(math.hypot(sink.front_midpoint_mm[0] - cooker.front_midpoint_mm[0], sink.front_midpoint_mm[1] - cooker.front_midpoint_mm[1]), 1)
    leg_cf = round(math.hypot(cooker.front_midpoint_mm[0] - fridge.front_midpoint_mm[0], cooker.front_midpoint_mm[1] - fridge.front_midpoint_mm[1]), 1)
    leg_fs = round(math.hypot(fridge.front_midpoint_mm[0] - sink.front_midpoint_mm[0], fridge.front_midpoint_mm[1] - sink.front_midpoint_mm[1]), 1)
    perim = round(leg_sc + leg_cf + leg_fs, 1)
    legs = {
        "sink_to_cooker_mm": leg_sc,
        "cooker_to_fridge_mm": leg_cf,
        "fridge_to_sink_mm": leg_fs,
    }
    legs_ok = all(1200.0 <= v <= 2700.0 for v in legs.values())
    perim_ok = 3600.0 <= perim <= 7900.0
    perim_severe = perim < 2800.0 or perim > 9500.0 or any(v < 550.0 or v > 3600.0 for v in legs.values())
    fmt_perim = units_mod.format_length(perim, house.units)

    details = {
        "sink": sink.name,
        "cooker": cooker.name,
        "fridge": fridge.name,
        "perimeter_mm": perim,
        "legs_mm": legs,
    }

    if perim_ok and legs_ok:
        return {
            "id": "kitchen_work_triangle",
            "title": "Kitchen work triangle",
            "status": "pass",
            "measured_mm": perim,
            "measured_value": f"{perim:.0f} mm",
            "measured_formatted": fmt_perim,
            "target": "Perimeter 3,600-7,900 mm; each leg 1,200-2,700 mm",
            "finding": (
                f"Work triangle perimeter is {perim:,.0f} mm "
                f"(sink-cooker {leg_sc:.0f} mm, cooker-fridge {leg_cf:.0f} mm, fridge-sink {leg_fs:.0f} mm), "
                "all within NKBA ergonomic bounds."
            ),
            "recommendation": "Keep the central work triangle unobstructed by through-traffic.",
            "details": details,
            "_pass_fraction": 1.0,
        }

    out_legs = [
        f"{k.replace('_mm', '').replace('_', ' ')} ({v:.0f} mm)"
        for k, v in legs.items()
        if not (1200.0 <= v <= 2700.0)
    ]
    if perim_severe:
        return {
            "id": "kitchen_work_triangle",
            "title": "Kitchen work triangle",
            "status": "fail",
            "measured_mm": perim,
            "measured_value": f"{perim:.0f} mm",
            "measured_formatted": fmt_perim,
            "target": "Perimeter 3,600-7,900 mm; each leg 1,200-2,700 mm",
            "finding": (
                f"Work triangle perimeter ({perim:,.0f} mm) or leg spacing falls well outside ergonomic bounds: "
                + (", ".join(out_legs) if out_legs else "perimeter out of range")
                + "."
            ),
            "recommendation": "Rebalance sink, cooker and fridge spacing so each leg sits between 1,200 mm and 2,700 mm with prep landing beside each appliance.",
            "details": details,
            "_pass_fraction": 0.0,
        }

    return {
        "id": "kitchen_work_triangle",
        "title": "Kitchen work triangle",
        "status": "advisory",
        "measured_mm": perim,
        "measured_value": f"{perim:.0f} mm",
        "measured_formatted": fmt_perim,
        "target": "Perimeter 3,600-7,900 mm; each leg 1,200-2,700 mm",
        "finding": (
            f"Work triangle perimeter is {perim:,.0f} mm "
            + ("(within 3,600-7,900 mm), " if perim_ok else "(outside 3,600-7,900 mm), ")
            + (f"with compact/stretched leg(s): {', '.join(out_legs)}." if out_legs else "check landing zones.")
        ),
        "recommendation": "Where space permits, add a 300-450 mm landing zone between cooker and fridge to ease hot-pan transfer.",
        "details": details,
        "_pass_fraction": 0.7,
    }


def _check_kitchen_aisle_clearance(
    house: CompiledHouse,
    *,
    use_shapely: bool,
) -> dict[str, Any]:
    islands = [f for f in house.furniture if f.asset == "kitchen_island"]
    units_and_appliances = [f for f in house.furniture if f.asset in KITCHEN_UNIT_ASSETS]
    if not islands or not units_and_appliances:
        return {
            "id": "kitchen_aisle_clearance",
            "title": "Kitchen island aisle clearance",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": ">= 1,050 mm single cook / >= 1,200 mm two cooks",
            "finding": "No kitchen island facing fitted kitchen units or appliances is modelled.",
            "recommendation": "No action required.",
            "details": {"aisles": []},
            "_pass_fraction": 1.0,
        }

    aisle_records: list[dict[str, Any]] = []
    for island in islands:
        opposing = [
            u for u in units_and_appliances
            if u.id != island.id and (u.room_id == island.room_id or _polygon_min_distance(island.footprint_mm, u.footprint_mm, use_shapely=use_shapely) <= 2500.0)
        ]
        if not opposing:
            continue
        obs_pairs = [(u.name, u.footprint_mm) for u in opposing]
        # Measure perpendicular clearance from every face of the island to opposing units
        face_hits: list[dict[str, Any]] = []
        for face in ("front", "back", "left", "right"):
            origin, au, av, u0, u1 = _item_face_frame(island, face, inset_mm=20.0)
            dist, blocker = _strip_clearance_from_face(origin, au, av, u0, u1, obs_pairs)
            if dist is not None and blocker is not None and dist <= 2500.0:
                face_hits.append(
                    {
                        "island_id": island.id,
                        "island_name": island.name,
                        "face": face,
                        "opposing_unit": blocker,
                        "clearance_mm": dist,
                    }
                )
        if not face_hits:
            # Fallback to polygon-to-polygon minimum distance
            nearest_u = min(opposing, key=lambda u: _polygon_min_distance(island.footprint_mm, u.footprint_mm, use_shapely=use_shapely))
            d_min = round(_polygon_min_distance(island.footprint_mm, nearest_u.footprint_mm, use_shapely=use_shapely), 1)
            face_hits.append(
                {
                    "island_id": island.id,
                    "island_name": island.name,
                    "face": "nearest",
                    "opposing_unit": nearest_u.name,
                    "clearance_mm": d_min,
                }
            )
        aisle_records.extend(face_hits)

    if not aisle_records:
        return {
            "id": "kitchen_aisle_clearance",
            "title": "Kitchen island aisle clearance",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": ">= 1,050 mm single cook / >= 1,200 mm two cooks",
            "finding": "No opposing kitchen cabinetry within 2,500 mm of the kitchen island.",
            "recommendation": "No action required.",
            "details": {"aisles": []},
            "_pass_fraction": 1.0,
        }

    tightest = min(aisle_records, key=lambda r: r["clearance_mm"])
    min_mm = tightest["clearance_mm"]
    fmt_min = units_mod.format_length(min_mm, house.units, compact=True)
    passing_count = sum(1 for r in aisle_records if r["clearance_mm"] >= 1050.0)

    if min_mm < 1050.0:
        return {
            "id": "kitchen_aisle_clearance",
            "title": "Kitchen island aisle clearance",
            "status": "fail",
            "measured_mm": min_mm,
            "measured_value": f"{min_mm:,.0f} mm",
            "measured_formatted": fmt_min,
            "target": ">= 1,050 mm single cook / >= 1,200 mm two cooks",
            "finding": (
                f"Tightest island aisle is {min_mm:,.0f} mm between {tightest['island_name']} and "
                f"{tightest['opposing_unit']} (below the 1,050 mm single-cook minimum)."
            ),
            "recommendation": "Shift or slim the island to achieve at least 1,050 mm clear (1,200 mm for two cooks and open dishwasher/oven doors).",
            "details": {"aisles": aisle_records},
            "_pass_fraction": passing_count / len(aisle_records),
        }

    if min_mm < 1200.0:
        return {
            "id": "kitchen_aisle_clearance",
            "title": "Kitchen island aisle clearance",
            "status": "advisory",
            "measured_mm": min_mm,
            "measured_value": f"{min_mm:,.0f} mm",
            "measured_formatted": fmt_min,
            "target": ">= 1,050 mm single cook / >= 1,200 mm two cooks",
            "finding": (
                f"Minimum island aisle is {min_mm:,.0f} mm between {tightest['island_name']} and "
                f"{tightest['opposing_unit']} (meets 1,050 mm single-cook minimum, below 1,200 mm two-cook target)."
            ),
            "recommendation": "If two people cook together or a dishwasher opens into this aisle, widen towards 1,200 mm.",
            "details": {"aisles": aisle_records},
            "_pass_fraction": 1.0,
        }

    return {
        "id": "kitchen_aisle_clearance",
        "title": "Kitchen island aisle clearance",
        "status": "pass",
        "measured_mm": min_mm,
        "measured_value": f"{min_mm:,.0f} mm",
        "measured_formatted": fmt_min,
        "target": ">= 1,050 mm single cook / >= 1,200 mm two cooks",
        "finding": (
            f"Island aisle achieves {min_mm:,.0f} mm between {tightest['island_name']} and "
            f"{tightest['opposing_unit']}, comfortably supporting two cooks and open appliance doors."
        ),
        "recommendation": "No adjustment required.",
        "details": {"aisles": aisle_records},
        "_pass_fraction": 1.0,
    }


def _wall_and_obstacle_list(
    house: CompiledHouse,
    exclude_ids: set[str],
) -> list[tuple[str, Sequence[tuple[float, float]]]]:
    obs: list[tuple[str, Sequence[tuple[float, float]]]] = [
        (wall.label, wall.polygon_mm) for wall in house.walls if len(wall.polygon_mm) >= 3
    ]
    for item in house.furniture:
        if item.id in exclude_ids or not _is_floor_standing(item):
            continue
        obs.append((item.name, item.footprint_mm))
    return obs


def _check_dining_chair_pullback(house: CompiledHouse) -> dict[str, Any]:
    chairs = [f for f in house.furniture if f.asset == "dining_chair"]
    if not chairs:
        return {
            "id": "dining_chair_pullback",
            "title": "Dining chair pull-back clearance",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": ">= 750 mm tight pass / >= 900 mm comfortable walk-behind",
            "finding": "No dining chairs are modelled in this specification.",
            "recommendation": "No action required.",
            "details": {"chairs": []},
            "_pass_fraction": 1.0,
        }

    records: list[dict[str, Any]] = []
    for chair in chairs:
        obs = _wall_and_obstacle_list(house, exclude_ids={chair.id})
        origin, au, av, u0, u1 = _item_face_frame(chair, "back", inset_mm=25.0)
        dist, blocker = _strip_clearance_from_face(origin, au, av, u0, u1, obs)
        records.append(
            {
                "id": chair.id,
                "name": chair.name,
                "room_id": chair.room_id,
                "clearance_mm": dist if dist is not None else 0.0,
                "blocker": blocker or "room boundary",
                "meets_tight": dist is not None and dist >= 750.0,
                "meets_comfortable": dist is not None and dist >= 900.0,
            }
        )

    tightest = min(records, key=lambda r: r["clearance_mm"])
    min_mm = tightest["clearance_mm"]
    fmt_min = units_mod.format_length(min_mm, house.units, compact=True)
    failing = [r for r in records if not r["meets_tight"]]
    tight_only = [r for r in records if r["meets_tight"] and not r["meets_comfortable"]]
    pass_frac = (len(records) - len(failing)) / len(records)

    if failing:
        summary = "; ".join(
            f"{r['name']} ({r['clearance_mm']:.0f} mm to {r['blocker']})" for r in failing[:3]
        )
        return {
            "id": "dining_chair_pullback",
            "title": "Dining chair pull-back clearance",
            "status": "fail",
            "measured_mm": min_mm,
            "measured_value": f"{min_mm:.0f} mm",
            "measured_formatted": fmt_min,
            "target": ">= 750 mm tight pass / >= 900 mm comfortable walk-behind",
            "finding": (
                f"{len(failing)} of {len(records)} dining chair(s) have less than 750 mm behind the backrest: {summary}."
            ),
            "recommendation": "Shift the dining table, choose a narrower table/bench, or relocate perimeter storage so >= 750 mm (ideally 900 mm) sits behind each occupied backrest.",
            "details": {
                "chairs": records,
                "failing_count": len(failing),
                "comfortable_count": sum(1 for r in records if r["meets_comfortable"]),
            },
            "_pass_fraction": pass_frac,
        }

    if tight_only:
        summary = ", ".join(f"{r['name']} ({r['clearance_mm']:.0f} mm)" for r in tight_only[:3])
        return {
            "id": "dining_chair_pullback",
            "title": "Dining chair pull-back clearance",
            "status": "advisory",
            "measured_mm": min_mm,
            "measured_value": f"{min_mm:.0f} mm",
            "measured_formatted": fmt_min,
            "target": ">= 750 mm tight pass / >= 900 mm comfortable walk-behind",
            "finding": (
                f"All {len(records)} dining chair(s) meet the 750 mm tight-pass threshold, "
                f"though {summary} sit below the 900 mm comfortable walk-behind zone."
            ),
            "recommendation": "Allow 900 mm behind backrests on primary circulation sides if people regularly walk past seated diners.",
            "details": {
                "chairs": records,
                "failing_count": 0,
                "comfortable_count": sum(1 for r in records if r["meets_comfortable"]),
            },
            "_pass_fraction": 1.0,
        }

    return {
        "id": "dining_chair_pullback",
        "title": "Dining chair pull-back clearance",
        "status": "pass",
        "measured_mm": min_mm,
        "measured_value": f"{min_mm:,.0f} mm",
        "measured_formatted": fmt_min,
        "target": ">= 750 mm tight pass / >= 900 mm comfortable walk-behind",
        "finding": (
            f"All {len(records)} dining chairs achieve at least {min_mm:,.0f} mm behind the backrest "
            f"(tightest: {tightest['name']} to {tightest['blocker']})."
        ),
        "recommendation": "Comfortable pull-back and walk-behind circulation confirmed.",
        "details": {
            "chairs": records,
            "failing_count": 0,
            "comfortable_count": len(records),
        },
        "_pass_fraction": 1.0,
    }


def _check_living_coffee_table_reach(
    house: CompiledHouse,
    *,
    use_shapely: bool,
) -> dict[str, Any]:
    sofas = [f for f in house.furniture if _is_sofa(f)]
    tables = [f for f in house.furniture if f.asset == "coffee_table"]
    if not sofas or not tables:
        return {
            "id": "living_coffee_table_reach",
            "title": "Sofa-to-coffee-table reach",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": "350-550 mm ideal reach",
            "finding": "No paired sofa and coffee table are modelled in this specification.",
            "recommendation": "No action required.",
            "details": {"pairs": []},
            "_pass_fraction": 1.0,
        }

    pairs: list[dict[str, Any]] = []
    for sofa in sofas:
        same_room_tables = [t for t in tables if t.room_id == sofa.room_id] or tables
        origin, au, av, u0, u1 = _item_face_frame(sofa, "front", inset_mm=20.0)
        dist, table_name = _strip_clearance_from_face(
            origin, au, av, u0, u1, [(t.name, t.footprint_mm) for t in same_room_tables]
        )
        if dist is None:
            nearest_t = min(
                same_room_tables,
                key=lambda t: _polygon_min_distance(sofa.footprint_mm, t.footprint_mm, use_shapely=use_shapely),
            )
            dist = round(_polygon_min_distance(sofa.footprint_mm, nearest_t.footprint_mm, use_shapely=use_shapely), 1)
            table_name = nearest_t.name
        pairs.append(
            {
                "sofa_id": sofa.id,
                "sofa_name": sofa.name,
                "coffee_table": table_name,
                "reach_mm": dist,
                "in_ideal_range": 350.0 <= dist <= 550.0,
            }
        )

    # Worst deviation from ideal 350-550 mm band
    def deviation(d: float) -> float:
        if d < 350.0:
            return 350.0 - d
        if d > 550.0:
            return d - 550.0
        return 0.0

    worst = max(pairs, key=lambda p: deviation(p["reach_mm"]))
    d_val = worst["reach_mm"]
    fmt_d = units_mod.format_length(d_val, house.units, compact=True)
    in_band = [p for p in pairs if p["in_ideal_range"]]

    if all(p["in_ideal_range"] for p in pairs):
        return {
            "id": "living_coffee_table_reach",
            "title": "Sofa-to-coffee-table reach",
            "status": "pass",
            "measured_mm": d_val,
            "measured_value": f"{d_val:.0f} mm",
            "measured_formatted": fmt_d,
            "target": "350-550 mm ideal reach",
            "finding": (
                f"Distance from {worst['sofa_name']} front to {worst['coffee_table']} is {d_val:.0f} mm "
                "(inside the 350-550 mm ergonomic reach and legroom zone)."
            ),
            "recommendation": "Comfortable seated reach and shin clearance confirmed.",
            "details": {"pairs": pairs},
            "_pass_fraction": 1.0,
        }

    if d_val < 250.0 or d_val > 750.0:
        reason = "too cramped for legroom" if d_val < 250.0 else "beyond comfortable seated reach"
        return {
            "id": "living_coffee_table_reach",
            "title": "Sofa-to-coffee-table reach",
            "status": "fail",
            "measured_mm": d_val,
            "measured_value": f"{d_val:.0f} mm",
            "measured_formatted": fmt_d,
            "target": "350-550 mm ideal reach",
            "finding": (
                f"{worst['sofa_name']} to {worst['coffee_table']} gap is {d_val:.0f} mm ({reason})."
            ),
            "recommendation": "Reposition the coffee table so its nearest edge sits 350-550 mm from the sofa front.",
            "details": {"pairs": pairs},
            "_pass_fraction": len(in_band) / len(pairs),
        }

    reason = "slightly tight legroom" if d_val < 350.0 else "slightly long reach"
    return {
        "id": "living_coffee_table_reach",
        "title": "Sofa-to-coffee-table reach",
        "status": "advisory",
        "measured_mm": d_val,
        "measured_value": f"{d_val:.0f} mm",
        "measured_formatted": fmt_d,
        "target": "350-550 mm ideal reach",
        "finding": f"{worst['sofa_name']} to {worst['coffee_table']} gap is {d_val:.0f} mm ({reason}).",
        "recommendation": "Nudge the coffee table into the 350-550 mm sweet spot for effortless reach and easy passage.",
        "details": {"pairs": pairs},
        "_pass_fraction": 0.75,
    }


def _check_bedroom_bed_access(house: CompiledHouse) -> dict[str, Any]:
    beds = [f for f in house.furniture if f.asset in BED_ASSETS]
    wardrobes = [f for f in house.furniture if f.asset == "wardrobe"]
    if not beds and not wardrobes:
        return {
            "id": "bedroom_bed_access",
            "title": "Bed side access and wardrobe opening",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": ">= 600 mm bed open sides / >= 600 mm wardrobe front",
            "finding": "No beds or wardrobes are modelled in this specification.",
            "recommendation": "No action required.",
            "details": {"beds": [], "wardrobes": []},
            "_pass_fraction": 1.0,
        }

    bed_records: list[dict[str, Any]] = []
    wardrobe_records: list[dict[str, Any]] = []
    failures: list[str] = []
    advisories: list[str] = []
    checked_values: list[float] = []
    total_subchecks = 0
    passed_subchecks = 0

    for bed in beds:
        # Exclude the bed itself and bedside tables sitting beside the headboard
        bedside_ids = {
            f.id for f in house.furniture
            if f.room_id == bed.room_id and f.asset == "bedside_table"
        }
        obs = _wall_and_obstacle_list(house, exclude_ids={bed.id} | bedside_ids)
        side_results: dict[str, dict[str, Any]] = {}
        # Check along the foot-to-shoulder 70% of the bed side so a headboard
        # nightstand does not falsely obscure walking access alongside the bed.
        for side_name in ("left", "right"):
            origin, au, av, u0, u1 = _item_face_frame(
                bed, side_name, inset_mm=20.0, span_slice=(0.30, 0.98)
            )
            dist, blocker = _strip_clearance_from_face(origin, au, av, u0, u1, obs)
            d_val = dist if dist is not None else 0.0
            side_results[side_name] = {
                "clearance_mm": d_val,
                "blocker": blocker or "room boundary",
                "wall_anchored": d_val <= 150.0,
            }

        left_r = side_results["left"]
        right_r = side_results["right"]
        open_sides = [s for s in (left_r, right_r) if not s["wall_anchored"]]

        if bed.asset == "double_bed":
            if len(open_sides) == 2:
                for label_s, sr in (("left", left_r), ("right", right_r)):
                    total_subchecks += 1
                    checked_values.append(sr["clearance_mm"])
                    if sr["clearance_mm"] >= 600.0:
                        passed_subchecks += 1
                    else:
                        failures.append(f"{bed.name} {label_s} side ({sr['clearance_mm']:.0f} mm to {sr['blocker']})")
            elif len(open_sides) == 1:
                total_subchecks += 1
                sr = open_sides[0]
                checked_values.append(sr["clearance_mm"])
                if sr["clearance_mm"] >= 600.0:
                    passed_subchecks += 1
                    advisories.append(f"{bed.name} is pushed against a wall on one side (single-side access only)")
                else:
                    failures.append(f"{bed.name} open side ({sr['clearance_mm']:.0f} mm to {sr['blocker']})")
            else:
                total_subchecks += 1
                checked_values.append(max(left_r["clearance_mm"], right_r["clearance_mm"]))
                failures.append(f"{bed.name} has no side access >= 600 mm")
        else:
            # Single / bunk bed: require >= 600 mm on every open side, and at least one open side
            if not open_sides:
                total_subchecks += 1
                checked_values.append(max(left_r["clearance_mm"], right_r["clearance_mm"]))
                failures.append(f"{bed.name} is boxed in on both sides")
            else:
                for sr in open_sides:
                    total_subchecks += 1
                    checked_values.append(sr["clearance_mm"])
                    if sr["clearance_mm"] >= 600.0:
                        passed_subchecks += 1
                    else:
                        failures.append(f"{bed.name} open side ({sr['clearance_mm']:.0f} mm to {sr['blocker']})")

        bed_records.append({"id": bed.id, "name": bed.name, "asset": bed.asset, "sides": side_results})

    for wrd in wardrobes:
        obs = _wall_and_obstacle_list(house, exclude_ids={wrd.id})
        origin, au, av, u0, u1 = _item_face_frame(wrd, "front", inset_mm=20.0)
        dist, blocker = _strip_clearance_from_face(origin, au, av, u0, u1, obs)
        d_val = dist if dist is not None else 0.0
        total_subchecks += 1
        checked_values.append(d_val)
        if d_val >= 600.0:
            passed_subchecks += 1
        else:
            failures.append(f"{wrd.name} front ({d_val:.0f} mm to {blocker or 'obstacle'})")
        wardrobe_records.append(
            {
                "id": wrd.id,
                "name": wrd.name,
                "front_clearance_mm": d_val,
                "blocker": blocker or "room boundary",
            }
        )

    min_mm = min(checked_values) if checked_values else 0.0
    fmt_min = units_mod.format_length(min_mm, house.units, compact=True)
    pass_frac = passed_subchecks / max(1, total_subchecks)

    if failures:
        return {
            "id": "bedroom_bed_access",
            "title": "Bed side access and wardrobe opening",
            "status": "fail",
            "measured_mm": min_mm,
            "measured_value": f"{min_mm:.0f} mm",
            "measured_formatted": fmt_min,
            "target": ">= 600 mm bed open sides / >= 600 mm wardrobe front",
            "finding": f"Bedroom access falls below 600 mm: {'; '.join(failures[:3])}.",
            "recommendation": "Allow at least 600 mm on open bed sides for dressing/making the bed and >= 600 mm in front of hinged wardrobe doors (or switch to sliding wardrobe doors).",
            "details": {"beds": bed_records, "wardrobes": wardrobe_records},
            "_pass_fraction": pass_frac,
        }

    if advisories:
        return {
            "id": "bedroom_bed_access",
            "title": "Bed side access and wardrobe opening",
            "status": "advisory",
            "measured_mm": min_mm,
            "measured_value": f"{min_mm:.0f} mm",
            "measured_formatted": fmt_min,
            "target": ">= 600 mm bed open sides / >= 600 mm wardrobe front",
            "finding": f"Open access meets >= 600 mm ({min_mm:.0f} mm min), with note: {'; '.join(advisories)}.",
            "recommendation": "Where room width allows, centre double beds to provide >= 600 mm access on both sides.",
            "details": {"beds": bed_records, "wardrobes": wardrobe_records},
            "_pass_fraction": 1.0,
        }

    return {
        "id": "bedroom_bed_access",
        "title": "Bed side access and wardrobe opening",
        "status": "pass",
        "measured_mm": min_mm,
        "measured_value": f"{min_mm:.0f} mm",
        "measured_formatted": fmt_min,
        "target": ">= 600 mm bed open sides / >= 600 mm wardrobe front",
        "finding": (
            f"All modelled bed open sides and wardrobe fronts exceed the 600 mm minimum "
            f"(minimum clearance {min_mm:.0f} mm)."
        ),
        "recommendation": "Comfortable dressing and bed-making clearances confirmed.",
        "details": {"beds": bed_records, "wardrobes": wardrobe_records},
        "_pass_fraction": 1.0,
    }


def _check_bathroom_clearances(
    house: CompiledHouse,
    *,
    use_shapely: bool,
) -> dict[str, Any]:
    bathroom_room_ids: set[str] = {
        r.id for r in house.rooms if r.category in {"bathroom", "wc", "wetroom", "ensuite"}
    }
    for f in house.furniture:
        if f.asset in BATHROOM_FIXTURE_ASSETS:
            bathroom_room_ids.add(f.room_id)

    toilets = [f for f in house.furniture if f.asset == "toilet"]
    if not bathroom_room_ids and not toilets:
        return {
            "id": "bathroom_clearances",
            "title": "Bathroom WC, door safety and 1,500 mm turning circle",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": "WC front >= 600 mm, side >= 200 mm; 1,500 mm turning circle; outward door",
            "finding": "No bathroom rooms or sanitary fixtures are modelled in this specification.",
            "recommendation": "No action required.",
            "details": {"toilets": [], "rooms": []},
            "_pass_fraction": 1.0,
        }

    toilet_records: list[dict[str, Any]] = []
    room_records: list[dict[str, Any]] = []
    failures: list[str] = []
    advisories: list[str] = []

    for wc in toilets:
        obs = _wall_and_obstacle_list(house, exclude_ids={wc.id})
        f_orig, f_au, f_av, f_u0, f_u1 = _item_face_frame(wc, "front", inset_mm=20.0)
        front_mm, front_blk = _strip_clearance_from_face(f_orig, f_au, f_av, f_u0, f_u1, obs)
        front_val = front_mm if front_mm is not None else 0.0

        l_orig, l_au, l_av, l_u0, l_u1 = _item_face_frame(wc, "left", inset_mm=20.0)
        left_mm, left_blk = _strip_clearance_from_face(l_orig, l_au, l_av, l_u0, l_u1, obs)
        r_orig, r_au, r_av, r_u0, r_u1 = _item_face_frame(wc, "right", inset_mm=20.0)
        right_mm, right_blk = _strip_clearance_from_face(r_orig, r_au, r_av, r_u0, r_u1, obs)
        left_val = left_mm if left_mm is not None else 0.0
        right_val = right_mm if right_mm is not None else 0.0
        min_side_val = min(left_val, right_val)

        if front_val < 600.0:
            failures.append(f"{wc.name} front clearance {front_val:.0f} mm (< 600 mm)")
        if min_side_val < 200.0:
            failures.append(f"{wc.name} side clearance {min_side_val:.0f} mm (< 200 mm)")

        toilet_records.append(
            {
                "id": wc.id,
                "name": wc.name,
                "room_id": wc.room_id,
                "front_clearance_mm": front_val,
                "front_blocker": front_blk,
                "left_clearance_mm": left_val,
                "right_clearance_mm": right_val,
                "min_side_clearance_mm": min_side_val,
                "left_blocker": left_blk,
                "right_blocker": right_blk,
            }
        )

    min_turning_mm: float | None = None
    engine_used = "shapely" if use_shapely and _shapely_available() else "pure_python"
    for rid in sorted(bathroom_room_ids):
        room = house.room_by_id(rid)
        if room is None:
            continue
        room_obstacles = [
            f.footprint_mm
            for f in house.furniture
            if f.room_id == rid and _is_floor_standing(f)
        ]
        diam_mm, centre_pt, eng = _max_inscribed_turning_circle(
            room.polygon_mm, room_obstacles, use_shapely=use_shapely
        )
        engine_used = eng
        if min_turning_mm is None or diam_mm < min_turning_mm:
            min_turning_mm = diam_mm

        room_doors = [op for op in house.openings if op.room_id == rid and op.kind == "door"]
        inward_doors = [
            op for op in room_doors if op.door_type in {"hinged", "double_hinged"} and op.swing == "inward"
        ]
        if inward_doors:
            names = ", ".join(op.name for op in inward_doors)
            advisories.append(
                f"{room.name} door ({names}) swings inward; outward-opening or lift-off hinges are recommended in compact/accessible bathrooms"
            )
        if diam_mm < 1500.0:
            advisories.append(
                f"{room.name} maximum unobstructed turning circle is {diam_mm:.0f} mm (below 1,500 mm wheelchair turning standard)"
            )

        room_records.append(
            {
                "room_id": rid,
                "room_name": room.name,
                "area_m2": room.area_m2,
                "max_turning_circle_mm": diam_mm,
                "turning_circle_centre_mm": list(centre_pt) if centre_pt else None,
                "meets_1500mm_turning": diam_mm >= 1500.0,
                "inward_hinged_doors": [op.name for op in inward_doors],
                "outward_or_sliding_door": bool(room_doors) and not inward_doors,
                "engine": eng,
            }
        )

    # Headline metric: prioritise turning circle diameter when WC passes, or worst WC metric on fail
    headline_mm: float | None = min_turning_mm
    if toilet_records and failures:
        worst_wc_front = min(t["front_clearance_mm"] for t in toilet_records)
        worst_wc_side = min(t["min_side_clearance_mm"] for t in toilet_records)
        headline_mm = min(worst_wc_front, worst_wc_side)

    fmt_headline = (
        units_mod.format_length(headline_mm, house.units, compact=True)
        if headline_mm is not None
        else "n/a"
    )
    details = {
        "toilets": toilet_records,
        "rooms": room_records,
        "turning_circle_engine": engine_used,
    }

    if failures:
        return {
            "id": "bathroom_clearances",
            "title": "Bathroom WC, door safety and 1,500 mm turning circle",
            "status": "fail",
            "measured_mm": headline_mm,
            "measured_value": f"{headline_mm:.0f} mm" if headline_mm is not None else "fail",
            "measured_formatted": fmt_headline,
            "target": "WC front >= 600 mm, side >= 200 mm; 1,500 mm turning circle; outward door",
            "finding": f"Minimum WC ergonomic clearance failed: {'; '.join(failures)}.",
            "recommendation": "Reposition sanitaryware to provide at least 600 mm clear in front of the WC pan and >= 200 mm on both sides (plus 1,500 mm turning circle and outward door for Part M / ADA access).",
            "details": details,
            "_pass_fraction": 0.0,
        }

    if advisories:
        return {
            "id": "bathroom_clearances",
            "title": "Bathroom WC, door safety and 1,500 mm turning circle",
            "status": "advisory",
            "measured_mm": min_turning_mm,
            "measured_value": f"{min_turning_mm:.0f} mm turn" if min_turning_mm is not None else "advisory",
            "measured_formatted": f"{fmt_headline} turn",
            "target": "WC front >= 600 mm, side >= 200 mm; 1,500 mm turning circle; outward door",
            "finding": f"WC front/side clearances pass, with accessibility/safety advisories: {'; '.join(advisories)}.",
            "recommendation": "Use an outward-opening door (or removable hinges) for emergency entry and preserve a 1,500 mm turning circle where step-free access is targeted.",
            "details": details,
            "_pass_fraction": 0.75,
        }

    wc_summary = ""
    if toilet_records:
        wc0 = toilet_records[0]
        wc_summary = (
            f"WC front {wc0['front_clearance_mm']:,.0f} mm and min side {wc0['min_side_clearance_mm']:,.0f} mm pass; "
        )
    turn_text = (
        f"unobstructed turning circle reaches {min_turning_mm:,.0f} mm (>= 1,500 mm) "
        if min_turning_mm is not None
        else ""
    )
    return {
        "id": "bathroom_clearances",
        "title": "Bathroom WC, door safety and 1,500 mm turning circle",
        "status": "pass",
        "measured_mm": min_turning_mm,
        "measured_value": f"{min_turning_mm:.0f} mm turn" if min_turning_mm is not None else "pass",
        "measured_formatted": f"{fmt_headline} turn",
        "target": "WC front >= 600 mm, side >= 200 mm; 1,500 mm turning circle; outward door",
        "finding": f"{wc_summary}{turn_text}with outward-opening/clear doorway safety verified.",
        "recommendation": "Verify grab-rail wall patressing and slip-resistant floor finish (PTV >= 36 wet) during fit-out.",
        "details": details,
        "_pass_fraction": 1.0,
    }


def _check_glazing_ratio(house: CompiledHouse) -> dict[str, Any]:
    total_floor_m2 = sum(r.area_m2 for r in house.rooms)
    if total_floor_m2 <= 0.0:
        return {
            "id": "glazing_ratio_and_overheating",
            "title": "Glazing ratio, daylight and solar gain",
            "status": "not_applicable",
            "measured_mm": None,
            "measured_value": "n/a",
            "measured_formatted": "n/a",
            "target": "10%-35% window glazing-to-floor area ratio",
            "finding": "Zero modelled floor area.",
            "recommendation": "No action required.",
            "details": {},
            "_pass_fraction": 1.0,
        }

    windows = [op for op in house.openings if op.kind == "window"]
    total_glazing_m2 = sum((w.width_mm * w.height_mm) / 1_000_000.0 for w in windows)
    whole_ratio_pct = round(100.0 * total_glazing_m2 / total_floor_m2, 1)

    per_room: list[dict[str, Any]] = []
    overheating_rooms: list[dict[str, Any]] = []
    for room in house.rooms:
        r_wins = [w for w in windows if w.room_id == room.id]
        r_glaz = sum((w.width_mm * w.height_mm) / 1_000_000.0 for w in r_wins)
        r_pct = round(100.0 * r_glaz / room.area_m2, 1) if room.area_m2 > 0 else 0.0
        entry = {
            "room_id": room.id,
            "room_name": room.name,
            "floor_area_m2": round(room.area_m2, 2),
            "glazing_area_m2": round(r_glaz, 2),
            "glazing_ratio_pct": r_pct,
        }
        per_room.append(entry)
        if r_pct > 35.0:
            overheating_rooms.append(entry)

    max_room_pct = max((r["glazing_ratio_pct"] for r in per_room), default=0.0)
    triggers_thermal = whole_ratio_pct > 35.0 or bool(overheating_rooms)
    low_daylight = whole_ratio_pct < 10.0

    details = {
        "total_glazing_area_m2": round(total_glazing_m2, 2),
        "total_floor_area_m2": round(total_floor_m2, 2),
        "glazing_ratio_pct": whole_ratio_pct,
        "max_room_glazing_ratio_pct": max_room_pct,
        "window_count": len(windows),
        "per_room_glazing": per_room,
        "triggers_thermal_review": triggers_thermal,
    }

    if triggers_thermal:
        hot_names = ", ".join(f"{r['room_name']} ({r['glazing_ratio_pct']:.1f}%)" for r in overheating_rooms)
        room_note = f"; high-glazing space(s): {hot_names}" if overheating_rooms else ""
        return {
            "id": "glazing_ratio_and_overheating",
            "title": "Glazing ratio, daylight and solar gain",
            "status": "advisory",
            "measured_mm": None,
            "measured_value": whole_ratio_pct,
            "measured_formatted": f"{whole_ratio_pct:.1f}% (max room {max_room_pct:.1f}%)",
            "target": "10%-35% window glazing-to-floor area ratio",
            "finding": (
                f"Whole-house glazing ratio is {whole_ratio_pct:.1f}% ({total_glazing_m2:.2f} m2 over "
                f"{total_floor_m2:.2f} m2){room_note}, exceeding the 35% high solar gain threshold and "
                "triggering Room by Room's seasonal glazed-room thermal review."
            ),
            "recommendation": "Run room_by_room.physics.thermal seasonal comfort screening and consider low-g glazing, external shading screens, or insulated roof upgrades.",
            "details": details,
            "_pass_fraction": 0.7,
        }

    if low_daylight:
        return {
            "id": "glazing_ratio_and_overheating",
            "title": "Glazing ratio, daylight and solar gain",
            "status": "advisory",
            "measured_mm": None,
            "measured_value": whole_ratio_pct,
            "measured_formatted": f"{whole_ratio_pct:.1f}%",
            "target": "10%-35% window glazing-to-floor area ratio",
            "finding": (
                f"Window glazing-to-floor ratio is {whole_ratio_pct:.1f}% ({total_glazing_m2:.2f} m2 over "
                f"{total_floor_m2:.2f} m2), below the 10% natural daylight advisory benchmark."
            ),
            "recommendation": "Review daylighting autonomy, consider enlarging openings or adding roof lights, and plan layered task/ambient artificial lighting.",
            "details": details,
            "_pass_fraction": 0.7,
        }

    return {
        "id": "glazing_ratio_and_overheating",
        "title": "Glazing ratio, daylight and solar gain",
        "status": "pass",
        "measured_mm": None,
        "measured_value": whole_ratio_pct,
        "measured_formatted": f"{whole_ratio_pct:.1f}%",
        "target": "10%-35% window glazing-to-floor area ratio",
        "finding": (
            f"Window glazing-to-floor ratio is {whole_ratio_pct:.1f}% ({total_glazing_m2:.2f} m2 over "
            f"{total_floor_m2:.2f} m2 across {len(windows)} window(s)), balanced for daylight and solar control."
        ),
        "recommendation": "No overheating or low-daylight flags raised from glazing area alone.",
        "details": details,
        "_pass_fraction": 1.0,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def audit_ergonomics(
    spec: dict[str, Any],
    *,
    use_shapely: bool | None = None,
) -> dict[str, Any]:
    """Validate a `house_spec` v1 dict and run all 10 architectural ergonomics checks.

    Parameters
    ----------
    spec:
        Raw `house_spec` v1 JSON dictionary accepted by `parse_house_spec`.
    use_shapely:
        Optional override to force Shapely (`True`) or pure-Python fallback
        (`False`). Defaults to using Shapely whenever installed.
    """
    house = parse_house_spec(spec)
    shapely_flag = _shapely_available() if use_shapely is None else (bool(use_shapely) and _shapely_available())

    raw_checks = [
        _check_furniture_overlaps(house, use_shapely=shapely_flag),
        _check_door_clear_width(house),
        _check_door_swing_clearance(house, use_shapely=shapely_flag),
        _check_kitchen_work_triangle(house),
        _check_kitchen_aisle_clearance(house, use_shapely=shapely_flag),
        _check_dining_chair_pullback(house),
        _check_living_coffee_table_reach(house, use_shapely=shapely_flag),
        _check_bedroom_bed_access(house),
        _check_bathroom_clearances(house, use_shapely=shapely_flag),
        _check_glazing_ratio(house),
    ]

    summary_counts = {"pass": 0, "advisory": 0, "fail": 0, "not_applicable": 0}
    total_weight = 0.0
    earned_weight = 0.0
    clean_checks: list[dict[str, Any]] = []

    for chk in raw_checks:
        status = chk["status"]
        summary_counts[status] += 1
        pass_frac = float(chk.pop("_pass_fraction", 1.0))
        if status != "not_applicable":
            w = CHECK_WEIGHTS.get(chk["id"], 10.0)
            total_weight += w
            if status == "pass":
                earned_weight += w
            elif status == "advisory":
                earned_weight += w * 0.72
            else:
                # Partial credit capped at 25% of check weight when only a subset of items fail
                earned_weight += w * (0.25 * max(0.0, min(1.0, pass_frac)))
        clean_checks.append(chk)

    livability_score = int(round(100.0 * earned_weight / total_weight)) if total_weight > 0.0 else 100
    livability_score = max(0, min(100, livability_score))

    if livability_score >= 90 and summary_counts["fail"] == 0:
        grade = "Excellent"
    elif livability_score >= 75 and summary_counts["fail"] <= 1:
        grade = "Good"
    elif livability_score >= 55:
        grade = "Needs Attention"
    else:
        grade = "Action Required"

    return {
        "house_name": house.house_name,
        "option_name": house.option_name,
        "revision": house.revision,
        "market": house.market,
        "units": house.units,
        "total_area_m2": house.total_area_m2,
        "room_count": len(house.rooms),
        "furniture_count": len(house.furniture),
        "opening_count": len(house.openings),
        "geometry_engine": "shapely" if shapely_flag else "pure_python",
        "livability_score": livability_score,
        "grade": grade,
        "summary_counts": summary_counts,
        "checks": clean_checks,
        "caveat": ERGONOMICS_CAVEAT,
    }


def _truncate(text: str, max_len: int) -> str:
    cleaned = " ".join(str(text).split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def _wrap_text(text: str, max_chars: int) -> list[str]:
    words = str(text).split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        if len(cur) + 1 + len(word) <= max_chars:
            cur = f"{cur} {word}"
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def _status_style(status: str) -> tuple[str, str]:
    if status == "pass":
        return (PASS_GREEN, "PASS")
    if status == "advisory":
        return (AMBER, "ADVISORY")
    if status == "fail":
        return (RUST, "FAIL")
    return (SAGE, "N/A")


def render_ergonomics_svg(report: dict[str, Any]) -> str:
    """Render a publication-grade architectural ergonomics scorecard SVG."""
    if not isinstance(report, dict) or "checks" not in report:
        raise ValueError("report must be a dictionary returned by audit_ergonomics()")

    house_name = str(report.get("house_name") or "Untitled Property")
    option_name = str(report.get("option_name") or "Layout Review")
    revision = str(report.get("revision") or "R1")
    units_sys = str(report.get("units") or "metric")
    area_m2 = float(report.get("total_area_m2") or 0.0)
    score = int(round(float(report.get("livability_score", 0))))
    grade = str(report.get("grade") or "")
    counts = report.get("summary_counts") or {}
    checks = list(report.get("checks") or [])
    caveat = str(report.get("caveat") or ERGONOMICS_CAVEAT)

    row_h = 56.0
    table_header_h = 34.0
    header_h = 114.0
    kpi_y = header_h + 18.0
    kpi_h = 74.0
    table_y = kpi_y + kpi_h + 18.0
    table_h = table_header_h + len(checks) * row_h + 16.0
    footer_y = table_y + table_h + 18.0
    footer_h = 112.0
    width = 1280.0
    height = footer_y + footer_h + 28.0

    score_col = PASS_GREEN if score >= 85 else (AMBER if score >= 65 else RUST)
    area_text = units_mod.format_area(area_m2, units_sys) if area_m2 > 0 else "n/a"

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" '
        f'aria-label="Room by Room ergonomic audit scorecard for {escape(house_name)}">',
        "  <title>" + escape(f"Room by Room Ergonomic Audit: {house_name}") + "</title>",
        f'  <rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="{PAPER}"/>',
    ]

    # === HEADER BANNER ===
    lines.append('  <g class="header-banner">')
    lines.append(f'    <rect x="0" y="0" width="{width:.0f}" height="{header_h:.0f}" fill="{FOREST}"/>')
    lines.append(
        f'    <text x="40" y="34" font-size="11" font-weight="700" letter-spacing="1.6" '
        f'fill="{AMBER}" font-family="system-ui, -apple-system, sans-serif">ROOM BY ROOM | ERGONOMIC &amp; BUILDING-CODE PRE-CHECK</text>'
    )
    lines.append(
        f'    <text x="40" y="68" font-size="25" font-weight="700" fill="{PAPER}" '
        f'font-family="Georgia, serif">{escape(_truncate(house_name, 46))}</text>'
    )
    subtitle = f"{option_name} | Rev {revision} | Floor area {area_text} | {report.get('room_count', 0)} room(s), {report.get('furniture_count', 0)} item(s)"
    lines.append(
        f'    <text x="40" y="93" font-size="11.5" fill="#d3ddd7" '
        f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(subtitle, 96))}</text>'
    )

    # Circular Livability Score Gauge on right side of header
    gx, gy, gr = 1178.0, 57.0, 39.0
    circ = 2.0 * math.pi * gr
    dash_filled = circ * (max(0, min(100, score)) / 100.0)
    lines.append(
        f'    <circle cx="{gx:.1f}" cy="{gy:.1f}" r="{gr:.1f}" fill="none" stroke="#285145" stroke-width="7"/>'
    )
    lines.append(
        f'    <circle cx="{gx:.1f}" cy="{gy:.1f}" r="{gr:.1f}" fill="none" stroke="{score_col}" '
        f'stroke-width="7" stroke-linecap="round" stroke-dasharray="{dash_filled:.1f} {circ:.1f}" '
        f'transform="rotate(-90 {gx:.1f} {gy:.1f})"/>'
    )
    lines.append(
        f'    <text x="{gx:.1f}" y="{gy + 5:.1f}" text-anchor="middle" font-size="22" font-weight="700" '
        f'fill="{PAPER}" font-family="system-ui, -apple-system, sans-serif">{score}</text>'
    )
    lines.append(
        f'    <text x="{gx:.1f}" y="{gy + 20:.1f}" text-anchor="middle" font-size="8.5" font-weight="600" '
        f'fill="#c8d6ce" font-family="system-ui, -apple-system, sans-serif">/ 100</text>'
    )
    lines.append(
        f'    <text x="1116" y="47" text-anchor="end" font-size="10" font-weight="700" letter-spacing="1.0" '
        f'fill="#c8d6ce" font-family="system-ui, -apple-system, sans-serif">LIVABILITY SCORE</text>'
    )
    lines.append(
        f'    <rect x="996" y="57" width="120" height="24" rx="4" fill="{score_col}"/>'
    )
    lines.append(
        f'    <text x="1056" y="73" text-anchor="middle" font-size="10.5" font-weight="700" '
        f'fill="{PAPER_CARD}" font-family="system-ui, -apple-system, sans-serif">{escape(grade.upper())}</text>'
    )
    lines.append("  </g>")

    # === KPI SUMMARY CARDS ===
    lines.append('  <g class="kpi-strip">')
    kpi_specs = [
        ("PASSED", int(counts.get("pass", 0)), PASS_GREEN, "Checks meeting full ergonomic target"),
        ("ADVISORY", int(counts.get("advisory", 0)), AMBER, "Review accessibility, reach or solar gain"),
        ("FAILED", int(counts.get("fail", 0)), RUST, "Clearance or collision issue to resolve"),
        ("NOT APPLICABLE", int(counts.get("not_applicable", 0)), SAGE, "Fixture or room type not in spec"),
    ]
    card_w = 286.0
    gap = 18.67
    for idx, (lbl, val, col, note) in enumerate(kpi_specs):
        cx = 40.0 + idx * (card_w + gap)
        lines.append(
            f'    <rect x="{cx:.1f}" y="{kpi_y:.1f}" width="{card_w:.1f}" height="{kpi_h:.1f}" '
            f'rx="6" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
        )
        lines.append(
            f'    <rect x="{cx:.1f}" y="{kpi_y:.1f}" width="6" height="{kpi_h:.1f}" rx="3" fill="{col}"/>'
        )
        lines.append(
            f'    <text x="{cx + 20:.1f}" y="{kpi_y + 24:.1f}" font-size="9.5" font-weight="700" '
            f'letter-spacing="0.8" fill="{MUTED_INK}" font-family="system-ui, -apple-system, sans-serif">{lbl}</text>'
        )
        lines.append(
            f'    <text x="{cx + 20:.1f}" y="{kpi_y + 52:.1f}" font-size="24" font-weight="700" '
            f'fill="{col}" font-family="system-ui, -apple-system, sans-serif">{val}</text>'
        )
        lines.append(
            f'    <text x="{cx + 68:.1f}" y="{kpi_y + 49:.1f}" font-size="9.5" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(note)}</text>'
        )
    lines.append("  </g>")

    # === SCORECARD TABLE ===
    lines.append('  <g class="checks-table">')
    lines.append(
        f'    <rect x="40" y="{table_y:.1f}" width="1200" height="{table_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <rect x="40" y="{table_y:.1f}" width="1200" height="{table_header_h:.1f}" rx="6" fill="#eae5d9"/>'
    )
    col_headers = [
        (58.0, "STATUS"),
        (158.0, "ERGONOMIC CHECK"),
        (434.0, "MEASURED"),
        (578.0, "TARGET"),
        (824.0, "FINDING & RECOMMENDATION"),
    ]
    for hx, hlbl in col_headers:
        lines.append(
            f'    <text x="{hx:.1f}" y="{table_y + 21.5:.1f}" font-size="9.5" font-weight="700" '
            f'letter-spacing="0.7" fill="{FOREST}" font-family="system-ui, -apple-system, sans-serif">{escape(hlbl)}</text>'
        )
    lines.append(
        f'    <line x1="40" y1="{table_y + table_header_h:.1f}" x2="1240" y2="{table_y + table_header_h:.1f}" '
        f'stroke="{FOREST}" stroke-width="1.0"/>'
    )

    for idx, chk in enumerate(checks):
        ry = table_y + table_header_h + idx * row_h
        cy = ry + row_h / 2.0
        if idx % 2 == 1:
            lines.append(
                f'    <rect x="41" y="{ry:.1f}" width="1198" height="{row_h:.1f}" fill="#f2eee4" fill-opacity="0.55"/>'
            )
        col, badge = _status_style(str(chk.get("status", "not_applicable")))
        lines.append(
            f'    <rect x="56" y="{cy - 11:.1f}" width="84" height="22" rx="4" fill="{col}"/>'
        )
        lines.append(
            f'    <text x="98" y="{cy + 3.5:.1f}" text-anchor="middle" font-size="9.0" font-weight="700" '
            f'letter-spacing="0.6" fill="{PAPER_CARD}" font-family="system-ui, -apple-system, sans-serif">{badge}</text>'
        )
        lines.append(
            f'    <text x="158" y="{cy - 4:.1f}" font-size="10.8" font-weight="700" fill="{INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(str(chk.get("title", "")), 36))}</text>'
        )
        lines.append(
            f'    <text x="158" y="{cy + 12:.1f}" font-size="8.6" fill="{MUTED_INK}" '
            f'font-family="ui-monospace, Consolas, monospace">{escape(str(chk.get("id", "")))}</text>'
        )
        meas_txt = str(chk.get("measured_formatted") or chk.get("measured_value") or "n/a")
        lines.append(
            f'    <text x="434" y="{cy + 3.5:.1f}" font-size="10.5" font-weight="700" fill="{col}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(meas_txt, 22))}</text>'
        )
        target_lines = _wrap_text(str(chk.get("target", "")), 34)[:2]
        if len(target_lines) == 1:
            lines.append(
                f'    <text x="578" y="{cy + 3.5:.1f}" font-size="9.3" fill="{MUTED_INK}" '
                f'font-family="system-ui, -apple-system, sans-serif">{escape(target_lines[0])}</text>'
            )
        else:
            lines.append(
                f'    <text x="578" y="{cy - 4:.1f}" font-size="9.1" fill="{MUTED_INK}" '
                f'font-family="system-ui, -apple-system, sans-serif">{escape(target_lines[0])}</text>'
            )
            lines.append(
                f'    <text x="578" y="{cy + 11:.1f}" font-size="9.1" fill="{MUTED_INK}" '
                f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(target_lines[1], 36))}</text>'
            )

        finding_txt = _truncate(str(chk.get("finding", "")), 66)
        rec_txt = _truncate(str(chk.get("recommendation", "")), 66)
        lines.append(
            f'    <text x="824" y="{cy - 4:.1f}" font-size="9.4" font-weight="600" fill="{INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(finding_txt)}</text>'
        )
        lines.append(
            f'    <text x="824" y="{cy + 12:.1f}" font-size="8.9" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(rec_txt)}</text>'
        )
    lines.append("  </g>")

    # === FOOTER KEY & CAVEAT ===
    lines.append('  <g class="footer-key">')
    lines.append(
        f'    <rect x="40" y="{footer_y:.1f}" width="1200" height="{footer_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    key_items = [
        (PASS_GREEN, "PASS: Meets ergonomic benchmark"),
        (AMBER, "ADVISORY: Accessible, reach or thermal review"),
        (RUST, "FAIL: Clearance or collision issue"),
        (SAGE, "N/A: Feature not present in spec"),
    ]
    for idx, (kcol, klbl) in enumerate(key_items):
        kx = 58.0 + idx * 292.0
        ky = footer_y + 24.0
        lines.append(f'    <rect x="{kx:.1f}" y="{ky - 6:.1f}" width="18" height="12" rx="3" fill="{kcol}"/>')
        lines.append(
            f'    <text x="{kx + 26:.1f}" y="{ky + 3.5:.1f}" font-size="9.4" fill="{INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(klbl)}</text>'
        )
    lines.append(
        f'    <line x1="56" y1="{footer_y + 44:.1f}" x2="1224" y2="{footer_y + 44:.1f}" stroke="{SAGE}" stroke-width="0.8"/>'
    )
    lines.append(
        f'    <rect x="56" y="{footer_y + 58:.1f}" width="138" height="24" rx="4" fill="{AMBER}"/>'
    )
    lines.append(
        f'    <text x="125" y="{footer_y + 73.5:.1f}" text-anchor="middle" font-size="8.6" font-weight="700" '
        f'letter-spacing="0.5" fill="{PAPER_CARD}" font-family="system-ui, -apple-system, sans-serif">ADVISORY PRE-CHECK</text>'
    )
    caveat_lines = _wrap_text(caveat, 118)[:2]
    for i, cline in enumerate(caveat_lines):
        lines.append(
            f'    <text x="208" y="{footer_y + 68 + i * 16:.1f}" font-size="9.5" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(cline)}</text>'
        )
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
