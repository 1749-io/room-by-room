"""Pure-Python Lighting, Electrical, Plumbing & Ventilation Pre-Check Engine.

Evaluates any declarative `house_spec` v1 JSON dictionary with zero external
dependencies beyond the Python 3.11+ standard library and `room_by_room`
internal modules, emitting structured MEP engineering schedules and a crisp
architectural Reflected Ceiling & Wet-Zone Plan SVG.

All calculations are design-stage pre-checks intended to brief a qualified
electrician (Part P / BS 7671 / NEC), plumber, or M&E designer, and never
replace a certified installation design.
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
    RoomModel,
    parse_house_spec,
)

# Room by Room brand palette (plus translucent wet-zone blue)
PAPER = "#f6f3eb"
PAPER_CARD = "#fbf9f4"
FOREST = "#163c32"
INK = "#1f332c"
MUTED_INK = "#4c5f58"
PASS_GREEN = "#205d48"
AMBER = "#c88a3b"
RUST = "#a6462b"
SAGE = "#8fa396"
WALL_FILL = "#d8e0da"
GLASS_FILL = "#cfe0dc"
WET_BLUE = "#2b6e9e"

MEP_CAVEAT = (
    "Design-stage MEP pre-check only, prepared to brief a qualified electrician "
    "(Part P / BS 7671 / NEC), plumber, or M&E designer. Indicative calculations "
    "from modelled geometry never replace a certified installation design, site "
    "survey, circuit calculation, or statutory Building Regulations / code sign-off."
)

# Lighting lumen-method engineering constants (CIBSE SLL / IES)
UTILISATION_FACTOR = 0.65
MAINTENANCE_FACTOR = 0.80
DOWNLIGHT_LUMENS = 600
PENDANT_DEFAULT_LUMENS = 800
LED_EFFICACY_LM_PER_W = 100.0

# Ventilation conversion factor (1 l/s = 2.11888 CFM)
LS_TO_CFM = 2.11888

# Plumbing fall and unvented branch run limits (BS EN 12056-2 / Approved Document H)
WASTE_40MM_FALL_MM_PER_M = 25.0       # 1:40 gradient
WASTE_40MM_MAX_RUN_M = 3.0            # 3.0 m max unvented 40 mm branch
SOIL_110MM_MIN_FALL_MM_PER_M = 12.5   # 1:80 minimum gradient
SOIL_110MM_PREF_FALL_MM_PER_M = 25.0  # 1:40 preferred self-cleansing gradient
SOIL_110MM_MAX_RUN_M = 6.0            # 6.0 m max unvented single-WC branch

# Bathroom BS 7671 Section 701 wet-zone dimensions (mm)
ZONE_1_HEIGHT_MM = 2250.0
ZONE_2_OFFSET_MM = 600.0
SOCKET_EXCLUSION_RADIUS_MM = 3000.0
OPEN_WETROOM_ZONE1_RADIUS_MM = 1200.0

# CIBSE / IES residential room lighting benchmarks
LIGHTING_BENCHMARKS: dict[str, dict[str, Any]] = {
    "kitchen": {
        "ambient_lux": 300,
        "task_lux": 500,
        "task_surface": "worktop",
        "kelvin": "3000K-4000K",
        "ip_rating": "IP20 (IP44 near sink)",
    },
    "kitchen_dining": {
        "ambient_lux": 300,
        "task_lux": 500,
        "task_surface": "worktop",
        "kelvin": "3000K-4000K",
        "ip_rating": "IP20 (IP44 near sink)",
    },
    "dining": {
        "ambient_lux": 150,
        "task_lux": 200,
        "task_surface": "dining table",
        "kelvin": "2700K",
        "ip_rating": "IP20",
    },
    "living": {
        "ambient_lux": 150,
        "task_lux": 300,
        "task_surface": "reading / seating",
        "kelvin": "2700K",
        "ip_rating": "IP20",
    },
    "bathroom": {
        "ambient_lux": 200,
        "task_lux": 300,
        "task_surface": "vanity mirror",
        "kelvin": "3000K",
        "ip_rating": "IP44+",
    },
    "bedroom": {
        "ambient_lux": 100,
        "task_lux": 300,
        "task_surface": "bedside reading",
        "kelvin": "2700K",
        "ip_rating": "IP20",
    },
    "study": {
        "ambient_lux": 400,
        "task_lux": 500,
        "task_surface": "desk",
        "kelvin": "3500K-4000K",
        "ip_rating": "IP20",
    },
    "conservatory": {
        "ambient_lux": 150,
        "task_lux": None,
        "task_surface": None,
        "kelvin": "2700K",
        "ip_rating": "IP20",
    },
    "hallway": {
        "ambient_lux": 100,
        "task_lux": None,
        "task_surface": None,
        "kelvin": "2700K",
        "ip_rating": "IP20",
    },
    "utility": {
        "ambient_lux": 200,
        "task_lux": 300,
        "task_surface": "laundry worktop",
        "kelvin": "4000K",
        "ip_rating": "IP44",
    },
    "generic": {
        "ambient_lux": 150,
        "task_lux": None,
        "task_surface": None,
        "kelvin": "3000K",
        "ip_rating": "IP20",
    },
}

BATHROOM_CATEGORIES: set[str] = {
    "bathroom",
    "wetroom",
    "ensuite",
    "en_suite",
    "shower_room",
    "wc",
    "cloakroom",
}
KITCHEN_CATEGORIES: set[str] = {"kitchen", "kitchen_dining", "kitchen_diner"}

WET_ZONE_SOURCE_ASSETS: set[str] = {"bathtub", "walk_in_shower", "shower"}
WC_ASSETS: set[str] = {"toilet"}
WASTE_40MM_ASSETS: set[str] = {
    "kitchen_sink_unit",
    "kitchen_run",
    "dishwasher",
    "bathtub",
    "walk_in_shower",
    "shower",
    "vanity_unit",
    "basin",
    "sink",
    "utility_sink",
    "washing_machine",
    "washer_dryer",
    "bidet",
}
WET_FIXTURE_ASSETS: set[str] = WC_ASSETS | WASTE_40MM_ASSETS

COOKER_HOB_ASSETS: set[str] = {"range_cooker", "cooker", "hob"}
OVEN_ASSETS: set[str] = {"oven", "built_in_oven"}
FRIDGE_ASSETS: set[str] = {"fridge_freezer", "fridge"}
DISHWASHER_ASSETS: set[str] = {"dishwasher"}
TOWEL_RAIL_ASSETS: set[str] = {"towel_rail"}
LAUNDRY_ASSETS: set[str] = {"washing_machine", "tumble_dryer", "washer_dryer"}
PENDANT_ASSETS: set[str] = {"pendant"}
KITCHEN_WORKTOP_ASSETS: set[str] = {
    "kitchen_run",
    "kitchen_base_unit",
    "kitchen_sink_unit",
    "kitchen_island",
}

ROOM_TINTS: dict[str, str] = {
    "kitchen": "#efeae0",
    "dining": "#f3ede0",
    "kitchen_dining": "#f1ece0",
    "conservatory": "#e7f0ea",
    "living": "#f2ece2",
    "hallway": "#ece7dc",
    "bedroom": "#f1eee6",
    "bathroom": "#e7eff0",
    "utility": "#eae8e2",
    "study": "#eeebe3",
    "generic": "#f1ede4",
}


# ---------------------------------------------------------------------------
# Pure-Python 2D geometry helpers
# ---------------------------------------------------------------------------


def _ls_to_cfm(ls: float) -> int:
    return int(round(ls * LS_TO_CFM))


def _norm_category(category: str) -> str:
    key = category.strip().lower()
    if key in BATHROOM_CATEGORIES:
        return "bathroom"
    if key in {"kitchen_diner", "kitchen_dining"}:
        return "kitchen_dining"
    if key in {"home_office", "office", "study"}:
        return "study"
    if key in {"hall", "hallway", "corridor", "landing"}:
        return "hallway"
    if key in {"lounge", "living", "sitting_room"}:
        return "living"
    return key if key in LIGHTING_BENCHMARKS else "generic"


def _item_text(item: FurnitureModel) -> str:
    finish_keys = " ".join(item.finishes.keys())
    return f"{item.name} {item.notes} {finish_keys}".lower()


def _item_has_hob(item: FurnitureModel, room_has_standalone_cooker: bool) -> bool:
    if item.asset in COOKER_HOB_ASSETS:
        return True
    txt = _item_text(item)
    if item.asset == "kitchen_run":
        if not room_has_standalone_cooker:
            return True
        return any(tok in txt for tok in ("hob", "cooker", "range"))
    if item.asset == "kitchen_base_unit":
        return any(tok in txt for tok in ("hob", "cooker", "range"))
    return False


def _item_has_built_in_oven(item: FurnitureModel) -> bool:
    if item.asset in OVEN_ASSETS:
        return True
    if item.asset == "kitchen_tall_unit":
        txt = _item_text(item)
        return "oven" in txt
    return False


def _point_to_segment_closest(
    pt: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> tuple[float, tuple[float, float]]:
    """Return `(distance_mm, closest_point_mm)` from `pt` to segment `a -> b`."""
    px, py = pt
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    seg_len2 = dx * dx + dy * dy
    if seg_len2 <= geom.EPS:
        return (math.hypot(px - ax, py - ay), (ax, ay))
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len2))
    cx = ax + t * dx
    cy = ay + t * dy
    return (math.hypot(px - cx, py - cy), (cx, cy))


def _point_to_polygon_distance(
    pt: tuple[float, float],
    poly: Sequence[tuple[float, float]],
) -> float:
    """Return minimum Euclidean distance (mm) from `pt` to `poly` (0.0 if inside)."""
    if len(poly) < 3:
        return float("inf")
    if geom.point_in_polygon(pt, poly):
        return 0.0
    best = float("inf")
    n = len(poly)
    for i in range(n):
        d, _ = _point_to_segment_closest(pt, poly[i], poly[(i + 1) % n])
        if d < best:
            best = d
    return best


def _orient(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _is_convex_ccw(poly: Sequence[tuple[float, float]]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        if _orient(poly[i], poly[(i + 1) % n], poly[(i + 2) % n]) < -1e-4:
            return False
    return True


def _clip_polygon_to_convex(
    subject: Sequence[tuple[float, float]],
    clip: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Clip a polygon against a CCW convex polygon using Sutherland-Hodgman."""
    output = list(geom.ensure_ccw(subject))
    clip_pts = geom.ensure_ccw(clip)
    if len(output) < 3 or len(clip_pts) < 3:
        return []

    def inside(pt: tuple[float, float], cp1: tuple[float, float], cp2: tuple[float, float]) -> bool:
        return _orient(cp1, cp2, pt) >= -1e-5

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
            return []
        s = input_list[-1]
        for e in input_list:
            if inside(e, cp1, cp2):
                if not inside(s, cp1, cp2):
                    output.append(intersection(s, e, cp1, cp2))
                output.append(e)
            elif inside(s, cp1, cp2):
                output.append(intersection(s, e, cp1, cp2))
            s = e

    cleaned: list[tuple[float, float]] = []
    for pt in output:
        rpt = geom.round_pt(pt, 1)
        if not cleaned or math.hypot(rpt[0] - cleaned[-1][0], rpt[1] - cleaned[-1][1]) > 0.5:
            cleaned.append(rpt)
    if len(cleaned) >= 2 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= 0.5:
        cleaned.pop()
    return cleaned if len(cleaned) >= 3 else []


def _clip_to_room(
    poly: Sequence[tuple[float, float]],
    room: RoomModel,
) -> list[tuple[float, float]]:
    if _is_convex_ccw(room.polygon_mm):
        return _clip_polygon_to_convex(poly, room.polygon_mm)
    x0, y0, x1, y1 = room.bounds_mm
    return _clip_polygon_to_convex(poly, geom.rect_polygon(x0, y0, x1, y1))


def _room_edge_name(room: RoomModel, idx: int) -> str:
    if room.rect_mm is not None:
        # geom.rect_polygon returns CCW: south(0), east(1), north(2), west(3)
        return ("south", "east", "north", "west")[idx % 4]
    return f"edge_{idx}"


