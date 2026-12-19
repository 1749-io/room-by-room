"""Auto-generated .routes.json study builder and live Shapely/NetworkX evaluator.

Produces route study files strictly compatible with `room_by_room/house_routes.py`
and evaluates every declared household journey against occupied furniture clearances
and accurately modelled hinged/sliding door leaves.
"""

from __future__ import annotations

from typing import Any

from room_by_room import units as units_mod
from room_by_room.parametric import geometry as geom
from room_by_room.parametric.schema import CompiledHouse, FurnitureModel, OpeningModel


def _unique_label(base: str, used: set[str]) -> str:
    candidate = base.strip() or "Obstacle"
    if candidate.lower() == "floor edge":
        candidate = f"{candidate} item"
    if candidate not in used:
        used.add(candidate)
        return candidate
    suffix = 2
    while f"{candidate} {suffix}" in used:
        suffix += 1
    unique = f"{candidate} {suffix}"
    used.add(unique)
    return unique


def _polygon_touches_rooms(poly: list[tuple[float, float]], house: CompiledHouse) -> bool:
    """Return True if any vertex or centroid of `poly` lies inside a room or connecting throat."""
    if not poly:
        return False
    check_pts = list(poly) + [geom.polygon_centroid(poly)]
    zones = [r.polygon_mm for r in house.rooms] + [
        op.throat_polygon_mm
        for op in house.openings
        if op.connects_rooms and op.throat_polygon_mm
    ]
    for pt in check_pts:
        for zone in zones:
            if geom.point_in_polygon(pt, zone):
                return True
    return False


def _poly_to_lists(poly: list[tuple[float, float]]) -> list[list[float]]:
    return [[round(float(x), 3), round(float(y), 3)] for x, y in poly]


def build_routes_study(house: CompiledHouse) -> tuple[dict[str, Any], dict[str, str]]:
    """Build a `.routes.json` study dict compatible with `room_by_room.house_routes.analyse`.

    Returns `(study_dict, furniture_id_to_obstacle_name)`.
    """
    obstacles: dict[str, list[list[float]]] = {}
    allowed_changes: dict[str, str] = {}
    used_names: set[str] = {"floor edge"}
    furn_name_map: dict[str, str] = {}

    for item in house.furniture:
        if not item.route_obstacle:
            continue
        obs_name = _unique_label(item.name, used_names)
        furn_name_map[item.id] = obs_name
        obstacles[obs_name] = _poly_to_lists(item.footprint_mm)
        if item.permission in {"reposition", "alter"}:
            allowed_changes[obs_name] = item.permission

    for op in house.openings:
        if not op.include_leaf_in_routes:
            continue
        if op.kind == "door" and op.door_type in {"hinged", "double_hinged"}:
            for idx, leaf_poly in enumerate(op.leaf_polygons_mm, 1):
                if not _polygon_touches_rooms(leaf_poly, house):
                    continue
                suffix = f" (open leaf {idx})" if len(op.leaf_polygons_mm) > 1 else " (open leaf)"
                obs_name = _unique_label(f"{op.name}{suffix}", used_names)
                obstacles[obs_name] = _poly_to_lists(leaf_poly)
        elif op.kind == "door" and op.door_type == "sliding":
            for idx, fixed_poly in enumerate(op.fixed_panel_polygons_mm, 1):
                obs_name = _unique_label(
                    f"{op.name} (fixed panel)" if len(op.fixed_panel_polygons_mm) == 1 else f"{op.name} (fixed panel {idx})",
                    used_names,
                )
                obstacles[obs_name] = _poly_to_lists(fixed_poly)
            for idx, parked_poly in enumerate(op.leaf_polygons_mm, 1):
                obs_name = _unique_label(
                    f"{op.name} (parked leaf)" if len(op.leaf_polygons_mm) == 1 else f"{op.name} (parked leaf {idx})",
                    used_names,
                )
                obstacles[obs_name] = _poly_to_lists(parked_poly)

    furn_by_id: dict[str, FurnitureModel] = {f.id: f for f in house.furniture}
    open_by_id: dict[str, OpeningModel] = {o.id: o for o in house.openings}
    journeys_dict: dict[str, dict[str, Any]] = {}

    for journey in house.journeys:
        in_use: dict[str, Any] = {}
        local_used = set(used_names)

        for fid in journey.include_clearances:
            item = furn_by_id.get(fid)
            if item is None or item.clearance_polygon_mm is None:
                continue
            env_name = _unique_label(item.clearance_label, local_used)
            parent_obs = furn_name_map.get(fid)
            if parent_obs is not None:
                in_use[env_name] = {
                    "attached_to": parent_obs,
                    "outline": _poly_to_lists(item.clearance_polygon_mm),
                }
            else:
                in_use[env_name] = _poly_to_lists(item.clearance_polygon_mm)

        swing_ids = set(journey.include_door_swings) | {
            op.id for op in house.openings if op.include_swing_in_routes
        }
        for oid in sorted(swing_ids):
            op = open_by_id.get(oid)
            if op is None:
                continue
            for idx, zone_poly in enumerate(op.swing_zone_polygons_mm, 1):
                if not _polygon_touches_rooms(zone_poly, house):
                    continue
                label = (
                    f"{op.name} (swing zone)"
                    if len(op.swing_zone_polygons_mm) == 1
                    else f"{op.name} (swing zone {idx})"
                )
                env_name = _unique_label(label, local_used)
                in_use[env_name] = _poly_to_lists(zone_poly)

        j_spec: dict[str, Any] = {
            "start": [round(journey.start_mm[0], 3), round(journey.start_mm[1], 3)],
            "end": [round(journey.end_mm[0], 3), round(journey.end_mm[1], 3)],
            "width_mm": journey.width_mm,
            "uncertainty_mm": journey.uncertainty_mm,
        }
        if in_use:
            j_spec["in_use"] = in_use
        if journey.measurements:
            j_spec["measurements"] = list(journey.measurements)
        journeys_dict[journey.id] = j_spec

    study: dict[str, Any] = {
        "revision": house.revision,
        "units": "mm",
        "basis": house.basis,
        "house_name": house.house_name,
        "option_name": house.option_name,
        "floor": house.walkable_floor_geojson,
        "obstacles": obstacles,
        "allowed_changes": allowed_changes,
        "journeys": journeys_dict,
    }
    return study, furn_name_map


