"""Zero-dependency architectural before/after demolition and revision diff engine.

Compares any two `house_spec` v1 specifications (`before_spec`, `after_spec`)
using pure Python (`stdlib` + `room_by_room.*`) to produce:
- A structured geometric, opening, furniture, fixed-item governance, ergonomic,
  and continuous-route revision diff report (`diff_house_specs`).
- A publication-grade 1280x900 Red/Green Architectural Alteration Plan SVG
  (`render_diff_svg`) showing retained fabric in muted grey, demolished/removed
  items in dashed terracotta-red, new/added items in pine green, and relocated
  furniture linked by brass motion vector arrows labelled with exact distances.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Sequence
from xml.sax.saxutils import escape

from room_by_room import units as units_mod
from room_by_room.parametric import geometry as geom
from room_by_room.parametric.routes import build_routes_study, evaluate_routes
from room_by_room.parametric.schema import (
    CompiledHouse,
    FurnitureModel,
    OpeningModel,
    RoomModel,
    WallModel,
    parse_house_spec,
)

# Exact caveat string required for architectural revision outputs
DIFF_CAVEAT = (
    "Architectural revision comparison for planning and briefing; verify all "
    "structural removals, walls and tolerances on site with qualified professionals."
)

# Brand and alteration-plan semantic palette
PAPER = "#faf7f0"
PAPER_CARD = "#fdfbf7"
FOREST = "#163c32"
INK = "#1f332c"
MUTED_INK = "#4c5f58"
RETAINED_GREY = "#94a199"
RETAINED_FILL = "#e6eae7"
RETAINED_FURN_FILL = "#edf0ee"
DEMOLISHED_RED = "#b43a2c"
DEMOLISHED_FILL = "#f7e2df"
NEW_GREEN = "#205d48"
NEW_FILL = "#d6e8df"
MOTION_BRASS = "#c88a3b"
SAGE_BORDER = "#b9c5bd"
ROOM_TINT_RETAINED = "#f3efe5"
ROOM_TINT_REMOVED = "#f8e7e4"
ROOM_TINT_ADDED = "#e5f1ea"

WALL_MATCH_TOL_MM = 5.0
WALL_ANGLE_TOL_DEG = 0.5
FIXED_MOVE_TOL_MM = 1.0
FIXED_ROT_TOL_DEG = 0.5
FIXED_SIZE_TOL_MM = 1.0
ROOM_RESIZE_TOL_MM = 5.0
ROOM_AREA_TOL_M2 = 0.005

_ROUTE_STATUS_RANK = {"restricted": 0, "measure": 1, "fits": 2}


# ---------------------------------------------------------------------------
# Input loading and small geometry/formatting utilities
# ---------------------------------------------------------------------------


def _load_spec_dict(spec: dict[str, Any] | str | Path, label: str) -> dict[str, Any]:
    if isinstance(spec, dict):
        return spec
    if isinstance(spec, Path):
        data = json.loads(spec.read_text(encoding="utf-8-sig"))
    elif isinstance(spec, str):
        stripped = spec.strip()
        if stripped.startswith("{"):
            data = json.loads(stripped)
        else:
            data = json.loads(Path(spec).read_text(encoding="utf-8-sig"))
    else:
        raise TypeError(f"{label} must be a dict, JSON string, or file path")
    if not isinstance(data, dict):
        raise ValueError(f"{label} must decode to a JSON object")
    return data


def _angle_delta_deg(before_deg: float, after_deg: float) -> float:
    """Return shortest signed angular difference in (-180, 180] degrees."""
    delta = (float(after_deg) - float(before_deg) + 180.0) % 360.0 - 180.0
    if abs(delta + 180.0) < 1e-6:
        delta = 180.0
    return round(delta, 1)


def _clean_round(value: float, digits: int = 1) -> float:
    rounded = round(float(value), digits)
    return 0.0 if rounded == 0.0 else rounded


def _poly_to_lists(poly: Sequence[tuple[float, float]]) -> list[list[float]]:
    return [[_clean_round(x, 1), _clean_round(y, 1)] for x, y in poly]


def _lists_to_poly(pts: Sequence[Sequence[float]]) -> list[tuple[float, float]]:
    return [(float(p[0]), float(p[1])) for p in pts]


def _polygons_match(
    poly_a: Sequence[tuple[float, float]],
    poly_b: Sequence[tuple[float, float]],
    tol_mm: float = ROOM_RESIZE_TOL_MM,
) -> bool:
    """Check whether two CCW polygons have matching vertices within `tol_mm`."""
    if len(poly_a) != len(poly_b):
        return False
    n = len(poly_a)
    if n == 0:
        return True
    for shift in range(n):
        if all(
            math.hypot(
                poly_a[i][0] - poly_b[(i + shift) % n][0],
                poly_a[i][1] - poly_b[(i + shift) % n][1],
            )
            <= tol_mm
            for i in range(n)
        ):
            return True
    return False


def _merge_intervals(
    intervals: Sequence[tuple[float, float]],
    gap_tol: float = 1.0,
) -> list[tuple[float, float]]:
    cleaned = sorted((min(a, b), max(a, b)) for a, b in intervals if abs(b - a) > geom.EPS)
    if not cleaned:
        return []
    merged: list[tuple[float, float]] = [cleaned[0]]
    for lo, hi in cleaned[1:]:
        prev_lo, prev_hi = merged[-1]
        if lo <= prev_hi + gap_tol:
            merged[-1] = (prev_lo, max(prev_hi, hi))
        else:
            merged.append((lo, hi))
    return merged


def _intersect_intervals(
    spans_a: Sequence[tuple[float, float]],
    spans_b: Sequence[tuple[float, float]],
    min_len: float = 1.0,
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a0, a1 in spans_a:
        for b0, b1 in spans_b:
            lo = max(a0, b0)
            hi = min(a1, b1)
            if hi - lo > min_len:
                out.append((lo, hi))
    return _merge_intervals(out, gap_tol=0.5)


def _subtract_interval_lists(
    spans: Sequence[tuple[float, float]],
    cuts: Sequence[tuple[float, float]],
    min_len: float = WALL_MATCH_TOL_MM,
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for span in spans:
        for piece in geom.subtract_intervals(span, cuts):
            if piece[1] - piece[0] > min_len:
                out.append(piece)
    return _merge_intervals(out, gap_tol=0.5)


def _format_distance_label(mm: float, units_system: str) -> str:
    """Format a displacement distance cleanly for arrows and reports."""
    system = units_mod.normalise_units(units_system)
    if system == "metric":
        return f"{int(round(abs(mm))):,} mm"
    total_inches = abs(mm) / units_mod.MM_PER_INCH
    if total_inches < 12.0:
        return f"{total_inches:.1f} in"
    feet = int(total_inches // 12)
    rem = int(round(total_inches - feet * 12))
    if rem >= 12:
        feet += 1
        rem = 0
    return f"{feet} ft {rem} in"


def _format_signed_length(mm: float, units_system: str) -> str:
    sign = "+" if mm > 0 else ("-" if mm < 0 else "")
    if abs(mm) < 0.5:
        return "0 mm" if units_mod.normalise_units(units_system) == "metric" else "0 in"
    return f"{sign}{_format_distance_label(abs(mm), units_system)}"


def _format_signed_area(delta_m2: float, units_system: str) -> str:
    system = units_mod.normalise_units(units_system)
    if abs(delta_m2) < 0.005:
        return "0.0 m2" if system == "metric" else "0 sq ft"
    sign = "+" if delta_m2 > 0 else "-"
    if system == "metric":
        return f"{sign}{abs(delta_m2):.1f} m2"
    sqft = abs(delta_m2) / units_mod.SQM_PER_SQFT
    return f"{sign}{sqft:,.0f} sq ft"


def _format_signed_currency(amount: float, currency: str) -> str:
    if abs(amount) < 0.005:
        return units_mod.format_currency(0.0, currency)
    formatted = units_mod.format_currency(amount, currency)
    return f"+{formatted}" if amount > 0 else formatted


def _truncate(text: str, max_len: int) -> str:
    cleaned = " ".join(str(text).split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


# ---------------------------------------------------------------------------
# Entity diffing: rooms, walls, openings, furniture, fixed-item guard, routes
# ---------------------------------------------------------------------------


def _diff_rooms(
    before_house: CompiledHouse,
    after_house: CompiledHouse,
) -> dict[str, list[dict[str, Any]]]:
    before_map = {r.id: r for r in before_house.rooms}
    after_map = {r.id: r for r in after_house.rooms}

    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    resized: list[dict[str, Any]] = []
    retained: list[dict[str, Any]] = []

    for r in after_house.rooms:
        if r.id not in before_map:
            added.append(
                {
                    "id": r.id,
                    "name": r.name,
                    "category": r.category,
                    "floor_finish": r.floor_finish,
                    "area_before_m2": 0.0,
                    "area_after_m2": round(r.area_m2, 3),
                    "area_delta_m2": round(r.area_m2, 3),
                    "width_mm": round(r.width_mm, 1),
                    "depth_mm": round(r.depth_mm, 1),
                    "ceiling_mm": round(r.ceiling_mm, 1),
                    "bounds_mm": [round(v, 1) for v in r.bounds_mm],
                }
            )

    for r in before_house.rooms:
        if r.id not in after_map:
            removed.append(
                {
                    "id": r.id,
                    "name": r.name,
                    "category": r.category,
                    "floor_finish": r.floor_finish,
                    "area_before_m2": round(r.area_m2, 3),
                    "area_after_m2": 0.0,
                    "area_delta_m2": round(-r.area_m2, 3),
                    "width_mm": round(r.width_mm, 1),
                    "depth_mm": round(r.depth_mm, 1),
                    "ceiling_mm": round(r.ceiling_mm, 1),
                    "bounds_mm": [round(v, 1) for v in r.bounds_mm],
                }
            )
            continue

        ra = after_map[r.id]
        area_delta = round(ra.area_m2 - r.area_m2, 3)
        bounds_diff = max(abs(a - b) for a, b in zip(ra.bounds_mm, r.bounds_mm))
        ceiling_diff = abs(ra.ceiling_mm - r.ceiling_mm)
        poly_same = _polygons_match(r.polygon_mm, ra.polygon_mm, tol_mm=ROOM_RESIZE_TOL_MM)
        is_resized = (
            abs(area_delta) > ROOM_AREA_TOL_M2
            or bounds_diff > ROOM_RESIZE_TOL_MM
            or ceiling_diff > ROOM_RESIZE_TOL_MM
            or not poly_same
        )
        record = {
            "id": r.id,
            "name": ra.name,
            "before_name": r.name,
            "after_name": ra.name,
            "category": ra.category,
            "area_before_m2": round(r.area_m2, 3),
            "area_after_m2": round(ra.area_m2, 3),
            "area_delta_m2": area_delta,
            "width_before_mm": round(r.width_mm, 1),
            "width_after_mm": round(ra.width_mm, 1),
            "depth_before_mm": round(r.depth_mm, 1),
            "depth_after_mm": round(ra.depth_mm, 1),
            "ceiling_before_mm": round(r.ceiling_mm, 1),
            "ceiling_after_mm": round(ra.ceiling_mm, 1),
            "open_edges_before": list(r.open_edges),
            "open_edges_after": list(ra.open_edges),
        }
        if is_resized:
            resized.append(record)
        else:
            retained.append(record)

    return {
        "added": added,
        "removed": removed,
        "resized": resized,
        "retained": retained,
    }


def _wall_centreline_spec(
    wall: WallModel,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float], float, tuple[float, float]]:
    """Extract canonical direction, normal, signed offset, and 1D span for `wall`.

    Returns `(p0, p1, u_dir, n_dir, d_offset, (s0, s1))`.
    """
    rad = math.radians(wall.yaw_deg)
    tx, ty = math.cos(rad), math.sin(rad)
    wnx, wny = -ty, tx
    ox, oy = wall.origin_mm[0], wall.origin_mm[1]
    half_t = wall.thickness_mm / 2.0
    p0 = (ox + wnx * half_t, oy + wny * half_t)
    p1 = (p0[0] + tx * wall.length_mm, p0[1] + ty * wall.length_mm)

    # Canonical direction has ux > 0, or ux == 0 and uy > 0
    if tx < -1e-6 or (abs(tx) <= 1e-6 and ty < 0.0):
        ux, uy = -tx, -ty
    else:
        ux, uy = tx, ty
    nx, ny = -uy, ux
    d_offset = p0[0] * nx + p0[1] * ny
    s0 = p0[0] * ux + p0[1] * uy
    s1 = p1[0] * ux + p1[1] * uy
    return (p0, p1, (ux, uy), (nx, ny), d_offset, (min(s0, s1), max(s0, s1)))


def _span_to_wall_record(
    ux: float,
    uy: float,
    nx: float,
    ny: float,
    d_offset: float,
    thickness: float,
    span: tuple[float, float],
    source_wall: WallModel,
    *,
    after_wall: WallModel | None = None,
) -> dict[str, Any]:
    s0, s1 = span
    start_xy = (s0 * ux + d_offset * nx, s0 * uy + d_offset * ny)
    end_xy = (s1 * ux + d_offset * nx, s1 * uy + d_offset * ny)
    half_t = thickness / 2.0
    corners = geom.ensure_ccw(
        [
            (start_xy[0] - half_t * nx, start_xy[1] - half_t * ny),
            (end_xy[0] - half_t * nx, end_xy[1] - half_t * ny),
            (end_xy[0] + half_t * nx, end_xy[1] + half_t * ny),
            (start_xy[0] + half_t * nx, start_xy[1] + half_t * ny),
        ]
    )
    record: dict[str, Any] = {
        "id": source_wall.id,
        "label": source_wall.label,
        "kind": source_wall.kind,
        "start_mm": [_clean_round(start_xy[0], 1), _clean_round(start_xy[1], 1)],
        "end_mm": [_clean_round(end_xy[0], 1), _clean_round(end_xy[1], 1)],
        "length_mm": _clean_round(s1 - s0, 1),
        "thickness_mm": _clean_round(thickness, 1),
        "height_mm": _clean_round(source_wall.height_mm, 1),
        "polygon_mm": _poly_to_lists(corners),
    }
    if after_wall is not None:
        record["after_id"] = after_wall.id
    return record


def _wall_plan_spans_on_line(
    wall: WallModel,
    ux: float,
    uy: float,
) -> list[tuple[float, float]]:
    """Project `wall.plan_segments_mm` onto canonical axis `(ux, uy)`."""
    spans: list[tuple[float, float]] = []
    for seg_poly in wall.plan_segments_mm:
        if not seg_poly:
            continue
        proj_vals = [pt[0] * ux + pt[1] * uy for pt in seg_poly]
        lo, hi = min(proj_vals), max(proj_vals)
        if hi - lo > 1.0:
            spans.append((lo, hi))
    return _merge_intervals(spans, gap_tol=0.5)


def _pick_covering_wall(
    entries: Sequence[tuple[tuple[float, float], WallModel]],
    span: tuple[float, float],
) -> WallModel:
    best_wall = entries[0][1]
    best_ov = -1.0
    for (e0, e1), wall in entries:
        ov = min(e1, span[1]) - max(e0, span[0])
        if ov > best_ov:
            best_ov = ov
            best_wall = wall
    return best_wall


def _diff_walls(
    before_house: CompiledHouse,
    after_house: CompiledHouse,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[list[list[float]]]]]:
    """Compare walls geometrically along collinear lines with 5 mm endpoint tolerance.

    Returns `(walls_diff_dict, render_wall_polygons_dict)`.
    """
    cos_tol = math.cos(math.radians(WALL_ANGLE_TOL_DEG))
    clusters: list[dict[str, Any]] = []

    def add_wall(side: str, wall: WallModel) -> None:
        p0, p1, (ux, uy), (nx, ny), d_offset, span = _wall_centreline_spec(wall)
        for cl in clusters:
            cux, cuy = cl["u"]
            cnx, cny = cl["n"]
            dot = ux * cux + uy * cuy
            if abs(dot) < cos_tol:
                continue
            d_cand = p0[0] * cnx + p0[1] * cny
            if abs(d_cand - cl["d"]) <= WALL_MATCH_TOL_MM and abs(wall.thickness_mm - cl["thickness"]) <= WALL_MATCH_TOL_MM:
                s0 = p0[0] * cux + p0[1] * cuy
                s1 = p1[0] * cux + p1[1] * cuy
                cl[side].append(((min(s0, s1), max(s0, s1)), wall))
                return
        clusters.append(
            {
                "u": (ux, uy),
                "n": (nx, ny),
                "d": d_offset,
                "thickness": wall.thickness_mm,
                "before": [(span, wall)] if side == "before" else [],
                "after": [(span, wall)] if side == "after" else [],
            }
        )

    for w in before_house.walls:
        add_wall("before", w)
    for w in after_house.walls:
        add_wall("after", w)

    demolished: list[dict[str, Any]] = []
    new_build: list[dict[str, Any]] = []
    retained: list[dict[str, Any]] = []

    # Plan-cut masonry polygons for clean SVG rendering (with openings cut out)
    render_polys: dict[str, list[list[list[float]]]] = {
        "retained": [],
        "demolished": [],
        "new_build": [],
    }

    for cl in clusters:
        ux, uy = cl["u"]
        nx, ny = cl["n"]
        d_offset = cl["d"]
        thickness = cl["thickness"]

        b_entries: list[tuple[tuple[float, float], WallModel]] = cl["before"]
        a_entries: list[tuple[tuple[float, float], WallModel]] = cl["after"]
        b_merged = _merge_intervals([e[0] for e in b_entries], gap_tol=1.0)
        a_merged = _merge_intervals([e[0] for e in a_entries], gap_tol=1.0)

        ret_spans = _intersect_intervals(b_merged, a_merged, min_len=WALL_MATCH_TOL_MM)
        dem_spans = _subtract_interval_lists(b_merged, a_merged, min_len=WALL_MATCH_TOL_MM)
        new_spans = _subtract_interval_lists(a_merged, b_merged, min_len=WALL_MATCH_TOL_MM)

        # Solid plan-cut segments (after subtracting openings) for crisp SVG wall fills
        b_plan_spans = _merge_intervals(
            [sp for _, w in b_entries for sp in _wall_plan_spans_on_line(w, ux, uy)],
            gap_tol=0.5,
        )
        a_plan_spans = _merge_intervals(
            [sp for _, w in a_entries for sp in _wall_plan_spans_on_line(w, ux, uy)],
            gap_tol=0.5,
        )

        for sp in ret_spans:
            bw = _pick_covering_wall(b_entries, sp)
            aw = _pick_covering_wall(a_entries, sp)
            retained.append(_span_to_wall_record(ux, uy, nx, ny, d_offset, thickness, sp, bw, after_wall=aw))
            # Clip against after's plan segments so new openings cut cleanly through retained walls
            for cut_sp in _intersect_intervals([sp], a_plan_spans, min_len=1.0):
                rec = _span_to_wall_record(ux, uy, nx, ny, d_offset, thickness, cut_sp, aw)
                render_polys["retained"].append(rec["polygon_mm"])

        for sp in dem_spans:
            bw = _pick_covering_wall(b_entries, sp)
            demolished.append(_span_to_wall_record(ux, uy, nx, ny, d_offset, thickness, sp, bw))
            # Clip against before's plan segments so removed doors on demolished walls stay clear
            cut_list = _intersect_intervals([sp], b_plan_spans, min_len=1.0)
            if cut_list:
                for cut_sp in cut_list:
                    rec = _span_to_wall_record(ux, uy, nx, ny, d_offset, thickness, cut_sp, bw)
                    render_polys["demolished"].append(rec["polygon_mm"])
            else:
                rec = _span_to_wall_record(ux, uy, nx, ny, d_offset, thickness, sp, bw)
                render_polys["demolished"].append(rec["polygon_mm"])

        for sp in new_spans:
            aw = _pick_covering_wall(a_entries, sp)
            new_build.append(_span_to_wall_record(ux, uy, nx, ny, d_offset, thickness, sp, aw))
            cut_list = _intersect_intervals([sp], a_plan_spans, min_len=1.0)
            if cut_list:
                for cut_sp in cut_list:
                    rec = _span_to_wall_record(ux, uy, nx, ny, d_offset, thickness, cut_sp, aw)
                    render_polys["new_build"].append(rec["polygon_mm"])
            else:
                rec = _span_to_wall_record(ux, uy, nx, ny, d_offset, thickness, sp, aw)
                render_polys["new_build"].append(rec["polygon_mm"])

    return (
        {"demolished": demolished, "new_build": new_build, "retained": retained},
        render_polys,
    )


def _serialise_opening_geometry(op: OpeningModel) -> dict[str, Any]:
    return {
        "id": op.id,
        "name": op.name,
        "kind": op.kind,
        "door_type": op.door_type,
        "room_id": op.room_id,
        "wall_name": op.wall_name,
        "width_mm": round(op.width_mm, 1),
        "wall_thickness_mm": round(op.wall_thickness_mm, 1),
        "jamb_start_mm": [round(op.jamb_start_mm[0], 1), round(op.jamb_start_mm[1], 1)],
        "jamb_end_mm": [round(op.jamb_end_mm[0], 1), round(op.jamb_end_mm[1], 1)],
        "inward_normal": [round(op.inward_normal[0], 4), round(op.inward_normal[1], 4)],
        "throat_polygon_mm": _poly_to_lists(op.throat_polygon_mm),
        "leaf_polygons_mm": [_poly_to_lists(p) for p in op.leaf_polygons_mm],
        "fixed_panel_polygons_mm": [_poly_to_lists(p) for p in op.fixed_panel_polygons_mm],
        "swing_arcs_mm": [_poly_to_lists(a) for a in op.swing_arcs_mm],
        "swing_zone_polygons_mm": [_poly_to_lists(z) for z in op.swing_zone_polygons_mm],
    }


def _opening_summary_record(op: OpeningModel) -> dict[str, Any]:
    return {
        "id": op.id,
        "name": op.name,
        "kind": op.kind,
        "door_type": op.door_type,
        "room_id": op.room_id,
        "wall": op.wall_name,
        "offset_mm": round(op.offset_room_mm, 1),
        "width_mm": round(op.width_mm, 1),
        "sill_mm": round(op.sill_mm, 1),
        "height_mm": round(op.height_mm, 1),
        "hinge": op.hinge,
        "swing": op.swing,
        "open_angle_deg": round(op.open_angle_deg, 1),
        "state": op.state,
    }


def _diff_openings(
    before_house: CompiledHouse,
    after_house: CompiledHouse,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    before_map = {o.id: o for o in before_house.openings}
    after_map = {o.id: o for o in after_house.openings}

    removed: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    modified: list[dict[str, Any]] = []
    retained: list[dict[str, Any]] = []

    render_ops: dict[str, list[dict[str, Any]]] = {
        "removed": [],
        "added": [],
        "modified_before": [],
        "modified_after": [],
        "retained": [],
    }

    for op in before_house.openings:
        if op.id not in after_map:
            removed.append(_opening_summary_record(op))
            render_ops["removed"].append(_serialise_opening_geometry(op))

    for op in after_house.openings:
        if op.id not in before_map:
            added.append(_opening_summary_record(op))
            render_ops["added"].append(_serialise_opening_geometry(op))

    for op_b in before_house.openings:
        op_a = after_map.get(op_b.id)
        if op_a is None:
            continue

        changed_fields: list[str] = []
        if op_b.kind != op_a.kind:
            changed_fields.append("kind")
        if op_b.door_type != op_a.door_type:
            changed_fields.append("door_type")
        if op_b.room_id != op_a.room_id:
            changed_fields.append("room")
        if op_b.wall_name != op_a.wall_name:
            changed_fields.append("wall")
        if abs(op_a.width_mm - op_b.width_mm) > 1.0:
            changed_fields.append("width_mm")
        jamb_shift = math.hypot(
            op_a.jamb_start_mm[0] - op_b.jamb_start_mm[0],
            op_a.jamb_start_mm[1] - op_b.jamb_start_mm[1],
        )
        if abs(op_a.offset_room_mm - op_b.offset_room_mm) > 1.0 or jamb_shift > WALL_MATCH_TOL_MM:
            changed_fields.append("offset_mm")
        if abs(op_a.height_mm - op_b.height_mm) > 1.0:
            changed_fields.append("height_mm")
        if abs(op_a.sill_mm - op_b.sill_mm) > 1.0:
            changed_fields.append("sill_mm")
        if op_b.kind == "door" or op_a.kind == "door":
            if op_b.hinge != op_a.hinge:
                changed_fields.append("hinge")
            if op_b.swing != op_a.swing:
                changed_fields.append("swing")
            if abs(op_a.open_angle_deg - op_b.open_angle_deg) > 0.5:
                changed_fields.append("open_angle_deg")
            if op_b.state != op_a.state:
                changed_fields.append("state")
            if op_b.door_type == "sliding" or op_a.door_type == "sliding":
                if op_b.panels != op_a.panels:
                    changed_fields.append("panels")
                if op_b.slide_to != op_a.slide_to:
                    changed_fields.append("slide_to")
                if abs(op_a.open_fraction - op_b.open_fraction) > 0.01:
                    changed_fields.append("open_fraction")

        if changed_fields:
            modified.append(
                {
                    "id": op_b.id,
                    "name": op_a.name,
                    "changed_fields": changed_fields,
                    "width_delta_mm": round(op_a.width_mm - op_b.width_mm, 1),
                    "offset_delta_mm": round(op_a.offset_room_mm - op_b.offset_room_mm, 1),
                    "before": _opening_summary_record(op_b),
                    "after": _opening_summary_record(op_a),
                }
            )
            render_ops["modified_before"].append(_serialise_opening_geometry(op_b))
            render_ops["modified_after"].append(_serialise_opening_geometry(op_a))
        else:
            retained.append(_opening_summary_record(op_a))
            render_ops["retained"].append(_serialise_opening_geometry(op_a))

    return (
        {"removed": removed, "added": added, "modified": modified, "retained": retained},
        render_ops,
    )


def _serialise_furniture_geometry(item: FurnitureModel) -> dict[str, Any]:
    return {
        "id": item.id,
        "name": item.name,
        "sku": item.sku,
        "asset": item.asset,
        "room_id": item.room_id,
        "permission": item.permission,
        "centre_mm": [round(item.centre_mm[0], 1), round(item.centre_mm[1], 1)],
        "size_mm": [round(v, 1) for v in item.size_mm],
        "yaw_deg": round(item.yaw_deg, 1),
        "footprint_mm": _poly_to_lists(item.footprint_mm),
    }


def _diff_furniture_and_governance(
    before_house: CompiledHouse,
    after_house: CompiledHouse,
    *,
    move_threshold_mm: float,
    display_units: str,
) -> tuple[
    dict[str, list[dict[str, Any]]],
    list[dict[str, Any]],
    dict[str, list[dict[str, Any]]],
]:
    before_map = {f.id: f for f in before_house.furniture}
    after_map = {f.id: f for f in after_house.furniture}

    removed: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    moved: list[dict[str, Any]] = []
    retained: list[dict[str, Any]] = []
    fixed_violations: list[dict[str, Any]] = []

    render_furn: dict[str, list[dict[str, Any]]] = {
        "removed": [],
        "added": [],
        "moved": [],
        "retained": [],
    }

    for fb in before_house.furniture:
        fa = after_map.get(fb.id)
        if fa is None:
            removed.append(
                {
                    "id": fb.id,
                    "name": fb.name,
                    "sku": fb.sku,
                    "asset": fb.asset,
                    "room_id": fb.room_id,
                    "permission": fb.permission,
                    "centre_mm": [round(fb.centre_mm[0], 1), round(fb.centre_mm[1], 1)],
                    "size_mm": [round(v, 1) for v in fb.size_mm],
                    "yaw_deg": round(fb.yaw_deg, 1),
                    "price": round(fb.price, 2),
                }
            )
            render_furn["removed"].append(_serialise_furniture_geometry(fb))
            if fb.permission == "fixed":
                fixed_violations.append(
                    {
                        "id": fb.id,
                        "name": fb.name,
                        "sku": fb.sku,
                        "asset": fb.asset,
                        "room_id": fb.room_id,
                        "violation_types": ["removed"],
                        "distance_mm": None,
                        "yaw_delta_deg": None,
                        "size_before_mm": [round(v, 1) for v in fb.size_mm],
                        "size_after_mm": None,
                        "before_centre_mm": [round(fb.centre_mm[0], 1), round(fb.centre_mm[1], 1)],
                        "after_centre_mm": None,
                        "message": f"Fixed item '{fb.name}' ({fb.id}) was removed in the revised layout.",
                    }
                )
            continue

        dx = fa.centre_mm[0] - fb.centre_mm[0]
        dy = fa.centre_mm[1] - fb.centre_mm[1]
        dist_raw = math.hypot(dx, dy)
        dist_mm = round(dist_raw, 1)
        yaw_delta = _angle_delta_deg(fb.yaw_deg, fa.yaw_deg)
        size_deltas = [round(a - b, 1) for a, b in zip(fa.size_mm, fb.size_mm)]
        size_changed = any(abs(d) > FIXED_SIZE_TOL_MM for d in size_deltas)
        room_changed = fb.room_id != fa.room_id

        # Strict fixed-item governance guard (1 mm move / 0.5 deg rotation / > 1 mm resize)
        if fb.permission == "fixed":
            reasons: list[str] = []
            if dist_raw > FIXED_MOVE_TOL_MM:
                reasons.append("moved")
            if abs(yaw_delta) > FIXED_ROT_TOL_DEG:
                reasons.append("rotated")
            if size_changed:
                reasons.append("resized")
            if reasons:
                detail_parts: list[str] = []
                if "moved" in reasons:
                    detail_parts.append(f"moved {dist_mm:,.1f} mm")
                if "rotated" in reasons:
                    detail_parts.append(f"rotated {yaw_delta:+.1f} deg")
                if "resized" in reasons:
                    detail_parts.append("resized")
                fixed_violations.append(
                    {
                        "id": fb.id,
                        "name": fb.name,
                        "sku": fb.sku,
                        "asset": fb.asset,
                        "room_id": fb.room_id,
                        "violation_types": reasons,
                        "distance_mm": dist_mm,
                        "yaw_delta_deg": yaw_delta,
                        "size_before_mm": [round(v, 1) for v in fb.size_mm],
                        "size_after_mm": [round(v, 1) for v in fa.size_mm],
                        "before_centre_mm": [round(fb.centre_mm[0], 1), round(fb.centre_mm[1], 1)],
                        "after_centre_mm": [round(fa.centre_mm[0], 1), round(fa.centre_mm[1], 1)],
                        "message": (
                            f"Fixed item '{fb.name}' ({fb.id}) violated its fixed permission: "
                            + ", ".join(detail_parts)
                            + "."
                        ),
                    }
                )

        is_moved = (
            dist_raw > move_threshold_mm
            or abs(yaw_delta) > FIXED_ROT_TOL_DEG
            or size_changed
            or room_changed
        )
        if is_moved:
            move_record = {
                "id": fb.id,
                "name": fa.name,
                "sku": fa.sku,
                "asset": fa.asset,
                "room_before": fb.room_id,
                "room_after": fa.room_id,
                "permission_before": fb.permission,
                "permission_after": fa.permission,
                "before_centre_mm": [round(fb.centre_mm[0], 1), round(fb.centre_mm[1], 1)],
                "after_centre_mm": [round(fa.centre_mm[0], 1), round(fa.centre_mm[1], 1)],
                "dx_mm": round(dx, 1),
                "dy_mm": round(dy, 1),
                "distance_mm": dist_mm,
                "distance_formatted": _format_distance_label(dist_mm, display_units),
                "before_yaw_deg": round(fb.yaw_deg, 1),
                "after_yaw_deg": round(fa.yaw_deg, 1),
                "yaw_delta_deg": yaw_delta,
                "size_before_mm": [round(v, 1) for v in fb.size_mm],
                "size_after_mm": [round(v, 1) for v in fa.size_mm],
                "size_changed": size_changed,
                "price_delta": round(fa.price - fb.price, 2),
            }
            moved.append(move_record)
            render_furn["moved"].append(
                {
                    "id": fb.id,
                    "name": fa.name,
                    "asset": fa.asset,
                    "distance_mm": dist_mm,
                    "distance_formatted": _format_distance_label(dist_mm, display_units),
                    "yaw_delta_deg": yaw_delta,
                    "size_changed": size_changed,
                    "fixed_violated": fb.permission == "fixed" and any(v["id"] == fb.id for v in fixed_violations),
                    "before": _serialise_furniture_geometry(fb),
                    "after": _serialise_furniture_geometry(fa),
                }
            )
        else:
            retained.append(
                {
                    "id": fa.id,
                    "name": fa.name,
                    "sku": fa.sku,
                    "asset": fa.asset,
                    "room_id": fa.room_id,
                    "permission": fa.permission,
                    "centre_mm": [round(fa.centre_mm[0], 1), round(fa.centre_mm[1], 1)],
                    "size_mm": [round(v, 1) for v in fa.size_mm],
                    "yaw_deg": round(fa.yaw_deg, 1),
                    "price": round(fa.price, 2),
                }
            )
            render_furn["retained"].append(_serialise_furniture_geometry(fa))

    for fa in after_house.furniture:
        if fa.id not in before_map:
            added.append(
                {
                    "id": fa.id,
                    "name": fa.name,
                    "sku": fa.sku,
                    "asset": fa.asset,
                    "room_id": fa.room_id,
                    "permission": fa.permission,
                    "centre_mm": [round(fa.centre_mm[0], 1), round(fa.centre_mm[1], 1)],
                    "size_mm": [round(v, 1) for v in fa.size_mm],
                    "yaw_deg": round(fa.yaw_deg, 1),
                    "price": round(fa.price, 2),
                }
            )
            render_furn["added"].append(_serialise_furniture_geometry(fa))

    return (
        {"removed": removed, "added": added, "moved": moved, "retained": retained},
        fixed_violations,
        render_furn,
    )


def _evaluate_routes_safe(house: CompiledHouse) -> dict[str, dict[str, Any]]:
    """Run route evaluation cleanly, degrading gracefully if Shapely/NetworkX are absent."""
    if not house.journeys:
        return {}
    try:
        study, _ = build_routes_study(house)
        return evaluate_routes(house, study)
    except ImportError:
        return {}


def _diff_routes(
    before_routes: dict[str, dict[str, Any]],
    after_routes: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    ordered_ids: list[str] = list(before_routes.keys())
    for jid in after_routes:
        if jid not in before_routes:
            ordered_ids.append(jid)

    deltas: dict[str, dict[str, Any]] = {}
    for jid in ordered_ids:
        rb = before_routes.get(jid)
        ra = after_routes.get(jid)
        name = (ra or rb or {}).get("name") or jid
        before_mm = rb.get("tested_mm") if rb else None
        after_mm = ra.get("tested_mm") if ra else None
        before_status = rb.get("status") if rb else None
        after_status = ra.get("status") if ra else None
        required_mm = (ra or rb or {}).get("required_mm")

        delta_mm: float | None = None
        if before_mm is not None and after_mm is not None:
            raw_d = float(after_mm) - float(before_mm)
            delta_mm = int(round(raw_d)) if abs(raw_d - round(raw_d)) < 1e-6 else round(raw_d, 1)

        improved = False
        if before_status is not None and after_status is not None:
            rank_b = _ROUTE_STATUS_RANK.get(before_status, -1)
            rank_a = _ROUTE_STATUS_RANK.get(after_status, -1)
            if delta_mm is not None:
                improved = (delta_mm > 0 and rank_a >= rank_b) or (rank_a > rank_b)
            else:
                improved = rank_a > rank_b

        deltas[jid] = {
            "id": jid,
            "name": name,
            "required_mm": required_mm,
            "before_mm": before_mm,
            "after_mm": after_mm,
            "delta_mm": delta_mm,
            "before_status": before_status,
            "after_status": after_status,
            "improved": improved,
        }
    return deltas


def _build_summary(
    before_house: CompiledHouse,
    after_house: CompiledHouse,
    change_counts: dict[str, int],
    metrics_delta: dict[str, Any],
    fixed_violations: list[dict[str, Any]],
    display_units: str,
) -> str:
    parts: list[str] = []

    wall_bits: list[str] = []
    if change_counts["walls_demolished"]:
        wall_bits.append(f"{change_counts['walls_demolished']} wall(s) demolished")
    if change_counts["walls_added"]:
        wall_bits.append(f"{change_counts['walls_added']} new-build wall(s)")
    if wall_bits:
        parts.append("Structural fabric: " + ", ".join(wall_bits) + ".")

    room_bits: list[str] = []
    if change_counts["rooms_added"]:
        room_bits.append(f"{change_counts['rooms_added']} added")
    if change_counts["rooms_removed"]:
        room_bits.append(f"{change_counts['rooms_removed']} removed")
    if change_counts["rooms_resized"]:
        room_bits.append(f"{change_counts['rooms_resized']} resized")
    if room_bits:
        parts.append(
            f"Rooms: {', '.join(room_bits)} (area {_format_signed_area(metrics_delta['area_delta_m2'], display_units)})."
        )

    op_bits: list[str] = []
    if change_counts["openings_added"]:
        op_bits.append(f"{change_counts['openings_added']} added")
    if change_counts["openings_removed"]:
        op_bits.append(f"{change_counts['openings_removed']} removed")
    if change_counts["openings_modified"]:
        op_bits.append(f"{change_counts['openings_modified']} modified")
    if op_bits:
        parts.append("Openings: " + ", ".join(op_bits) + ".")

    furn_bits: list[str] = []
    if change_counts["furniture_moved"]:
        furn_bits.append(f"{change_counts['furniture_moved']} relocated")
    if change_counts["furniture_added"]:
        furn_bits.append(f"{change_counts['furniture_added']} added")
    if change_counts["furniture_removed"]:
        furn_bits.append(f"{change_counts['furniture_removed']} removed")
    if furn_bits:
        parts.append("Furniture: " + ", ".join(furn_bits) + ".")

    # Route and livability highlights
    route_deltas = metrics_delta["route_deltas"]
    numeric_deltas = [r["delta_mm"] for r in route_deltas.values() if r["delta_mm"] is not None]
    if numeric_deltas:
        best_r = max(numeric_deltas)
        worst_r = min(numeric_deltas)
        if best_r > 0:
            parts.append(
                f"Continuous routes improved by up to {_format_signed_length(best_r, display_units)}."
            )
        elif worst_r < 0:
            parts.append(
                f"Continuous routes narrowed by {_format_signed_length(worst_r, display_units)}."
            )

    liv_delta = metrics_delta["livability_delta"]
    if liv_delta != 0:
        parts.append(
            f"Livability score changed from {metrics_delta['livability_before']} to "
            f"{metrics_delta['livability_after']} ({liv_delta:+d})."
        )

    cost_delta = metrics_delta["cost_delta"]
    if abs(cost_delta) >= 0.01:
        parts.append(
            f"Furnishing cost changed by {_format_signed_currency(cost_delta, metrics_delta['currency'])}."
        )

    if fixed_violations:
        names = ", ".join(v["name"] for v in fixed_violations[:3])
        parts.append(
            f"Governance warning: {len(fixed_violations)} fixed item(s) altered ({names})."
        )
    elif not parts:
        return (
            f"No geometric, opening, or furniture changes detected between "
            f"{before_house.option_name} ({before_house.revision}) and "
            f"{after_house.option_name} ({after_house.revision}). All fixed items respected."
        )
    else:
        parts.append("All fixed items respected.")

    return " ".join(parts)


def _build_render_geometry(
    before_house: CompiledHouse,
    after_house: CompiledHouse,
    rooms_diff: dict[str, list[dict[str, Any]]],
    render_wall_polys: dict[str, list[list[list[float]]]],
    render_ops: dict[str, list[dict[str, Any]]],
    render_furn: dict[str, list[dict[str, Any]]],
    fixed_violations: list[dict[str, Any]],
) -> dict[str, Any]:
    all_pts: list[tuple[float, float]] = []
    for h in (before_house, after_house):
        all_pts.extend(pt for w in h.walls for pt in w.polygon_mm)
        all_pts.extend(pt for r in h.rooms for pt in r.polygon_mm)
    union_bounds = geom.polygon_bounds(all_pts)

    removed_ids = {r["id"] for r in rooms_diff["removed"]}
    added_ids = {r["id"] for r in rooms_diff["added"]}
    resized_map = {r["id"]: r for r in rooms_diff["resized"]}

    render_rooms: list[dict[str, Any]] = []
    for r in before_house.rooms:
        if r.id in removed_ids:
            render_rooms.append(
                {
                    "id": r.id,
                    "name": r.name,
                    "status": "removed",
                    "area_m2": r.area_m2,
                    "area_delta_m2": round(-r.area_m2, 3),
                    "centroid_mm": [round(r.centroid_mm[0], 1), round(r.centroid_mm[1], 1)],
                    "bounds_mm": [round(v, 1) for v in r.bounds_mm],
                    "polygon_mm": _poly_to_lists(r.polygon_mm),
                }
            )
    for r in after_house.rooms:
        if r.id in added_ids:
            status = "added"
            area_delta = round(r.area_m2, 3)
        elif r.id in resized_map:
            status = "resized"
            area_delta = resized_map[r.id]["area_delta_m2"]
        else:
            status = "retained"
            area_delta = 0.0
        render_rooms.append(
            {
                "id": r.id,
                "name": r.name,
                "status": status,
                "area_m2": r.area_m2,
                "area_delta_m2": area_delta,
                "centroid_mm": [round(r.centroid_mm[0], 1), round(r.centroid_mm[1], 1)],
                "bounds_mm": [round(v, 1) for v in r.bounds_mm],
                "polygon_mm": _poly_to_lists(r.polygon_mm),
            }
        )

    return {
        "bounds_mm": [round(v, 1) for v in union_bounds],
        "north_deg": round(after_house.north_deg, 1),
        "rooms": render_rooms,
        "walls": render_wall_polys,
        "openings": render_ops,
        "furniture": render_furn,
        "fixed_violations": [
            {
                "id": v["id"],
                "name": v["name"],
                "violation_types": list(v["violation_types"]),
                "centre_mm": v["after_centre_mm"] or v["before_centre_mm"],
            }
            for v in fixed_violations
        ],
    }


def diff_house_specs(
    before_spec: dict[str, Any] | str | Path,
    after_spec: dict[str, Any] | str | Path,
    *,
    units: str | None = None,
    move_threshold_mm: float = 5.0,
) -> dict[str, Any]:
    """Compare two `house_spec` v1 specifications and return a structured revision diff.

    Parameters
    ----------
    before_spec, after_spec:
        Raw `house_spec` v1 dicts, JSON strings, or file paths.
    units:
        Optional display unit system override (`'metric'` or `'imperial'`).
    move_threshold_mm:
        Minimum centre-to-centre displacement (mm) to classify a non-fixed
        furniture item as moved (default 5.0 mm). Items marked
        `permission == "fixed"` are always audited against strict governance
        tolerances (> 1 mm move, > 0.5 deg rotation, > 1 mm resize, or removal).
    """
    if isinstance(move_threshold_mm, bool) or not isinstance(move_threshold_mm, (int, float)) or not math.isfinite(move_threshold_mm) or move_threshold_mm < 0:
        raise ValueError("move_threshold_mm must be a non-negative finite number")
    threshold = float(move_threshold_mm)

    before_dict = _load_spec_dict(before_spec, "before_spec")
    after_dict = _load_spec_dict(after_spec, "after_spec")

    before_house = parse_house_spec(before_dict, units_override=units)
    after_house = parse_house_spec(after_dict, units_override=units)
    display_units = units_mod.normalise_units(units) if units is not None else after_house.units

    rooms_diff = _diff_rooms(before_house, after_house)
    walls_diff, render_wall_polys = _diff_walls(before_house, after_house)
    openings_diff, render_ops = _diff_openings(before_house, after_house)
    furniture_diff, fixed_violations, render_furn = _diff_furniture_and_governance(
        before_house,
        after_house,
        move_threshold_mm=threshold,
        display_units=display_units,
    )

    # Ergonomics audit (always pure-Python capable; lazy import avoids circular init)
    from room_by_room.ergonomics import audit_ergonomics

    before_ergo = audit_ergonomics(before_dict)
    after_ergo = audit_ergonomics(after_dict)
    livability_before = int(before_ergo["livability_score"])
    livability_after = int(after_ergo["livability_score"])
    livability_delta = livability_after - livability_before

    # Route comparison (uses Shapely/NetworkX when available; degrades cleanly if absent)
    before_routes = _evaluate_routes_safe(before_house)
    after_routes = _evaluate_routes_safe(after_house)
    route_deltas = _diff_routes(before_routes, after_routes)

    change_counts = {
        "rooms_added": len(rooms_diff["added"]),
        "rooms_removed": len(rooms_diff["removed"]),
        "rooms_resized": len(rooms_diff["resized"]),
        "rooms_retained": len(rooms_diff["retained"]),
        "walls_demolished": len(walls_diff["demolished"]),
        "walls_added": len(walls_diff["new_build"]),
        "walls_retained": len(walls_diff["retained"]),
        "openings_added": len(openings_diff["added"]),
        "openings_removed": len(openings_diff["removed"]),
        "openings_modified": len(openings_diff["modified"]),
        "openings_retained": len(openings_diff["retained"]),
        "furniture_added": len(furniture_diff["added"]),
        "furniture_removed": len(furniture_diff["removed"]),
        "furniture_moved": len(furniture_diff["moved"]),
        "furniture_retained": len(furniture_diff["retained"]),
    }

    metrics_delta = {
        "area_before_m2": round(before_house.total_area_m2, 2),
        "area_after_m2": round(after_house.total_area_m2, 2),
        "area_delta_m2": round(after_house.total_area_m2 - before_house.total_area_m2, 2),
        "cost_before": round(before_house.total_cost, 2),
        "cost_after": round(after_house.total_cost, 2),
        "cost_delta": round(after_house.total_cost - before_house.total_cost, 2),
        "currency": after_house.currency,
        "livability_before": livability_before,
        "livability_after": livability_after,
        "livability_delta": livability_delta,
        "route_deltas": route_deltas,
        "change_counts": change_counts,
    }

    has_changes = any(
        change_counts[k] > 0
        for k in (
            "rooms_added",
            "rooms_removed",
            "rooms_resized",
            "walls_demolished",
            "walls_added",
            "openings_added",
            "openings_removed",
            "openings_modified",
            "furniture_added",
            "furniture_removed",
            "furniture_moved",
        )
    ) or bool(fixed_violations)

    summary = _build_summary(
        before_house,
        after_house,
        change_counts,
        metrics_delta,
        fixed_violations,
        display_units,
    )

    render_geometry = _build_render_geometry(
        before_house,
        after_house,
        rooms_diff,
        render_wall_polys,
        render_ops,
        render_furn,
        fixed_violations,
    )

    return {
        "schema_version": 1,
        "house_name": after_house.house_name,
        "before": {
            "house_name": before_house.house_name,
            "option_name": before_house.option_name,
            "revision": before_house.revision,
            "units": before_house.units,
            "market": before_house.market,
            "currency": before_house.currency,
            "total_area_m2": before_house.total_area_m2,
            "total_cost": before_house.total_cost,
            "livability_score": livability_before,
            "livability_grade": before_ergo["grade"],
        },
        "after": {
            "house_name": after_house.house_name,
            "option_name": after_house.option_name,
            "revision": after_house.revision,
            "units": after_house.units,
            "market": after_house.market,
            "currency": after_house.currency,
            "total_area_m2": after_house.total_area_m2,
            "total_cost": after_house.total_cost,
            "livability_score": livability_after,
            "livability_grade": after_ergo["grade"],
        },
        "units": display_units,
        "move_threshold_mm": threshold,
        "has_changes": has_changes,
        "rooms": rooms_diff,
        "walls": walls_diff,
        "openings": openings_diff,
        "furniture": furniture_diff,
        "fixed_item_violations": fixed_violations,
        "respects_fixed_items": len(fixed_violations) == 0,
        "metrics_delta": metrics_delta,
        "summary": summary,
        "caveat": DIFF_CAVEAT,
        "_render_geometry": render_geometry,
    }


# ---------------------------------------------------------------------------
# Publication-grade 1280x900 Red/Green Architectural Alteration Plan SVG
# ---------------------------------------------------------------------------


def _pts_str(pts: Sequence[tuple[float, float]]) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


class _DiffProjector:
    """Projects world millimetres (+X East, +Y North) to SVG pixels (+X Right, +Y Down)."""

    def __init__(
        self,
        bounds_mm: Sequence[float],
        vx: float,
        vy: float,
        vw: float,
        vh: float,
        pad_x: float = 84.0,
        pad_y: float = 64.0,
    ) -> None:
        self.min_x, self.min_y, self.max_x, self.max_y = (
            float(bounds_mm[0]),
            float(bounds_mm[1]),
            float(bounds_mm[2]),
            float(bounds_mm[3]),
        )
        span_x = max(1000.0, self.max_x - self.min_x)
        span_y = max(1000.0, self.max_y - self.min_y)
        avail_w = max(200.0, vw - 2.0 * pad_x)
        avail_h = max(200.0, vh - 2.0 * pad_y)
        self.scale = min(avail_w / span_x, avail_h / span_y)
        draw_w = span_x * self.scale
        draw_h = span_y * self.scale
        self.origin_x = vx + (vw - draw_w) / 2.0
        self.origin_y = vy + (vh - draw_h) / 2.0

    def pt(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        sx = self.origin_x + (x_mm - self.min_x) * self.scale
        sy = self.origin_y + (self.max_y - y_mm) * self.scale
        return (sx, sy)

    def poly(self, pts_mm: Sequence[Sequence[float]]) -> list[tuple[float, float]]:
        return [self.pt(float(p[0]), float(p[1])) for p in pts_mm]


def _render_diff_opening(
    op: dict[str, Any],
    proj: _DiffProjector,
    *,
    stroke: str,
    fill: str,
    dash: str | None = None,
    fill_opacity: float = 0.72,
    css_class: str = "opening-retained",
) -> list[str]:
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    lines = [f'    <g class="{css_class}" data-id="{escape(op["id"])}" data-kind="{escape(op["kind"])}">']

    kind = op["kind"]
    door_type = op["door_type"]
    throat = op.get("throat_polygon_mm") or []
    j0 = op["jamb_start_mm"]
    j1 = op["jamb_end_mm"]
    in_n = op["inward_normal"]
    wt = float(op["wall_thickness_mm"])

    if kind == "window":
        if throat:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(throat))}" fill="{fill}" '
                f'fill-opacity="{fill_opacity:.2f}" stroke="{stroke}" stroke-width="1.5"{dash_attr}/>'
            )
        for frac in (0.36, 0.64):
            d = -wt * frac
            p0 = proj.pt(j0[0] + in_n[0] * d, j0[1] + in_n[1] * d)
            p1 = proj.pt(j1[0] + in_n[0] * d, j1[1] + in_n[1] * d)
            lines.append(
                f'      <line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                f'stroke="{stroke}" stroke-width="1.35"{dash_attr}/>'
            )
    elif kind == "archway" or door_type == "archway":
        if throat and dash:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(throat))}" fill="{fill}" '
                f'fill-opacity="{fill_opacity * 0.6:.2f}" stroke="{stroke}" stroke-width="1.4"{dash_attr}/>'
            )
        p0 = proj.pt(j0[0], j0[1])
        p1 = proj.pt(j1[0], j1[1])
        lines.append(
            f'      <line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
            f'stroke="{stroke}" stroke-width="1.6" stroke-dasharray="{dash or "5 4"}"/>'
        )
    elif door_type == "sliding":
        if throat:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(throat))}" fill="{fill}" '
                f'fill-opacity="{fill_opacity * 0.45:.2f}" stroke="{stroke}" stroke-width="1.1"{dash_attr}/>'
            )
        for frac in (0.38, 0.62):
            d = -wt * frac
            p0 = proj.pt(j0[0] + in_n[0] * d, j0[1] + in_n[1] * d)
            p1 = proj.pt(j1[0] + in_n[0] * d, j1[1] + in_n[1] * d)
            lines.append(
                f'      <line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                f'stroke="{stroke}" stroke-width="1.2"{dash_attr}/>'
            )
        for fp in op.get("fixed_panel_polygons_mm") or []:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(fp))}" fill="{fill}" '
                f'fill-opacity="{fill_opacity:.2f}" stroke="{stroke}" stroke-width="1.4"{dash_attr}/>'
            )
        for lp in op.get("leaf_polygons_mm") or []:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(lp))}" fill="{stroke}" '
                f'fill-opacity="0.28" stroke="{stroke}" stroke-width="1.5"{dash_attr}/>'
            )
    else:
        for zone in op.get("swing_zone_polygons_mm") or []:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(zone))}" fill="{stroke}" '
                f'fill-opacity="0.07" stroke="none"/>'
            )
        for arc in op.get("swing_arcs_mm") or []:
            lines.append(
                f'      <polyline points="{_pts_str(proj.poly(arc))}" fill="none" '
                f'stroke="{stroke}" stroke-width="1.35" stroke-dasharray="{dash or "4 3"}"/>'
            )
        for leaf in op.get("leaf_polygons_mm") or []:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(leaf))}" fill="{fill}" '
                f'fill-opacity="{fill_opacity:.2f}" stroke="{stroke}" stroke-width="1.6"{dash_attr}/>'
            )

    lines.append("    </g>")
    return lines


def _render_diff_furniture_shape(
    item: dict[str, Any],
    proj: _DiffProjector,
    *,
    stroke: str,
    fill: str,
    fill_opacity: float,
    stroke_width: float,
    dash: str | None = None,
    show_label: bool = True,
    label_colour: str = INK,
    css_class: str = "furn-retained",
) -> list[str]:
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    cx_mm, cy_mm = float(item["centre_mm"][0]), float(item["centre_mm"][1])
    w_mm, d_mm = float(item["size_mm"][0]), float(item["size_mm"][1])
    cx_px, cy_px = proj.pt(cx_mm, cy_mm)
    asset = item["asset"]
    fp_px = proj.poly(item["footprint_mm"])

    lines = [f'    <g class="{css_class}" data-id="{escape(item["id"])}">']
    if asset in {"side_table", "pendant"}:
        r_px = max(6.0, (min(w_mm, d_mm) / 2.0) * proj.scale)
        lines.append(
            f'      <circle cx="{cx_px:.1f}" cy="{cy_px:.1f}" r="{r_px:.1f}" '
            f'fill="{fill}" fill-opacity="{fill_opacity:.2f}" stroke="{stroke}" '
            f'stroke-width="{stroke_width:.2f}"{dash_attr}/>'
        )
    else:
        lines.append(
            f'      <polygon points="{_pts_str(fp_px)}" fill="{fill}" fill-opacity="{fill_opacity:.2f}" '
            f'stroke="{stroke}" stroke-width="{stroke_width:.2f}" stroke-linejoin="round"{dash_attr}/>'
        )
        # Subtle functional-front tick for solid (non-ghost) items
        if not dash and asset not in {"dining_table", "side_table", "pendant", "roller_blind"}:
            yaw = float(item["yaw_deg"])
            hd = d_mm / 2.0
            m_len = max(35.0, min(90.0, min(w_mm, d_mm) * 0.14))
            tip = proj.pt(*geom.local_to_world((cx_mm, cy_mm), yaw, 0.0, hd - 16.0))
            left = proj.pt(*geom.local_to_world((cx_mm, cy_mm), yaw, -m_len * 0.55, hd - 16.0 - m_len))
            right = proj.pt(*geom.local_to_world((cx_mm, cy_mm), yaw, m_len * 0.55, hd - 16.0 - m_len))
            lines.append(
                f'      <polygon points="{_pts_str([tip, left, right])}" fill="{stroke}" fill-opacity="0.72"/>'
            )

    if show_label and asset not in {"roller_blind", "pendant"}:
        span_px = max(w_mm, d_mm) * proj.scale
        min_px = min(w_mm, d_mm) * proj.scale
        if min_px >= 24.0 and span_px >= 50.0:
            max_chars = max(12, int(span_px / 5.8))
            short = _truncate(item["name"], max_chars)
            lines.append(
                f'      <text x="{cx_px:.1f}" y="{cy_px + 3.0:.1f}" text-anchor="middle" '
                f'font-size="8.8" font-weight="600" fill="{label_colour}" '
                f'font-family="system-ui, -apple-system, sans-serif">{escape(short)}</text>'
            )
    lines.append("    </g>")
    return lines


def _boxes_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    pad: float = 3.0,
) -> bool:
    return not (
        a[2] + pad < b[0]
        or b[2] + pad < a[0]
        or a[3] + pad < b[1]
        or b[3] + pad < a[1]
    )


def _render_motion_vectors(
    moved_items: list[dict[str, Any]],
    proj: _DiffProjector,
    vx: float,
    vy: float,
    vw: float,
    vh: float,
) -> list[str]:
    if not moved_items:
        return []
    lines = ['  <g class="motion-vectors">']
    placed_labels: list[tuple[float, float, float, float]] = []
    seen_identical_vectors: set[tuple[int, int, int, int]] = set()

    # Largest moves placed first so key relocations (e.g. sideboard) claim prime label spots
    ordered = sorted(moved_items, key=lambda m: float(m["distance_mm"]), reverse=True)
    for m in ordered:
        b_c = m["before"]["centre_mm"]
        a_c = m["after"]["centre_mm"]
        dist_mm = float(m["distance_mm"])
        yaw_delta = float(m["yaw_delta_deg"])
        p0 = proj.pt(float(b_c[0]), float(b_c[1]))
        p1 = proj.pt(float(a_c[0]), float(a_c[1]))
        dx_px = p1[0] - p0[0]
        dy_px = p1[1] - p0[1]
        seg_px = math.hypot(dx_px, dy_px)

        vec_key = (round(p0[0]), round(p0[1]), round(p1[0]), round(p1[1]))
        is_dup_vec = vec_key in seen_identical_vectors
        seen_identical_vectors.add(vec_key)

        if seg_px >= 6.0:
            ux = dx_px / seg_px
            uy = dy_px / seg_px
            trim_start = min(5.0, seg_px * 0.15)
            trim_end = min(7.0, seg_px * 0.22)
            sx = p0[0] + ux * trim_start
            sy = p0[1] + uy * trim_start
            ex = p1[0] - ux * trim_end
            ey = p1[1] - uy * trim_end

            lines.append(
                f'    <g class="motion-vector" data-id="{escape(m["id"])}" data-distance-mm="{dist_mm:.1f}">'
            )
            lines.append(
                f'      <circle cx="{p0[0]:.1f}" cy="{p0[1]:.1f}" r="3.8" '
                f'fill="{PAPER}" stroke="{MOTION_BRASS}" stroke-width="1.9"/>'
            )
            lines.append(
                f'      <line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
                f'stroke="{MOTION_BRASS}" stroke-width="2.4" stroke-linecap="round" '
                f'marker-end="url(#motion-arrow)"/>'
            )

            # Label pill with exact distance moved
            if not is_dup_vec:
                label_text = m["distance_formatted"]
                pill_w = max(56.0, len(label_text) * 6.2 + 14.0)
                pill_h = 18.0
                mx = (p0[0] + p1[0]) / 2.0
                my = (p0[1] + p1[1]) / 2.0
                # Perpendicular normal for label offset so it sits beside the shaft
                px_n, py_n = -uy, ux

                chosen: tuple[float, float] | None = None
                for offset in (-15.0, 15.0, -30.0, 30.0, -45.0, 45.0):
                    cx_l = max(vx + pill_w / 2 + 8.0, min(vx + vw - pill_w / 2 - 8.0, mx + px_n * offset))
                    cy_l = max(vy + pill_h / 2 + 8.0, min(vy + vh - pill_h / 2 - 8.0, my + py_n * offset))
                    cand_box = (cx_l - pill_w / 2, cy_l - pill_h / 2, cx_l + pill_w / 2, cy_l + pill_h / 2)
                    if not any(_boxes_overlap(cand_box, prev) for prev in placed_labels):
                        chosen = (cx_l, cy_l)
                        placed_labels.append(cand_box)
                        break

                if chosen is not None:
                    lx, ly = chosen
                    lines.append(
                        f'      <rect x="{lx - pill_w / 2:.1f}" y="{ly - pill_h / 2:.1f}" '
                        f'width="{pill_w:.1f}" height="{pill_h:.1f}" rx="9" '
                        f'fill="{PAPER_CARD}" stroke="{MOTION_BRASS}" stroke-width="1.4"/>'
                    )
                    lines.append(
                        f'      <text x="{lx:.1f}" y="{ly + 3.2:.1f}" text-anchor="middle" '
                        f'font-size="9.0" font-weight="700" fill="{FOREST}" '
                        f'font-family="system-ui, -apple-system, sans-serif">{escape(label_text)}</text>'
                    )
            lines.append("    </g>")
        elif abs(yaw_delta) > FIXED_ROT_TOL_DEG or m.get("size_changed"):
            # Rotated or resized in place: show compact brass badge
            tag = f"{yaw_delta:+.0f} deg" if abs(yaw_delta) > FIXED_ROT_TOL_DEG else "Resized"
            pill_w = max(48.0, len(tag) * 6.2 + 12.0)
            pill_h = 17.0
            lx, ly = p1[0], p1[1] - 18.0
            lines.append(
                f'    <g class="motion-vector" data-id="{escape(m["id"])}" data-distance-mm="{dist_mm:.1f}">'
            )
            lines.append(
                f'      <rect x="{lx - pill_w / 2:.1f}" y="{ly - pill_h / 2:.1f}" '
                f'width="{pill_w:.1f}" height="{pill_h:.1f}" rx="8.5" '
                f'fill="{PAPER_CARD}" stroke="{MOTION_BRASS}" stroke-width="1.4"/>'
            )
            lines.append(
                f'      <text x="{lx:.1f}" y="{ly + 3.1:.1f}" text-anchor="middle" '
                f'font-size="8.6" font-weight="700" fill="{FOREST}" '
                f'font-family="system-ui, -apple-system, sans-serif">{escape(tag)}</text>'
            )
            lines.append("    </g>")

    lines.append("  </g>")
    return lines


def _render_north_arrow(cx: float, cy: float, north_deg: float) -> list[str]:
    return [
        f'  <g class="north-arrow" transform="translate({cx:.1f} {cy:.1f}) rotate({north_deg:.1f})">',
        f'    <circle cx="0" cy="0" r="19" fill="{PAPER_CARD}" stroke="{FOREST}" stroke-width="1.15"/>',
        f'    <polygon points="0,-13 5,5 0,2 -5,5" fill="{FOREST}"/>',
        f'    <polygon points="0,13 3.5,3.5 0,2 -3.5,3.5" fill="{RETAINED_GREY}"/>',
        f'    <text x="0" y="-22" text-anchor="middle" font-size="9.5" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">N</text>',
        "  </g>",
    ]


def _render_scale_bar(x: float, y: float, scale_px_per_mm: float, units: str) -> list[str]:
    if units == "imperial":
        step_mm = 5.0 * units_mod.MM_PER_FOOT
        labels = ("0", "5 ft", "10 ft")
    else:
        step_mm = 1000.0
        labels = ("0", "1 m", "2 m")
    seg_px = step_mm * scale_px_per_mm
    if seg_px * 2 > 190.0:
        if units == "imperial":
            step_mm = 2.0 * units_mod.MM_PER_FOOT
            labels = ("0", "2 ft", "4 ft")
        else:
            step_mm = 500.0
            labels = ("0", "0.5 m", "1 m")
        seg_px = step_mm * scale_px_per_mm
    h = 5.5
    return [
        f'  <g class="scale-bar" transform="translate({x:.1f} {y:.1f})">',
        f'    <rect x="0" y="0" width="{seg_px:.1f}" height="{h:.1f}" fill="{FOREST}" stroke="{FOREST}" stroke-width="0.9"/>',
        f'    <rect x="{seg_px:.1f}" y="0" width="{seg_px:.1f}" height="{h:.1f}" fill="{PAPER_CARD}" stroke="{FOREST}" stroke-width="0.9"/>',
        f'    <text x="0" y="-5" text-anchor="start" font-size="8.8" fill="{INK}" font-family="system-ui, -apple-system, sans-serif">{labels[0]}</text>',
        f'    <text x="{seg_px:.1f}" y="-5" text-anchor="middle" font-size="8.8" fill="{INK}" font-family="system-ui, -apple-system, sans-serif">{labels[1]}</text>',
        f'    <text x="{seg_px * 2:.1f}" y="-5" text-anchor="end" font-size="8.8" fill="{INK}" font-family="system-ui, -apple-system, sans-serif">{labels[2]}</text>',
        "  </g>",
    ]


def _render_kpi_pill(
    x: float,
    y: float,
    w: float,
    h: float,
    label: str,
    value: str,
    sub: str,
    accent: str,
    *,
    solid_fill: bool = False,
) -> list[str]:
    bg = accent if solid_fill else PAPER_CARD
    stroke = accent if solid_fill else SAGE_BORDER
    lbl_col = PAPER_CARD if solid_fill else MUTED_INK
    val_col = PAPER_CARD if solid_fill else accent
    sub_col = "#f3eae8" if solid_fill else MUTED_INK
    lines = [
        f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="6" '
        f'fill="{bg}" stroke="{stroke}" stroke-width="1.15"/>',
    ]
    if not solid_fill:
        lines.append(
            f'    <rect x="{x:.1f}" y="{y:.1f}" width="4.5" height="{h:.1f}" rx="2.2" fill="{accent}"/>'
        )
    tx = x + (12.0 if solid_fill else 13.0)
    lines.append(
        f'    <text x="{tx:.1f}" y="{y + 14.5:.1f}" font-size="7.8" font-weight="700" '
        f'letter-spacing="0.6" fill="{lbl_col}" font-family="system-ui, -apple-system, sans-serif">{escape(label)}</text>'
    )
    lines.append(
        f'    <text x="{tx:.1f}" y="{y + 31.5:.1f}" font-size="12.2" font-weight="700" '
        f'fill="{val_col}" font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(value, 20))}</text>'
    )
    lines.append(
        f'    <text x="{tx:.1f}" y="{y + 44.0:.1f}" font-size="8.0" '
        f'fill="{sub_col}" font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(sub, 24))}</text>'
    )
    return lines


def render_diff_svg(
    diff_report: dict[str, Any],
    before_spec: dict[str, Any] | str | Path | None = None,
    after_spec: dict[str, Any] | str | Path | None = None,
) -> str:
    """Render a publication-grade 1280x900 Red/Green Architectural Alteration Plan SVG.

    Accepts either `diff_report` alone (using embedded `_render_geometry`) or
    optional `before_spec` and `after_spec` inputs to regenerate geometry if
    `_render_geometry` was stripped prior to rendering.
    """
    if not isinstance(diff_report, dict) or "metrics_delta" not in diff_report:
        raise ValueError("diff_report must be a dictionary returned by diff_house_specs()")

    geom_data = diff_report.get("_render_geometry")
    if geom_data is None:
        if before_spec is not None and after_spec is not None:
            recomputed = diff_house_specs(
                before_spec,
                after_spec,
                units=diff_report.get("units"),
                move_threshold_mm=float(diff_report.get("move_threshold_mm", 5.0)),
            )
            geom_data = recomputed["_render_geometry"]
        else:
            raise ValueError(
                "diff_report does not include '_render_geometry'; pass before_spec and after_spec "
                "or pass the full dictionary returned by diff_house_specs()."
            )

    width = 1280
    height = 900
    vx, vy, vw, vh = 32.0, 98.0, 1216.0, 612.0
    proj = _DiffProjector(geom_data["bounds_mm"], vx, vy, vw, vh)

    units_sys = str(diff_report.get("units") or "metric")
    house_name = str(diff_report.get("house_name") or "Untitled Property")
    before_meta = diff_report.get("before") or {}
    after_meta = diff_report.get("after") or {}
    metrics = diff_report["metrics_delta"]
    counts = metrics.get("change_counts") or {}
    route_deltas = metrics.get("route_deltas") or {}
    respects_fixed = bool(diff_report.get("respects_fixed_items", True))
    fixed_violations = list(diff_report.get("fixed_item_violations") or [])
    caveat = str(diff_report.get("caveat") or DIFF_CAVEAT)

    unit_badge = "METRIC (mm)" if units_sys == "metric" else "IMPERIAL (ft-in)"
    b_opt = str(before_meta.get("option_name") or "Before")
    b_rev = str(before_meta.get("revision") or "R1")
    a_opt = str(after_meta.get("option_name") or "After")
    a_rev = str(after_meta.get("revision") or "R2")
    subtitle = f"{b_opt} [{b_rev}] to {a_opt} [{a_rev}] | {unit_badge}"

    # Prepare header KPI delta pills
    numeric_route_deltas = [
        (r["delta_mm"], r) for r in route_deltas.values() if r.get("delta_mm") is not None
    ]
    if numeric_route_deltas:
        # Highlight the most significant route change (preferring largest magnitude)
        headline_d, headline_r = max(numeric_route_deltas, key=lambda item: (abs(item[0]), item[0]))
        route_val = f"{_format_signed_length(headline_d, units_sys)} route"
        route_col = NEW_GREEN if headline_d > 0 else (DEMOLISHED_RED if headline_d < 0 else RETAINED_GREY)
        b_st = str(headline_r.get("before_status") or "").upper()
        a_st = str(headline_r.get("after_status") or "").upper()
        route_sub = f"{b_st} to {a_st}" if b_st and a_st else "Continuous route delta"
    else:
        route_val = "No routes"
        route_col = RETAINED_GREY
        route_sub = "No route delta evaluated"

    liv_before = int(metrics.get("livability_before", 0))
    liv_after = int(metrics.get("livability_after", 0))
    liv_delta = int(metrics.get("livability_delta", 0))
    liv_sign = "+" if liv_delta > 0 else ""
    liv_val = f"{liv_sign}{liv_delta} livability"
    liv_col = NEW_GREEN if liv_delta > 0 else (DEMOLISHED_RED if liv_delta < 0 else RETAINED_GREY)
    liv_sub = f"Score {liv_before} to {liv_after} / 100"

    currency = str(metrics.get("currency") or "GBP")
    cost_delta = float(metrics.get("cost_delta", 0.0))
    cost_before = float(metrics.get("cost_before", 0.0))
    cost_after = float(metrics.get("cost_after", 0.0))
    cost_val = _format_signed_currency(cost_delta, currency)
    cost_col = NEW_GREEN if cost_delta < 0 else (MOTION_BRASS if cost_delta > 0 else RETAINED_GREY)
    cost_sub = f"{units_mod.format_currency(cost_before, currency)} to {units_mod.format_currency(cost_after, currency)}"

    area_delta = float(metrics.get("area_delta_m2", 0.0))
    area_after = float(metrics.get("area_after_m2", 0.0))
    if not respects_fixed:
        gov_label = "FIXED GOVERNANCE"
        gov_val = f"{len(fixed_violations)} VIOLATION(S)"
        gov_sub = "Fixed item altered"
        gov_col = DEMOLISHED_RED
        gov_solid = True
    elif abs(area_delta) >= 0.01:
        gov_label = "AREA & GOVERNANCE"
        gov_val = _format_signed_area(area_delta, units_sys)
        gov_sub = "Fixed items respected"
        gov_col = NEW_GREEN if area_delta > 0 else MOTION_BRASS
        gov_solid = False
    else:
        gov_label = "FIXED GOVERNANCE"
        gov_val = "FIXED ITEMS OK"
        gov_sub = f"Floor {units_mod.format_area(area_after, units_sys)}"
        gov_col = NEW_GREEN
        gov_solid = False

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-labelledby="diff-title">',
        f'  <title id="diff-title">{escape(house_name)} Before vs After Revision Diff</title>',
        "  <defs>",
        '    <pattern id="retained-wall-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">',
        f'      <rect width="8" height="8" fill="{RETAINED_FILL}"/>',
        f'      <line x1="0" y1="0" x2="0" y2="8" stroke="{RETAINED_GREY}" stroke-width="1.1" stroke-opacity="0.65"/>',
        "    </pattern>",
        '    <pattern id="demolished-wall-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">',
        f'      <rect width="8" height="8" fill="{DEMOLISHED_FILL}"/>',
        f'      <line x1="0" y1="0" x2="0" y2="8" stroke="{DEMOLISHED_RED}" stroke-width="1.15" stroke-opacity="0.45"/>',
        "    </pattern>",
        '    <pattern id="new-wall-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">',
        f'      <rect width="8" height="8" fill="{NEW_FILL}"/>',
        f'      <line x1="0" y1="0" x2="0" y2="8" stroke="{NEW_GREEN}" stroke-width="1.2" stroke-opacity="0.55"/>',
        "    </pattern>",
        '    <marker id="motion-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        f'      <path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="{MOTION_BRASS}"/>',
        "    </marker>",
        "  </defs>",
        # Warm architectural paper canvas and crisp frame
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{PAPER}"/>',
        f'  <rect x="14" y="14" width="{width - 28}" height="{height - 28}" rx="8" fill="none" stroke="{FOREST}" stroke-width="1.5"/>',
        # Header title block
        '  <g class="title-block">',
        f'    <text x="34" y="37" font-size="9.2" font-weight="700" letter-spacing="1.3" '
        f'fill="{MOTION_BRASS}" font-family="system-ui, -apple-system, sans-serif">BEFORE VS AFTER REVISION DIFF</text>',
        f'    <text x="34" y="61" font-size="22.5" font-weight="700" fill="{FOREST}" '
        f'font-family="Georgia, serif">{escape(_truncate(house_name, 36))}</text>',
        f'    <text x="34" y="79" font-size="9.6" fill="{MUTED_INK}" '
        f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(subtitle, 96))}</text>',
    ]

    # 4 KPI delta pills on top right
    lines.extend(_render_kpi_pill(642.0, 27.0, 144.0, 52.0, "ROUTE DELTA", route_val, route_sub, route_col))
    lines.extend(_render_kpi_pill(796.0, 27.0, 144.0, 52.0, "LIVABILITY", liv_val, liv_sub, liv_col))
    lines.extend(_render_kpi_pill(950.0, 27.0, 144.0, 52.0, "COST DELTA", cost_val, cost_sub, cost_col))
    lines.extend(
        _render_kpi_pill(1104.0, 27.0, 144.0, 52.0, gov_label, gov_val, gov_sub, gov_col, solid_fill=gov_solid)
    )
    lines.append(f'    <line x1="32" y1="88" x2="{width - 32}" y2="88" stroke="{FOREST}" stroke-width="1.15"/>')
    lines.append("  </g>")

    # Main drawing canvas viewport
    lines.append(
        f'  <rect x="{vx:.1f}" y="{vy:.1f}" width="{vw:.1f}" height="{vh:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE_BORDER}" stroke-width="1.05"/>'
    )

    # 1. Room floors
    lines.append('  <g class="rooms">')
    for room in geom_data.get("rooms") or []:
        poly_px = proj.poly(room["polygon_mm"])
        st = room["status"]
        if st == "removed":
            lines.append(
                f'    <polygon points="{_pts_str(poly_px)}" fill="{ROOM_TINT_REMOVED}" '
                f'stroke="{DEMOLISHED_RED}" stroke-width="1.3" stroke-dasharray="8 5" data-room="{escape(room["id"])}"/>'
            )
        elif st == "added":
            lines.append(
                f'    <polygon points="{_pts_str(poly_px)}" fill="{ROOM_TINT_ADDED}" '
                f'stroke="{NEW_GREEN}" stroke-width="1.3" data-room="{escape(room["id"])}"/>'
            )
        else:
            lines.append(
                f'    <polygon points="{_pts_str(poly_px)}" fill="{ROOM_TINT_RETAINED}" '
                f'stroke="{SAGE_BORDER}" stroke-width="0.9" data-room="{escape(room["id"])}"/>'
            )
    lines.append("  </g>")

    # 2. Retained furniture (muted grey)
    furn_data = geom_data.get("furniture") or {}
    lines.append('  <g class="furniture-retained">')
    for item in furn_data.get("retained") or []:
        lines.extend(
            _render_diff_furniture_shape(
                item,
                proj,
                stroke=RETAINED_GREY,
                fill=RETAINED_FURN_FILL,
                fill_opacity=0.88,
                stroke_width=1.3,
                label_colour=MUTED_INK,
                css_class="furn-retained",
            )
        )
    lines.append("  </g>")

    # 3. Walls: retained (muted grey), demolished (red dashed), new_build (pine green)
    walls_data = geom_data.get("walls") or {}
    lines.append('  <g class="walls-retained">')
    for poly in walls_data.get("retained") or []:
        lines.append(
            f'    <polygon points="{_pts_str(proj.poly(poly))}" fill="url(#retained-wall-hatch)" '
            f'stroke="{RETAINED_GREY}" stroke-width="1.7" stroke-linejoin="miter"/>'
        )
    lines.append("  </g>")

    lines.append('  <g class="walls-demolished">')
    for poly in walls_data.get("demolished") or []:
        lines.append(
            f'    <polygon points="{_pts_str(proj.poly(poly))}" fill="url(#demolished-wall-hatch)" '
            f'stroke="{DEMOLISHED_RED}" stroke-width="2.1" stroke-dasharray="8 5" stroke-linejoin="miter"/>'
        )
    lines.append("  </g>")

    lines.append('  <g class="walls-new-build">')
    for poly in walls_data.get("new_build") or []:
        lines.append(
            f'    <polygon points="{_pts_str(proj.poly(poly))}" fill="url(#new-wall-hatch)" '
            f'stroke="{NEW_GREEN}" stroke-width="2.1" stroke-linejoin="miter"/>'
        )
    lines.append("  </g>")

    # 4. Openings: retained (grey), removed / modified-before (red dashed), added / modified-after (pine green)
    ops_data = geom_data.get("openings") or {}
    lines.append('  <g class="openings-retained">')
    for op in ops_data.get("retained") or []:
        lines.extend(
            _render_diff_opening(
                op,
                proj,
                stroke=RETAINED_GREY,
                fill=RETAINED_FILL,
                fill_opacity=0.65,
                css_class="opening-retained",
            )
        )
    lines.append("  </g>")

    lines.append('  <g class="openings-removed">')
    for op in ops_data.get("removed") or []:
        lines.extend(
            _render_diff_opening(
                op,
                proj,
                stroke=DEMOLISHED_RED,
                fill=DEMOLISHED_FILL,
                dash="8 5",
                fill_opacity=0.55,
                css_class="opening-removed",
            )
        )
    for op in ops_data.get("modified_before") or []:
        lines.extend(
            _render_diff_opening(
                op,
                proj,
                stroke=DEMOLISHED_RED,
                fill=DEMOLISHED_FILL,
                dash="8 5",
                fill_opacity=0.35,
                css_class="opening-modified-before",
            )
        )
    lines.append("  </g>")

    lines.append('  <g class="openings-added">')
    for op in ops_data.get("added") or []:
        lines.extend(
            _render_diff_opening(
                op,
                proj,
                stroke=NEW_GREEN,
                fill=NEW_FILL,
                fill_opacity=0.82,
                css_class="opening-added",
            )
        )
    for op in ops_data.get("modified_after") or []:
        lines.extend(
            _render_diff_opening(
                op,
                proj,
                stroke=NEW_GREEN,
                fill=NEW_FILL,
                fill_opacity=0.82,
                css_class="opening-modified-after",
            )
        )
    lines.append("  </g>")

    # 5. Removed furniture (red dashed ghost)
    lines.append('  <g class="furniture-removed">')
    for item in furn_data.get("removed") or []:
        lines.extend(
            _render_diff_furniture_shape(
                item,
                proj,
                stroke=DEMOLISHED_RED,
                fill=DEMOLISHED_FILL,
                fill_opacity=0.55,
                stroke_width=1.8,
                dash="8 5",
                label_colour=DEMOLISHED_RED,
                css_class="furn-removed",
            )
        )
    lines.append("  </g>")

    # 6. Relocated furniture: ghosted before footprint (red dashed) + solid after footprint (pine green)
    moved_items = furn_data.get("moved") or []
    lines.append('  <g class="furniture-moved-before">')
    for m in moved_items:
        lines.extend(
            _render_diff_furniture_shape(
                m["before"],
                proj,
                stroke=DEMOLISHED_RED,
                fill=DEMOLISHED_FILL,
                fill_opacity=0.45,
                stroke_width=1.65,
                dash="8 5",
                show_label=False,
                css_class="furn-moved-before",
            )
        )
    lines.append("  </g>")

    lines.append('  <g class="furniture-added">')
    for item in furn_data.get("added") or []:
        lines.extend(
            _render_diff_furniture_shape(
                item,
                proj,
                stroke=NEW_GREEN,
                fill=NEW_FILL,
                fill_opacity=0.88,
                stroke_width=1.85,
                label_colour=FOREST,
                css_class="furn-added",
            )
        )
    lines.append("  </g>")

    lines.append('  <g class="furniture-moved-after">')
    for m in moved_items:
        after_stroke = DEMOLISHED_RED if m.get("fixed_violated") else NEW_GREEN
        after_fill = DEMOLISHED_FILL if m.get("fixed_violated") else NEW_FILL
        lines.extend(
            _render_diff_furniture_shape(
                m["after"],
                proj,
                stroke=after_stroke,
                fill=after_fill,
                fill_opacity=0.88,
                stroke_width=1.85,
                label_colour=FOREST,
                css_class="furn-moved-after",
            )
        )
    lines.append("  </g>")

    # 7. Brass motion vector arrows connecting before -> after centres
    lines.extend(_render_motion_vectors(moved_items, proj, vx, vy, vw, vh))

    # 8. Fixed-item violation warning markers on canvas
    viol_markers = geom_data.get("fixed_violations") or []
    if viol_markers:
        lines.append('  <g class="fixed-violations">')
        for v in viol_markers:
            vc = v.get("centre_mm")
            if not vc:
                continue
            px, py = proj.pt(float(vc[0]), float(vc[1]))
            tag = f"FIXED VIOLATION: {_truncate(v['name'], 18)}"
            bw = max(124.0, len(tag) * 5.6 + 16.0)
            bx = max(vx + 10.0, min(vx + vw - bw - 10.0, px - bw / 2.0))
            by = max(vy + 10.0, py - 34.0)
            lines.append(
                f'    <circle cx="{px:.1f}" cy="{py:.1f}" r="11" fill="{DEMOLISHED_RED}" '
                f'fill-opacity="0.18" stroke="{DEMOLISHED_RED}" stroke-width="2.0"/>'
            )
            lines.append(
                f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="20" rx="4" '
                f'fill="{DEMOLISHED_RED}"/>'
            )
            lines.append(
                f'    <text x="{bx + bw / 2.0:.1f}" y="{by + 13.5:.1f}" text-anchor="middle" '
                f'font-size="8.6" font-weight="700" fill="{PAPER_CARD}" '
                f'font-family="system-ui, -apple-system, sans-serif">{escape(tag)}</text>'
            )
        lines.append("  </g>")

    # 9. Room labels (choose least-cluttered interior position per room)
    active_footprints = [
        _lists_to_poly(item["footprint_mm"])
        for item in (furn_data.get("retained") or []) + (furn_data.get("added") or [])
        if item.get("asset") not in {"pendant", "roller_blind", "rug"}
    ] + [
        _lists_to_poly(m["after"]["footprint_mm"])
        for m in moved_items
        if m["after"].get("asset") not in {"pendant", "roller_blind", "rug"}
    ]
    lines.append('  <g class="room-labels">')
    for room in geom_data.get("rooms") or []:
        rx0, ry0, rx1, ry1 = [float(v) for v in room["bounds_mm"]]
        rw, rd = rx1 - rx0, ry1 - ry0
        room_poly = _lists_to_poly(room["polygon_mm"])
        candidates = [
            (rx0 + rw * 0.50, ry0 + rd * 0.16),
            (rx0 + rw * 0.50, ry0 + rd * 0.80),
            (rx0 + rw * 0.24, ry0 + rd * 0.62),
            (rx0 + rw * 0.76, ry0 + rd * 0.62),
            (rx0 + rw * 0.76, ry0 + rd * 0.25),
            (rx0 + rw * 0.24, ry0 + rd * 0.25),
            (float(room["centroid_mm"][0]), float(room["centroid_mm"][1])),
        ]

        def _score_label_pt(pt: tuple[float, float]) -> float:
            if not geom.point_in_polygon(pt, room_poly):
                return -1e9
            if not active_footprints:
                return 1e6
            min_clear = 1e9
            for fp in active_footprints:
                if geom.point_in_polygon(pt, fp):
                    return -500.0
                fx0, fy0, fx1, fy1 = geom.polygon_bounds(fp)
                dx = max(fx0 - pt[0], 0.0, pt[0] - fx1)
                dy = max(fy0 - pt[1], 0.0, pt[1] - fy1)
                min_clear = min(min_clear, math.hypot(dx, dy))
            return min_clear

        lx_mm, ly_mm = max(candidates, key=_score_label_pt)
        lx, ly = proj.pt(lx_mm, ly_mm)
        st = room["status"]
        area_txt = units_mod.format_area(float(room["area_m2"]), units_sys)
        if st == "removed":
            sub_txt = f"REMOVED ({area_txt})"
            border_c = DEMOLISHED_RED
            title_c = DEMOLISHED_RED
        elif st == "added":
            sub_txt = f"NEW ROOM ({area_txt})"
            border_c = NEW_GREEN
            title_c = NEW_GREEN
        elif st == "resized":
            sub_txt = f"{area_txt} ({_format_signed_area(float(room['area_delta_m2']), units_sys)})"
            border_c = MOTION_BRASS
            title_c = FOREST
        else:
            sub_txt = area_txt
            border_c = SAGE_BORDER
            title_c = FOREST

        badge_w = max(116.0, max(len(room["name"]) * 6.8, len(sub_txt) * 5.6) + 22.0)
        lines.append(
            f'    <rect x="{lx - badge_w / 2:.1f}" y="{ly - 13:.1f}" width="{badge_w:.1f}" height="29" rx="4" '
            f'fill="{PAPER_CARD}" fill-opacity="0.90" stroke="{border_c}" stroke-width="0.95"/>'
        )
        lines.append(
            f'    <text x="{lx:.1f}" y="{ly - 1.5:.1f}" text-anchor="middle" font-size="10.2" font-weight="700" '
            f'fill="{title_c}" font-family="Georgia, serif">{escape(_truncate(room["name"], 24))}</text>'
        )
        lines.append(
            f'    <text x="{lx:.1f}" y="{ly + 10.5:.1f}" text-anchor="middle" font-size="8.2" '
            f'fill="{MUTED_INK}" font-family="system-ui, -apple-system, sans-serif">{escape(sub_txt)}</text>'
        )
    lines.append("  </g>")

    # 10. North arrow and scale bar inside drawing viewport
    lines.extend(_render_north_arrow(vx + vw - 38.0, vy + 46.0, float(geom_data.get("north_deg", 0.0))))
    lines.extend(_render_scale_bar(vx + 20.0, vy + vh - 20.0, proj.scale, units_sys))

    # 11. On-sheet DRAWING KEY and Revision Summary panel
    fx, fy, fw, fh = 32.0, 720.0, 1216.0, 118.0
    split_x = fx + fw * 0.56
    lines.append('  <g class="drawing-key">')
    lines.append(
        f'    <rect x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" height="{fh:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE_BORDER}" stroke-width="1.05"/>'
    )
    lines.append(
        f'    <line x1="{split_x:.1f}" y1="{fy + 10:.1f}" x2="{split_x:.1f}" y2="{fy + fh - 10:.1f}" '
        f'stroke="{SAGE_BORDER}" stroke-width="0.9"/>'
    )
    lines.append(
        f'    <text x="{fx + 16:.1f}" y="{fy + 22:.1f}" font-size="10.2" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.9" font-family="system-ui, -apple-system, sans-serif">DRAWING KEY</text>'
    )

    col_w = (split_x - fx - 32.0) / 2.0
    r1_y = fy + 48.0
    r2_y = fy + 86.0

    def key_swatch(col: int, ry: float, shape_svg: str, title: str, detail: str) -> None:
        sx = fx + 16.0 + col * col_w
        lines.append(f'    <g transform="translate({sx:.1f} {ry:.1f})">')
        lines.append(f"      {shape_svg}")
        lines.append(
            f'      <text x="48" y="-1" font-size="9.6" font-weight="700" fill="{INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(title)}</text>'
        )
        lines.append(
            f'      <text x="48" y="12" font-size="8.4" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(detail)}</text>'
        )
        lines.append("    </g>")

    key_swatch(
        0,
        r1_y,
        f'<rect x="0" y="-9" width="36" height="18" fill="url(#retained-wall-hatch)" stroke="{RETAINED_GREY}" stroke-width="1.6"/>',
        "Retained",
        "Unchanged walls, openings & furniture",
    )
    key_swatch(
        1,
        r1_y,
        f'<rect x="0" y="-9" width="36" height="18" fill="url(#demolished-wall-hatch)" stroke="{DEMOLISHED_RED}" stroke-width="1.8" stroke-dasharray="8 5"/>',
        "Demolished / Removed",
        "Removed walls, openings & furniture",
    )
    key_swatch(
        0,
        r2_y,
        f'<rect x="0" y="-9" width="36" height="18" fill="url(#new-wall-hatch)" stroke="{NEW_GREEN}" stroke-width="1.8"/>',
        "New / Added",
        "New-build walls, openings & items",
    )
    key_swatch(
        1,
        r2_y,
        (
            f'<rect x="0" y="-8" width="12" height="16" fill="{DEMOLISHED_FILL}" stroke="{DEMOLISHED_RED}" stroke-width="1.3" stroke-dasharray="4 2"/>'
            f'<line x1="13" y1="0" x2="23" y2="0" stroke="{MOTION_BRASS}" stroke-width="2.2" marker-end="url(#motion-arrow)"/>'
            f'<rect x="26" y="-8" width="12" height="16" fill="{NEW_FILL}" stroke="{NEW_GREEN}" stroke-width="1.5"/>'
        ),
        "Relocated + Arrow",
        "Ghost before -> brass vector -> after",
    )

    # Right half: Revision Change Summary
    rx = split_x + 18.0
    lines.append(
        f'    <text x="{rx:.1f}" y="{fy + 22:.1f}" font-size="10.2" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.9" font-family="system-ui, -apple-system, sans-serif">REVISION SUMMARY</text>'
    )
    summary_rows = [
        (
            "FABRIC",
            f"Walls: {counts.get('walls_demolished', 0)} demolished, {counts.get('walls_added', 0)} new, {counts.get('walls_retained', 0)} retained",
        ),
        (
            "OPENINGS",
            f"Openings: {counts.get('openings_added', 0)} added, {counts.get('openings_removed', 0)} removed, {counts.get('openings_modified', 0)} modified",
        ),
        (
            "FURNITURE",
            f"Items: {counts.get('furniture_moved', 0)} relocated, {counts.get('furniture_added', 0)} added, {counts.get('furniture_removed', 0)} removed, {counts.get('furniture_retained', 0)} retained",
        ),
    ]
    for idx, (tag, text) in enumerate(summary_rows):
        ry = fy + 44.0 + idx * 24.0
        lines.append(
            f'    <rect x="{rx:.1f}" y="{ry - 10.5:.1f}" width="70" height="16" rx="3" fill="#e8ece9"/>'
        )
        lines.append(
            f'    <text x="{rx + 35:.1f}" y="{ry + 0.8:.1f}" text-anchor="middle" font-size="7.8" font-weight="700" '
            f'fill="{FOREST}" font-family="system-ui, -apple-system, sans-serif">{tag}</text>'
        )
        lines.append(
            f'    <text x="{rx + 78:.1f}" y="{ry + 1.0:.1f}" font-size="9.2" fill="{INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(text, 62))}</text>'
        )
    lines.append("  </g>")

    # 12. Bottom caveat strip
    cy = 846.0
    lines.append('  <g class="caveat-strip">')
    lines.append(
        f'    <rect x="32" y="{cy:.1f}" width="1216" height="30" rx="5" '
        f'fill="#f2ede0" stroke="{SAGE_BORDER}" stroke-width="0.9"/>'
    )
    lines.append(
        f'    <rect x="42" y="{cy + 6:.1f}" width="112" height="18" rx="3.5" fill="{MOTION_BRASS}"/>'
    )
    lines.append(
        f'    <text x="98" y="{cy + 18.2:.1f}" text-anchor="middle" font-size="8.0" font-weight="700" '
        f'letter-spacing="0.5" fill="{PAPER_CARD}" font-family="system-ui, -apple-system, sans-serif">PLANNING NOTICE</text>'
    )
    lines.append(
        f'    <text x="166" y="{cy + 18.5:.1f}" font-size="9.0" fill="{MUTED_INK}" '
        f'font-family="system-ui, -apple-system, sans-serif">{escape(caveat)}</text>'
    )
    lines.append("  </g>")

    lines.append("</svg>")
    return "\n".join(lines) + "\n"
