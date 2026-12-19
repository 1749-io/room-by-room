"""Deterministic geometric multi-option spatial layout optimiser for Room by Room.

Automatically resolves pinched circulation routes and ergonomic layout clashes
while strictly obeying homeowner permission tags (`fixed` items never move by
even 0.1 mm). Reuses the canonical parametric compiler geometry, Shapely and
NetworkX route clearance solver, and 10-check architectural ergonomics auditor.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import math
from typing import Any, Sequence
from xml.sax.saxutils import escape

from room_by_room import ergonomics as ergo_mod
from room_by_room import units as units_mod
from room_by_room.parametric import geometry as geom
from room_by_room.parametric.routes import build_routes_study, evaluate_routes
from room_by_room.parametric.schema import (
    CompiledHouse,
    FurnitureModel,
    OpeningModel,
    RoomModel,
    _room_edge_spec,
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
WALL_FILL = "#d8e0da"
GLASS_FILL = "#cfe0dc"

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

FURNITURE_FILLS: dict[str, str] = {
    "dining_table": "#e4d3b6",
    "round_dining_table": "#e4d3b6",
    "dining_chair": "#ede4d3",
    "sideboard": "#dec7a3",
    "bookcase": "#d9c29e",
    "tv_unit": "#dec7a3",
    "chest_of_drawers": "#dec7a3",
    "console_table": "#e2ceae",
    "rattan_armchair": "#e6cfa8",
    "block_armchair": "#e5cabd",
    "sofa_three_seat": "#dfd3c2",
    "sofa_two_seat": "#dfd3c2",
    "side_table": "#e6d8be",
    "coffee_table": "#e4d3b6",
    "kitchen_run": "#e6e2d8",
    "kitchen_island": "#e2ddd1",
    "fridge": "#dce2df",
    "fridge_freezer": "#dce2df",
    "pendant": "#f6e7c6",
    "roller_blind": "#e8ece9",
}

OPTIMISER_CAVEAT = (
    "Advisory geometric layout optimisation based on modelled room boundaries, "
    "occupied furniture clearances and declared permission tags; verify site "
    "dimensions, electrical/plumbing points and local Building Regulations "
    "before moving fixtures."
)

# Permissions allowed to move within room bounds.
# Any item tagged "fixed" (or not in this set) is strictly immutable.
MOVABLE_PERMISSIONS: frozenset[str] = frozenset({"reposition", "movable", "optional"})

# Storage and cabinet assets eligible for flush wall-snap placements.
WALL_SNAP_ASSETS: frozenset[str] = frozenset({
    "sideboard",
    "bookcase",
    "tv_unit",
    "chest_of_drawers",
    "console_table",
    "cabinet",
    "credenza",
    "wardrobe",
})

DINING_TABLE_ASSETS: frozenset[str] = frozenset({
    "dining_table",
    "round_dining_table",
    "patio_table",
})

DINING_SEAT_ASSETS: frozenset[str] = frozenset({
    "dining_chair",
    "bench",
})

DESK_ASSETS: frozenset[str] = frozenset({"desk"})
DESK_SEAT_ASSETS: frozenset[str] = frozenset({"office_chair"})

CLUSTER_AXIS_SHIFTS_MM: tuple[tuple[float, float], ...] = (
    (150.0, 0.0),
    (-150.0, 0.0),
    (300.0, 0.0),
    (-300.0, 0.0),
    (450.0, 0.0),
    (-450.0, 0.0),
    (0.0, 150.0),
    (0.0, -150.0),
    (0.0, 300.0),
    (0.0, -300.0),
    (0.0, 450.0),
    (0.0, -450.0),
)

CLUSTER_DIAGONAL_SHIFTS_MM: tuple[tuple[float, float], ...] = (
    (150.0, -150.0),
    (300.0, -150.0),
    (150.0, -300.0),
    (300.0, -300.0),
    (-150.0, -150.0),
    (150.0, 150.0),
    (-150.0, 150.0),
    (300.0, 150.0),
)

CLUSTER_ROT90_SHIFTS_MM: tuple[tuple[float, float], ...] = (
    (0.0, 0.0),
    (150.0, 0.0),
    (-150.0, 0.0),
    (0.0, -150.0),
    (0.0, 150.0),
    (300.0, 0.0),
    (-300.0, 0.0),
    (0.0, -300.0),
)


# ---------------------------------------------------------------------------
# Internal geometry and validation helpers
# ---------------------------------------------------------------------------


def _angle_diff_deg(a: float, b: float) -> float:
    """Return shortest unsigned angular difference in degrees in [0, 180]."""
    return abs(((float(a) - float(b) + 180.0) % 360.0) - 180.0)


def _normalise_yaw(yaw_deg: float) -> float:
    val = round(float(yaw_deg) % 360.0, 1)
    return 0.0 if val >= 360.0 or val == -0.0 else val


def _prepare_working_spec(raw_spec: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Deep-copy `raw_spec` and normalise optional `'movable'` permission alias.

    Returns `(normalised_spec, original_permission_by_id)`.
    """
    if not isinstance(raw_spec, dict):
        raise ValueError("spec must be a house_spec dictionary")
    spec = copy.deepcopy(raw_spec)
    orig_perms: dict[str, str] = {}
    furniture = spec.get("furniture")
    if isinstance(furniture, list):
        for idx, entry in enumerate(furniture):
            if not isinstance(entry, dict):
                continue
            raw_perm = str(entry.get("permission") or "reposition").strip().lower()
            if raw_perm == "movable":
                entry["permission"] = "reposition"
            key = str(entry.get("id") or f"__idx_{idx}")
            orig_perms[key] = raw_perm
    return spec, orig_perms


def _rebuild_house_with_placements(
    baseline_house: CompiledHouse,
    placements: dict[str, tuple[geom.Point2D, float]],
) -> CompiledHouse:
    """Create a `CompiledHouse` copy reusing invariant walls/openings/floor geometry."""
    new_furniture: list[FurnitureModel] = []
    for item in baseline_house.furniture:
        if item.id not in placements:
            new_furniture.append(item)
            continue
        centre, yaw = placements[item.id]
        centre_r = geom.round_pt(centre)
        yaw_n = _normalise_yaw(yaw)
        w, d, _ = item.size_mm
        fp = geom.oriented_rect_polygon(centre_r, w, d, yaw_n)
        fvec = geom.rotate_vec(0.0, 1.0, yaw_n)
        fmid = geom.round_pt(geom.local_to_world(centre_r, yaw_n, 0.0, d * 0.5))
        cpoly: list[tuple[float, float]] | None = None
        if item.clearance_front_mm > geom.EPS or item.clearance_back_mm > geom.EPS:
            cpoly = geom.oriented_rect_polygon(
                centre_r,
                w,
                d,
                yaw_n,
                extra_front_mm=item.clearance_front_mm,
                extra_back_mm=item.clearance_back_mm,
            )
        new_furniture.append(
            replace(
                item,
                centre_mm=centre_r,
                yaw_deg=yaw_n,
                footprint_mm=fp,
                front_vector=(round(fvec[0], 4), round(fvec[1], 4)),
                front_midpoint_mm=fmid,
                clearance_polygon_mm=cpoly,
            )
        )
    return replace(baseline_house, furniture=new_furniture)


def _hinged_door_sweep_zones(house: CompiledHouse) -> list[tuple[OpeningModel, list[geom.Polygon2D]]]:
    """Collect full 90 deg sweep polygons for every hinged or double-hinged door."""
    result: list[tuple[OpeningModel, list[geom.Polygon2D]]] = []
    for op in house.openings:
        if op.kind != "door" or op.door_type not in {"hinged", "double_hinged"}:
            continue
        zones = list(op.swing_zone_polygons_mm)
        if not zones:
            swing_dir = (
                op.inward_normal
                if op.swing == "inward"
                else (-op.inward_normal[0], -op.inward_normal[1])
            )
            wt = op.wall_thickness_mm
            far_start = (
                op.jamb_start_mm[0] - op.inward_normal[0] * wt,
                op.jamb_start_mm[1] - op.inward_normal[1] * wt,
            )
            far_end = (
                op.jamb_end_mm[0] - op.inward_normal[0] * wt,
                op.jamb_end_mm[1] - op.inward_normal[1] * wt,
            )
            face_start = op.jamb_start_mm if op.swing == "inward" else far_start
            face_end = op.jamb_end_mm if op.swing == "inward" else far_end
            if op.door_type == "hinged":
                h_pt = face_start if op.hinge == "start" else face_end
                c_dir = op.tangent if op.hinge == "start" else (-op.tangent[0], -op.tangent[1])
                _, _, zone = geom.hinged_leaf_geometry(
                    h_pt, c_dir, swing_dir, op.width_mm, op.leaf_thickness_mm, 90.0
                )
                zones = [zone]
            else:
                half_w = op.width_mm / 2.0
                for h_pt, c_dir in ((face_start, op.tangent), (face_end, (-op.tangent[0], -op.tangent[1]))):
                    _, _, zone = geom.hinged_leaf_geometry(
                        h_pt, c_dir, swing_dir, half_w, op.leaf_thickness_mm, 90.0
                    )
                    zones.append(zone)
        if zones:
            result.append((op, zones))
    return result


def _polygon_inside_room(
    footprint: Sequence[geom.Point2D],
    room: RoomModel,
    *,
    room_shapely: Any | None = None,
) -> bool:
    """Return True if `footprint` sits completely inside `room` within 0.5 mm tolerance."""
    if not footprint:
        return False
    tol = 0.5
    if room.rect_mm is not None:
        x0, y0, x1, y1 = room.rect_mm
        for px, py in footprint:
            if px < x0 - tol or px > x1 + tol or py < y0 - tol or py > y1 + tol:
                return False
        return True

    if room_shapely is not None:
        try:
            from shapely.geometry import Polygon as ShapelyPolygon

            return bool(room_shapely.covers(ShapelyPolygon(footprint)))
        except Exception:
            pass

    n = len(footprint)
    for i in range(n):
        p0 = footprint[i]
        p1 = footprint[(i + 1) % n]
        mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
        if not geom.point_in_polygon(p0, room.polygon_mm):
            return False
        if not geom.point_in_polygon(mid, room.polygon_mm):
            return False
    return geom.point_in_polygon(geom.polygon_centroid(footprint), room.polygon_mm)


def _baseline_pinch_points(
    routes: dict[str, dict[str, Any]],
) -> tuple[list[geom.Point2D], set[str]]:
    """Extract pinch coordinates and obstacle names from baseline route evaluation."""
    restricted_pts: list[geom.Point2D] = []
    all_pts: list[geom.Point2D] = []
    blockers: set[str] = set()
    for jid in sorted(routes):
        res = routes[jid]
        pinch = res.get("pinch_mm")
        beside = res.get("beside")
        if pinch and len(pinch) == 2:
            pt = (float(pinch[0]), float(pinch[1]))
            all_pts.append(pt)
            if res.get("status") != "fits":
                restricted_pts.append(pt)
                if beside:
                    blockers.add(str(beside).lower())
        if res.get("status") != "fits" and beside:
            blockers.add(str(beside).lower())
    return (restricted_pts if restricted_pts else all_pts, blockers)


def _dist_to_points(pt: geom.Point2D, targets: Sequence[geom.Point2D]) -> float:
    if not targets:
        return 0.0
    return min(math.hypot(pt[0] - tx, pt[1] - ty) for tx, ty in targets)


def _item_matches_blocker(item: FurnitureModel, blockers: set[str]) -> bool:
    if not blockers:
        return False
    name_lo = item.name.lower()
    cl_lo = item.clearance_label.lower()
    return any(name_lo in b or b in name_lo or cl_lo in b for b in blockers)


# ---------------------------------------------------------------------------
# Fast exact route & ergonomics screening (reuses house_routes & ergonomics)
# ---------------------------------------------------------------------------