def _extract_external_wall_segments(
    house: CompiledHouse,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Return inner-face wall segments that face the building exterior."""
    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
    probe_dists = (
        40.0,
        house.internal_wall_thickness_mm + 60.0,
        house.wall_thickness_mm + 120.0,
    )

    for room in house.rooms:
        pts = room.polygon_mm
        n = len(pts)
        other_rooms = [r for r in house.rooms if r.id != room.id]
        for idx in range(n):
            if _room_edge_name(room, idx) in room.open_edges:
                continue
            p0 = pts[idx]
            p1 = pts[(idx + 1) % n]
            edge_len = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if edge_len <= geom.EPS:
                continue
            tx = (p1[0] - p0[0]) / edge_len
            ty = (p1[1] - p0[1]) / edge_len
            # Outward normal for CCW polygon is (ty, -tx)
            nx, ny = ty, -tx
            steps = max(1, int(math.ceil(edge_len / 200.0)))
            run_start: tuple[float, float] | None = None
            run_end: tuple[float, float] | None = None
            for s in range(steps):
                t0 = s / steps
                t1 = (s + 1) / steps
                tm = 0.5 * (t0 + t1)
                mx = p0[0] + tm * (p1[0] - p0[0])
                my = p0[1] + tm * (p1[1] - p0[1])
                faces_other = False
                for d in probe_dists:
                    probe = (mx + nx * d, my + ny * d)
                    if any(geom.point_in_polygon(probe, other.polygon_mm) for other in other_rooms):
                        faces_other = True
                        break
                seg_a = (p0[0] + t0 * (p1[0] - p0[0]), p0[1] + t0 * (p1[1] - p0[1]))
                seg_b = (p0[0] + t1 * (p1[0] - p0[0]), p0[1] + t1 * (p1[1] - p0[1]))
                if not faces_other:
                    if run_start is None:
                        run_start = seg_a
                    run_end = seg_b
                else:
                    if run_start is not None and run_end is not None:
                        segments.append((geom.round_pt(run_start, 1), geom.round_pt(run_end, 1)))
                        run_start = None
                        run_end = None
            if run_start is not None and run_end is not None:
                segments.append((geom.round_pt(run_start, 1), geom.round_pt(run_end, 1)))

    if not segments:
        x0, y0, x1, y1 = house.bounds_mm
        rect = geom.rect_polygon(x0, y0, x1, y1)
        for i in range(4):
            segments.append((rect[i], rect[(i + 1) % 4]))
    return segments


def _room_max_distance_from_polygons(
    room: RoomModel,
    zone1_polys: Sequence[Sequence[tuple[float, float]]],
) -> float:
    """Compute the maximum achievable horizontal distance (mm) inside `room` from Zone 1."""
    if not zone1_polys:
        return float("inf")

    sample_pts: list[tuple[float, float]] = list(room.polygon_mm)
    pts = room.polygon_mm
    n = len(pts)
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        edge_len = math.hypot(b[0] - a[0], b[1] - a[1])
        steps = max(2, int(math.ceil(edge_len / 100.0)))
        for s in range(1, steps):
            frac = s / steps
            sample_pts.append((a[0] + frac * (b[0] - a[0]), a[1] + frac * (b[1] - a[1])))

    best_max = 0.0
    for sp in sample_pts:
        d_min = min(_point_to_polygon_distance(sp, zp) for zp in zone1_polys)
        if d_min > best_max:
            best_max = d_min
    return round(best_max, 1)


def _pick_orthogonal_elbow(
    start: tuple[float, float],
    target: tuple[float, float],
    room: RoomModel | None,
    all_rooms: Sequence[RoomModel],
) -> tuple[float, float]:
    """Choose a neat L-bend waypoint inside the building for orthogonal pipe routing."""
    fx, fy = start
    tx, ty = target
    if abs(fx - tx) <= 1.0 or abs(fy - ty) <= 1.0:
        return (round(tx, 1), round(ty, 1))

    cand_a = (round(tx, 1), round(fy, 1))
    cand_b = (round(fx, 1), round(ty, 1))

    def score(pt: tuple[float, float]) -> tuple[int, float]:
        in_own = 2 if (room is not None and geom.point_in_polygon(pt, room.polygon_mm)) else 0
        in_any = 1 if any(geom.point_in_polygon(pt, r.polygon_mm) for r in all_rooms) else 0
        ref = room.centroid_mm if room is not None else ((fx + tx) / 2.0, (fy + ty) / 2.0)
        dist_ref = math.hypot(pt[0] - ref[0], pt[1] - ref[1])
        return (in_own + in_any, -dist_ref)

    return cand_a if score(cand_a) >= score(cand_b) else cand_b


def _parse_soil_stack_mm(spec: dict[str, Any]) -> tuple[float, float] | None:
    raw = spec.get("soil_stack_mm")
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise ValueError("soil_stack_mm must be a 2-element [x_mm, y_mm] coordinate list")
    vals: list[float] = []
    for idx, val in enumerate(raw):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            raise ValueError(f"soil_stack_mm[{idx}] must be a finite number")
        vals.append(round(float(val), 1))
    return (vals[0], vals[1])


# ---------------------------------------------------------------------------
# Wet-Zone Analysis (BS 7671 Section 701 / NEC 406.9 & 410.10)
# ---------------------------------------------------------------------------


def _analyse_wet_zones(house: CompiledHouse) -> list[dict[str, Any]]:
    wet_zones: list[dict[str, Any]] = []

    for room in house.rooms:
        room_items = [f for f in house.furniture if f.room_id == room.id]
        sources = [f for f in room_items if f.asset in WET_ZONE_SOURCE_ASSETS]
        is_bathroom = _norm_category(room.category) == "bathroom"
        if not is_bathroom and not sources:
            continue

        zone1_polys: list[list[tuple[float, float]]] = []
        fixture_zones: list[dict[str, Any]] = []

        for src in sources:
            z0_poly = _clip_to_room(src.footprint_mm, room)
            if not z0_poly:
                z0_poly = [geom.round_pt(p, 1) for p in src.footprint_mm]
            z1_poly = list(z0_poly)
            zone1_polys.append(z1_poly)

            w_mm, d_mm, h_mm = src.size_mm
            z2_raw = geom.oriented_rect_polygon(
                src.centre_mm,
                w_mm + 2.0 * ZONE_2_OFFSET_MM,
                d_mm + 2.0 * ZONE_2_OFFSET_MM,
                src.yaw_deg,
            )
            z2_poly = _clip_to_room(z2_raw, room)
            if not z2_poly:
                z2_poly = [geom.round_pt(p, 1) for p in z2_raw]

            is_open_shower = src.asset in {"walk_in_shower", "shower"}
            zone0_h = float(src.options.get("tray_mm", 50.0)) if is_open_shower else min(h_mm, 560.0)
            open_radius = OPEN_WETROOM_ZONE1_RADIUS_MM if is_open_shower else None

            z1_rule = (
                "Above bath/shower basin to 2.25 m (or fixed shower head height); min IPX4 "
                "(IPX5 where water jets used) and 30 mA RCD protection."
            )
            if is_open_shower:
                z1_rule += (
                    " For basinless walk-in wetrooms, BS 7671 Reg 701.32.3 extends Zone 1 "
                    "to 1.20 m horizontal radius from the fixed water outlet."
                )

            fixture_zones.append(
                {
                    "fixture_id": src.id,
                    "fixture_name": src.name,
                    "asset": src.asset,
                    "centre_mm": [round(src.centre_mm[0], 1), round(src.centre_mm[1], 1)],
                    "zone_0": {
                        "polygon_mm": [[p[0], p[1]] for p in z0_poly],
                        "height_mm": round(zone0_h, 1),
                        "min_ip": "IPX7",
                        "rule": "Inside bath tub or shower basin: IPX7 minimum, SELV max 12V AC / 30V DC only.",
                    },
                    "zone_1": {
                        "polygon_mm": [[p[0], p[1]] for p in z1_poly],
                        "height_mm": ZONE_1_HEIGHT_MM,
                        "min_ip": "IPX4",
                        "open_wetroom_radius_mm": open_radius,
                        "rule": z1_rule,
                    },
                    "zone_2": {
                        "polygon_mm": [[p[0], p[1]] for p in z2_poly],
                        "offset_mm": ZONE_2_OFFSET_MM,
                        "height_mm": ZONE_1_HEIGHT_MM,
                        "min_ip": "IPX4",
                        "rule": (
                            "0.60 m horizontally outside Zone 1 to 2.25 m height: min IPX4 "
                            "(IP44+ luminaires, fans, or BS EN 61558-2-5 shaver supply unit)."
                        ),
                    },
                }
            )

        if zone1_polys:
            max_dist_mm = _room_max_distance_from_polygons(room, zone1_polys)
            sockets_prohibited = max_dist_mm < SOCKET_EXCLUSION_RADIUS_MM
        else:
            max_dist_mm = None
            sockets_prohibited = False

        if not zone1_polys:
            socket_summary = (
                "WC / cloakroom without bath or shower: standard BS 7671 Section 701 bath/shower "
                "zones do not apply; maintain >= 300 mm separation from hand basin and 30 mA RCD."
            )
        elif sockets_prohibited:
            socket_summary = (
                f"Standard 13A UK sockets are PROHIBITED in {room.name} under BS 7671 Reg 701.512.3: "
                f"maximum horizontal distance from bath/shower Zone 1 edge is {max_dist_mm / 1000.0:.2f} m "
                f"(< 3.00 m required). Fit a shaver supply unit to BS EN 61558-2-5 only."
            )
        else:
            socket_summary = (
                f"BS 7671 Reg 701.512.3 allows a 30 mA RCD-protected 13A socket only >= 3.00 m "
                f"horizontally from bath/shower Zone 1 edge (max available in room: "
                f"{max_dist_mm / 1000.0:.2f} m); fit a BS EN 61558-2-5 shaver supply unit near the vanity."
            )
        if house.market == "US" and zone1_polys:
            socket_summary += (
                " For US NEC 210.52(D) / 406.9(C), a dedicated 20A GFCI receptacle is required "
                "within 915 mm (36 in) of the basin edge and outside the tub/shower footprint."
            )

        # Check secondary electrical items in the wet room against Zone 1 / Zone 2
        equipment_checks: list[dict[str, Any]] = []
        for item in room_items:
            if item.asset in WET_ZONE_SOURCE_ASSETS:
                continue
            if item.asset not in {"towel_rail", "wall_mirror", "vanity_unit", "pendant", "wall_lamp"}:
                continue
            if not zone1_polys:
                continue
            dist_z1 = round(min(_point_to_polygon_distance(item.centre_mm, zp) for zp in zone1_polys), 1)
            if dist_z1 <= 1.0:
                zone_tag = "Zone 1"
                min_ip = "IPX4 (IP65 preferred)"
                adv = f"{item.name} sits within Zone 1; relocate outside Zone 1 or specify SELV / IP65 rated equipment."
            elif dist_z1 <= ZONE_2_OFFSET_MM:
                zone_tag = "Zone 2"
                min_ip = "IPX4 (IP44+)"
                adv = f"{item.name} sits within Zone 2 ({dist_z1:.0f} mm from Zone 1); specify IP44+ rated fitting on 30 mA RCD."
            else:
                zone_tag = "Outside Zones"
                min_ip = "IP44 recommended"
                adv = (
                    f"{item.name} sits outside Zone 2 ({dist_z1:.0f} mm from Zone 1); "
                    "suitable for IP44+ accessory or FCU isolator (verify 3.0 m rule for sockets)."
                )
            equipment_checks.append(
                {
                    "fixture_id": item.id,
                    "fixture_name": item.name,
                    "asset": item.asset,
                    "zone": zone_tag,
                    "min_ip": min_ip,
                    "distance_to_zone1_mm": dist_z1,
                    "advisory": adv,
                }
            )

        wet_zones.append(
            {
                "room_id": room.id,
                "room_name": room.name,
                "ceiling_mm": round(room.ceiling_mm, 1),
                "max_distance_from_zone1_mm": max_dist_mm,
                "socket_exclusion_radius_mm": SOCKET_EXCLUSION_RADIUS_MM,
                "standard_13a_sockets_prohibited": sockets_prohibited,
                "shaver_supply_standard": "BS EN 61558-2-5",
                "socket_rule_summary": socket_summary,
                "fixtures": fixture_zones,
                "equipment_checks": equipment_checks,
            }
        )

    return wet_zones


# ---------------------------------------------------------------------------
# Lighting & Illuminance Pre-Check (CIBSE SLL / IES)
# ---------------------------------------------------------------------------


def _choose_downlight_grid(
    room: RoomModel,
    min_count: int,
    pendants: Sequence[dict[str, Any]],
) -> tuple[int, int, list[tuple[float, float]]]:
    """Choose an evenly proportioned `(cols, rows)` ceiling grid meeting `min_count`.

    Evaluates candidate grids after filtering points outside `room.polygon_mm`
    and within 320 mm of any modelled pendant canopy, preferring near-square
    spacing without unnecessary over-lighting or missing grid holes.
    """
    if min_count <= 0:
        return (0, 0, [])

    x0, y0, x1, y1 = room.bounds_mm
    w = max(500.0, x1 - x0)
    d = max(500.0, y1 - y0)

    best_choice: tuple[int, int, list[tuple[float, float]]] | None = None
    best_cost = float("inf")

    max_cols = min(max(min_count + 3, 6), 16)
    for cols in range(1, max_cols + 1):
        base_rows = int(math.ceil(min_count / cols))
        for rows in (base_rows, base_rows + 1):
            if rows < 1 or rows > 16:
                continue
            pts: list[tuple[float, float]] = []
            dropped_for_pendant = 0
            for j in range(rows):
                py = y0 + (j + 0.5) * (d / rows)
                for i in range(cols):
                    px = x0 + (i + 0.5) * (w / cols)
                    if not geom.point_in_polygon((px, py), room.polygon_mm):
                        continue
                    if any(
                        math.hypot(px - p["centre_mm"][0], py - p["centre_mm"][1]) < 320.0
                        for p in pendants
                    ):
                        dropped_for_pendant += 1
                        continue
                    pts.append((px, py))
            if len(pts) < min_count:
                continue
            sx = w / cols
            sy = d / rows
            aspect_pen = abs(math.log(max(sx, 1.0) / max(sy, 1.0)))
            excess_pen = 0.85 * (len(pts) - min_count) / max(1, min_count)
            hole_pen = 0.25 * dropped_for_pendant
            spacing_pen = 0.0
            if min(sx, sy) < 650.0:
                spacing_pen += 0.35
            if max(sx, sy) > 2200.0:
                spacing_pen += 0.25
            cost = aspect_pen + excess_pen + hole_pen + spacing_pen
            if cost < best_cost - 1e-9:
                best_cost = cost
                best_choice = (cols, rows, pts)

    if best_choice is not None:
        return best_choice

    # Safe fallback for tiny / unusual polygons
    cx, cy = room.centroid_mm
    return (1, 1, [(cx, cy)])


def _point_wet_zone_rating(
    pt: tuple[float, float],
    ceiling_mm: float,
    room_wet_zone: dict[str, Any] | None,
    is_bathroom: bool,
) -> tuple[str, str | None]:
    """Return `(ip_rating, wet_zone_label)` for a ceiling downlight at `pt`."""
    if not is_bathroom and room_wet_zone is None:
        return ("IP20", None)
    if room_wet_zone is not None:
        for fz in room_wet_zone["fixtures"]:
            z1_poly = [(p[0], p[1]) for p in fz["zone_1"]["polygon_mm"]]
            if geom.point_in_polygon(pt, z1_poly):
                if ceiling_mm <= ZONE_1_HEIGHT_MM:
                    return ("IP65", "Zone 1")
                return ("IP65", "Above Zone 1 (>2.25 m)")
        for fz in room_wet_zone["fixtures"]:
            z2_poly = [(p[0], p[1]) for p in fz["zone_2"]["polygon_mm"]]
            if geom.point_in_polygon(pt, z2_poly):
                if ceiling_mm <= ZONE_1_HEIGHT_MM:
                    return ("IP44", "Zone 2")
                return ("IP44", "Above Zone 2 (>2.25 m)")
    return ("IP44", "Bathroom Outside Zones")


def _analyse_lighting(
    house: CompiledHouse,
    wet_zones: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    wet_zone_by_room = {wz["room_id"]: wz for wz in wet_zones}
    room_reports: list[dict[str, Any]] = []
    uf_mf = UTILISATION_FACTOR * MAINTENANCE_FACTOR

    for room in house.rooms:
        norm_cat = _norm_category(room.category)
        bench = LIGHTING_BENCHMARKS[norm_cat]
        is_bathroom = norm_cat == "bathroom" or room.id in wet_zone_by_room
        room_items = [f for f in house.furniture if f.room_id == room.id]

        target_ambient_lux = int(bench["ambient_lux"])
        target_task_lux = bench["task_lux"]
        kelvin = str(bench["kelvin"])
        ip_rating = "IP44+" if is_bathroom else str(bench["ip_rating"])

        required_lumens = int(math.ceil((room.area_m2 * target_ambient_lux) / uf_mf))

        # Account for modelled overhead pendant fixtures
        pendants_out: list[dict[str, Any]] = []
        pendant_lumens_total = 0
        for item in room_items:
            if item.asset not in PENDANT_ASSETS:
                continue
            raw_lm = item.options.get("lumens")
            if isinstance(raw_lm, (int, float)) and not isinstance(raw_lm, bool) and raw_lm > 0:
                lm = int(round(float(raw_lm)))
            else:
                lm = PENDANT_DEFAULT_LUMENS
            led_w = round(lm / LED_EFFICACY_LM_PER_W, 1)
            pendant_lumens_total += lm
            pendants_out.append(
                {
                    "id": item.id,
                    "name": item.name,
                    "centre_mm": [round(item.centre_mm[0], 1), round(item.centre_mm[1], 1)],
                    "lumens": lm,
                    "watts": led_w,
                }
            )

        remaining_lumens = max(0, required_lumens - pendant_lumens_total)
        min_downlights = int(math.ceil(remaining_lumens / DOWNLIGHT_LUMENS)) if remaining_lumens > 0 else 0

        x0, y0, x1, y1 = room.bounds_mm
        rw = max(500.0, x1 - x0)
        rd = max(500.0, y1 - y0)

        cols, rows, grid_pts = _choose_downlight_grid(room, min_downlights, pendants_out)
        sx = round(rw / cols, 1) if cols > 0 else 0.0
        sy = round(rd / rows, 1) if rows > 0 else 0.0
        room_wz = wet_zone_by_room.get(room.id)
        downlights_out: list[dict[str, Any]] = []
        for px, py in grid_pts:
            dl_ip, dl_zone = _point_wet_zone_rating((px, py), room.ceiling_mm, room_wz, is_bathroom)
            downlights_out.append(
                {
                    "x_mm": round(px, 1),
                    "y_mm": round(py, 1),
                    "lumens": DOWNLIGHT_LUMENS,
                    "ip_rating": dl_ip,
                    "wet_zone": dl_zone,
                }
            )

        delivered_lumens = len(downlights_out) * DOWNLIGHT_LUMENS + pendant_lumens_total
        achieved_lux = round((delivered_lumens * uf_mf) / max(room.area_m2, 0.01), 1)
        ambient_load_w = round(delivered_lumens / LED_EFFICACY_LM_PER_W, 1)

        # Task lighting recommendations and load estimate
        task_notes: list[str] = []
        task_load_w = 0.0

        worktop_items = [f for f in room_items if f.asset in KITCHEN_WORKTOP_ASSETS]
        if norm_cat in {"kitchen", "kitchen_dining"} or worktop_items:
            worktop_run_m = sum(max(f.size_mm[0], f.size_mm[1]) / 1000.0 for f in worktop_items)
            strip_m = max(1.5, min(worktop_run_m, 6.0)) if worktop_items else 2.5
            strip_w = round(strip_m * 10.0, 1)
            task_load_w += strip_w
            task_notes.append(
                f"Provide 500 lux worktop task lighting (3000K-4000K under-cabinet LED strip, approx {strip_m:.1f} m / {strip_w:.0f} W)."
            )

        has_desk = any(f.asset == "desk" for f in room_items)
        if norm_cat == "study" or has_desk:
            task_load_w += 10.0
            task_notes.append(
                "Provide 400-500 lux glare-free desk task lighting (3500K-4000K) with high CRI (>= 90)."
            )

        if is_bathroom:
            has_vanity_or_mirror = any(f.asset in {"vanity_unit", "wall_mirror"} for f in room_items)
            if has_vanity_or_mirror:
                task_load_w += 12.0
                task_notes.append(
                    "Provide IP44+ illuminated vanity mirror or vertical side sconces (300 lux facial task, 3000K, CRI >= 90)."
                )
            if room.ceiling_mm <= ZONE_1_HEIGHT_MM:
                task_notes.append(
                    f"Ceiling height ({room.ceiling_mm:.0f} mm) is <= 2,250 mm: luminaires above bath/shower lie in Zone 1 (min IPX4, IP65 fire-rated recommended)."
                )
            else:
                task_notes.append(
                    "Specify IP44+ / IP65 fire-rated LED downlights across wetroom ceiling on 30 mA RCD lighting circuit."
                )

        if pendants_out:
            task_notes.append(
                f"Accounts for {len(pendants_out)} modelled pendant fixture(s) ({pendant_lumens_total:,} lm) on separate dimmed switch gang."
            )

        total_load_w = round(ambient_load_w + task_load_w, 1)
        lpd = round(ambient_load_w / max(room.area_m2, 0.01), 2)

        room_reports.append(
            {
                "room_id": room.id,
                "room_name": room.name,
                "category": room.category,
                "normalised_category": norm_cat,
                "area_m2": room.area_m2,
                "ceiling_mm": round(room.ceiling_mm, 1),
                "target_ambient_lux": target_ambient_lux,
                "target_task_lux": target_task_lux,
                "kelvin": kelvin,
                "ip_rating": ip_rating,
                "required_lumens": required_lumens,
                "pendant_count": len(pendants_out),
                "pendant_lumens": pendant_lumens_total,
                "pendants": pendants_out,
                "downlight_grid": {
                    "cols": cols,
                    "rows": rows,
                    "count": len(downlights_out),
                    "spacing_x_mm": sx,
                    "spacing_y_mm": sy,
                },
                "downlights": downlights_out,
                "delivered_lumens": delivered_lumens,
                "achieved_lux": achieved_lux,
                "ambient_load_w": ambient_load_w,
                "task_load_w": round(task_load_w, 1),
                "total_load_w": total_load_w,
                "power_density_w_per_m2": lpd,
                "task_notes": task_notes,
            }
        )

    return {
        "assumptions": {
            "utilisation_factor": UTILISATION_FACTOR,
            "maintenance_factor": MAINTENANCE_FACTOR,
            "downlight_lumens": DOWNLIGHT_LUMENS,
            "pendant_default_lumens": PENDANT_DEFAULT_LUMENS,
            "led_efficacy_lm_per_w": LED_EFFICACY_LM_PER_W,
        },
        "rooms": room_reports,
    }


# ---------------------------------------------------------------------------
# Electrical Circuits & Socket Pre-Check (BS 7671 / NEC)
# ---------------------------------------------------------------------------


def _analyse_electrical(
    house: CompiledHouse,
    wet_zones: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    wet_zone_by_room = {wz["room_id"]: wz for wz in wet_zones}
    is_us = house.market in {"US", "CA"}
    standards_note = (
        "NEC (NFPA 70) branch-circuit / GFCI / AFCI guidance alongside BS 7671 wet-zone cross-check."
        if is_us
        else "BS 7671:2018+A2 (IET Wiring Regulations) & Building Regulations Part P pre-check."
    )

    room_elec: list[dict[str, Any]] = []
    dedicated_circuits: list[dict[str, Any]] = []
    total_double_sockets = 0
    total_shaver_units = 0

    for room in house.rooms:
        norm_cat = _norm_category(room.category)
        room_items = [f for f in house.furniture if f.room_id == room.id]
        room_wz = wet_zone_by_room.get(room.id)
        is_bathroom = norm_cat == "bathroom" or room_wz is not None

        has_standalone_cooker = any(f.asset in COOKER_HOB_ASSETS for f in room_items)
        has_kitchen_zone = norm_cat in {"kitchen", "kitchen_dining"} or any(
            f.asset in (KITCHEN_WORKTOP_ASSETS | COOKER_HOB_ASSETS | FRIDGE_ASSETS | DISHWASHER_ASSETS)
            for f in room_items
        )
        has_desk = any(f.asset == "desk" for f in room_items)
        has_tv = any(f.asset == "tv_unit" for f in room_items)
        has_bed = any(f.asset in {"double_bed", "single_bed", "bunk_bed"} for f in room_items)

        socket_notes: list[str] = []
        sockets_prohibited = False
        shaver_units = 0

        if is_bathroom:
            sockets_prohibited = bool(room_wz["standard_13a_sockets_prohibited"]) if room_wz else False
            if sockets_prohibited:
                double_sockets = 0
                shaver_units = 1
                socket_notes.append(
                    "Standard 13A UK sockets PROHIBITED (< 3.0 m from bath/shower Zone 1); fit 1x shaver supply unit (BS EN 61558-2-5)."
                )
            else:
                # Even in large bathrooms, avoid standard sockets unless > 3.0 m from Zone 1
                double_sockets = 0 if (room_wz and room_wz["fixtures"]) else 0
                shaver_units = 1
                if room_wz and room_wz["fixtures"]:
                    socket_notes.append(
                        "1x BS EN 61558-2-5 shaver supply unit at vanity; optional 13A socket permitted only >= 3.0 m from Zone 1 on 30 mA RCD."
                    )
                else:
                    socket_notes.append("Cloakroom WC: optional shaver supply unit near hand basin.")
            if is_us:
                socket_notes.append(
                    "US NEC 210.52(D): install at least 1x 20A GFCI duplex receptacle within 915 mm (36 in) of the basin."
                )
        else:
            if norm_cat in {"kitchen", "kitchen_dining"}:
                worktop_len_m = sum(
                    max(f.size_mm[0], f.size_mm[1]) / 1000.0
                    for f in room_items
                    if f.asset in KITCHEN_WORKTOP_ASSETS
                )
                extra_worktop = max(0, int(math.floor(max(0.0, worktop_len_m - 3.0) / 1.5)))
                double_sockets = 6 + extra_worktop
                if norm_cat == "kitchen_dining":
                    double_sockets += 2
                socket_notes.append(
                    "Mount worktop sockets >= 300 mm horizontally from sink edge and hob edge (150 mm above worktop)."
                )
                if is_us:
                    socket_notes.append("US NEC 210.52(C): minimum two 20A small-appliance GFCI/AFCI countertop circuits.")
            elif norm_cat == "living":
                double_sockets = max(5, int(math.ceil(room.area_m2 / 4.5)))
                if has_tv:
                    double_sockets += 2
                    socket_notes.append("Include twin double sockets + data point behind TV media unit.")
                if has_kitchen_zone:
                    double_sockets += 3
                    socket_notes.append("Includes 3x worktop double sockets for open-plan galley kitchen (>= 300 mm from sink/hob).")
                if has_desk:
                    double_sockets += 2
                    socket_notes.append("Includes 2x double sockets + data/USB-C at home-office desk.")
                if has_bed:
                    double_sockets += 2
                    socket_notes.append("Includes bedside double sockets with USB charging for sleeping zone.")
            elif norm_cat == "dining":
                double_sockets = 4
                socket_notes.append("Perimeter double sockets for sideboard lamps, vacuuming and occasional laptop use.")
            elif norm_cat == "bedroom":
                double_sockets = 4 if any(f.asset == "double_bed" for f in room_items) else 3
                socket_notes.append("Position 1x double socket on each side of bed plus general wall outlets.")
            elif norm_cat == "study":
                double_sockets = 4
                socket_notes.append("Minimum 2x double sockets + Cat6 data at desk plus 2x perimeter outlets.")
            elif norm_cat == "conservatory":
                double_sockets = 3
                socket_notes.append("30 mA RCD protected outlets; verify weather-tight sealing on external masonry wall.")
            elif norm_cat == "utility":
                double_sockets = 2
                socket_notes.append("Above-worktop double sockets plus switched FCUs for fixed white goods.")
            elif norm_cat == "hallway":
                double_sockets = 2 if room.area_m2 >= 6.0 else 1
                socket_notes.append("Low-level general socket for vacuuming plus router/doorbell spur if required.")
            else:
                double_sockets = max(2, int(math.ceil(room.area_m2 / 6.0)))

        # Dedicated circuits and FCUs in this room
        room_dedicated: list[dict[str, Any]] = []
        cooker_added_in_room = False

        for item in room_items:
            if _item_has_hob(item, has_standalone_cooker) and not cooker_added_in_room:
                cooker_added_in_room = True
                rec = {
                    "id": f"ckt_cooker_{item.id}",
                    "room_id": room.id,
                    "room_name": room.name,
                    "fixture_id": item.id,
                    "fixture_name": item.name,
                    "asset": item.asset,
                    "kind": "dedicated_circuit",
                    "rating": "40A / 50A 240V radial (UK 32A / 45A)" if is_us else "32A / 45A radial",
                    "description": (
                        f"Dedicated cooker/hob circuit for {item.name} with accessible double-pole isolator within 2 m."
                    ),
                    "standard_ref": "BS 7671 / IET On-Site Guide" if not is_us else "NEC 210.19 / BS 7671",
                }
                room_dedicated.append(rec)
                dedicated_circuits.append(rec)

            if _item_has_built_in_oven(item):
                rec = {
                    "id": f"ckt_oven_{item.id}",
                    "room_id": room.id,
                    "room_name": room.name,
                    "fixture_id": item.id,
                    "fixture_name": item.name,
                    "asset": item.asset,
                    "kind": "dedicated_circuit",
                    "rating": "20A / 30A radial (UK 20A)" if is_us else "20A radial",
                    "description": f"Dedicated oven radial circuit for built-in oven in {item.name}.",
                    "standard_ref": "BS 7671 / manufacturer rating" if not is_us else "NEC 210.23 / BS 7671",
                }
                room_dedicated.append(rec)
                dedicated_circuits.append(rec)

            if item.asset in FRIDGE_ASSETS:
                rec = {
                    "id": f"fcu_fridge_{item.id}",
                    "room_id": room.id,
                    "room_name": room.name,
                    "fixture_id": item.id,
                    "fixture_name": item.name,
                    "asset": item.asset,
                    "kind": "fcu_spur",
                    "rating": "13A switched FCU / dedicated spur",
                    "description": (
                        f"Above-worktop 13A switched FCU feeding unswitched low-level socket for {item.name} "
                        "(dedicated RCBO avoids food spoilage from nuisance tripping)."
                    ),
                    "standard_ref": "BS 7671 Reg 314.1" if not is_us else "NEC 210.52(B) / BS 7671",
                }
                room_dedicated.append(rec)
                dedicated_circuits.append(rec)

            if item.asset in DISHWASHER_ASSETS:
                rec = {
                    "id": f"fcu_dw_{item.id}",
                    "room_id": room.id,
                    "room_name": room.name,
                    "fixture_id": item.id,
                    "fixture_name": item.name,
                    "asset": item.asset,
                    "kind": "fcu_spur",
                    "rating": "13A switched FCU / dedicated spur",
                    "description": (
                        f"Above-worktop 13A switched FCU feeding under-counter unswitched socket for {item.name}."
                    ),
                    "standard_ref": "BS 7671" if not is_us else "NEC 210.8(D) GFCI / BS 7671",
                }
                room_dedicated.append(rec)
                dedicated_circuits.append(rec)

            if item.asset in TOWEL_RAIL_ASSETS:
                rec = {
                    "id": f"fcu_towel_{item.id}",
                    "room_id": room.id,
                    "room_name": room.name,
                    "fixture_id": item.id,
                    "fixture_name": item.name,
                    "asset": item.asset,
                    "kind": "fcu_spur",
                    "rating": "13A switched FCU (3A-5A fuse)",
                    "description": (
                        f"Switched FCU outside Zone 2 (or outside bathroom wall) feeding IPX4 flex outlet for {item.name}."
                    ),
                    "standard_ref": "BS 7671 Section 701",
                }
                room_dedicated.append(rec)
                dedicated_circuits.append(rec)

            if item.asset in LAUNDRY_ASSETS:
                rec = {
                    "id": f"fcu_laundry_{item.id}",
                    "room_id": room.id,
                    "room_name": room.name,
                    "fixture_id": item.id,
                    "fixture_name": item.name,
                    "asset": item.asset,
                    "kind": "fcu_spur",
                    "rating": "13A switched FCU / dedicated spur",
                    "description": f"Dedicated 13A switched FCU and unswitched socket for {item.name}.",
                    "standard_ref": "BS 7671" if not is_us else "NEC 210.11(C)(2)",
                }
                room_dedicated.append(rec)
                dedicated_circuits.append(rec)

        total_double_sockets += double_sockets
        total_shaver_units += shaver_units

        room_elec.append(
            {
                "room_id": room.id,
                "room_name": room.name,
                "category": room.category,
                "double_sockets": double_sockets,
                "shaver_units": shaver_units,
                "rcd_protection": "30 mA RCD / RCBO (all circuits)" if not is_us else "GFCI / AFCI per NEC 210.8 & 210.12",
                "standard_13a_sockets_prohibited": sockets_prohibited,
                "socket_notes": socket_notes,
                "dedicated_items": room_dedicated,
            }
        )

    return {
        "standards_note": standards_note,
        "total_double_sockets": total_double_sockets,
        "total_shaver_units": total_shaver_units,
        "rooms": room_elec,
        "dedicated_circuits": dedicated_circuits,
        "wet_zones": list(wet_zones),
    }


# ---------------------------------------------------------------------------
# Plumbing & Drainage Fall Pre-Check
# ---------------------------------------------------------------------------


def _analyse_plumbing(
    house: CompiledHouse,
    soil_stack_mm: tuple[float, float] | None,
) -> dict[str, Any]:
    ext_segments = _extract_external_wall_segments(house)
    fixtures_out: list[dict[str, Any]] = []
    warning_count = 0

    for item in house.furniture:
        if item.asset not in WET_FIXTURE_ASSETS:
            continue
        room = house.room_by_id(item.room_id)
        room_name = room.name if room is not None else item.room_id
        fx, fy = item.centre_mm

        if soil_stack_mm is not None:
            tx, ty = soil_stack_mm
            target_source = "declared_soil_stack"
        else:
            best_dist = float("inf")
            best_pt = (fx, fy)
            for seg_a, seg_b in ext_segments:
                d, cpt = _point_to_segment_closest((fx, fy), seg_a, seg_b)
                if d < best_dist:
                    best_dist = d
                    best_pt = cpt
            tx, ty = round(best_pt[0], 1), round(best_pt[1], 1)
            target_source = "nearest_external_wall"

        straight_mm = round(math.hypot(tx - fx, ty - fy), 1)
        orthogonal_mm = round(abs(tx - fx) + abs(ty - fy), 1)
        design_run_m = round(orthogonal_mm / 1000.0, 2)
        elbow = _pick_orthogonal_elbow((fx, fy), (tx, ty), room, house.rooms)

        is_wc = item.asset in WC_ASSETS
        if is_wc:
            pipe_type = "soil_110mm"
            pipe_diam = 110
            fall_ratio = "1:40 to 1:80"
            min_fall_per_m = SOIL_110MM_MIN_FALL_MM_PER_M
            pref_fall_per_m = SOIL_110MM_PREF_FALL_MM_PER_M
            max_run_m = SOIL_110MM_MAX_RUN_M
            drop_min_mm = round((orthogonal_mm / 1000.0) * min_fall_per_m, 1)
            drop_pref_mm = round((orthogonal_mm / 1000.0) * pref_fall_per_m, 1)
        else:
            pipe_type = "waste_40mm"
            pipe_diam = 40
            fall_ratio = "1:40"
            min_fall_per_m = WASTE_40MM_FALL_MM_PER_M
            pref_fall_per_m = WASTE_40MM_FALL_MM_PER_M
            max_run_m = WASTE_40MM_MAX_RUN_M
            drop_min_mm = round((orthogonal_mm / 1000.0) * min_fall_per_m, 1)
            drop_pref_mm = drop_min_mm

        long_run_flag = (orthogonal_mm / 1000.0) > max_run_m
        if long_run_flag:
            warning_count += 1
            status = "warning"
            if is_wc:
                advisory = (
                    f"Long 110 mm WC soil run ({design_run_m:.2f} m orthogonal > {max_run_m:.1f} m unvented limit; "
                    f"invert drop {drop_min_mm:.0f} to {drop_pref_mm:.0f} mm). Verify floor joist depth/build-up, "
                    "add branch ventilation / AAV, relocate soil stack closer, or evaluate pumped macerator."
                )
            else:
                advisory = (
                    f"Long 40 mm waste run ({design_run_m:.2f} m orthogonal > {max_run_m:.1f} m unvented limit; "
                    f"invert drop {drop_pref_mm:.0f} mm at 1:40). Upgrade to 50 mm pipe with anti-syphon trap / AAV, "
                    "check floor build-up for fall, or consider pumped waste."
                )
        else:
            status = "pass"
            if is_wc:
                advisory = (
                    f"110 mm WC soil run ({design_run_m:.2f} m) within {max_run_m:.1f} m unvented limit; "
                    f"allow {drop_min_mm:.0f} to {drop_pref_mm:.0f} mm gravity fall (1:80 to 1:40)."
                )
            elif item.asset == "walk_in_shower":
                advisory = (
                    f"40 mm shower waste ({design_run_m:.2f} m) within {max_run_m:.1f} m limit; "
                    f"allow {drop_pref_mm:.0f} mm fall (1:40) plus recessed wetroom gully trap depth below floor level."
                )
            elif item.asset == "vanity_unit" and design_run_m > 1.7:
                advisory = (
                    f"Basin waste ({design_run_m:.2f} m) exceeds 1.7 m 32 mm limit: run in 40 mm pipe "
                    f"with {drop_pref_mm:.0f} mm fall (1:40) and anti-syphon trap."
                )
            else:
                advisory = (
                    f"40 mm waste run ({design_run_m:.2f} m) within {max_run_m:.1f} m limit; "
                    f"allow {drop_pref_mm:.0f} mm gravity fall at 1:40 (25 mm/m)."
                )

        fixtures_out.append(
            {
                "fixture_id": item.id,
                "fixture_name": item.name,
                "asset": item.asset,
                "room_id": item.room_id,
                "room_name": room_name,
                "centre_mm": [round(fx, 1), round(fy, 1)],
                "target_mm": [tx, ty],
                "elbow_mm": [elbow[0], elbow[1]],
                "target_source": target_source,
                "pipe_type": pipe_type,
                "pipe_diameter_mm": pipe_diam,
                "straight_line_mm": straight_mm,
                "orthogonal_run_mm": orthogonal_mm,
                "design_run_m": design_run_m,
                "min_fall_ratio": fall_ratio,
                "min_fall_mm_per_m": min_fall_per_m,
                "preferred_fall_mm_per_m": pref_fall_per_m,
                "required_invert_drop_mm": drop_pref_mm,
                "required_invert_drop_min_mm": drop_min_mm,
                "max_unvented_run_m": max_run_m,
                "long_run_flag": long_run_flag,
                "status": status,
                "advisory": advisory,
            }
        )

    return {
        "soil_stack_declared": soil_stack_mm is not None,
        "soil_stack_mm": [soil_stack_mm[0], soil_stack_mm[1]] if soil_stack_mm is not None else None,
        "fixtures": fixtures_out,
        "warning_count": warning_count,
    }


# ---------------------------------------------------------------------------
# Extract Ventilation Pre-Check (UK Part F / ASHRAE 62.2)
# ---------------------------------------------------------------------------


def _analyse_ventilation(house: CompiledHouse) -> dict[str, Any]:
    rooms_out: list[dict[str, Any]] = []
    total_intermittent_ls = 0.0

    for room in house.rooms:
        norm_cat = _norm_category(room.category)
        room_items = [f for f in house.furniture if f.room_id == room.id]
        room_windows = [op for op in house.openings if op.room_id == room.id and op.kind == "window"]
        has_window = len(room_windows) > 0

        has_standalone_cooker = any(f.asset in COOKER_HOB_ASSETS for f in room_items)
        has_hob = any(_item_has_hob(f, has_standalone_cooker) for f in room_items)
        has_kitchen_assets = has_hob or any(
            f.asset in {"kitchen_sink_unit", "kitchen_run", "dishwasher"} for f in room_items
        )
        has_bath_assets = any(f.asset in (WET_ZONE_SOURCE_ASSETS | WC_ASSETS) for f in room_items)
        has_laundry = any(f.asset in LAUNDRY_ASSETS for f in room_items)

        if norm_cat in {"kitchen", "kitchen_dining"} or has_kitchen_assets:
            role = "kitchen"
            inter_ls = 30.0
            inter_cfm = _ls_to_cfm(30.0)
            alt_ls = 60.0
            alt_cfm = _ls_to_cfm(60.0)
            cont_ls = 13.0
            cont_cfm = _ls_to_cfm(13.0)
            ashrae_cfm = 100
            total_intermittent_ls += inter_ls
            rec = (
                "Provide 30 l/s (64 CFM) ducted extract adjacent to hob OR 60 l/s (127 CFM) elsewhere "
                "(UK Part F; continuous MEV 13 l/s). Duct to outside (recirculating hood alone does not meet Part F). "
                "US ASHRAE 62.2 benchmark: 100 CFM vented range hood."
            )
            std_ref = "UK Building Regs Part F / ASHRAE 62.2"
        elif norm_cat == "bathroom" or has_bath_assets:
            role = "bathroom"
            inter_ls = 15.0
            inter_cfm = _ls_to_cfm(15.0)
            alt_ls = None
            alt_cfm = None
            cont_ls = 8.0
            cont_cfm = _ls_to_cfm(8.0)
            ashrae_cfm = 50
            total_intermittent_ls += inter_ls
            overrun = "15-minute overrun timer mandatory (no openable window)" if not has_window else "15-minute overrun timer recommended"
            rec = (
                f"Provide 15 l/s (32 CFM) intermittent extract ({overrun}) OR 8 l/s (17 CFM) continuous "
                "(UK Part F; IPX4 / SELV fan if mounted in Zone 1). US ASHRAE 62.2 benchmark: 50 CFM intermittent."
            )
            std_ref = "UK Building Regs Part F / ASHRAE 62.2"
        elif norm_cat == "utility" or has_laundry:
            role = "utility"
            inter_ls = 30.0
            inter_cfm = _ls_to_cfm(30.0)
            alt_ls = None
            alt_cfm = None
            cont_ls = 8.0
            cont_cfm = _ls_to_cfm(8.0)
            ashrae_cfm = 50
            total_intermittent_ls += inter_ls
            rec = (
                "Provide 30 l/s (64 CFM) intermittent extract OR 8 l/s (17 CFM) continuous (UK Part F) "
                "with external duct termination."
            )
            std_ref = "UK Building Regs Part F / ASHRAE 62.2"
        else:
            role = "habitable"
            inter_ls = None
            inter_cfm = None
            alt_ls = None
            alt_cfm = None
            cont_ls = None
            cont_cfm = None
            ashrae_cfm = None
            if has_window:
                rec = (
                    "Habitable room: provide background trickle ventilation (>= 8,000 mm2 equivalent area per UK Part F) "
                    "and purge ventilation via openable windows."
                )
            else:
                rec = (
                    "Internal habitable room without modelled window: verify mechanical background supply and "
                    "cross-ventilation route to adjacent openable glazing."
                )
            std_ref = "UK Building Regs Part F / ASHRAE 62.2"

        rooms_out.append(
            {
                "room_id": room.id,
                "room_name": room.name,
                "category": room.category,
                "ventilation_role": role,
                "has_hob": bool(has_hob or role == "kitchen"),
                "has_window": has_window,
                "window_count": len(room_windows),
                "intermittent_extract_ls": inter_ls,
                "intermittent_extract_cfm": inter_cfm,
                "intermittent_alt_extract_ls": alt_ls,
                "intermittent_alt_extract_cfm": alt_cfm,
                "continuous_extract_ls": cont_ls,
                "continuous_extract_cfm": cont_cfm,
                "ashrae_62_2_cfm": ashrae_cfm,
                "standard_ref": std_ref,
                "recommendation": rec,
            }
        )

    return {
        "rooms": rooms_out,
        "total_intermittent_extract_ls": round(total_intermittent_ls, 1),
        "total_intermittent_extract_cfm": _ls_to_cfm(total_intermittent_ls),
    }


# ---------------------------------------------------------------------------
# Public Entrypoint: analyse_mep(spec)
# ---------------------------------------------------------------------------


def analyse_mep(spec: dict[str, Any]) -> dict[str, Any]:
    """Run the pure-Python MEP pre-check on a declarative `house_spec` v1 dict.

    Returns a deterministic JSON-serialisable dictionary covering per-room
    lighting and illuminance (CIBSE / IES), electrical circuits and BS 7671 /
    NEC bathroom wet-zones, plumbing and drainage gravity-fall checks, and
    Part F / ASHRAE 62.2 extract ventilation requirements.
    """
    house = parse_house_spec(spec)
    soil_stack_mm = _parse_soil_stack_mm(spec)

    wet_zones = _analyse_wet_zones(house)
    lighting = _analyse_lighting(house, wet_zones)
    electrical = _analyse_electrical(house, wet_zones)
    plumbing = _analyse_plumbing(house, soil_stack_mm)
    ventilation = _analyse_ventilation(house)

    # Compile concise cross-discipline advisories
    advisories: list[dict[str, Any]] = []

    for wz in wet_zones:
        if wz["standard_13a_sockets_prohibited"]:
            advisories.append(
                {
                    "severity": "advisory",
                    "discipline": "electrical",
                    "room_id": wz["room_id"],
                    "title": f"{wz['room_name']}: BS 7671 3.0 m socket exclusion",
                    "detail": wz["socket_rule_summary"],
                }
            )
        for eq in wz["equipment_checks"]:
            if eq["zone"] in {"Zone 1", "Zone 2"}:
                advisories.append(
                    {
                        "severity": "warning" if eq["zone"] == "Zone 1" else "advisory",
                        "discipline": "electrical",
                        "room_id": wz["room_id"],
                        "title": f"{eq['fixture_name']} in {eq['zone']}",
                        "detail": eq["advisory"],
                    }
                )

    for pf in plumbing["fixtures"]:
        if pf["long_run_flag"]:
            advisories.append(
                {
                    "severity": "warning",
                    "discipline": "plumbing",
                    "room_id": pf["room_id"],
                    "title": f"Long {pf['pipe_diameter_mm']} mm run: {pf['fixture_name']} ({pf['design_run_m']:.2f} m)",
                    "detail": pf["advisory"],
                }
            )

    for vr in ventilation["rooms"]:
        if vr["ventilation_role"] in {"kitchen", "bathroom", "utility"} and not vr["has_window"]:
            advisories.append(
                {
                    "severity": "advisory",
                    "discipline": "ventilation",
                    "room_id": vr["room_id"],
                    "title": f"Windowless wet room extract: {vr['room_name']}",
                    "detail": vr["recommendation"],
                }
            )

    for lr in lighting["rooms"]:
        if lr["ceiling_mm"] <= ZONE_1_HEIGHT_MM and any(wz["room_id"] == lr["room_id"] for wz in wet_zones):
            advisories.append(
                {
                    "severity": "advisory",
                    "discipline": "lighting",
                    "room_id": lr["room_id"],
                    "title": f"Low wetroom ceiling ({lr['ceiling_mm']:.0f} mm): Zone 1 IP65 downlights",
                    "detail": (
                        f"Ceiling in {lr['room_name']} is <= 2,250 mm; fittings directly above bath/shower "
                        "lie in Zone 1 and require IPX4 minimum (IP65 fire-rated LED recommended)."
                    ),
                }
            )

    warning_count = sum(1 for a in advisories if a["severity"] == "warning")
    advisory_count = sum(1 for a in advisories if a["severity"] == "advisory")
    if warning_count > 0:
        overall_status = "warning"
    elif advisory_count > 0:
        overall_status = "advisory"
    else:
        overall_status = "pass"

    dedicated_only = sum(1 for c in electrical["dedicated_circuits"] if c["kind"] == "dedicated_circuit")
    fcu_only = sum(1 for c in electrical["dedicated_circuits"] if c["kind"] == "fcu_spur")
    dedicated_ids = {c["fixture_id"] for c in electrical["dedicated_circuits"]}
    wet_ids = {f["fixture_id"] for f in plumbing["fixtures"]}

    plan_geometry = {
        "rooms": [
            {
                "id": r.id,
                "name": r.name,
                "category": r.category,
                "polygon_mm": [[round(p[0], 1), round(p[1], 1)] for p in r.polygon_mm],
                "bounds_mm": [round(v, 1) for v in r.bounds_mm],
                "centroid_mm": [round(r.centroid_mm[0], 1), round(r.centroid_mm[1], 1)],
            }
            for r in house.rooms
        ],
        "walls": [
            {
                "id": w.id,
                "kind": w.kind,
                "plan_segments_mm": [
                    [[round(p[0], 1), round(p[1], 1)] for p in seg]
                    for seg in w.plan_segments_mm
                ],
            }
            for w in house.walls
        ],
        "openings": [
            {
                "id": op.id,
                "kind": op.kind,
                "door_type": op.door_type,
                "jamb_start_mm": [round(op.jamb_start_mm[0], 1), round(op.jamb_start_mm[1], 1)],
                "jamb_end_mm": [round(op.jamb_end_mm[0], 1), round(op.jamb_end_mm[1], 1)],
                "throat_polygon_mm": [[round(p[0], 1), round(p[1], 1)] for p in op.throat_polygon_mm],
                "swing_arcs_mm": [
                    [[round(p[0], 1), round(p[1], 1)] for p in arc]
                    for arc in op.swing_arcs_mm
                ],
                "leaf_polygons_mm": [
                    [[round(p[0], 1), round(p[1], 1)] for p in leaf]
                    for leaf in op.leaf_polygons_mm
                ],
            }
            for op in house.openings
        ],
        "fixtures": [
            {
                "id": f.id,
                "name": f.name,
                "asset": f.asset,
                "room_id": f.room_id,
                "centre_mm": [round(f.centre_mm[0], 1), round(f.centre_mm[1], 1)],
                "footprint_mm": [[round(p[0], 1), round(p[1], 1)] for p in f.footprint_mm],
                "is_wet": f.id in wet_ids,
                "is_electrical_dedicated": f.id in dedicated_ids,
                "is_pendant": f.asset in PENDANT_ASSETS,
            }
            for f in house.furniture
        ],
    }

    summary = {
        "total_required_lumens": sum(r["required_lumens"] for r in lighting["rooms"]),
        "total_delivered_lumens": sum(r["delivered_lumens"] for r in lighting["rooms"]),
        "total_downlights": sum(r["downlight_grid"]["count"] for r in lighting["rooms"]),
        "total_pendants": sum(r["pendant_count"] for r in lighting["rooms"]),
        "total_ambient_lighting_load_w": round(sum(r["ambient_load_w"] for r in lighting["rooms"]), 1),
        "total_lighting_load_w": round(sum(r["total_load_w"] for r in lighting["rooms"]), 1),
        "total_double_sockets": electrical["total_double_sockets"],
        "total_shaver_units": electrical["total_shaver_units"],
        "dedicated_circuit_count": dedicated_only,
        "fcu_spur_count": fcu_only,
        "wet_fixture_count": len(plumbing["fixtures"]),
        "plumbing_warning_count": plumbing["warning_count"],
        "wet_zone_room_count": len(wet_zones),
        "bathroom_sockets_prohibited_rooms": [
            wz["room_id"] for wz in wet_zones if wz["standard_13a_sockets_prohibited"]
        ],
        "total_intermittent_extract_ls": ventilation["total_intermittent_extract_ls"],
        "total_intermittent_extract_cfm": ventilation["total_intermittent_extract_cfm"],
        "advisory_count": advisory_count,
        "warning_count": warning_count,
        "overall_status": overall_status,
    }

    return {
        "schema_version": house.schema_version,
        "house_name": house.house_name,
        "option_name": house.option_name,
        "revision": house.revision,
        "market": house.market,
        "units": house.units,
        "total_area_m2": house.total_area_m2,
        "room_count": len(house.rooms),
        "bounds_mm": [round(v, 1) for v in house.bounds_mm],
        "north_deg": house.north_deg,
        "caveat": MEP_CAVEAT,
        "summary": summary,
        "lighting": lighting,
        "electrical": electrical,
        "plumbing": plumbing,
        "ventilation": ventilation,
        "advisories": advisories,
        "plan_geometry": plan_geometry,
    }


# ---------------------------------------------------------------------------
# Reflected Ceiling & Wet-Zone Plan SVG Renderer
# ---------------------------------------------------------------------------


def _truncate(text: str, max_chars: int) -> str:
    clean = " ".join(str(text).split())
    if len(clean) <= max_chars:
        return clean
    return clean[: max(1, max_chars - 3)].rstrip() + "..."


def _wrap_text(text: str, max_chars: int) -> list[str]:
    words = str(text).split()
    if not words:
        return [""]
    out: list[str] = []
    cur = words[0]
    for word in words[1:]:
        if len(cur) + 1 + len(word) <= max_chars:
            cur = f"{cur} {word}"
        else:
            out.append(cur)
            cur = word
    out.append(cur)
    return out


def _pts_str(pts: Sequence[tuple[float, float]]) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


class _PlanProjector:
    """Projects world millimetres (+X East, +Y North) to SVG sheet pixels (+X Right, +Y Down)."""

    def __init__(
        self,
        bounds_mm: Sequence[float],
        vx: float,
        vy: float,
        vw: float,
        vh: float,
        pad_x: float = 56.0,
        pad_y: float = 64.0,
    ) -> None:
        self.min_x, self.min_y, self.max_x, self.max_y = (float(v) for v in bounds_mm)
        span_x = max(1000.0, self.max_x - self.min_x)
        span_y = max(1000.0, self.max_y - self.min_y)
        avail_w = max(160.0, vw - 2.0 * pad_x)
        avail_h = max(160.0, vh - 2.0 * pad_y)
        self.scale = min(avail_w / span_x, avail_h / span_y)
        draw_w = span_x * self.scale
        draw_h = span_y * self.scale
        self.origin_x = vx + (vw - draw_w) / 2.0
        self.origin_y = vy + (vh - draw_h) / 2.0

    def pt(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        sx = self.origin_x + (float(x_mm) - self.min_x) * self.scale
        sy = self.origin_y + (self.max_y - float(y_mm)) * self.scale
        return (sx, sy)

    def poly(self, pts_mm: Sequence[Sequence[float]]) -> list[tuple[float, float]]:
        return [self.pt(p[0], p[1]) for p in pts_mm]


def _render_scale_bar(x: float, y: float, scale: float, units: str) -> list[str]:
    if units == "imperial":
        step_mm = 5.0 * units_mod.MM_PER_FOOT
        labels = ("0", "5 ft", "10 ft")
    else:
        step_mm = 1000.0
        labels = ("0", "1 m", "2 m")
    seg_px = step_mm * scale
    if seg_px * 2.0 > 180.0:
        if units == "imperial":
            step_mm = 2.0 * units_mod.MM_PER_FOOT
            labels = ("0", "2 ft", "4 ft")
        else:
            step_mm = 500.0
            labels = ("0", "0.5 m", "1 m")
        seg_px = step_mm * scale
    elif seg_px * 2.0 < 56.0:
        if units == "imperial":
            step_mm = 10.0 * units_mod.MM_PER_FOOT
            labels = ("0", "10 ft", "20 ft")
        else:
            step_mm = 2000.0
            labels = ("0", "2 m", "4 m")
        seg_px = step_mm * scale

    return [
        f'  <g class="scale-bar" transform="translate({x:.1f} {y:.1f})">',
        f'    <rect x="0" y="0" width="{seg_px:.1f}" height="5" fill="{FOREST}" stroke="{FOREST}" stroke-width="0.9"/>',
        f'    <rect x="{seg_px:.1f}" y="0" width="{seg_px:.1f}" height="5" fill="{PAPER_CARD}" stroke="{FOREST}" stroke-width="0.9"/>',
        f'    <text x="0" y="-4" text-anchor="start" font-size="8.5" fill="{INK}" font-family="system-ui, sans-serif">{labels[0]}</text>',
        f'    <text x="{seg_px:.1f}" y="-4" text-anchor="middle" font-size="8.5" fill="{INK}" font-family="system-ui, sans-serif">{labels[1]}</text>',
        f'    <text x="{seg_px * 2.0:.1f}" y="-4" text-anchor="end" font-size="8.5" fill="{INK}" font-family="system-ui, sans-serif">{labels[2]}</text>',
        "  </g>",
    ]


def _render_north_arrow(cx: float, cy: float, north_deg: float) -> list[str]:
    return [
        f'  <g class="north-arrow" transform="translate({cx:.1f} {cy:.1f}) rotate({north_deg:.1f})">',
        f'    <circle cx="0" cy="0" r="18" fill="{PAPER_CARD}" stroke="{FOREST}" stroke-width="1.1"/>',
        f'    <polygon points="0,-13 5,5 0,2 -5,5" fill="{FOREST}"/>',
        f'    <polygon points="0,13 3.5,3.5 0,2 -3.5,3.5" fill="{SAGE}"/>',
        f'    <text x="0" y="-21" text-anchor="middle" font-size="9.5" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">N</text>',
        "  </g>",
    ]


def render_mep_svg(report: dict[str, Any]) -> str:
    """Render a crisp architectural Reflected Ceiling & Wet-Zone Plan SVG."""
    if not isinstance(report, dict) or "lighting" not in report or "plan_geometry" not in report:
        raise ValueError("report must be a dictionary returned by analyse_mep()")

    house_name = str(report.get("house_name") or "Untitled Property")
    option_name = str(report.get("option_name") or "MEP Pre-Check")
    revision = str(report.get("revision") or "R1")
    market = str(report.get("market") or "UK")
    units_sys = str(report.get("units") or "metric")
    area_m2 = float(report.get("total_area_m2") or 0.0)
    north_deg = float(report.get("north_deg") or 0.0)
    bounds_mm = report.get("bounds_mm") or [0.0, 0.0, 4000.0, 4000.0]
    caveat = str(report.get("caveat") or MEP_CAVEAT)

    summary = report.get("summary") or {}
    lighting_rooms = list((report.get("lighting") or {}).get("rooms") or [])
    electrical = report.get("electrical") or {}
    dedicated_circuits = list(electrical.get("dedicated_circuits") or [])
    wet_zones = list(electrical.get("wet_zones") or [])
    plumbing = report.get("plumbing") or {}
    plumbing_fixtures = list(plumbing.get("fixtures") or [])
    vent_rooms = list((report.get("ventilation") or {}).get("rooms") or [])
    plan_geom = report.get("plan_geometry") or {}

    overall_status = str(summary.get("overall_status") or "pass")
    if overall_status == "warning":
        status_col, status_lbl = RUST, "WARNINGS TO RESOLVE"
    elif overall_status == "advisory":
        status_col, status_lbl = AMBER, "WET-ZONE / CODE ADVISORY"
    else:
        status_col, status_lbl = PASS_GREEN, "PRE-CHECK CLEAR"

    # Compute dynamic panel height so the right-hand MEP schedule never overflows
    sec_light_h = 46.0 + max(1, len(lighting_rooms)) * 24.0
    elec_rows = min(len(dedicated_circuits), 6)
    wz_banner_h = 34.0 if wet_zones else 0.0
    sec_elec_h = 60.0 + max(1, elec_rows) * 22.0 + wz_banner_h
    plumb_rows = min(len(plumbing_fixtures), 6)
    sec_plumb_h = 48.0 + max(1, plumb_rows) * 24.0
    vent_active = [r for r in vent_rooms if r.get("ventilation_role") != "habitable"] or vent_rooms[:3]
    sec_vent_h = 46.0 + max(1, min(len(vent_active), 4)) * 24.0

    sched_needed_h = sec_light_h + sec_elec_h + sec_plumb_h + sec_vent_h + 62.0
    main_h = max(660.0, sched_needed_h)

    width = 1400.0
    header_h = 104.0
    main_y = header_h + 18.0
    footer_y = main_y + main_h + 16.0
    footer_h = 114.0
    height = footer_y + footer_h + 22.0

    # Left drawing canvas and right schedule panel bounds
    vx, vy, vw, vh = 28.0, main_y, 804.0, main_h
    sx, sy, sw, sh = 848.0, main_y, 524.0, main_h

    proj = _PlanProjector(bounds_mm, vx, vy + 24.0, vw, vh - 36.0, pad_x=52.0, pad_y=48.0)

    area_str = units_mod.format_area(area_m2, units_sys) if area_m2 > 0 else "n/a"
    subtitle = (
        f"{option_name} | Rev {revision} | {market} | Area {area_str} | "
        f"Lighting {summary.get('total_ambient_lighting_load_w', 0):.0f} W ambient | "
        f"Extract {summary.get('total_intermittent_extract_ls', 0):.0f} l/s "
        f"({summary.get('total_intermittent_extract_cfm', 0)} CFM)"
    )

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" '
        f'aria-label="Room by Room Reflected Ceiling and MEP Plan for {escape(house_name)}">',
        "  <title>" + escape(f"Room by Room MEP & Reflected Ceiling Plan: {house_name}") + "</title>",
        "  <defs>",
        '    <pattern id="mep-wall-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">',
        f'      <rect width="8" height="8" fill="{WALL_FILL}"/>',
        f'      <line x1="0" y1="0" x2="0" y2="8" stroke="{FOREST}" stroke-width="1.15" stroke-opacity="0.48"/>',
        "    </pattern>",
        '    <pattern id="zone2-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">',
        f'      <line x1="0" y1="0" x2="0" y2="8" stroke="{AMBER}" stroke-width="1.1" stroke-opacity="0.34"/>',
        "    </pattern>",
        '    <pattern id="zone1-hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">',
        f'      <line x1="0" y1="0" x2="0" y2="7" stroke="{WET_BLUE}" stroke-width="1.1" stroke-opacity="0.35"/>',
        "    </pattern>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="{PAPER}"/>',
    ]

    # === HEADER BANNER ===
    lines.append('  <g class="header-banner">')
    lines.append(f'    <rect x="0" y="0" width="{width:.0f}" height="{header_h:.0f}" fill="{FOREST}"/>')
    lines.append(
        f'    <text x="32" y="30" font-size="10.5" font-weight="700" letter-spacing="1.5" '
        f'fill="{AMBER}" font-family="system-ui, -apple-system, sans-serif">ROOM BY ROOM | REFLECTED CEILING, WET-ZONE &amp; MEP PRE-CHECK</text>'
    )
    lines.append(
        f'    <text x="32" y="62" font-size="24" font-weight="700" fill="{PAPER}" '
        f'font-family="Georgia, serif">{escape(_truncate(house_name, 46))}</text>'
    )
    lines.append(
        f'    <text x="32" y="86" font-size="11" fill="#d3ddd7" '
        f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(subtitle, 108))}</text>'
    )

    # Header summary chips
    chip_specs = [
        (878.0, 118.0, "DOWNLIGHTS", f"{summary.get('total_downlights', 0)} + {summary.get('total_pendants', 0)} pend"),
        (1006.0, 122.0, "CIRCUITS / FCU", f"{summary.get('dedicated_circuit_count', 0)} ckt / {summary.get('fcu_spur_count', 0)} FCU"),
    ]
    for cx, cw, clbl, cval in chip_specs:
        lines.append(
            f'    <rect x="{cx:.1f}" y="26" width="{cw:.1f}" height="52" rx="5" fill="#1e4a3f" stroke="#36675a" stroke-width="1"/>'
        )
        lines.append(
            f'    <text x="{cx + 10:.1f}" y="44" font-size="8.2" font-weight="700" letter-spacing="0.7" '
            f'fill="#c4d3cb" font-family="system-ui, sans-serif">{escape(clbl)}</text>'
        )
        lines.append(
            f'    <text x="{cx + 10:.1f}" y="66" font-size="13.5" font-weight="700" fill="{PAPER}" '
            f'font-family="system-ui, sans-serif">{escape(cval)}</text>'
        )

    lines.append(f'    <rect x="1140" y="26" width="232" height="52" rx="5" fill="{status_col}"/>')
    lines.append(
        f'    <text x="1256" y="45" text-anchor="middle" font-size="8.4" font-weight="700" letter-spacing="0.8" '
        f'fill="{PAPER_CARD}" fill-opacity="0.9" font-family="system-ui, sans-serif">MEP PRE-CHECK STATUS</text>'
    )
    lines.append(
        f'    <text x="1256" y="66" text-anchor="middle" font-size="11.5" font-weight="700" '
        f'fill="{PAPER_CARD}" font-family="system-ui, sans-serif">{escape(status_lbl)}</text>'
    )
    lines.append("  </g>")

    # === LEFT DRAWING CANVAS: REFLECTED CEILING & WET-ZONE PLAN ===
    lines.append('  <g class="rcp-canvas">')
    lines.append(
        f'    <rect x="{vx:.1f}" y="{vy:.1f}" width="{vw:.1f}" height="{vh:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1.1"/>'
    )
    lines.append(
        f'    <text x="{vx + 16:.1f}" y="{vy + 22:.1f}" font-size="10" font-weight="700" letter-spacing="0.9" '
        f'fill="{FOREST}" font-family="system-ui, sans-serif">REFLECTED CEILING, IP WET-ZONE &amp; DRAINAGE PLAN</text>'
    )

    # 1. Room outlines
    lines.append('    <g class="rooms">')
    for room in plan_geom.get("rooms", []):
        tint = ROOM_TINTS.get(_norm_category(room.get("category", "generic")), ROOM_TINTS["generic"])
        poly_px = proj.poly(room["polygon_mm"])
        lines.append(
            f'      <polygon points="{_pts_str(poly_px)}" fill="{tint}" stroke="{SAGE}" stroke-width="1.0" '
            f'data-room="{escape(room["id"])}"/>'
        )
    lines.append("    </g>")

    # 2. Translucent IP Wet-Zones (Zone 2 amber first, then Zone 0/1 blue on top)
    if wet_zones:
        lines.append('    <g class="wet-zones">')
        for wz in wet_zones:
            for fz in wz.get("fixtures", []):
                z2_px = proj.poly(fz["zone_2"]["polygon_mm"])
                lines.append(
                    f'      <polygon points="{_pts_str(z2_px)}" fill="{AMBER}" fill-opacity="0.18" '
                    f'stroke="{AMBER}" stroke-width="1.35" stroke-dasharray="5 3"/>'
                )
                lines.append(
                    f'      <polygon points="{_pts_str(z2_px)}" fill="url(#zone2-hatch)" stroke="none"/>'
                )
            for fz in wz.get("fixtures", []):
                z1_px = proj.poly(fz["zone_1"]["polygon_mm"])
                lines.append(
                    f'      <polygon points="{_pts_str(z1_px)}" fill="{WET_BLUE}" fill-opacity="0.24" '
                    f'stroke="{WET_BLUE}" stroke-width="1.7"/>'
                )
                lines.append(
                    f'      <polygon points="{_pts_str(z1_px)}" fill="url(#zone1-hatch)" stroke="none"/>'
                )
                cx_px, cy_px = proj.pt(fz["centre_mm"][0], fz["centre_mm"][1])
                lines.append(
                    f'      <rect x="{cx_px - 36:.1f}" y="{cy_px - 9:.1f}" width="72" height="17" rx="3" '
                    f'fill="{WET_BLUE}" fill-opacity="0.88"/>'
                )
                lines.append(
                    f'      <text x="{cx_px:.1f}" y="{cy_px + 2.8:.1f}" text-anchor="middle" font-size="8.0" '
                    f'font-weight="700" fill="{PAPER_CARD}" font-family="system-ui, sans-serif">Z0/Z1 IPX4+</text>'
                )
        lines.append("    </g>")

    # 3. Context furniture silhouettes (muted so lighting & MEP layers lead visually)
    lines.append('    <g class="furniture-context">')
    for fix in plan_geom.get("fixtures", []):
        if fix.get("is_pendant"):
            continue
        fp_px = proj.poly(fix["footprint_mm"])
        if fix.get("is_wet"):
            stroke_c = WET_BLUE
            fill_c = "#dceaf0"
            sw_px = "1.2"
        elif fix.get("is_electrical_dedicated"):
            stroke_c = AMBER
            fill_c = "#f2e7d3"
            sw_px = "1.2"
        else:
            stroke_c = SAGE
            fill_c = "#ebe6da"
            sw_px = "0.85"
        lines.append(
            f'      <polygon points="{_pts_str(fp_px)}" fill="{fill_c}" fill-opacity="0.58" '
            f'stroke="{stroke_c}" stroke-width="{sw_px}" stroke-linejoin="round"/>'
        )
    lines.append("    </g>")

    # 4. Structural walls & openings
    lines.append('    <g class="walls">')
    for wall in plan_geom.get("walls", []):
        for seg_poly in wall.get("plan_segments_mm", []):
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(seg_poly))}" fill="url(#mep-wall-hatch)" '
                f'stroke="{FOREST}" stroke-width="1.65"/>'
            )
    lines.append("    </g>")

    lines.append('    <g class="openings">')
    for op in plan_geom.get("openings", []):
        if op["kind"] == "window":
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(op["throat_polygon_mm"]))}" '
                f'fill="{GLASS_FILL}" fill-opacity="0.78" stroke="{FOREST}" stroke-width="1.05"/>'
            )
        else:
            for arc in op.get("swing_arcs_mm", []):
                lines.append(
                    f'      <polyline points="{_pts_str(proj.poly(arc))}" fill="none" '
                    f'stroke="{SAGE}" stroke-width="1.0" stroke-dasharray="3 3"/>'
                )
            for leaf in op.get("leaf_polygons_mm", []):
                lines.append(
                    f'      <polygon points="{_pts_str(proj.poly(leaf))}" fill="#e6c186" '
                    f'fill-opacity="0.65" stroke="{FOREST}" stroke-width="1.0"/>'
                )
    lines.append("    </g>")

    # 5. Reflected Ceiling Luminaire Grid Dots & Pendant Markers
    lines.append('    <g class="rcp-lighting">')
    for lr in lighting_rooms:
        dls = lr.get("downlights", [])
        # Faint RCP alignment lines across distinct grid rows and columns
        xs_unique = sorted({d["x_mm"] for d in dls})
        ys_unique = sorted({d["y_mm"] for d in dls})
        if len(xs_unique) >= 2 and len(ys_unique) >= 1:
            for y_val in ys_unique:
                row_pts = sorted((d["x_mm"] for d in dls if abs(d["y_mm"] - y_val) < 1.0))
                if len(row_pts) >= 2:
                    p0 = proj.pt(row_pts[0], y_val)
                    p1 = proj.pt(row_pts[-1], y_val)
                    lines.append(
                        f'      <line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                        f'stroke="{FOREST}" stroke-width="0.65" stroke-opacity="0.28" stroke-dasharray="3 4"/>'
                    )
        if len(ys_unique) >= 2 and len(xs_unique) >= 1:
            for x_val in xs_unique:
                col_pts = sorted((d["y_mm"] for d in dls if abs(d["x_mm"] - x_val) < 1.0))
                if len(col_pts) >= 2:
                    p0 = proj.pt(x_val, col_pts[0])
                    p1 = proj.pt(x_val, col_pts[-1])
                    lines.append(
                        f'      <line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                        f'stroke="{FOREST}" stroke-width="0.65" stroke-opacity="0.28" stroke-dasharray="3 4"/>'
                    )

        # Recessed LED downlight symbols
        for dl in dls:
            dx, dy = proj.pt(dl["x_mm"], dl["y_mm"])
            dot_col = WET_BLUE if dl["ip_rating"] in {"IP44", "IP65"} else PASS_GREEN
            lines.append(
                f'      <circle cx="{dx:.1f}" cy="{dy:.1f}" r="5.5" fill="{PAPER_CARD}" '
                f'stroke="{FOREST}" stroke-width="1.35"/>'
            )
            lines.append(
                f'      <circle cx="{dx:.1f}" cy="{dy:.1f}" r="2.2" fill="{dot_col}"/>'
            )
            lines.append(
                f'      <line x1="{dx - 7.5:.1f}" y1="{dy:.1f}" x2="{dx - 5.5:.1f}" y2="{dy:.1f}" stroke="{FOREST}" stroke-width="0.9"/>'
            )
            lines.append(
                f'      <line x1="{dx + 5.5:.1f}" y1="{dy:.1f}" x2="{dx + 7.5:.1f}" y2="{dy:.1f}" stroke="{FOREST}" stroke-width="0.9"/>'
            )

        # Modelled pendant markers
        for pend in lr.get("pendants", []):
            px, py = proj.pt(pend["centre_mm"][0], pend["centre_mm"][1])
            lines.append(
                f'      <circle cx="{px:.1f}" cy="{py:.1f}" r="11.0" fill="{AMBER}" fill-opacity="0.22" '
                f'stroke="{AMBER}" stroke-width="1.5" stroke-dasharray="3 2"/>'
            )
            lines.append(
                f'      <circle cx="{px:.1f}" cy="{py:.1f}" r="5.2" fill="{PAPER_CARD}" stroke="{AMBER}" stroke-width="1.6"/>'
            )
            lines.append(
                f'      <text x="{px:.1f}" y="{py + 2.8:.1f}" text-anchor="middle" font-size="7.5" '
                f'font-weight="700" fill="{INK}" font-family="system-ui, sans-serif">P</text>'
            )
    lines.append("    </g>")

    # 6. Plumbing & Drainage Waste Run Lines with Fall Annotations
    if plumbing_fixtures:
        lines.append('    <g class="plumbing-runs">')
        for idx, pf in enumerate(plumbing_fixtures):
            p_start = proj.pt(pf["centre_mm"][0], pf["centre_mm"][1])
            p_elbow = proj.pt(pf["elbow_mm"][0], pf["elbow_mm"][1])
            p_end = proj.pt(pf["target_mm"][0], pf["target_mm"][1])

            if pf["long_run_flag"]:
                run_col = RUST
                stroke_w = "2.6"
                dash = ' stroke-dasharray="6 3"'
            elif pf["pipe_diameter_mm"] == 110:
                run_col = FOREST
                stroke_w = "2.8"
                dash = ""
            else:
                run_col = PASS_GREEN
                stroke_w = "2.0"
                dash = ' stroke-dasharray="5 3"'

            lines.append(
                f'      <polyline points="{_pts_str([p_start, p_elbow, p_end])}" fill="none" '
                f'stroke="{run_col}" stroke-width="{stroke_w}"{dash} stroke-linecap="round" stroke-linejoin="round"/>'
            )
            lines.append(
                f'      <circle cx="{p_start[0]:.1f}" cy="{p_start[1]:.1f}" r="3.8" fill="{run_col}" stroke="{PAPER_CARD}" stroke-width="1.1"/>'
            )
            # Wall exit diamond (if not shared declared soil stack)
            if pf["target_source"] != "declared_soil_stack":
                ex, ey = p_end
                lines.append(
                    f'      <polygon points="{ex:.1f},{ey - 4.5:.1f} {ex + 4.5:.1f},{ey:.1f} '
                    f'{ex:.1f},{ey + 4.5:.1f} {ex - 4.5:.1f},{ey:.1f}" fill="{run_col}" stroke="{PAPER_CARD}" stroke-width="0.9"/>'
                )

            # Fall annotation label placed at midpoint of longer leg
            leg1 = math.hypot(p_elbow[0] - p_start[0], p_elbow[1] - p_start[1])
            leg2 = math.hypot(p_end[0] - p_elbow[0], p_end[1] - p_elbow[1])
            if leg1 >= leg2:
                mx = 0.5 * (p_start[0] + p_elbow[0])
                my = 0.5 * (p_start[1] + p_elbow[1])
            else:
                mx = 0.5 * (p_elbow[0] + p_end[0])
                my = 0.5 * (p_elbow[1] + p_end[1])
            # Slight deterministic vertical stagger if multiple fixtures are near each other
            my += (-12.0 if idx % 2 == 0 else 14.0)
            fall_txt = f"{pf['pipe_diameter_mm']}mm {pf['design_run_m']:.2f}m ({pf['min_fall_ratio']}, -{pf['required_invert_drop_mm']:.0f}mm)"
            pill_w = max(110.0, len(fall_txt) * 4.9 + 12.0)
            # Clamp pill inside drawing canvas horizontally
            pill_x = max(vx + 10.0, min(vx + vw - pill_w - 10.0, mx - pill_w / 2.0))
            pill_y = max(vy + 30.0, min(vy + vh - 36.0, my - 8.5))
            lines.append(
                f'      <rect x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w:.1f}" height="16" rx="3" '
                f'fill="{PAPER_CARD}" fill-opacity="0.92" stroke="{run_col}" stroke-width="1.0"/>'
            )
            lines.append(
                f'      <text x="{pill_x + pill_w / 2.0:.1f}" y="{pill_y + 11.2:.1f}" text-anchor="middle" '
                f'font-size="7.8" font-weight="700" fill="{run_col}" font-family="system-ui, sans-serif">{escape(fall_txt)}</text>'
            )

        # Declared soil stack SVP marker
        if plumbing.get("soil_stack_mm") is not None:
            st_x, st_y = proj.pt(plumbing["soil_stack_mm"][0], plumbing["soil_stack_mm"][1])
            lines.append(
                f'      <circle cx="{st_x:.1f}" cy="{st_y:.1f}" r="10.5" fill="{FOREST}" stroke="{PAPER_CARD}" stroke-width="1.8"/>'
            )
            lines.append(
                f'      <text x="{st_x:.1f}" y="{st_y + 3.0:.1f}" text-anchor="middle" font-size="7.5" '
                f'font-weight="700" fill="{PAPER_CARD}" font-family="system-ui, sans-serif">SVP</text>'
            )
        lines.append("    </g>")

    # 7. Room Lighting Badges
    lines.append('    <g class="room-mep-labels">')
    lr_map = {r["room_id"]: r for r in lighting_rooms}
    for room in plan_geom.get("rooms", []):
        lr = lr_map.get(room["id"])
        cx, cy = proj.pt(room["centroid_mm"][0], room["centroid_mm"][1])
        title_txt = _truncate(room["name"], 22)
        sub_txt = (
            f"{lr['target_ambient_lux']} lx | {lr['kelvin']} | {lr['downlight_grid']['cols']}x{lr['downlight_grid']['rows']} LED"
            if lr
            else ""
        )
        bw = max(136.0, max(len(title_txt) * 6.5, len(sub_txt) * 4.8) + 20.0)
        lines.append(
            f'      <rect x="{cx - bw / 2.0:.1f}" y="{cy - 15.0:.1f}" width="{bw:.1f}" height="30" rx="4" '
            f'fill="{PAPER_CARD}" fill-opacity="0.90" stroke="{FOREST}" stroke-width="0.85"/>'
        )
        lines.append(
            f'      <text x="{cx:.1f}" y="{cy - 2.0:.1f}" text-anchor="middle" font-size="9.8" font-weight="700" '
            f'fill="{FOREST}" font-family="Georgia, serif">{escape(title_txt)}</text>'
        )
        lines.append(
            f'      <text x="{cx:.1f}" y="{cy + 10.5:.1f}" text-anchor="middle" font-size="8.0" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(sub_txt)}</text>'
        )
    lines.append("    </g>")

    # Scale bar and north arrow inside canvas
    lines.extend(_render_north_arrow(vx + vw - 36.0, vy + 46.0, north_deg))
    lines.extend(_render_scale_bar(vx + 18.0, vy + vh - 18.0, proj.scale, units_sys))
    lines.append("  </g>")

    # === RIGHT-HAND MEP SCHEDULE PANEL ===
    lines.append('  <g class="mep-schedule">')
    lines.append(
        f'    <rect x="{sx:.1f}" y="{sy:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1.1"/>'
    )
    cur_y = sy + 16.0

    def section_header(title: str, tag: str) -> None:
        nonlocal cur_y
        lines.append(
            f'    <rect x="{sx + 12:.1f}" y="{cur_y:.1f}" width="{sw - 24:.1f}" height="22" rx="3" fill="#eae5d9"/>'
        )
        lines.append(
            f'    <text x="{sx + 20:.1f}" y="{cur_y + 14.5:.1f}" font-size="9.2" font-weight="700" letter-spacing="0.7" '
            f'fill="{FOREST}" font-family="system-ui, sans-serif">{escape(title)}</text>'
        )
        lines.append(
            f'    <text x="{sx + sw - 20:.1f}" y="{cur_y + 14.5:.1f}" text-anchor="end" font-size="8.2" font-weight="600" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(tag)}</text>'
        )
        cur_y += 28.0

    # Section 1: Lighting Schedule
    section_header("1. LIGHTING SCHEDULE", "CIBSE / IES | UF 0.65 x MF 0.80")
    lines.append(
        f'    <text x="{sx + 18:.1f}" y="{cur_y + 8:.1f}" font-size="8.0" font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">ROOM</text>'
    )
    lines.append(
        f'    <text x="{sx + 190:.1f}" y="{cur_y + 8:.1f}" font-size="8.0" font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">TARGET / K</text>'
    )
    lines.append(
        f'    <text x="{sx + 314:.1f}" y="{cur_y + 8:.1f}" font-size="8.0" font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">LUMINAIRES</text>'
    )
    lines.append(
        f'    <text x="{sx + sw - 18:.1f}" y="{cur_y + 8:.1f}" text-anchor="end" font-size="8.0" font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">LUMENS / W</text>'
    )
    cur_y += 14.0
    for idx, lr in enumerate(lighting_rooms):
        if idx % 2 == 1:
            lines.append(f'    <rect x="{sx + 12:.1f}" y="{cur_y - 2:.1f}" width="{sw - 24:.1f}" height="21" fill="#f2eee4" fill-opacity="0.6"/>')
        grid = lr["downlight_grid"]
        lum_str = f"{grid['cols']}x{grid['rows']} ({grid['count']} LED)" + (f" +{lr['pendant_count']}P" if lr["pendant_count"] else "")
        lines.append(
            f'    <text x="{sx + 18:.1f}" y="{cur_y + 12:.1f}" font-size="9.0" font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(_truncate(lr["room_name"], 24))}</text>'
        )
        lines.append(
            f'    <text x="{sx + 190:.1f}" y="{cur_y + 12:.1f}" font-size="8.6" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{lr["target_ambient_lux"]} lx | {escape(lr["kelvin"])}</text>'
        )
        lines.append(
            f'    <text x="{sx + 314:.1f}" y="{cur_y + 12:.1f}" font-size="8.6" fill="{INK}" font-family="system-ui, sans-serif">{escape(lum_str)}</text>'
        )
        lines.append(
            f'    <text x="{sx + sw - 18:.1f}" y="{cur_y + 12:.1f}" text-anchor="end" font-size="8.6" font-weight="600" fill="{PASS_GREEN}" font-family="system-ui, sans-serif">{lr["required_lumens"]:,} lm / {lr["ambient_load_w"]:.0f}W</text>'
        )
        cur_y += 22.0
    cur_y += 8.0

    # Section 2: Electrical & Wet-Zone Schedule
    section_header("2. ELECTRICAL & WET-ZONES", "BS 7671 / NEC")
    elec_sum_txt = (
        f"Double sockets: {electrical.get('total_double_sockets', 0)}  |  "
        f"Shaver units (BS EN 61558-2-5): {electrical.get('total_shaver_units', 0)}  |  "
        f"Dedicated / FCU: {len(dedicated_circuits)}"
    )
    lines.append(
        f'    <text x="{sx + 18:.1f}" y="{cur_y + 10:.1f}" font-size="8.8" font-weight="700" fill="{INK}" font-family="system-ui, sans-serif">{escape(elec_sum_txt)}</text>'
    )
    cur_y += 19.0

    if wet_zones:
        prohibited = [wz for wz in wet_zones if wz["standard_13a_sockets_prohibited"]]
        if prohibited:
            wz_col = RUST
            wz_msg = (
                f"BS 7671 3.0 m rule: NO 13A sockets in {', '.join(w['room_name'] for w in prohibited)} "
                "(shaver unit BS EN 61558-2-5 only; Z1/Z2 IPX4+)"
            )
        else:
            wz_col = WET_BLUE
            wz_msg = "Wet-zones mapped (Z0 IPX7, Z1/Z2 IPX4+); verify >= 3.0 m socket separation."
        lines.append(
            f'    <rect x="{sx + 14:.1f}" y="{cur_y:.1f}" width="{sw - 28:.1f}" height="24" rx="4" '
            f'fill="{wz_col}" fill-opacity="0.12" stroke="{wz_col}" stroke-width="1.0"/>'
        )
        lines.append(
            f'    <text x="{sx + 22:.1f}" y="{cur_y + 15.2:.1f}" font-size="8.3" font-weight="700" '
            f'fill="{wz_col}" font-family="system-ui, sans-serif">{escape(_truncate(wz_msg, 76))}</text>'
        )
        cur_y += 30.0

    if not dedicated_circuits:
        lines.append(
            f'    <text x="{sx + 18:.1f}" y="{cur_y + 11:.1f}" font-size="8.6" fill="{MUTED_INK}" font-family="system-ui, sans-serif">No high-load appliances or switched spurs modelled.</text>'
        )
        cur_y += 20.0
    else:
        for idx, ckt in enumerate(dedicated_circuits[:6]):
            if idx % 2 == 1:
                lines.append(f'    <rect x="{sx + 12:.1f}" y="{cur_y - 2:.1f}" width="{sw - 24:.1f}" height="20" fill="#f2eee4" fill-opacity="0.6"/>')
            badge_col = RUST if ckt["kind"] == "dedicated_circuit" else AMBER
            badge_txt = "CKT" if ckt["kind"] == "dedicated_circuit" else "FCU"
            lines.append(f'    <rect x="{sx + 16:.1f}" y="{cur_y + 1:.1f}" width="32" height="14" rx="2.5" fill="{badge_col}"/>')
            lines.append(
                f'    <text x="{sx + 32:.1f}" y="{cur_y + 11:.1f}" text-anchor="middle" font-size="7.5" font-weight="700" '
                f'fill="{PAPER_CARD}" font-family="system-ui, sans-serif">{badge_txt}</text>'
            )
            lines.append(
                f'    <text x="{sx + 56:.1f}" y="{cur_y + 11.5:.1f}" font-size="8.7" font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(_truncate(ckt["fixture_name"], 26))}</text>'
            )
            lines.append(
                f'    <text x="{sx + sw - 18:.1f}" y="{cur_y + 11.5:.1f}" text-anchor="end" font-size="8.4" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(_truncate(ckt["rating"], 32))}</text>'
            )
            cur_y += 21.0
    cur_y += 8.0

    # Section 3: Plumbing & Drainage Fall Pre-Check
    stack_tag = "Declared SVP" if plumbing.get("soil_stack_declared") else "Nearest Ext Wall"
    section_header("3. PLUMBING & DRAINAGE FALL", f"{stack_tag} | 1:40 / 1:80")
    if not plumbing_fixtures:
        lines.append(
            f'    <text x="{sx + 18:.1f}" y="{cur_y + 12:.1f}" font-size="8.6" fill="{MUTED_INK}" font-family="system-ui, sans-serif">No wet fixtures modelled in this specification.</text>'
        )
        cur_y += 22.0
    else:
        lines.append(
            f'    <text x="{sx + 18:.1f}" y="{cur_y + 8:.1f}" font-size="8.0" font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">WET FIXTURE</text>'
        )
        lines.append(
            f'    <text x="{sx + 206:.1f}" y="{cur_y + 8:.1f}" font-size="8.0" font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">PIPE</text>'
        )
        lines.append(
            f'    <text x="{sx + 258:.1f}" y="{cur_y + 8:.1f}" font-size="8.0" font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">RUN / DROP</text>'
        )
        lines.append(
            f'    <text x="{sx + sw - 18:.1f}" y="{cur_y + 8:.1f}" text-anchor="end" font-size="8.0" font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">CHECK</text>'
        )
        cur_y += 14.0
        for idx, pf in enumerate(plumbing_fixtures[:6]):
            if idx % 2 == 1:
                lines.append(f'    <rect x="{sx + 12:.1f}" y="{cur_y - 2:.1f}" width="{sw - 24:.1f}" height="21" fill="#f2eee4" fill-opacity="0.6"/>')
            pcol = RUST if pf["long_run_flag"] else PASS_GREEN
            plbl = "LONG RUN" if pf["long_run_flag"] else "OK"
            lines.append(
                f'    <text x="{sx + 18:.1f}" y="{cur_y + 12:.1f}" font-size="8.8" font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(_truncate(pf["fixture_name"], 25))}</text>'
            )
            lines.append(
                f'    <text x="{sx + 206:.1f}" y="{cur_y + 12:.1f}" font-size="8.5" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{pf["pipe_diameter_mm"]}mm</text>'
            )
            lines.append(
                f'    <text x="{sx + 258:.1f}" y="{cur_y + 12:.1f}" font-size="8.5" fill="{INK}" font-family="system-ui, sans-serif">{pf["design_run_m"]:.2f}m (-{pf["required_invert_drop_mm"]:.0f}mm @ {escape(pf["min_fall_ratio"])})</text>'
            )
            lines.append(
                f'    <rect x="{sx + sw - 74:.1f}" y="{cur_y + 1:.1f}" width="58" height="15" rx="3" fill="{pcol}"/>'
            )
            lines.append(
                f'    <text x="{sx + sw - 45:.1f}" y="{cur_y + 11.2:.1f}" text-anchor="middle" font-size="7.6" font-weight="700" '
                f'fill="{PAPER_CARD}" font-family="system-ui, sans-serif">{plbl}</text>'
            )
            cur_y += 22.0
    cur_y += 8.0

    # Section 4: Extract Ventilation
    section_header("4. EXTRACT VENTILATION", "UK Part F / ASHRAE 62.2")
    for idx, vr in enumerate(vent_active[:4]):
        if idx % 2 == 1:
            lines.append(f'    <rect x="{sx + 12:.1f}" y="{cur_y - 2:.1f}" width="{sw - 24:.1f}" height="21" fill="#f2eee4" fill-opacity="0.6"/>')
        role = vr["ventilation_role"]
        if role == "kitchen":
            rate_str = f"{vr['intermittent_extract_ls']:.0f} l/s ({vr['intermittent_extract_cfm']} CFM) hob | {vr['intermittent_alt_extract_ls']:.0f} l/s ({vr['intermittent_alt_extract_cfm']} CFM) other"
        elif role in {"bathroom", "utility"}:
            rate_str = f"{vr['intermittent_extract_ls']:.0f} l/s ({vr['intermittent_extract_cfm']} CFM) int. | {vr['continuous_extract_ls']:.0f} l/s cont."
        else:
            rate_str = "Background trickle + purge via windows"
        lines.append(
            f'    <text x="{sx + 18:.1f}" y="{cur_y + 12:.1f}" font-size="8.8" font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(_truncate(vr["room_name"], 22))}</text>'
        )
        lines.append(
            f'    <text x="{sx + sw - 18:.1f}" y="{cur_y + 12:.1f}" text-anchor="end" font-size="8.3" font-weight="600" fill="{FOREST}" font-family="system-ui, sans-serif">{escape(rate_str)}</text>'
        )
        cur_y += 22.0

    lines.append("  </g>")

    # === FOOTER: DRAWING KEY & DESIGN PRE-CHECK CAVEAT ===
    lines.append('  <g class="footer-key">')
    lines.append(
        f'    <rect x="28" y="{footer_y:.1f}" width="{width - 56:.0f}" height="{footer_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1.1"/>'
    )
    split_x = 848.0
    lines.append(
        f'    <line x1="{split_x:.1f}" y1="{footer_y + 10:.1f}" x2="{split_x:.1f}" y2="{footer_y + footer_h - 10:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.9"/>'
    )

    lines.append(
        f'    <text x="44" y="{footer_y + 22:.1f}" font-size="9.8" font-weight="700" letter-spacing="0.8" '
        f'fill="{FOREST}" font-family="system-ui, sans-serif">DRAWING KEY</text>'
    )

    def key_swatch(col_idx: int, row_idx: int, glyph: str, label: str) -> None:
        kx = 44.0 + col_idx * 266.0
        ky = footer_y + 48.0 + row_idx * 34.0
        lines.append(f'    <g transform="translate({kx:.1f} {ky:.1f})">')
        lines.append(f"      {glyph}")
        lines.append(
            f'      <text x="32" y="3.5" font-size="9.0" fill="{INK}" font-family="system-ui, sans-serif">{escape(label)}</text>'
        )
        lines.append("    </g>")

    key_swatch(
        0,
        0,
        f'<circle cx="12" cy="0" r="5.5" fill="{PAPER_CARD}" stroke="{FOREST}" stroke-width="1.35"/>'
        f'<circle cx="12" cy="0" r="2.2" fill="{PASS_GREEN}"/>',
        "LED downlight grid (600 lm)",
    )
    key_swatch(
        1,
        0,
        f'<circle cx="12" cy="0" r="8" fill="{AMBER}" fill-opacity="0.22" stroke="{AMBER}" stroke-width="1.3" stroke-dasharray="3 2"/>'
        f'<circle cx="12" cy="0" r="3.5" fill="{PAPER_CARD}" stroke="{AMBER}" stroke-width="1.4"/>',
        "Modelled pendant fixture",
    )
    key_swatch(
        2,
        0,
        f'<rect x="0" y="-7" width="24" height="14" fill="{WET_BLUE}" fill-opacity="0.24" stroke="{WET_BLUE}" stroke-width="1.4"/>',
        "Wet Zone 0 / 1 (IPX7 / IPX4+)",
    )
    key_swatch(
        0,
        1,
        f'<rect x="0" y="-7" width="24" height="14" fill="{AMBER}" fill-opacity="0.18" stroke="{AMBER}" stroke-width="1.3" stroke-dasharray="4 2"/>',
        "Wet Zone 2 (+0.60 m IPX4+)",
    )
    key_swatch(
        1,
        1,
        f'<line x1="0" y1="0" x2="24" y2="0" stroke="{PASS_GREEN}" stroke-width="2.2" stroke-dasharray="5 2"/>',
        "Waste / soil run (within limit)",
    )
    key_swatch(
        2,
        1,
        f'<line x1="0" y1="0" x2="24" y2="0" stroke="{RUST}" stroke-width="2.5" stroke-dasharray="5 2"/>',
        "Long waste run warning (>3m/6m)",
    )

    # Right half: Explicit Caveat
    cx_cav = split_x + 16.0
    lines.append(
        f'    <rect x="{cx_cav:.1f}" y="{footer_y + 14:.1f}" width="142" height="20" rx="3.5" fill="{AMBER}"/>'
    )
    lines.append(
        f'    <text x="{cx_cav + 71:.1f}" y="{footer_y + 27.5:.1f}" text-anchor="middle" font-size="8.2" '
        f'font-weight="700" letter-spacing="0.5" fill="{PAPER_CARD}" font-family="system-ui, sans-serif">DESIGN PRE-CHECK ONLY</text>'
    )
    cav_lines = _wrap_text(caveat, 78)[:4]
    for i, cline in enumerate(cav_lines):
        lines.append(
            f'    <text x="{cx_cav:.1f}" y="{footer_y + 50 + i * 14.5:.1f}" font-size="8.8" fill="{MUTED_INK}" '
            f'font-family="system-ui, sans-serif">{escape(cline)}</text>'
        )
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