def evaluate_routes(house: CompiledHouse, study: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Run live `house_routes.analyse` when Shapely and NetworkX are available."""
    if not house.journeys:
        return {}

    journey_meta = {j.id: j for j in house.journeys}
    try:
        from room_by_room import house_routes
    except ImportError:
        fallback: dict[str, dict[str, Any]] = {}
        for j in house.journeys:
            fallback[j.id] = {
                "id": j.id,
                "name": j.name,
                "status": "measure",
                "required_mm": j.width_mm,
                "uncertainty_mm": j.uncertainty_mm,
                "tested_mm": None,
                "beside": None,
                "pinch_mm": None,
                "length_mm": None,
                "path_mm": [list(j.start_mm), list(j.end_mm)],
                "path_clearance_mm": None,
                "measurements": list(j.measurements),
                "start_mm": list(j.start_mm),
                "end_mm": list(j.end_mm),
                "required_formatted": units_mod.format_length(j.width_mm, house.units, compact=True),
                "tested_formatted": "not evaluated",
                "finding": "Install Shapely and NetworkX to compute continuous walking routes",
            }
        return fallback

    raw_results = house_routes.analyse(study, "baseline")
    formatted: dict[str, dict[str, Any]] = {}
    for jid, res in raw_results.items():
        meta = journey_meta[jid]
        tested = res.get("tested_mm")
        pinch = res.get("pinch_mm")
        path_pts = [[round(float(x), 1), round(float(y), 1)] for x, y in res.get("path_mm", [])]
        pinch_clean = [round(float(pinch[0]), 1), round(float(pinch[1]), 1)] if pinch else None
        formatted[jid] = {
            "id": jid,
            "name": meta.name,
            "status": res["status"],
            "required_mm": res["required_mm"],
            "uncertainty_mm": res["uncertainty_mm"],
            "tested_mm": tested,
            "beside": res.get("beside"),
            "pinch_mm": pinch_clean,
            "length_mm": res.get("length_mm"),
            "path_mm": path_pts,
            "path_clearance_mm": res.get("path_clearance_mm"),
            "measurements": list(res.get("measurements", [])),
            "start_mm": list(meta.start_mm),
            "end_mm": list(meta.end_mm),
            "required_formatted": units_mod.format_length(res["required_mm"], house.units, compact=True),
            "tested_formatted": (
                units_mod.format_length(tested, house.units, compact=True)
                if tested is not None
                else "n/a"
            ),
            "delta_mm": (tested - res["required_mm"]) if tested is not None else None,
            "finding": res.get("finding", ""),
        }
    return formatted