class _FastRouteScreener:
    """Precomputes invariant floor and fixed-obstacle Shapely geometry once per run.

    Uses `room_by_room.house_routes.corridor` directly to measure exact corridor
    widths and pass/measure/restricted statuses without paying Delaunay mesh
    triangulation costs on rejected intermediate candidates.
    """

    def __init__(
        self,
        house: CompiledHouse,
        baseline_study: dict[str, Any],
        furn_name_map: dict[str, str],
        movable_ids: set[str],
    ) -> None:
        self.enabled = False
        self.movable_ids = movable_ids
        self.house = house
        self.journey_static_free: dict[str, Any] = {}
        self.journey_meta: dict[str, dict[str, Any]] = {}
        if not house.journeys:
            return
        try:
            import shapely
            from shapely.geometry import Point, Polygon
            from shapely.ops import unary_union
            from room_by_room import house_routes
        except ImportError:
            return

        self._Polygon = Polygon
        self._unary_union = unary_union
        self._get_parts = shapely.get_parts
        self._corridor = house_routes.corridor
        self._fast_cos = math.cos(math.pi / 12.0)

        floor = house_routes.footprint(baseline_study["floor"], "floor")
        movable_obs_names = {
            furn_name_map[fid] for fid in movable_ids if fid in furn_name_map
        }

        static_obs_polys = [
            house_routes.footprint(val, name)
            for name, val in baseline_study["obstacles"].items()
            if val is not None and name not in movable_obs_names
        ]
        self._base_free = floor.difference(unary_union(static_obs_polys)) if static_obs_polys else floor

        for j in house.journeys:
            j_spec = baseline_study["journeys"][j.id]
            static_in_use = []
            for env_name, env_val in j_spec.get("in_use", {}).items():
                if isinstance(env_val, dict) and "attached_to" in env_val:
                    if env_val["attached_to"] in movable_obs_names:
                        continue
                    static_in_use.append(house_routes.footprint(env_val["outline"], env_name))
                else:
                    static_in_use.append(house_routes.footprint(env_val, env_name))
            self.journey_static_free[j.id] = unary_union(static_in_use) if static_in_use else None
            self.journey_meta[j.id] = {
                "start": Point(j.start_mm[0], j.start_mm[1]),
                "end": Point(j.end_mm[0], j.end_mm[1]),
                "width_mm": float(j.width_mm),
                "uncertainty_mm": float(j.uncertainty_mm),
                "measurements": list(j.measurements),
                "movable_clearances": [fid for fid in j.include_clearances if fid in movable_ids],
            }
        self.enabled = True

    def _fast_corridor_fits(self, free: Any, start_pt: Any, end_pt: Any, width: float) -> bool:
        if width <= 0.0:
            inset = free
        else:
            radius = width / (2.0 * self._fast_cos)
            inset = free.buffer(-radius, quad_segs=3)
        if inset.is_empty:
            return False
        for region in self._get_parts(inset):
            if region.geom_type == "Polygon" and region.covers(start_pt) and region.covers(end_pt):
                return True
        return False

    def screen(self, cand_house: CompiledHouse) -> dict[str, dict[str, Any]]:
        if not self.house.journeys:
            return {}
        if not self.enabled:
            study, _ = build_routes_study(cand_house)
            return evaluate_routes(cand_house, study)

        Polygon = self._Polygon
        unary_union = self._unary_union
        corridor = self._corridor

        furn_by_id = {f.id: f for f in cand_house.furniture}
        movable_obs_polys = [
            Polygon(f.footprint_mm)
            for f in cand_house.furniture
            if f.id in self.movable_ids and f.route_obstacle
        ]
        cand_base_free = (
            self._base_free.difference(unary_union(movable_obs_polys))
            if movable_obs_polys
            else self._base_free
        )

        results: dict[str, dict[str, Any]] = {}
        for j in self.house.journeys:
            meta = self.journey_meta[j.id]
            dyn_polys = []
            static_in_use = self.journey_static_free[j.id]
            if static_in_use is not None:
                dyn_polys.append(static_in_use)
            for fid in meta["movable_clearances"]:
                item = furn_by_id.get(fid)
                if item is not None and item.clearance_polygon_mm is not None:
                    dyn_polys.append(Polygon(item.clearance_polygon_mm))
            free = (
                cand_base_free.difference(unary_union(dyn_polys) if len(dyn_polys) > 1 else dyn_polys[0])
                if dyn_polys
                else cand_base_free
            )

            start_pt = meta["start"]
            end_pt = meta["end"]
            width = meta["width_mm"]
            unc = meta["uncertainty_mm"]
            has_meas = bool(meta["measurements"])

            if not self._fast_corridor_fits(free, start_pt, end_pt, 0.0):
                status = "measure" if (has_meas or unc) else "restricted"
                results[j.id] = {
                    "id": j.id,
                    "status": status,
                    "required_mm": width,
                    "uncertainty_mm": unc,
                    "tested_mm": 0,
                }
                continue

            low = 0
            high = math.ceil(2.0 * min(start_pt.distance(free.boundary), end_pt.distance(free.boundary))) + 1
            while high - low > 24:
                mid = (low + high) // 2
                if self._fast_corridor_fits(free, start_pt, end_pt, float(mid)):
                    low = mid
                else:
                    high = mid

            # Fast status classification with exact corridor check only in the borderline band
            hi_thresh = width + unc
            lo_thresh = max(0.0, width - unc)
            if has_meas:
                status = "measure"
            elif low >= hi_thresh + 36.0:
                status = "fits"
            elif high < lo_thresh - 36.0:
                status = "restricted"
            else:
                comfortable = corridor(free, start_pt, end_pt, hi_thresh)
                if comfortable is not None:
                    status = "fits"
                elif corridor(free, start_pt, end_pt, lo_thresh) is not None:
                    status = "measure"
                else:
                    status = "restricted"

            results[j.id] = {
                "id": j.id,
                "status": status,
                "required_mm": width,
                "uncertainty_mm": unc,
                "tested_mm": low,
            }
        return results


def _fast_screen_ergonomics(
    cand_house: CompiledHouse,
    baseline_ergo: dict[str, Any],
    *,
    use_shapely_bathrooms: bool,
) -> dict[str, Any]:
    """Run exact ergonomic checks directly on `cand_house` without re-parsing JSON."""
    base_map = {c["id"]: c for c in baseline_ergo["checks"]}
    door_width_chk = dict(base_map["door_clear_width"])
    glazing_chk = dict(base_map["glazing_ratio_and_overheating"])

    # Geometric pre-filter already strictly verified zero moved overlaps & zero door-swing clashes.
    ov_chk = (
        dict(base_map["furniture_overlaps"])
        if base_map["furniture_overlaps"]["status"] == "pass"
        else ergo_mod._check_furniture_overlaps(cand_house, use_shapely=False)
    )
    ds_chk = (
        dict(base_map["door_swing_clearance"])
        if base_map["door_swing_clearance"]["status"] == "pass"
        else ergo_mod._check_door_swing_clearance(cand_house, use_shapely=False)
    )

    raw_checks = [
        ov_chk,
        door_width_chk,
        ds_chk,
        ergo_mod._check_kitchen_work_triangle(cand_house),
        ergo_mod._check_kitchen_aisle_clearance(cand_house, use_shapely=False),
        ergo_mod._check_dining_chair_pullback(cand_house),
        ergo_mod._check_living_coffee_table_reach(cand_house, use_shapely=False),
        ergo_mod._check_bedroom_bed_access(cand_house),
        ergo_mod._check_bathroom_clearances(cand_house, use_shapely=use_shapely_bathrooms),
        glazing_chk,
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
            w = ergo_mod.CHECK_WEIGHTS.get(chk["id"], 10.0)
            total_weight += w
            if status == "pass":
                earned_weight += w
            elif status == "advisory":
                earned_weight += w * 0.72
            else:
                earned_weight += w * (0.25 * max(0.0, min(1.0, pass_frac)))
        clean_checks.append(chk)

    score = int(round(100.0 * earned_weight / total_weight)) if total_weight > 0.0 else 100
    score = max(0, min(100, score))

    if score >= 90 and summary_counts["fail"] == 0:
        grade = "Excellent"
    elif score >= 75 and summary_counts["fail"] <= 1:
        grade = "Good"
    elif score >= 55:
        grade = "Needs Attention"
    else:
        grade = "Action Required"

    return {
        "livability_score": score,
        "grade": grade,
        "summary_counts": summary_counts,
        "checks": clean_checks,
    }


# ---------------------------------------------------------------------------
# Cluster grouping and wall-snap placement generation
# ---------------------------------------------------------------------------


def _build_movable_clusters(
    house: CompiledHouse,
    movable_ids: set[str],
    storage_ids: set[str],
    pinch_pts: Sequence[geom.Point2D],
    blockers: set[str],
) -> list[dict[str, Any]]:
    """Group cohesive dining/desk sets into rigid clusters plus remaining movable items."""
    by_room: dict[str, list[FurnitureModel]] = {}
    for item in house.furniture:
        if item.id in movable_ids:
            by_room.setdefault(item.room_id, []).append(item)

    clusters: list[dict[str, Any]] = []
    assigned: set[str] = set(storage_ids)

    for room_id in sorted(by_room):
        room_items = sorted(by_room[room_id], key=lambda f: f.id)

        # 1. Dining table + nearby dining chairs/benches + centred overhead pendant
        tables = [
            f
            for f in room_items
            if f.id not in assigned and ergo_mod._is_floor_standing(f) and f.asset in DINING_TABLE_ASSETS
        ]
        seats = [
            f
            for f in room_items
            if f.id not in assigned and ergo_mod._is_floor_standing(f) and f.asset in DINING_SEAT_ASSETS
        ]
        pendants = [
            f
            for f in room_items
            if f.id not in assigned and f.asset == "pendant"
        ]

        seat_assign: dict[str, list[FurnitureModel]] = {t.id: [] for t in tables}
        for seat in seats:
            if not tables:
                break
            best_t: FurnitureModel | None = None
            best_d = 450.0
            for t in tables:
                d = ergo_mod._polygon_min_distance(seat.footprint_mm, t.footprint_mm, use_shapely=False)
                if d <= best_d:
                    best_d = d
                    best_t = t
            if best_t is not None:
                seat_assign[best_t.id].append(seat)

        for t in tables:
            members: list[FurnitureModel] = [t] + sorted(seat_assign[t.id], key=lambda f: f.id)
            for pend in pendants:
                if pend.id in assigned:
                    continue
                if math.hypot(pend.centre_mm[0] - t.centre_mm[0], pend.centre_mm[1] - t.centre_mm[1]) <= 250.0:
                    members.append(pend)
            for m in members:
                assigned.add(m.id)
            clusters.append(
                {
                    "id": f"cluster_{t.id}",
                    "kind": "dining_cluster",
                    "room_id": room_id,
                    "anchor": t,
                    "members": members,
                    "rotatable": True,
                }
            )

        # 2. Desk + nearby office chair
        desks = [
            f
            for f in room_items
            if f.id not in assigned and ergo_mod._is_floor_standing(f) and f.asset in DESK_ASSETS
        ]
        office_chairs = [
            f
            for f in room_items
            if f.id not in assigned and ergo_mod._is_floor_standing(f) and f.asset in DESK_SEAT_ASSETS
        ]
        for desk in desks:
            members = [desk]
            for oc in office_chairs:
                if oc.id in assigned:
                    continue
                d = ergo_mod._polygon_min_distance(oc.footprint_mm, desk.footprint_mm, use_shapely=False)
                if d <= 450.0:
                    members.append(oc)
            for m in members:
                assigned.add(m.id)
            clusters.append(
                {
                    "id": f"cluster_{desk.id}",
                    "kind": "desk_cluster",
                    "room_id": room_id,
                    "anchor": desk,
                    "members": members,
                    "rotatable": True,
                }
            )

        # 3. Remaining standalone movable floor-standing items
        for item in room_items:
            if item.id in assigned or not ergo_mod._is_floor_standing(item):
                continue
            assigned.add(item.id)
            clusters.append(
                {
                    "id": f"cluster_{item.id}",
                    "kind": "single_item",
                    "room_id": room_id,
                    "anchor": item,
                    "members": [item],
                    "rotatable": abs(item.size_mm[0] - item.size_mm[1]) >= 100.0,
                }
            )

    def _cluster_sort_key(c: dict[str, Any]) -> tuple[int, int, float, int, str]:
        hit_blocker = 0 if any(_item_matches_blocker(m, blockers) for m in c["members"]) else 1
        is_dining = 0 if c["kind"] == "dining_cluster" else 1
        dist = round(_dist_to_points(c["anchor"].centre_mm, pinch_pts), 1)
        return (hit_blocker, is_dining, dist, -len(c["members"]), c["id"])

    clusters.sort(key=_cluster_sort_key)
    return clusters


def _wall_names_for_room(room: RoomModel) -> list[str]:
    if room.rect_mm is not None:
        walls = ["west", "east", "north", "south"]
    else:
        walls = [f"edge_{i}" for i in range(len(room.polygon_mm))]
    return [w for w in walls if w not in room.open_edges]


def _generate_wall_snap_moves(
    item: FurnitureModel,
    room: RoomModel,
    house: CompiledHouse,
    locked_ids: set[str],
    door_sweeps: list[tuple[OpeningModel, list[geom.Polygon2D]]],
) -> list[dict[str, Any]]:
    """Generate clean flush-to-wall placements along unobstructed wall segments."""
    width_mm, depth_mm, height_mm = item.size_mm
    wall_names = _wall_names_for_room(room)
    if not wall_names:
        return []

    fixed_in_room = [
        f
        for f in house.furniture
        if f.room_id == room.id and f.id != item.id and f.id in locked_ids and ergo_mod._is_floor_standing(f)
    ]

    def _collect_for_mode(*, skip_windows: bool, door_margin_mm: float) -> list[dict[str, Any]]:
        moves: list[dict[str, Any]] = []
        for wall_name in wall_names:
            edge_start, edge_end, tangent, inward_normal = _room_edge_spec(room, wall_name)
            edge_len = math.hypot(edge_end[0] - edge_start[0], edge_end[1] - edge_start[1])
            if edge_len < width_mm - geom.EPS:
                continue

            # Back flush to wall means item front (+Y) aligns with inward_normal.
            yaw_deg = _normalise_yaw(math.degrees(math.atan2(-inward_normal[0], inward_normal[1])))

            band_depth = depth_mm + 20.0
            band_poly = geom.ensure_ccw(
                [
                    edge_start,
                    edge_end,
                    (edge_end[0] + inward_normal[0] * band_depth, edge_end[1] + inward_normal[1] * band_depth),
                    (edge_start[0] + inward_normal[0] * band_depth, edge_start[1] + inward_normal[1] * band_depth),
                ]
            )

            blocked: list[tuple[float, float]] = []

            # 1. Doors, archways and windows on this wall.
            for op in house.openings:
                if op.room_id != room.id or op.wall_name != wall_name:
                    continue
                if op.kind in {"door", "archway"}:
                    blocked.append(
                        (
                            max(0.0, op.offset_room_mm - door_margin_mm),
                            min(edge_len, op.offset_room_mm + op.width_mm + door_margin_mm),
                        )
                    )
                elif op.kind == "window":
                    if skip_windows or height_mm > op.sill_mm - 20.0:
                        blocked.append(
                            (
                                max(0.0, op.offset_room_mm),
                                min(edge_len, op.offset_room_mm + op.width_mm),
                            )
                        )

            # 2. Hinged door sweep zones touching this wall's depth band.
            for op, zones in door_sweeps:
                for zone in zones:
                    if ergo_mod._polygon_intersection_area(band_poly, zone, use_shapely=False) <= 1.0:
                        continue
                    us = [
                        (px - edge_start[0]) * tangent[0] + (py - edge_start[1]) * tangent[1]
                        for px, py in zone
                    ]
                    blocked.append((max(0.0, min(us) - 20.0), min(edge_len, max(us) + 20.0)))

            # 3. Fixed / locked floor-standing furniture intersecting this wall's depth band.
            for fx in fixed_in_room:
                if ergo_mod._polygon_intersection_area(band_poly, fx.footprint_mm, use_shapely=False) <= 1.0:
                    continue
                us = [
                    (px - edge_start[0]) * tangent[0] + (py - edge_start[1]) * tangent[1]
                    for px, py in fx.footprint_mm
                ]
                blocked.append((max(0.0, min(us) - 20.0), min(edge_len, max(us) + 20.0)))

            free_spans = geom.subtract_intervals((0.0, edge_len), blocked)
            for s0, s1 in free_spans:
                span_len = s1 - s0
                if span_len < width_mm - geom.EPS:
                    continue
                slack = span_len - width_mm
                anchor_us: list[tuple[str, float]] = [("centred", 0.5 * (s0 + s1))]
                if slack >= 120.0:
                    trim = min(60.0, slack * 0.25)
                    u_hi = s1 - width_mm * 0.5 - trim
                    u_lo = s0 + width_mm * 0.5 + trim
                    anchor_us.append(("upper", u_hi))
                    anchor_us.append(("lower", u_lo))

                chosen_us: list[tuple[str, float]] = []
                for pos_tag, u_val in anchor_us:
                    u_clamped = max(s0 + width_mm * 0.5, min(s1 - width_mm * 0.5, u_val))
                    if all(abs(u_clamped - prev_u) >= 80.0 for _, prev_u in chosen_us):
                        chosen_us.append((pos_tag, u_clamped))

                for pos_tag, u_val in chosen_us:
                    cx = round(edge_start[0] + u_val * tangent[0] + (depth_mm * 0.5) * inward_normal[0], 1)
                    cy = round(edge_start[1] + u_val * tangent[1] + (depth_mm * 0.5) * inward_normal[1], 1)
                    if (
                        math.hypot(cx - item.centre_mm[0], cy - item.centre_mm[1]) < 25.0
                        and _angle_diff_deg(yaw_deg, item.yaw_deg) < 5.0
                    ):
                        continue
                    moves.append(
                        {
                            "placements": {item.id: ((cx, cy), yaw_deg)},
                            "wall_name": wall_name,
                            "pos_tag": pos_tag,
                            "item_id": item.id,
                            "description": f"Move {item.name} flush to {wall_name} wall",
                        }
                    )
        return moves

    primary = _collect_for_mode(skip_windows=True, door_margin_mm=80.0)
    if primary:
        return primary
    tight = _collect_for_mode(skip_windows=True, door_margin_mm=20.0)
    if tight:
        return tight
    return _collect_for_mode(skip_windows=False, door_margin_mm=20.0)


def _cluster_transform_placements(
    cluster: dict[str, Any],
    dx: float,
    dy: float,
    rot_deg: float = 0.0,
) -> dict[str, tuple[geom.Point2D, float]]:
    """Compute rigid translation + rotation placements for every member of `cluster`."""
    anchor: FurnitureModel = cluster["anchor"]
    ax, ay = anchor.centre_mm
    placements: dict[str, tuple[geom.Point2D, float]] = {}
    for member in cluster["members"]:
        rx = member.centre_mm[0] - ax
        ry = member.centre_mm[1] - ay
        if abs(rot_deg) > geom.EPS:
            rx, ry = geom.rotate_vec(rx, ry, rot_deg)
        nx = round(ax + rx + dx, 1)
        ny = round(ay + ry + dy, 1)
        if member.asset == "pendant":
            nyaw = _normalise_yaw(member.yaw_deg)
        else:
            nyaw = _normalise_yaw(member.yaw_deg + rot_deg)
        placements[member.id] = ((nx, ny), nyaw)
    return placements


def _describe_cluster_move(cluster: dict[str, Any], dx: float, dy: float, rot_deg: float) -> str:
    name = cluster["anchor"].name
    parts: list[str] = []
    if abs(rot_deg) > geom.EPS:
        parts.append(f"rotate {rot_deg:.0f} deg")
    if abs(dx) > geom.EPS:
        direction = "east" if dx > 0 else "west"
        parts.append(f"shift {abs(dx):.0f} mm {direction}")
    if abs(dy) > geom.EPS:
        direction = "north" if dy > 0 else "south"
        parts.append(f"shift {abs(dy):.0f} mm {direction}")
    action = " and ".join(parts) if parts else "reposition"
    group_label = f"{name} group" if len(cluster["members"]) > 1 else name
    return f"{action.capitalize()} ({group_label})"


# ---------------------------------------------------------------------------
# Feasibility verification, scoring and spec materialisation
# ---------------------------------------------------------------------------


def _assert_fixed_items_unchanged(
    baseline_house: CompiledHouse,
    candidate_spec: dict[str, Any],
    fixed_ids: set[str],
) -> None:
    """Strictly assert no `fixed` item moved by even 0.001 mm or rotated."""
    baseline_by_id = {f.id: f for f in baseline_house.furniture}
    cand_furniture = candidate_spec.get("furniture") or []
    for idx, entry in enumerate(cand_furniture):
        fid = str(entry.get("id") or baseline_house.furniture[idx].id)
        if fid not in fixed_ids:
            continue
        base = baseline_by_id[fid]
        cx, cy = float(entry["centre_mm"][0]), float(entry["centre_mm"][1])
        yaw = float(entry.get("yaw_deg", 0.0))
        shift = math.hypot(cx - base.centre_mm[0], cy - base.centre_mm[1])
        yaw_delta = _angle_diff_deg(yaw, base.yaw_deg)
        if shift > 1e-6 or yaw_delta > 1e-6:
            raise AssertionError(
                f"Fixed item {fid!r} moved unexpectedly (shift={shift:.4f} mm, yaw_delta={yaw_delta:.4f} deg)"
            )


def _is_candidate_geometrically_feasible(
    placements: dict[str, tuple[geom.Point2D, float]],
    baseline_house: CompiledHouse,
    locked_ids: set[str],
    door_sweeps: list[tuple[OpeningModel, list[geom.Polygon2D]]],
    room_shapely_map: dict[str, Any],
    journey_endpoints: Sequence[geom.Point2D],
    baseline_covered_endpoints: set[int],
) -> bool:
    """Fast deterministic geometric pre-filter before running route/ergonomics solvers."""
    if not placements:
        return True

    for fid in placements:
        if fid in locked_ids:
            return False

    room_map = {r.id: r for r in baseline_house.rooms}
    moved_ids = set(placements.keys())

    affected_rooms: set[str] = set()
    updated_footprints: dict[str, geom.Polygon2D] = {}
    updated_bounds: dict[str, tuple[float, float, float, float]] = {}

    for item in baseline_house.furniture:
        if item.id in placements:
            centre, yaw = placements[item.id]
            fp = geom.oriented_rect_polygon(centre, item.size_mm[0], item.size_mm[1], yaw)
            updated_footprints[item.id] = fp
            updated_bounds[item.id] = geom.polygon_bounds(fp)
            affected_rooms.add(item.room_id)
        else:
            updated_footprints[item.id] = item.footprint_mm
            updated_bounds[item.id] = geom.polygon_bounds(item.footprint_mm)

    # 1. Every moved item must stay cleanly inside its room polygon.
    for item in baseline_house.furniture:
        if item.id not in moved_ids:
            continue
        room = room_map[item.room_id]
        if not _polygon_inside_room(
            updated_footprints[item.id],
            room,
            room_shapely=room_shapely_map.get(room.id),
        ):
            return False

    # 2. Zero floor-standing furniture collisions (honouring normal chair-table tuck).
    floor_items = [
        f
        for f in baseline_house.furniture
        if f.room_id in affected_rooms and ergo_mod._is_floor_standing(f)
    ]
    for i in range(len(floor_items)):
        a = floor_items[i]
        for j in range(i + 1, len(floor_items)):
            b = floor_items[j]
            if a.room_id != b.room_id:
                continue
            if a.id not in moved_ids and b.id not in moved_ids:
                continue
            if not ergo_mod._bbox_overlap(updated_bounds[a.id], updated_bounds[b.id], margin=0.5):
                continue
            area = ergo_mod._polygon_intersection_area(
                updated_footprints[a.id],
                updated_footprints[b.id],
                use_shapely=False,
            )
            if area <= 1.0:
                continue
            if ergo_mod._is_normal_chair_table_tuck(a, b, area):
                continue
            return False

    # 3. Zero hinged door-swing clashes with moved floor-standing items.
    for op, zones in door_sweeps:
        for zone in zones:
            z_bb = geom.polygon_bounds(zone)
            for item in floor_items:
                if item.id not in moved_ids:
                    continue
                if not ergo_mod._bbox_overlap(z_bb, updated_bounds[item.id], margin=0.5):
                    continue
                area = ergo_mod._polygon_intersection_area(
                    zone,
                    updated_footprints[item.id],
                    use_shapely=False,
                )
                if area > 1.0:
                    return False

    # 4. Moved floor-standing items must not cover a previously clear journey endpoint.
    for ep_idx, ep in enumerate(journey_endpoints):
        if ep_idx in baseline_covered_endpoints:
            continue
        for item in floor_items:
            if item.id not in moved_ids:
                continue
            bb = updated_bounds[item.id]
            if bb[0] <= ep[0] <= bb[2] and bb[1] <= ep[1] <= bb[3]:
                if geom.point_in_polygon(ep, updated_footprints[item.id]):
                    return False

    return True


def _materialise_candidate_spec(
    working_spec: dict[str, Any],
    baseline_house: CompiledHouse,
    placements: dict[str, tuple[geom.Point2D, float]],
    *,
    option_name: str | None = None,
    basis_note: str | None = None,
) -> dict[str, Any]:
    """Produce a complete valid `house_spec` v1 dict with updated furniture coordinates."""
    cand_spec = copy.deepcopy(working_spec)
    raw_furniture = cand_spec.get("furniture") or []
    for idx, entry in enumerate(raw_furniture):
        model = baseline_house.furniture[idx]
        if model.id in placements:
            centre, yaw = placements[model.id]
            entry["centre_mm"] = [round(float(centre[0]), 1), round(float(centre[1]), 1)]
            entry["yaw_deg"] = _normalise_yaw(yaw)
    if option_name is not None:
        cand_spec["option_name"] = option_name
    if basis_note is not None:
        cand_spec["basis"] = basis_note
    return cand_spec


def _compute_moved_items(
    baseline_house: CompiledHouse,
    placements: dict[str, tuple[geom.Point2D, float]],
    orig_perms: dict[str, str],
) -> tuple[list[dict[str, Any]], float]:
    """Compute exact `moved_items` records and total Euclidean displacement (mm)."""
    moved: list[dict[str, Any]] = []
    total_disp = 0.0
    for idx, item in enumerate(baseline_house.furniture):
        if item.id not in placements:
            continue
        new_centre, new_yaw = placements[item.id]
        shift_mm = round(
            math.hypot(new_centre[0] - item.centre_mm[0], new_centre[1] - item.centre_mm[1]),
            1,
        )
        yaw_before = _normalise_yaw(item.yaw_deg)
        yaw_after = _normalise_yaw(new_yaw)
        yaw_delta = _angle_diff_deg(yaw_after, yaw_before)
        if shift_mm < 0.1 and yaw_delta < 0.1:
            continue
        effective_disp = shift_mm + (
            150.0 * (yaw_delta / 90.0) if shift_mm < 1.0 and yaw_delta >= 1.0 else 0.0
        )
        total_disp += effective_disp
        perm_label = orig_perms.get(item.id, orig_perms.get(f"__idx_{idx}", item.permission))
        moved.append(
            {
                "id": item.id,
                "name": item.name,
                "asset": item.asset,
                "room_id": item.room_id,
                "permission": perm_label,
                "before_mm": [round(item.centre_mm[0], 1), round(item.centre_mm[1], 1)],
                "after_mm": [round(new_centre[0], 1), round(new_centre[1], 1)],
                "yaw_before": yaw_before,
                "yaw_after": yaw_after,
                "shift_mm": shift_mm,
            }
        )
    return moved, round(total_disp, 1)


def _route_metrics(routes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    total = len(routes)
    if total == 0:
        return {
            "all_journeys_fit": True,
            "fitting_journeys": 0,
            "total_journeys": 0,
            "min_tested_mm": None,
            "mean_tested_mm": None,
            "worst_journey_id": None,
            "worst_journey_status": None,
        }
    fitting = sum(1 for r in routes.values() if r.get("status") == "fits")
    tested_pairs: list[tuple[float, str, str]] = []
    for jid in sorted(routes):
        r = routes[jid]
        t_val = r.get("tested_mm")
        tested_pairs.append(
            (float(t_val) if t_val is not None else 0.0, jid, str(r.get("status") or "restricted"))
        )
    tested_pairs.sort(key=lambda row: (row[0], row[1]))
    min_mm, worst_id, worst_status = tested_pairs[0]
    mean_mm = sum(row[0] for row in tested_pairs) / len(tested_pairs)
    return {
        "all_journeys_fit": fitting == total,
        "fitting_journeys": fitting,
        "total_journeys": total,
        "min_tested_mm": round(min_mm, 1),
        "mean_tested_mm": round(mean_mm, 1),
        "worst_journey_id": worst_id,
        "worst_journey_status": worst_status,
    }


def _chair_pullback_mm(ergo_report: dict[str, Any]) -> float | None:
    for chk in ergo_report.get("checks", []):
        if chk.get("id") == "dining_chair_pullback" and chk.get("status") != "not_applicable":
            val = chk.get("measured_mm")
            return float(val) if val is not None else None
    return None


def _compute_composite_score(
    rmetrics: dict[str, Any],
    livability_score: int,
    total_displacement_mm: float,
    moved_count: int,
    *,
    chair_pullback_mm: float | None = None,
    baseline_chair_pullback_mm: float | None = None,
) -> float:
    """Multi-objective score prioritising:
    1. All journeys fitting (`status == 'fits'`),
    2. Minimum journey clearance (`min_tested_mm`),
    3. Ergonomics `livability_score`,
    4. Minimal total displacement (without regressing chair usability).
    """
    tier_bonus = 100_000.0 if rmetrics["all_journeys_fit"] else 0.0
    fit_bonus = 10_000.0 * float(rmetrics["fitting_journeys"])
    min_mm = float(rmetrics["min_tested_mm"] or 0.0)
    mean_mm = float(rmetrics["mean_tested_mm"] or 0.0)
    clearance_term = min_mm * 2.5 + mean_mm * 0.25
    ergo_term = float(livability_score) * 20.0
    displacement_penalty = total_displacement_mm * 0.02 + float(moved_count) * 5.0

    # Penalise moves that squeeze a dining chair backrest tighter than baseline into < 350 mm
    regression_penalty = 0.0
    if (
        chair_pullback_mm is not None
        and baseline_chair_pullback_mm is not None
        and chair_pullback_mm < min(350.0, baseline_chair_pullback_mm - 20.0)
    ):
        regression_penalty = 500.0 + (baseline_chair_pullback_mm - chair_pullback_mm) * 2.0

    return round(
        tier_bonus + fit_bonus + clearance_term + ergo_term - displacement_penalty - regression_penalty,
        2,
    )


def _canonical_state_key(
    placements: dict[str, tuple[geom.Point2D, float]],
) -> tuple[tuple[str, int, int, int], ...]:
    return tuple(
        (fid, int(round(pos[0])), int(round(pos[1])), int(round(_normalise_yaw(yaw))))
        for fid, (pos, yaw) in sorted(placements.items())
    )


def _has_moved_ergo_failure(
    ergo_report: dict[str, Any],
    moved_ids: set[str],
    baseline_ergo: dict[str, Any],
) -> bool:
    """Return True if candidate fails overlap or door-swing checks due to moved items."""
    base_map = {c["id"]: c for c in baseline_ergo["checks"]}
    cand_map = {c["id"]: c for c in ergo_report["checks"]}

    ov = cand_map.get("furniture_overlaps")
    if ov and ov["status"] == "fail":
        base_ov = base_map.get("furniture_overlaps")
        if not base_ov or base_ov["status"] != "fail":
            return True
        for col in ov.get("details", {}).get("collisions", []):
            if any(item_id in moved_ids for item_id in col.get("items", [])):
                return True

    ds = cand_map.get("door_swing_clearance")
    if ds and ds["status"] == "fail":
        base_ds = base_map.get("door_swing_clearance")
        if not base_ds or base_ds["status"] != "fail":
            return True
        for hit in ds.get("details", {}).get("blocked_swings", []):
            if hit.get("item_id") in moved_ids:
                return True

    return False


# ---------------------------------------------------------------------------
# Pareto selection and option labelling
# ---------------------------------------------------------------------------


def _pareto_vector(cand: dict[str, Any]) -> tuple[int, int, float, int, float]:
    """Objectives to maximise: (all_fit, fitting_count, min_mm, livability, -displacement)."""
    rm = cand["route_metrics"]
    return (
        1 if rm["all_journeys_fit"] else 0,
        int(rm["fitting_journeys"]),
        round(float(rm["min_tested_mm"] or 0.0), 1),
        int(cand["livability_score"]),
        -round(float(cand["total_displacement_mm"]), 1),
    )


def _dominates(vec_a: tuple[Any, ...], vec_b: tuple[Any, ...]) -> bool:
    return all(a >= b for a, b in zip(vec_a, vec_b)) and any(a > b for a, b in zip(vec_a, vec_b))


def _options_are_distinct(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Return True if two options represent genuinely distinct layout choices."""
    map_a = {m["id"]: m for m in a["moved_items"]}
    map_b = {m["id"]: m for m in b["moved_items"]}
    ids_a = set(map_a.keys())
    ids_b = set(map_b.keys())
    if ids_a != ids_b:
        return True
    if not ids_a:
        return False
    for fid in ids_a:
        ma, mb = map_a[fid], map_b[fid]
        if _angle_diff_deg(ma["yaw_after"], mb["yaw_after"]) >= 45.0:
            return True
        dist = math.hypot(
            ma["after_mm"][0] - mb["after_mm"][0],
            ma["after_mm"][1] - mb["after_mm"][1],
        )
        if dist >= 250.0:
            return True
    return False


def _select_pareto_options(
    evaluated: list[dict[str, Any]],
    baseline_record: dict[str, Any],
    *,
    max_options: int = 3,
) -> list[dict[str, Any]]:
    """Select up to `max_options` distinct top Pareto-optimal layout options."""
    pool = [baseline_record] + evaluated
    pool.sort(key=lambda c: (-c["score"], c["total_displacement_mm"], c["state_key"]))

    best = pool[0]
    if best is baseline_record:
        return [baseline_record]

    improving = [c for c in evaluated if c["score"] > baseline_record["score"]]
    if not improving:
        return [baseline_record]

    vecs = [_pareto_vector(c) for c in improving]
    pareto_front: list[dict[str, Any]] = []
    for i, cand in enumerate(improving):
        if not any(_dominates(vecs[j], vecs[i]) for j in range(len(improving)) if j != i):
            cand["pareto_optimal"] = True
            pareto_front.append(cand)
        else:
            cand["pareto_optimal"] = False

    pareto_front.sort(key=lambda c: (-c["score"], c["total_displacement_mm"], c["state_key"]))

    selected: list[dict[str, Any]] = [best]

    # Surface the best minimal-move all-fit Pareto option (fewest moved items, highest score).
    fitting_pareto = [c for c in pareto_front if c["route_metrics"]["all_journeys_fit"]]
    if fitting_pareto:
        min_disrupt = min(
            fitting_pareto,
            key=lambda c: (len(c["moved_items"]), -c["score"], c["total_displacement_mm"], c["state_key"]),
        )
        if all(_options_are_distinct(min_disrupt, s) for s in selected):
            selected.append(min_disrupt)

    for cand in pareto_front:
        if len(selected) >= max_options:
            break
        if all(_options_are_distinct(cand, s) for s in selected):
            selected.append(cand)

    if len(selected) < max_options:
        improving_sorted = sorted(
            improving,
            key=lambda c: (-c["score"], c["total_displacement_mm"], c["state_key"]),
        )
        for cand in improving_sorted:
            if len(selected) >= max_options:
                break
            if all(_options_are_distinct(cand, s) for s in selected):
                selected.append(cand)

    return selected[:max_options]


def _assign_option_label(rank: int, cand: dict[str, Any], selected: list[dict[str, Any]]) -> str:
    if not cand["moved_items"]:
        return "Baseline layout (unchanged)"
    if rank == 1:
        return "Recommended layout (best overall)"
    min_moved = min(len(c["moved_items"]) for c in selected if c["moved_items"])
    if len(cand["moved_items"]) == min_moved and len(cand["moved_items"]) < len(selected[0]["moved_items"]):
        return "Minimal disruption option"
    max_clear = max(float(c["route_metrics"]["min_tested_mm"] or 0.0) for c in selected)
    cand_clear = float(cand["route_metrics"]["min_tested_mm"] or 0.0)
    if cand_clear >= max_clear - 1.0 and cand_clear > float(selected[0]["route_metrics"]["min_tested_mm"] or 0.0):
        return "Maximum clearance option"
    max_ergo = max(int(c["livability_score"]) for c in selected)
    if int(cand["livability_score"]) == max_ergo and int(cand["livability_score"]) > int(selected[0]["livability_score"]):
        return "Highest livability option"
    return f"Alternative layout option {rank}"


# ---------------------------------------------------------------------------
# Public API: optimise_layout
# ---------------------------------------------------------------------------


def optimise_layout(spec: dict[str, Any], *, max_candidates: int = 48) -> dict[str, Any]:
    """Deterministically search for feasible layout improvements obeying permission rules.

    Parameters
    ----------
    spec:
        Declarative `house_spec` v1 JSON dictionary accepted by `parse_house_spec`.
    max_candidates:
        Maximum number of distinct feasible alternative layouts to evaluate
        against the Shapely/NetworkX route corridor solver and ergonomics
        auditor (default 48).

    Returns
    -------
    dict
        Deterministic JSON-serialisable optimisation report containing `best_spec`,
        up to 3 distinct Pareto `top_options`, `moved_items`, `route_gain_mm`,
        `livability_gain`, baseline vs optimised route/ergonomic metrics, and `caveat`.
    """
    if isinstance(max_candidates, bool) or not isinstance(max_candidates, int) or max_candidates < 1:
        raise ValueError("max_candidates must be a positive integer")

    working_spec, orig_perms = _prepare_working_spec(spec)
    shapely_flag = ergo_mod._shapely_available()

    # 1. Parse and evaluate baseline with full official solvers
    baseline_house = parse_house_spec(working_spec)
    baseline_study, furn_name_map = build_routes_study(baseline_house)
    baseline_routes = evaluate_routes(baseline_house, baseline_study)
    baseline_ergo = ergo_mod.audit_ergonomics(working_spec, use_shapely=shapely_flag)
    base_rm = _route_metrics(baseline_routes)
    base_pullback_mm = _chair_pullback_mm(baseline_ergo)
    base_score = _compute_composite_score(
        base_rm,
        int(baseline_ergo["livability_score"]),
        0.0,
        0,
        chair_pullback_mm=base_pullback_mm,
        baseline_chair_pullback_mm=base_pullback_mm,
    )

    baseline_record: dict[str, Any] = {
        "placements": {},
        "strategy": "Keep all furniture in baseline positions",
        "spec": copy.deepcopy(working_spec),
        "routes": baseline_routes,
        "ergonomics": baseline_ergo,
        "route_metrics": base_rm,
        "livability_score": int(baseline_ergo["livability_score"]),
        "livability_grade": str(baseline_ergo["grade"]),
        "moved_items": [],
        "total_displacement_mm": 0.0,
        "score": base_score,
        "pareto_optimal": True,
        "state_key": (),
    }

    # 2. Partition furniture strictly by permission
    fixed_items_models = [f for f in baseline_house.furniture if f.permission == "fixed"]
    fixed_ids = {f.id for f in fixed_items_models}
    movable_models = [
        f
        for idx, f in enumerate(baseline_house.furniture)
        if orig_perms.get(f.id, orig_perms.get(f"__idx_{idx}", f.permission)) in MOVABLE_PERMISSIONS
    ]
    movable_ids = {f.id for f in movable_models}
    locked_ids = {f.id for f in baseline_house.furniture if f.id not in movable_ids}
    movable_floor_models = [f for f in movable_models if ergo_mod._is_floor_standing(f)]

    fixed_records = [
        {
            "id": f.id,
            "name": f.name,
            "asset": f.asset,
            "room_id": f.room_id,
            "centre_mm": [round(f.centre_mm[0], 1), round(f.centre_mm[1], 1)],
            "yaw_deg": _normalise_yaw(f.yaw_deg),
            "shift_mm": 0.0,
        }
        for f in fixed_items_models
    ]

    # Graceful early exit if no floor-standing furniture is eligible to move.
    if not movable_floor_models:
        note = (
            f"All {len(fixed_items_models)} fixed/locked floor-standing item(s) are protected by "
            "homeowner permission rules, so zero items were moved."
            if baseline_house.furniture
            else "No floor-standing furniture items are modelled in this specification, so no moves were required."
        )
        return _assemble_result(
            baseline_house=baseline_house,
            working_spec=working_spec,
            baseline_record=baseline_record,
            selected_options=[baseline_record],
            fixed_records=fixed_records,
            fixed_ids=fixed_ids,
            stats={
                "max_candidates": max_candidates,
                "candidates_generated": 0,
                "candidates_feasible": 0,
                "candidates_evaluated": 0,
                "movable_item_count": 0,
                "fixed_item_count": len(fixed_items_models),
                "cluster_count": 0,
            },
            note=note,
        )

    # Precompute invariant geometry and fast exact corridor screener
    door_sweeps = _hinged_door_sweep_zones(baseline_house)
    room_map = {r.id: r for r in baseline_house.rooms}
    room_shapely_map: dict[str, Any] = {}
    if shapely_flag:
        from shapely.geometry import Polygon as ShapelyPolygon

        for r in baseline_house.rooms:
            if r.rect_mm is None:
                room_shapely_map[r.id] = ShapelyPolygon(r.polygon_mm).buffer(0.5)

    journey_endpoints: list[geom.Point2D] = []
    for j in baseline_house.journeys:
        journey_endpoints.append(j.start_mm)
        journey_endpoints.append(j.end_mm)
    baseline_covered_endpoints: set[int] = set()
    for ep_idx, ep in enumerate(journey_endpoints):
        for f in baseline_house.furniture:
            if ergo_mod._is_floor_standing(f) and geom.point_in_polygon(ep, f.footprint_mm):
                baseline_covered_endpoints.add(ep_idx)
                break

    route_screener = _FastRouteScreener(
        baseline_house,
        baseline_study,
        furn_name_map,
        movable_ids=movable_ids,
    )
    pinch_pts, pinch_blockers = _baseline_pinch_points(baseline_routes)

    # 3. Identify movable storage pieces and cohesive movable clusters
    storage_models = [f for f in movable_floor_models if f.asset in WALL_SNAP_ASSETS]
    storage_models.sort(
        key=lambda f: (
            0 if _item_matches_blocker(f, pinch_blockers) else 1,
            round(_dist_to_points(f.centre_mm, pinch_pts), 1),
            f.room_id,
            f.id,
        )
    )
    storage_ids = {f.id for f in storage_models}

    clusters = _build_movable_clusters(
        baseline_house,
        movable_ids=movable_ids,
        storage_ids=storage_ids,
        pinch_pts=pinch_pts,
        blockers=pinch_blockers,
    )

    seen_keys: set[tuple[tuple[str, int, int, int], ...]] = {()}
    screened: list[dict[str, Any]] = []
    candidates_generated = 0
    candidates_feasible = 0

    def _try_screen(
        placements: dict[str, tuple[geom.Point2D, float]],
        strategy: str,
    ) -> dict[str, Any] | None:
        nonlocal candidates_generated, candidates_feasible
        if len(screened) >= max_candidates:
            return None
        key = _canonical_state_key(placements)
        if key in seen_keys:
            return None
        seen_keys.add(key)
        candidates_generated += 1

        if not _is_candidate_geometrically_feasible(
            placements,
            baseline_house,
            locked_ids=locked_ids,
            door_sweeps=door_sweeps,
            room_shapely_map=room_shapely_map,
            journey_endpoints=journey_endpoints,
            baseline_covered_endpoints=baseline_covered_endpoints,
        ):
            return None
        candidates_feasible += 1

        moved_items, total_disp = _compute_moved_items(baseline_house, placements, orig_perms)
        if not moved_items:
            return None

        # Verify no fixed item appears in placements or moved_items
        for fid in fixed_ids:
            if fid in placements:
                raise AssertionError(f"Fixed item {fid!r} appeared in candidate placements")

        cand_house = _rebuild_house_with_placements(baseline_house, placements)
        try:
            cand_routes = route_screener.screen(cand_house)
            cand_ergo = _fast_screen_ergonomics(
                cand_house,
                baseline_ergo,
                use_shapely_bathrooms=shapely_flag,
            )
        except ValueError:
            return None

        moved_id_set = {m["id"] for m in moved_items}
        if _has_moved_ergo_failure(cand_ergo, moved_id_set, baseline_ergo):
            return None

        rm = _route_metrics(cand_routes)
        pullback_mm = _chair_pullback_mm(cand_ergo)
        score = _compute_composite_score(
            rm,
            int(cand_ergo["livability_score"]),
            total_disp,
            len(moved_items),
            chair_pullback_mm=pullback_mm,
            baseline_chair_pullback_mm=base_pullback_mm,
        )
        record = {
            "placements": dict(placements),
            "strategy": strategy,
            "route_metrics": rm,
            "livability_score": int(cand_ergo["livability_score"]),
            "livability_grade": str(cand_ergo["grade"]),
            "moved_items": moved_items,
            "total_displacement_mm": total_disp,
            "score": score,
            "pareto_optimal": False,
            "state_key": key,
        }
        screened.append(record)
        return record

    # 4. Budgeted 3-phase deterministic search (strictly <= max_candidates)
    has_storage = bool(storage_models)
    has_clusters = bool(clusters)

    if has_storage and has_clusters:
        phase1_limit = max(4, max_candidates // 3)
        phase2_limit = max(4, max_candidates // 3)
    elif has_storage:
        phase1_limit = max_candidates
        phase2_limit = 0
    else:
        phase1_limit = 0
        phase2_limit = max_candidates

    # --- Phase 1: Flush wall-snap moves for movable storage pieces ---
    storage_screened: list[dict[str, Any]] = []
    phase1_count = 0
    for item in storage_models:
        if len(screened) >= max_candidates or phase1_count >= phase1_limit:
            break
        room = room_map[item.room_id]
        wall_moves = _generate_wall_snap_moves(
            item,
            room,
            baseline_house,
            locked_ids=locked_ids,
            door_sweeps=door_sweeps,
        )
        for wm in wall_moves:
            if len(screened) >= max_candidates or phase1_count >= phase1_limit:
                break
            rec = _try_screen(wm["placements"], wm["description"])
            if rec is not None:
                storage_screened.append(rec)
                phase1_count += 1

    # --- Phase 2: Cluster translations and 90 deg rotations ---
    phase2_count = 0
    cluster_proposals: list[tuple[dict[str, Any], float, float, float]] = []
    for cluster in clusters[:3]:
        for dx, dy in CLUSTER_AXIS_SHIFTS_MM:
            cluster_proposals.append((cluster, dx, dy, 0.0))
        if cluster["rotatable"]:
            for dx, dy in CLUSTER_ROT90_SHIFTS_MM[:5]:
                cluster_proposals.append((cluster, dx, dy, 90.0))
        for dx, dy in CLUSTER_DIAGONAL_SHIFTS_MM[:4]:
            cluster_proposals.append((cluster, dx, dy, 0.0))

    for cluster, dx, dy, rot in cluster_proposals:
        if len(screened) >= max_candidates or phase2_count >= phase2_limit:
            break
        placements = _cluster_transform_placements(cluster, dx, dy, rot)
        desc = _describe_cluster_move(cluster, dx, dy, rot)
        rec = _try_screen(placements, desc)
        if rec is not None:
            phase2_count += 1

    # --- Phase 3: Combined best-wall-snap + best-cluster-shift/rotation refinement ---
    if storage_screened and clusters and len(screened) < max_candidates:
        storage_ranked = sorted(
            storage_screened,
            key=lambda c: (-c["score"], c["total_displacement_mm"], c["state_key"]),
        )
        top_storage: list[dict[str, Any]] = []
        for sc in storage_ranked:
            if len(top_storage) >= 3:
                break
            if all(_options_are_distinct(sc, prev) for prev in top_storage) or len(top_storage) < 2:
                top_storage.append(sc)

        combined_shifts: list[tuple[float, float, float]] = [
            (0.0, 0.0, 90.0),
            (150.0, 0.0, 90.0),
            (300.0, 0.0, 90.0),
            (-150.0, 0.0, 90.0),
            (0.0, -150.0, 90.0),
            (0.0, 150.0, 90.0),
            (150.0, 0.0, 0.0),
            (300.0, 0.0, 0.0),
            (450.0, 0.0, 0.0),
            (-150.0, 0.0, 0.0),
            (-300.0, 0.0, 0.0),
            (0.0, -150.0, 0.0),
            (0.0, -300.0, 0.0),
            (0.0, 150.0, 0.0),
            (150.0, -150.0, 0.0),
            (300.0, -150.0, 0.0),
            (150.0, -300.0, 0.0),
            (300.0, -300.0, 0.0),
        ]

        for sc in top_storage:
            if len(screened) >= max_candidates:
                break
            storage_rooms = {m["room_id"] for m in sc["moved_items"]}
            target_clusters = [c for c in clusters if c["room_id"] in storage_rooms] or clusters[:1]
            primary_cluster = target_clusters[0]
            for dx, dy, rot in combined_shifts:
                if len(screened) >= max_candidates:
                    break
                if abs(rot) > geom.EPS and not primary_cluster["rotatable"]:
                    continue
                c_place = _cluster_transform_placements(primary_cluster, dx, dy, rot)
                merged = dict(sc["placements"])
                merged.update(c_place)
                desc = f"{sc['strategy']}; {_describe_cluster_move(primary_cluster, dx, dy, rot)}"
                _try_screen(merged, desc)

    # Extra multi-storage combination if budget remains
    if len(screened) < max_candidates and len(storage_screened) >= 2:
        storage_ranked = sorted(
            storage_screened,
            key=lambda c: (-c["score"], c["total_displacement_mm"], c["state_key"]),
        )
        seen_item_ids: set[str] = set()
        best_per_item: list[dict[str, Any]] = []
        for sc in storage_ranked:
            iid = sc["moved_items"][0]["id"]
            if iid not in seen_item_ids:
                seen_item_ids.add(iid)
                best_per_item.append(sc)
        for i in range(len(best_per_item)):
            for j in range(i + 1, len(best_per_item)):
                if len(screened) >= max_candidates:
                    break
                merged = dict(best_per_item[i]["placements"])
                merged.update(best_per_item[j]["placements"])
                desc = f"{best_per_item[i]['strategy']}; {best_per_item[j]['strategy']}"
                _try_screen(merged, desc)

    # 5. Shortlist top diverse finalists and run full authoritative solvers on each
    provisional_top = _select_pareto_options(screened, baseline_record, max_options=6)
    shortlist_keys: set[tuple[tuple[str, int, int, int], ...]] = set()
    shortlist: list[dict[str, Any]] = []

    for cand in provisional_top:
        if cand is baseline_record:
            continue
        if cand["state_key"] not in shortlist_keys:
            shortlist_keys.add(cand["state_key"])
            shortlist.append(cand)

    for cand in sorted(screened, key=lambda c: (-c["score"], c["total_displacement_mm"], c["state_key"])):
        if len(shortlist) >= 6:
            break
        # Skip candidates clearly worse than baseline during final full-solver verification
        if cand["score"] < base_score - 120.0 and shortlist:
            break
        if cand["state_key"] not in shortlist_keys:
            shortlist_keys.add(cand["state_key"])
            shortlist.append(cand)

    verified: list[dict[str, Any]] = []
    for cand in shortlist:
        cand_spec = _materialise_candidate_spec(working_spec, baseline_house, cand["placements"])
        _assert_fixed_items_unchanged(baseline_house, cand_spec, fixed_ids)
        try:
            cand_house = parse_house_spec(cand_spec)
            cand_study, _ = build_routes_study(cand_house)
            cand_routes = evaluate_routes(cand_house, cand_study)
            cand_ergo = ergo_mod.audit_ergonomics(cand_spec, use_shapely=shapely_flag)
        except ValueError:
            continue

        moved_id_set = {m["id"] for m in cand["moved_items"]}
        if _has_moved_ergo_failure(cand_ergo, moved_id_set, baseline_ergo):
            continue

        rm = _route_metrics(cand_routes)
        pullback_mm = _chair_pullback_mm(cand_ergo)
        score = _compute_composite_score(
            rm,
            int(cand_ergo["livability_score"]),
            cand["total_displacement_mm"],
            len(cand["moved_items"]),
            chair_pullback_mm=pullback_mm,
            baseline_chair_pullback_mm=base_pullback_mm,
        )
        verified.append(
            {
                "placements": cand["placements"],
                "strategy": cand["strategy"],
                "spec": cand_spec,
                "routes": cand_routes,
                "ergonomics": cand_ergo,
                "route_metrics": rm,
                "livability_score": int(cand_ergo["livability_score"]),
                "livability_grade": str(cand_ergo["grade"]),
                "moved_items": cand["moved_items"],
                "total_displacement_mm": cand["total_displacement_mm"],
                "score": score,
                "pareto_optimal": False,
                "state_key": cand["state_key"],
            }
        )

    selected_options = _select_pareto_options(verified, baseline_record, max_options=3)

    return _assemble_result(
        baseline_house=baseline_house,
        working_spec=working_spec,
        baseline_record=baseline_record,
        selected_options=selected_options,
        fixed_records=fixed_records,
        fixed_ids=fixed_ids,
        stats={
            "max_candidates": max_candidates,
            "candidates_generated": candidates_generated,
            "candidates_feasible": candidates_feasible,
            "candidates_evaluated": len(screened),
            "movable_item_count": len(movable_floor_models),
            "fixed_item_count": len(fixed_items_models),
            "cluster_count": len(clusters),
        },
        note=None,
    )


def _assemble_result(
    *,
    baseline_house: CompiledHouse,
    working_spec: dict[str, Any],
    baseline_record: dict[str, Any],
    selected_options: list[dict[str, Any]],
    fixed_records: list[dict[str, Any]],
    fixed_ids: set[str],
    stats: dict[str, Any],
    note: str | None,
) -> dict[str, Any]:
    best = selected_options[0]
    improved = bool(best["moved_items"])

    base_rm = baseline_record["route_metrics"]
    best_rm = best["route_metrics"]

    if base_rm["min_tested_mm"] is not None and best_rm["min_tested_mm"] is not None:
        route_gain_mm = round(float(best_rm["min_tested_mm"]) - float(base_rm["min_tested_mm"]), 1)
    else:
        route_gain_mm = 0.0
    livability_gain = int(best["livability_score"]) - int(baseline_record["livability_score"])

    top_options_payload: list[dict[str, Any]] = []
    for rank, opt in enumerate(selected_options, 1):
        opt_rm = opt["route_metrics"]
        label = _assign_option_label(rank, opt, selected_options)
        if base_rm["min_tested_mm"] is not None and opt_rm["min_tested_mm"] is not None:
            opt_route_gain = round(float(opt_rm["min_tested_mm"]) - float(base_rm["min_tested_mm"]), 1)
        else:
            opt_route_gain = 0.0
        opt_liv_gain = int(opt["livability_score"]) - int(baseline_record["livability_score"])

        if opt["moved_items"]:
            opt_spec = _materialise_candidate_spec(
                working_spec,
                baseline_house,
                opt["placements"],
                option_name=f"Optimised layout (Option {rank}: {label})",
                basis_note=(
                    f"Automated spatial layout optimisation ({opt['strategy']}). "
                    f"Preserves all {len(fixed_records)} fixed item(s) unchanged."
                ),
            )
        else:
            opt_spec = copy.deepcopy(working_spec)

        _assert_fixed_items_unchanged(baseline_house, opt_spec, fixed_ids)

        top_options_payload.append(
            {
                "rank": rank,
                "label": label,
                "strategy": opt["strategy"],
                "pareto_optimal": bool(opt.get("pareto_optimal", True)),
                "score": opt["score"],
                "all_journeys_fit": opt_rm["all_journeys_fit"],
                "fitting_journeys": opt_rm["fitting_journeys"],
                "total_journeys": opt_rm["total_journeys"],
                "min_tested_mm": opt_rm["min_tested_mm"],
                "mean_tested_mm": opt_rm["mean_tested_mm"],
                "route_gain_mm": opt_route_gain,
                "livability_score": int(opt["livability_score"]),
                "livability_grade": str(opt["livability_grade"]),
                "livability_gain": opt_liv_gain,
                "total_displacement_mm": opt["total_displacement_mm"],
                "moved_count": len(opt["moved_items"]),
                "moved_items": opt["moved_items"],
                "routes": opt["routes"],
                "spec": opt_spec,
            }
        )

    best_payload = top_options_payload[0]
    best_spec = copy.deepcopy(best_payload["spec"])
    _assert_fixed_items_unchanged(baseline_house, best_spec, fixed_ids)

    if note is None:
        if improved:
            if base_rm["min_tested_mm"] is not None and best_rm["min_tested_mm"] is not None:
                note = (
                    f"Upgraded minimum route clearance from {base_rm['min_tested_mm']:,.0f} mm "
                    f"({str(base_rm['worst_journey_status'] or '').upper()}) to "
                    f"{best_rm['min_tested_mm']:,.0f} mm ({str(best_rm['worst_journey_status'] or '').upper()}) "
                    f"and livability from {baseline_record['livability_score']} to {best['livability_score']}/100 "
                    f"by relocating {len(best['moved_items'])} permitted item(s); "
                    f"all {len(fixed_records)} fixed item(s) remained locked at 0.0 mm shift."
                )
            else:
                note = (
                    f"Improved ergonomic livability from {baseline_record['livability_score']} to "
                    f"{best['livability_score']}/100 by relocating {len(best['moved_items'])} permitted item(s); "
                    f"all {len(fixed_records)} fixed item(s) remained locked at 0.0 mm shift."
                )
        else:
            note = (
                "Baseline layout is already optimal within declared room boundaries and permission constraints; "
                "no furniture moves were required."
            )

    summary = note

    return {
        "schema_version": baseline_house.schema_version,
        "house_name": baseline_house.house_name,
        "units": baseline_house.units,
        "status": "optimised" if improved else "unchanged",
        "improved": improved,
        "summary": summary,
        "note": note,
        "baseline": {
            "option_name": baseline_house.option_name,
            "all_journeys_fit": base_rm["all_journeys_fit"],
            "fitting_journeys": base_rm["fitting_journeys"],
            "total_journeys": base_rm["total_journeys"],
            "min_tested_mm": base_rm["min_tested_mm"],
            "mean_tested_mm": base_rm["mean_tested_mm"],
            "worst_journey_id": base_rm["worst_journey_id"],
            "worst_journey_status": base_rm["worst_journey_status"],
            "livability_score": int(baseline_record["livability_score"]),
            "livability_grade": str(baseline_record["livability_grade"]),
            "routes": baseline_record["routes"],
            "ergonomics": baseline_record["ergonomics"],
        },
        "optimised": {
            "option_name": best_spec.get("option_name", "Optimised layout"),
            "label": best_payload["label"],
            "strategy": best_payload["strategy"],
            "all_journeys_fit": best_rm["all_journeys_fit"],
            "fitting_journeys": best_rm["fitting_journeys"],
            "total_journeys": best_rm["total_journeys"],
            "min_tested_mm": best_rm["min_tested_mm"],
            "mean_tested_mm": best_rm["mean_tested_mm"],
            "worst_journey_id": best_rm["worst_journey_id"],
            "worst_journey_status": best_rm["worst_journey_status"],
            "livability_score": int(best["livability_score"]),
            "livability_grade": str(best["livability_grade"]),
            "total_displacement_mm": best["total_displacement_mm"],
            "score": best["score"],
            "routes": best["routes"],
            "ergonomics": best["ergonomics"],
        },
        "best_spec": best_spec,
        "baseline_spec": copy.deepcopy(working_spec),
        "moved_items": best["moved_items"],
        "fixed_items": fixed_records,
        "route_gain_mm": route_gain_mm,
        "livability_gain": livability_gain,
        "top_options": top_options_payload,
        "stats": stats,
        "caveat": OPTIMISER_CAVEAT,
    }


# ---------------------------------------------------------------------------
# Public API: render_optimisation_svg
# ---------------------------------------------------------------------------


def _pts_str(pts: Sequence[tuple[float, float]]) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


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


def _route_status_colour(status: str | None) -> str:
    if status == "fits":
        return PASS_GREEN
    if status == "restricted":
        return RUST
    return AMBER


def _route_status_label(status: str | None) -> str:
    if status == "fits":
        return "FITS"
    if status == "restricted":
        return "RESTRICTED"
    if status == "measure":
        return "MEASURE"
    return "N/A"


class _PanelProjector:
    """Projects world mm (+X East, +Y North) into a comparison panel box."""

    def __init__(
        self,
        bounds_mm: tuple[float, float, float, float],
        vx: float,
        vy: float,
        vw: float,
        vh: float,
        pad_x: float = 34.0,
        pad_y: float = 34.0,
    ) -> None:
        self.min_x, self.min_y, self.max_x, self.max_y = bounds_mm
        span_x = max(1000.0, self.max_x - self.min_x)
        span_y = max(1000.0, self.max_y - self.min_y)
        avail_w = max(120.0, vw - 2.0 * pad_x)
        avail_h = max(120.0, vh - 2.0 * pad_y)
        self.scale = min(avail_w / span_x, avail_h / span_y)
        draw_w = span_x * self.scale
        draw_h = span_y * self.scale
        self.origin_x = vx + (vw - draw_w) * 0.5
        self.origin_y = vy + (vh - draw_h) * 0.5

    def pt(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        sx = self.origin_x + (x_mm - self.min_x) * self.scale
        sy = self.origin_y + (self.max_y - y_mm) * self.scale
        return (sx, sy)

    def poly(self, pts_mm: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
        return [self.pt(x, y) for x, y in pts_mm]


def _render_mini_plan(
    house: CompiledHouse,
    routes: dict[str, dict[str, Any]],
    proj: _PanelProjector,
    *,
    panel_x: float,
    panel_y: float,
    panel_w: float,
    moved_ids: set[str],
    fixed_ids: set[str],
    ghost_footprints: Sequence[geom.Polygon2D],
    movement_arrows: Sequence[tuple[geom.Point2D, geom.Point2D, str]],
    marker_id: str,
) -> list[str]:
    lines: list[str] = []

    # 1. Room floors
    for room in house.rooms:
        tint = ROOM_TINTS.get(room.category, "#f1ede4")
        lines.append(
            f'      <polygon points="{_pts_str(proj.poly(room.polygon_mm))}" '
            f'fill="{tint}" stroke="none"/>'
        )

    # 2. Ghosted before-positions on the optimised panel
    for gpoly in ghost_footprints:
        lines.append(
            f'      <polygon points="{_pts_str(proj.poly(gpoly))}" '
            f'fill="{AMBER}" fill-opacity="0.08" stroke="{AMBER}" '
            f'stroke-width="1.15" stroke-dasharray="4 3"/>'
        )

    # 3. Solid walls
    for wall in house.walls:
        segs = wall.plan_segments_mm or [wall.polygon_mm]
        for seg in segs:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(seg))}" '
                f'fill="{WALL_FILL}" stroke="{FOREST}" stroke-width="1.25" stroke-linejoin="round"/>'
            )

    # 4. Openings (windows, hinged doors + sweeps, sliding doors)
    for op in house.openings:
        if op.kind == "window":
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(op.throat_polygon_mm))}" '
                f'fill="{GLASS_FILL}" stroke="{FOREST}" stroke-width="1.0"/>'
            )
        elif op.door_type == "sliding":
            for fp in op.fixed_panel_polygons_mm:
                lines.append(
                    f'      <polygon points="{_pts_str(proj.poly(fp))}" '
                    f'fill="{GLASS_FILL}" stroke="{FOREST}" stroke-width="1.0"/>'
                )
            for lp in op.leaf_polygons_mm:
                lines.append(
                    f'      <polygon points="{_pts_str(proj.poly(lp))}" '
                    f'fill="{AMBER}" fill-opacity="0.7" stroke="{FOREST}" stroke-width="1.0"/>'
                )
        elif op.kind == "door":
            for zp in op.swing_zone_polygons_mm:
                lines.append(
                    f'      <polygon points="{_pts_str(proj.poly(zp))}" '
                    f'fill="{AMBER}" fill-opacity="0.09" stroke="none"/>'
                )
            for arc in op.swing_arcs_mm:
                lines.append(
                    f'      <polyline points="{_pts_str(proj.poly(arc))}" '
                    f'fill="none" stroke="{AMBER}" stroke-width="1.1" stroke-dasharray="3 2.5"/>'
                )
            for lp in op.leaf_polygons_mm:
                lines.append(
                    f'      <polygon points="{_pts_str(proj.poly(lp))}" '
                    f'fill="#e6c186" stroke="{FOREST}" stroke-width="1.15"/>'
                )

    # 5. Occupied clearance zones
    for item in house.furniture:
        if item.clearance_polygon_mm is None or item.asset == "sideboard":
            continue
        lines.append(
            f'      <polygon points="{_pts_str(proj.poly(item.clearance_polygon_mm))}" '
            f'fill="{SAGE}" fill-opacity="0.16" stroke="{SAGE}" stroke-width="0.7" stroke-dasharray="2.5 2"/>'
        )

    # 6. Furniture silhouettes
    for item in house.furniture:
        fill = FURNITURE_FILLS.get(item.asset, "#e7dfd0")
        cx_px, cy_px = proj.pt(*item.centre_mm)
        w_mm, d_mm, _ = item.size_mm
        is_moved = item.id in moved_ids
        is_fixed = item.id in fixed_ids

        if item.asset == "pendant":
            r_px = max(5.0, (min(w_mm, d_mm) * 0.5) * proj.scale)
            lines.append(
                f'      <circle cx="{cx_px:.1f}" cy="{cy_px:.1f}" r="{r_px:.1f}" '
                f'fill="{fill}" fill-opacity="0.4" stroke="{AMBER}" stroke-width="1.0" stroke-dasharray="3 2"/>'
            )
            continue
        if item.asset == "roller_blind":
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(item.footprint_mm))}" '
                f'fill="{fill}" stroke="{SAGE}" stroke-width="0.8" stroke-dasharray="2 2"/>'
            )
            continue

        stroke_col = AMBER if is_moved else (FOREST if is_fixed else INK)
        stroke_w = "1.9" if is_moved else ("1.55" if is_fixed else "1.1")
        lines.append(
            f'      <polygon points="{_pts_str(proj.poly(item.footprint_mm))}" '
            f'fill="{fill}" stroke="{stroke_col}" stroke-width="{stroke_w}" stroke-linejoin="round"/>'
        )

        if item.asset == "dining_chair":
            hw, hd = w_mm * 0.5, d_mm * 0.5
            back_poly = [
                proj.pt(*geom.local_to_world(item.centre_mm, item.yaw_deg, -hw, -hd)),
                proj.pt(*geom.local_to_world(item.centre_mm, item.yaw_deg, hw, -hd)),
                proj.pt(*geom.local_to_world(item.centre_mm, item.yaw_deg, hw, -hd + min(75.0, d_mm * 0.22))),
                proj.pt(*geom.local_to_world(item.centre_mm, item.yaw_deg, -hw, -hd + min(75.0, d_mm * 0.22))),
            ]
            lines.append(
                f'      <polygon points="{_pts_str(back_poly)}" fill="{FOREST}" fill-opacity="0.75"/>'
            )

        span_px = max(w_mm, d_mm) * proj.scale
        min_px = min(w_mm, d_mm) * proj.scale
        if span_px >= 46.0 and min_px >= 20.0:
            max_ch = max(10, int(span_px / 5.2))
            lbl = _truncate(item.name, max_ch)
            lines.append(
                f'      <text x="{cx_px:.1f}" y="{cy_px + 3.0:.1f}" text-anchor="middle" '
                f'font-size="8.2" font-weight="600" fill="{INK}" '
                f'font-family="system-ui, -apple-system, sans-serif">{escape(lbl)}</text>'
            )

    # 7. Walking routes and pinch/pass markers
    worst_res: dict[str, Any] | None = None
    for jid in sorted(routes):
        res = routes[jid]
        col = _route_status_colour(res.get("status"))
        path_mm = res.get("path_mm") or []
        if len(path_mm) >= 2:
            pts_px = [proj.pt(p[0], p[1]) for p in path_mm]
            req = float(res.get("required_mm") or 750.0)
            tested = float(res.get("tested_mm") or req)
            ribbon_px = max(6.0, min(req, max(tested, 220.0)) * proj.scale)
            lines.append(
                f'      <polyline points="{_pts_str(pts_px)}" fill="none" stroke="{col}" '
                f'stroke-width="{ribbon_px:.1f}" stroke-opacity="0.14" stroke-linecap="round" stroke-linejoin="round"/>'
            )
            lines.append(
                f'      <polyline points="{_pts_str(pts_px)}" fill="none" stroke="{col}" '
                f'stroke-width="2.2" stroke-dasharray="6 4" stroke-linecap="round" stroke-linejoin="round"/>'
            )
        if res.get("start_mm"):
            sx, sy = proj.pt(*res["start_mm"])
            lines.append(
                f'      <circle cx="{sx:.1f}" cy="{sy:.1f}" r="5.5" fill="{PAPER_CARD}" stroke="{col}" stroke-width="1.8"/>'
            )
        if res.get("end_mm"):
            ex, ey = proj.pt(*res["end_mm"])
            lines.append(
                f'      <rect x="{ex - 4.8:.1f}" y="{ey - 4.8:.1f}" width="9.6" height="9.6" rx="2" '
                f'fill="{col}" stroke="{PAPER_CARD}" stroke-width="1.3"/>'
            )
        if worst_res is None or float(res.get("tested_mm") or 0.0) < float(worst_res.get("tested_mm") or 0.0):
            worst_res = res

    if worst_res is not None and worst_res.get("pinch_mm"):
        px, py = proj.pt(*worst_res["pinch_mm"])
        col = _route_status_colour(worst_res.get("status"))
        lines.append(
            f'      <circle cx="{px:.1f}" cy="{py:.1f}" r="8.5" fill="{col}" fill-opacity="0.22" '
            f'stroke="{col}" stroke-width="2.0"/>'
        )
        lines.append(f'      <circle cx="{px:.1f}" cy="{py:.1f}" r="3.0" fill="{col}"/>')

        tested_val = worst_res.get("tested_mm")
        tested_txt = f"{tested_val:,.0f} mm" if tested_val is not None else "n/a"
        st_lbl = _route_status_label(worst_res.get("status"))
        beside = _truncate(str(worst_res.get("beside") or "corridor"), 24)
        bx = panel_x + 16.0
        by = panel_y + 48.0
        bw, bh = 210.0, 36.0
        lines.append(
            f'      <line x1="{px:.1f}" y1="{py:.1f}" x2="{bx + bw:.1f}" y2="{by + bh * 0.5:.1f}" '
            f'stroke="{col}" stroke-width="1.15" stroke-dasharray="3 2"/>'
        )
        lines.append(
            f'      <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="4" '
            f'fill="{PAPER_CARD}" stroke="{col}" stroke-width="1.5"/>'
        )
        lines.append(
            f'      <text x="{bx + 8:.1f}" y="{by + 14.5:.1f}" font-size="9.2" font-weight="700" '
            f'fill="{col}" font-family="system-ui, -apple-system, sans-serif">'
            f'{escape(st_lbl)}: {escape(tested_txt)}</text>'
        )
        lines.append(
            f'      <text x="{bx + 8:.1f}" y="{by + 27.5:.1f}" font-size="8.2" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">Tightest beside {escape(beside)}</text>'
        )

    # 8. Amber movement arrows for relocated pieces
    for start_mm, end_mm, label in movement_arrows:
        x0, y0 = proj.pt(*start_mm)
        x1, y1 = proj.pt(*end_mm)
        dist_px = math.hypot(x1 - x0, y1 - y0)
        if dist_px < 6.0:
            # In-place rotation ring indicator (e.g. rotated dining table)
            if label:
                lines.append(
                    f'      <circle cx="{x1:.1f}" cy="{y1:.1f}" r="14.0" fill="none" stroke="{AMBER}" '
                    f'stroke-width="2.0" stroke-dasharray="5 3"/>'
                )
                lines.append(
                    f'      <rect x="{x1 - 30:.1f}" y="{y1 - 26:.1f}" width="60" height="15" rx="3" '
                    f'fill="{AMBER}" fill-opacity="0.92"/>'
                )
                lines.append(
                    f'      <text x="{x1:.1f}" y="{y1 - 15.5:.1f}" text-anchor="middle" font-size="7.8" '
                    f'font-weight="700" fill="{PAPER_CARD}" '
                    f'font-family="system-ui, -apple-system, sans-serif">{escape(label)}</text>'
                )
            continue
        mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        nx, ny = -(y1 - y0) / dist_px, (x1 - x0) / dist_px
        bend = min(22.0, dist_px * 0.14)
        cx, cy = mx + nx * bend, my + ny * bend
        lines.append(
            f'      <circle cx="{x0:.1f}" cy="{y0:.1f}" r="3.4" fill="{AMBER}" stroke="{PAPER_CARD}" stroke-width="1.0"/>'
        )
        lines.append(
            f'      <path d="M {x0:.1f} {y0:.1f} Q {cx:.1f} {cy:.1f} {x1:.1f} {y1:.1f}" '
            f'fill="none" stroke="{AMBER}" stroke-width="2.3" stroke-linecap="round" '
            f'marker-end="url(#{marker_id})"/>'
        )
        if label:
            lines.append(
                f'      <rect x="{cx - 30:.1f}" y="{cy - 9:.1f}" width="60" height="15" rx="3" '
                f'fill="{AMBER}" fill-opacity="0.92"/>'
            )
            lines.append(
                f'      <text x="{cx:.1f}" y="{cy + 1.5:.1f}" text-anchor="middle" font-size="7.8" '
                f'font-weight="700" fill="{PAPER_CARD}" '
                f'font-family="system-ui, -apple-system, sans-serif">{escape(label)}</text>'
            )

    return lines


def render_optimisation_svg(result: dict[str, Any]) -> str:
    """Render a side-by-side Before vs Optimised Architectural Comparison SVG."""
    if not isinstance(result, dict) or "best_spec" not in result or "baseline_spec" not in result:
        raise ValueError("result must be a dictionary returned by optimise_layout()")

    house_name = str(result.get("house_name") or "Untitled Property")
    units_sys = str(result.get("units") or "metric")
    baseline_info = result["baseline"]
    opt_info = result["optimised"]
    moved_items = list(result.get("moved_items") or [])
    fixed_items = list(result.get("fixed_items") or [])
    top_options = list(result.get("top_options") or [])
    stats = result.get("stats") or {}
    caveat = str(result.get("caveat") or OPTIMISER_CAVEAT)

    base_house = parse_house_spec(result["baseline_spec"])
    opt_house = parse_house_spec(result["best_spec"])

    bounds = (
        min(base_house.bounds_mm[0], opt_house.bounds_mm[0]),
        min(base_house.bounds_mm[1], opt_house.bounds_mm[1]),
        max(base_house.bounds_mm[2], opt_house.bounds_mm[2]),
        max(base_house.bounds_mm[3], opt_house.bounds_mm[3]),
    )

    width = 1400.0
    height = 900.0
    header_h = 104.0
    kpi_y = 120.0
    kpi_h = 74.0
    panels_y = 210.0
    panels_h = 448.0
    panel_w = 656.0
    left_x = 32.0
    right_x = 712.0
    bottom_y = 674.0
    bottom_h = 126.0
    footer_y = 814.0
    footer_h = 68.0

    moved_ids = {m["id"] for m in moved_items}
    fixed_ids = {f["id"] for f in fixed_items}
    base_by_id = {f.id: f for f in base_house.furniture}

    ghost_footprints: list[geom.Polygon2D] = []
    movement_arrows: list[tuple[geom.Point2D, geom.Point2D, str]] = []
    moved_assets = {m["asset"] for m in moved_items}
    has_moved_table = bool(moved_assets & DINING_TABLE_ASSETS)
    for m in moved_items:
        base_f = base_by_id.get(m["id"])
        if base_f is None or not ergo_mod._is_floor_standing(base_f):
            continue
        ghost_footprints.append(base_f.footprint_mm)
        if has_moved_table and m["asset"] in DINING_SEAT_ASSETS:
            continue
        shift_val = float(m["shift_mm"])
        yaw_delta = _angle_diff_deg(float(m["yaw_after"]), float(m["yaw_before"]))
        if shift_val >= 20.0:
            tag = f"{shift_val:,.0f} mm"
        elif yaw_delta >= 15.0:
            tag = f"rot {yaw_delta:.0f} deg"
        else:
            tag = ""
        movement_arrows.append(
            (
                (float(m["before_mm"][0]), float(m["before_mm"][1])),
                (float(m["after_mm"][0]), float(m["after_mm"][1])),
                tag,
            )
        )

    b_min = baseline_info.get("min_tested_mm")
    o_min = opt_info.get("min_tested_mm")
    b_st = _route_status_label(baseline_info.get("worst_journey_status"))
    o_st = _route_status_label(opt_info.get("worst_journey_status"))
    if b_min is not None and o_min is not None:
        route_delta_headline = f"{b_min:,.0f} mm {b_st} -> {o_min:,.0f} mm {o_st}"
        gain = float(result.get("route_gain_mm") or 0.0)
        gain_sign = "+" if gain >= 0 else ""
        route_delta_sub = f"Minimum route clearance delta: {gain_sign}{gain:,.0f} mm"
        route_card_col = PASS_GREEN if opt_info.get("all_journeys_fit") else (AMBER if gain > 0 else RUST)
    else:
        route_delta_headline = "No routes declared"
        route_delta_sub = "Optimised on ergonomic clearances only"
        route_card_col = SAGE

    b_liv = int(baseline_info.get("livability_score", 0))
    o_liv = int(opt_info.get("livability_score", 0))
    liv_gain = int(result.get("livability_gain", 0))
    liv_sign = "+" if liv_gain >= 0 else ""
    liv_col = PASS_GREEN if o_liv >= 85 else (AMBER if o_liv >= 65 else RUST)

    badge_col = PASS_GREEN if result.get("improved") else AMBER
    badge_txt = "LAYOUT OPTIMISED" if result.get("improved") else "BASELINE RETAINED"

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" '
        f'aria-label="Room by Room layout optimisation comparison for {escape(house_name)}">',
        f"  <title>{escape(f'Room by Room Spatial Layout Optimiser: {house_name}')}</title>",
        "  <defs>",
        f'    <marker id="move-arrow-head" viewBox="0 0 10 10" refX="7.5" refY="5" '
        f'markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">',
        f'      <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="{AMBER}"/>',
        "    </marker>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="{PAPER}"/>',
    ]

    # === HEADER BANNER ===
    lines.append('  <g class="header-banner">')
    lines.append(f'    <rect x="0" y="0" width="{width:.0f}" height="{header_h:.0f}" fill="{FOREST}"/>')
    lines.append(
        f'    <text x="32" y="31" font-size="10.5" font-weight="700" letter-spacing="1.6" '
        f'fill="{AMBER}" font-family="system-ui, -apple-system, sans-serif">'
        f"ROOM BY ROOM | GEOMETRIC SPATIAL LAYOUT OPTIMISER</text>"
    )
    lines.append(
        f'    <text x="32" y="64" font-size="24" font-weight="700" fill="{PAPER}" '
        f'font-family="Georgia, serif">{escape(_truncate(house_name, 42))}: Before vs Optimised</text>'
    )
    lines.append(
        f'    <text x="32" y="88" font-size="11.2" fill="#d3ddd7" '
        f'font-family="system-ui, -apple-system, sans-serif">'
        f'{escape(_truncate(str(result.get("summary") or ""), 118))}</text>'
    )
    lines.append(f'    <rect x="1196" y="34" width="172" height="32" rx="5" fill="{badge_col}"/>')
    lines.append(
        f'    <text x="1282" y="54" text-anchor="middle" font-size="11" font-weight="700" '
        f'letter-spacing="0.8" fill="{PAPER_CARD}" font-family="system-ui, -apple-system, sans-serif">'
        f"{badge_txt}</text>"
    )
    lines.append("  </g>")

    # === KPI DELTA STRIP ===
    lines.append('  <g class="kpi-delta-strip">')
    total_disp = float(opt_info.get("total_displacement_mm") or 0.0)
    disp_fmt = units_mod.format_length(total_disp, units_sys, compact=True) if total_disp > 0 else "0 mm"
    kpi_cards = [
        ("ROUTE CLEARANCE DELTA", route_delta_headline, route_delta_sub, route_card_col, 420.0),
        (
            "LIVABILITY SCORE",
            f"{b_liv} -> {o_liv} / 100 ({liv_sign}{liv_gain})",
            f"Grade: {opt_info.get('livability_grade', '')}",
            liv_col,
            290.0,
        ),
        (
            "PERMISSION BOUNDARIES",
            f"{len(moved_items)} moved | {len(fixed_items)} fixed locked",
            f"Total shift {disp_fmt} (0.0 mm fixed drift)",
            AMBER if moved_items else PASS_GREEN,
            320.0,
        ),
        (
            "PARETO OPTIONS",
            f"{len(top_options)} distinct option(s)",
            f"{stats.get('candidates_evaluated', 0)} feasible layouts verified",
            FOREST,
            258.0,
        ),
    ]
    cx = left_x
    gap = 16.0
    for lbl, headline, sub, col, cw in kpi_cards:
        lines.append(
            f'    <rect x="{cx:.1f}" y="{kpi_y:.1f}" width="{cw:.1f}" height="{kpi_h:.1f}" '
            f'rx="6" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
        )
        lines.append(
            f'    <rect x="{cx:.1f}" y="{kpi_y:.1f}" width="6" height="{kpi_h:.1f}" rx="3" fill="{col}"/>'
        )
        lines.append(
            f'    <text x="{cx + 18:.1f}" y="{kpi_y + 21:.1f}" font-size="9.0" font-weight="700" '
            f'letter-spacing="0.8" fill="{MUTED_INK}" font-family="system-ui, -apple-system, sans-serif">'
            f"{escape(lbl)}</text>"
        )
        lines.append(
            f'    <text x="{cx + 18:.1f}" y="{kpi_y + 44:.1f}" font-size="14.5" font-weight="700" '
            f'fill="{col}" font-family="system-ui, -apple-system, sans-serif">'
            f"{escape(_truncate(headline, 36))}</text>"
        )
        lines.append(
            f'    <text x="{cx + 18:.1f}" y="{kpi_y + 62:.1f}" font-size="9.3" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(sub, 44))}</text>'
        )
        cx += cw + gap
    lines.append("  </g>")

    # === SIDE-BY-SIDE COMPARISON PANELS ===
    left_badge_col = _route_status_colour(baseline_info.get("worst_journey_status")) if b_min is not None else SAGE
    left_badge_txt = f"{b_min:,.0f} mm {b_st}" if b_min is not None else f"Score {b_liv}/100"
    right_badge_col = _route_status_colour(opt_info.get("worst_journey_status")) if o_min is not None else PASS_GREEN
    right_badge_txt = f"{o_min:,.0f} mm {o_st}" if o_min is not None else f"Score {o_liv}/100"

    panel_specs = [
        (
            "before-panel",
            left_x,
            "BEFORE: BASELINE LAYOUT",
            left_badge_txt,
            left_badge_col,
            base_house,
            baseline_info.get("routes") or {},
            set(),
            [],
            [],
        ),
        (
            "optimised-panel",
            right_x,
            "AFTER: OPTIMISED LAYOUT",
            right_badge_txt,
            right_badge_col,
            opt_house,
            opt_info.get("routes") or {},
            moved_ids,
            ghost_footprints,
            movement_arrows,
        ),
    ]

    for cls, px, title, btxt, bcol, phouse, proutes, p_moved, p_ghosts, p_arrows in panel_specs:
        lines.append(f'  <g class="{cls}">')
        lines.append(
            f'    <rect x="{px:.1f}" y="{panels_y:.1f}" width="{panel_w:.1f}" height="{panels_h:.1f}" '
            f'rx="6" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1.1"/>'
        )
        lines.append(
            f'    <rect x="{px:.1f}" y="{panels_y:.1f}" width="{panel_w:.1f}" height="36" '
            f'rx="6" fill="#eae5d9"/>'
        )
        lines.append(
            f'    <line x1="{px:.1f}" y1="{panels_y + 36:.1f}" x2="{px + panel_w:.1f}" y2="{panels_y + 36:.1f}" '
            f'stroke="{FOREST}" stroke-width="1.0"/>'
        )
        lines.append(
            f'    <text x="{px + 16:.1f}" y="{panels_y + 22.5:.1f}" font-size="11.0" font-weight="700" '
            f'letter-spacing="0.8" fill="{FOREST}" font-family="system-ui, -apple-system, sans-serif">'
            f"{escape(title)}</text>"
        )
        lines.append(
            f'    <rect x="{px + panel_w - 172:.1f}" y="{panels_y + 7:.1f}" width="156" height="22" rx="4" fill="{bcol}"/>'
        )
        lines.append(
            f'    <text x="{px + panel_w - 94:.1f}" y="{panels_y + 21.5:.1f}" text-anchor="middle" '
            f'font-size="9.5" font-weight="700" fill="{PAPER_CARD}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(btxt)}</text>'
        )

        proj = _PanelProjector(
            bounds,
            vx=px + 10.0,
            vy=panels_y + 42.0,
            vw=panel_w - 20.0,
            vh=panels_h - 52.0,
            pad_x=32.0,
            pad_y=28.0,
        )
        lines.extend(
            _render_mini_plan(
                phouse,
                proutes,
                proj,
                panel_x=px,
                panel_y=panels_y,
                panel_w=panel_w,
                moved_ids=p_moved,
                fixed_ids=fixed_ids,
                ghost_footprints=p_ghosts,
                movement_arrows=p_arrows,
                marker_id="move-arrow-head",
            )
        )
        lines.append("  </g>")

    # === BOTTOM STRIP: TOP PARETO OPTIONS & RELOCATED ITEMS ===
    lines.append('  <g class="options-and-moves">')
    lines.append(
        f'    <rect x="{left_x:.1f}" y="{bottom_y:.1f}" width="{panel_w:.1f}" height="{bottom_h:.1f}" '
        f'rx="6" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{left_x + 16:.1f}" y="{bottom_y + 21:.1f}" font-size="9.5" font-weight="700" '
        f'letter-spacing="0.8" fill="{FOREST}" font-family="system-ui, -apple-system, sans-serif">'
        f"TOP PARETO OPTIONS</text>"
    )
    lines.append(
        f'    <line x1="{left_x + 14:.1f}" y1="{bottom_y + 28:.1f}" x2="{left_x + panel_w - 14:.1f}" '
        f'y2="{bottom_y + 28:.1f}" stroke="{SAGE}" stroke-width="0.8"/>'
    )
    for idx, opt in enumerate(top_options[:3]):
        ry = bottom_y + 49.0 + idx * 26.0
        o_clear = opt.get("min_tested_mm")
        clear_s = f"{o_clear:,.0f} mm" if o_clear is not None else "n/a"
        pill_col = PASS_GREEN if opt.get("all_journeys_fit") else RUST
        lines.append(
            f'    <rect x="{left_x + 16:.1f}" y="{ry - 11:.1f}" width="22" height="16" rx="3" fill="{pill_col}"/>'
        )
        lines.append(
            f'    <text x="{left_x + 27:.1f}" y="{ry + 0.5:.1f}" text-anchor="middle" font-size="8.8" '
            f'font-weight="700" fill="{PAPER_CARD}" font-family="system-ui, -apple-system, sans-serif">'
            f'#{opt["rank"]}</text>'
        )
        lines.append(
            f'    <text x="{left_x + 46:.1f}" y="{ry + 0.5:.1f}" font-size="9.6" font-weight="700" '
            f'fill="{INK}" font-family="system-ui, -apple-system, sans-serif">'
            f'{escape(_truncate(str(opt.get("label", "")), 34))}</text>'
        )
        metrics_txt = (
            f"Clearance {clear_s} | Livability {opt.get('livability_score', 0)}/100 | "
            f"{opt.get('moved_count', 0)} moved"
        )
        lines.append(
            f'    <text x="{left_x + panel_w - 16:.1f}" y="{ry + 0.5:.1f}" text-anchor="end" '
            f'font-size="9.0" fill="{MUTED_INK}" font-family="system-ui, -apple-system, sans-serif">'
            f"{escape(metrics_txt)}</text>"
        )

    lines.append(
        f'    <rect x="{right_x:.1f}" y="{bottom_y:.1f}" width="{panel_w:.1f}" height="{bottom_h:.1f}" '
        f'rx="6" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{right_x + 16:.1f}" y="{bottom_y + 21:.1f}" font-size="9.5" font-weight="700" '
        f'letter-spacing="0.8" fill="{FOREST}" font-family="system-ui, -apple-system, sans-serif">'
        f"RELOCATED PIECES (RECOMMENDED OPTION)</text>"
    )
    lines.append(
        f'    <line x1="{right_x + 14:.1f}" y1="{bottom_y + 28:.1f}" x2="{right_x + panel_w - 14:.1f}" '
        f'y2="{bottom_y + 28:.1f}" stroke="{SAGE}" stroke-width="0.8"/>'
    )
    if moved_items:
        display_moves = sorted(moved_items, key=lambda m: (-float(m["shift_mm"]), m["id"]))[:3]
        for idx, m in enumerate(display_moves):
            ry = bottom_y + 48.0 + idx * 22.0
            move_desc = (
                f"{m['name']}: [{m['before_mm'][0]:.0f}, {m['before_mm'][1]:.0f}] -> "
                f"[{m['after_mm'][0]:.0f}, {m['after_mm'][1]:.0f}] ({m['shift_mm']:,.0f} mm"
                + (
                    f", yaw {m['yaw_before']:.0f} -> {m['yaw_after']:.0f} deg)"
                    if _angle_diff_deg(float(m["yaw_after"]), float(m["yaw_before"])) >= 1.0
                    else ")"
                )
            )
            lines.append(
                f'    <circle cx="{right_x + 22:.1f}" cy="{ry - 3:.1f}" r="3.5" fill="{AMBER}"/>'
            )
            lines.append(
                f'    <text x="{right_x + 34:.1f}" y="{ry:.1f}" font-size="9.2" fill="{INK}" '
                f'font-family="system-ui, -apple-system, sans-serif">'
                f"{escape(_truncate(move_desc, 78))}</text>"
            )
        extra_note = (
            f"+ {len(moved_items) - 3} additional item(s) moved with group | "
            if len(moved_items) > 3
            else ""
        )
    else:
        lines.append(
            f'    <text x="{right_x + 18:.1f}" y="{bottom_y + 54:.1f}" font-size="9.6" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">'
            f"No items relocated. Baseline layout preserved unchanged.</text>"
        )
        extra_note = ""
    lines.append(
        f'    <text x="{right_x + 18:.1f}" y="{bottom_y + 114:.1f}" font-size="8.9" font-weight="700" '
        f'fill="{PASS_GREEN}" font-family="system-ui, -apple-system, sans-serif">'
        f"{escape(extra_note)}Fixed items locked: {len(fixed_items)} item(s) verified at 0.0 mm shift.</text>"
    )
    lines.append("  </g>")

    # === FOOTER KEY & CAVEAT ===
    lines.append('  <g class="footer-key">')
    lines.append(
        f'    <rect x="{left_x:.1f}" y="{footer_y:.1f}" width="{width - 2.0 * left_x:.1f}" '
        f'height="{footer_h:.1f}" rx="6" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    legend_items = [
        (RUST, "Restricted route / pinch"),
        (PASS_GREEN, "Passing route / fits"),
        (AMBER, "Relocated furniture & move arrow"),
        (FOREST, "Fixed walls & locked fixtures"),
    ]
    for idx, (lcol, llbl) in enumerate(legend_items):
        lx = left_x + 16.0 + idx * 332.0
        ly = footer_y + 18.0
        lines.append(f'    <rect x="{lx:.1f}" y="{ly - 5:.1f}" width="16" height="10" rx="2.5" fill="{lcol}"/>')
        lines.append(
            f'    <text x="{lx + 23:.1f}" y="{ly + 3.0:.1f}" font-size="9.0" fill="{INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(llbl)}</text>'
        )
    lines.append(
        f'    <line x1="{left_x + 14:.1f}" y1="{footer_y + 32:.1f}" x2="{width - left_x - 14:.1f}" '
        f'y2="{footer_y + 32:.1f}" stroke="{SAGE}" stroke-width="0.75"/>'
    )
    caveat_lines = _wrap_text(caveat, 145)[:2]
    for i, cline in enumerate(caveat_lines):
        lines.append(
            f'    <text x="{left_x + 16:.1f}" y="{footer_y + 47 + i * 13:.1f}" font-size="8.8" '
            f'fill="{MUTED_INK}" font-family="system-ui, -apple-system, sans-serif">{escape(cline)}</text>'
        )
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
