"""Declarative parametric house_spec schema validation and geometric resolution.

Transforms a clean, human-readable JSON specification into a fully resolved,
millimetre-accurate `CompiledHouse` ready for 2D SVG, 3D glTF, interactive
offline 3D viewing, Shapely/NetworkX route checks, FreeCAD, and Blender.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any

from room_by_room import units as units_mod
from room_by_room.parametric import geometry as geom

SUPPORTED_SCHEMA_VERSION = 1
VALID_OPENING_KINDS = {"door", "window", "archway"}
VALID_DOOR_TYPES = {"hinged", "double_hinged", "french", "sliding", "archway", "none"}
VALID_PERMISSIONS = {"fixed", "reposition", "alter", "optional"}
VALID_CARDINAL_WALLS = {"south", "north", "west", "east"}
NON_OBSTACLE_ASSETS = {"pendant", "roller_blind", "rug", "wall_lamp", "skylight"}


def _slug(text: str, prefix: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", str(text).strip()).strip("_").lower()
    if not cleaned:
        cleaned = prefix
    if cleaned[0].isdigit():
        cleaned = f"{prefix}_{cleaned}"
    return cleaned


def _freecad_name(text: str, prefix: str = "Wall") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", str(text).strip()).strip("_")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"{prefix}_{cleaned}" if cleaned else prefix
    return cleaned


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def _positive_number(value: Any, label: str) -> float:
    num = _finite_number(value, label)
    if num <= 0:
        raise ValueError(f"{label} must be positive (got {num})")
    return num


def _non_negative_number(value: Any, label: str) -> float:
    num = _finite_number(value, label)
    if num < 0:
        raise ValueError(f"{label} must be non-negative (got {num})")
    return num


def _point2(value: Any, label: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{label} must be a 2-element [x_mm, y_mm] list")
    return (_finite_number(value[0], f"{label}[0]"), _finite_number(value[1], f"{label}[1]"))


@dataclass
class RoomModel:
    id: str
    name: str
    category: str
    floor_finish: str
    ceiling_mm: float
    polygon_mm: list[tuple[float, float]]
    rect_mm: tuple[float, float, float, float] | None
    open_edges: tuple[str, ...]
    area_m2: float
    centroid_mm: tuple[float, float]
    bounds_mm: tuple[float, float, float, float]

    @property
    def width_mm(self) -> float:
        return self.bounds_mm[2] - self.bounds_mm[0]

    @property
    def depth_mm(self) -> float:
        return self.bounds_mm[3] - self.bounds_mm[1]


@dataclass
class OpeningModel:
    id: str
    name: str
    kind: str
    door_type: str
    room_id: str
    wall_name: str
    offset_room_mm: float
    width_mm: float
    sill_mm: float
    height_mm: float
    leaf_thickness_mm: float
    hinge: str
    swing: str
    open_angle_deg: float
    state: str
    panels: int
    slide_to: str
    open_fraction: float
    include_leaf_in_routes: bool
    include_swing_in_routes: bool
    wall_id: str = ""
    offset_along_wall_mm: float = 0.0
    wall_thickness_mm: float = 180.0
    jamb_start_mm: tuple[float, float] = (0.0, 0.0)
    jamb_end_mm: tuple[float, float] = (0.0, 0.0)
    tangent: tuple[float, float] = (1.0, 0.0)
    inward_normal: tuple[float, float] = (0.0, 1.0)
    connects_rooms: bool = False
    throat_polygon_mm: list[tuple[float, float]] = field(default_factory=list)
    leaf_polygons_mm: list[list[tuple[float, float]]] = field(default_factory=list)
    fixed_panel_polygons_mm: list[list[tuple[float, float]]] = field(default_factory=list)
    swing_arcs_mm: list[list[tuple[float, float]]] = field(default_factory=list)
    swing_zone_polygons_mm: list[list[tuple[float, float]]] = field(default_factory=list)


@dataclass
class WallModel:
    id: str
    label: str
    origin_mm: tuple[float, float, float]
    yaw_deg: float
    length_mm: float
    thickness_mm: float
    height_mm: float
    kind: str
    polygon_mm: list[tuple[float, float]]
    openings: list[OpeningModel] = field(default_factory=list)
    solid_segments_mm: list[tuple[float, float, float, float]] = field(default_factory=list)
    plan_segments_mm: list[list[tuple[float, float]]] = field(default_factory=list)


@dataclass
class FurnitureModel:
    id: str
    sku: str
    name: str
    asset: str
    room_id: str
    centre_mm: tuple[float, float]
    size_mm: tuple[float, float, float]
    elevation_mm: float
    yaw_deg: float
    price: float
    permission: str
    route_obstacle: bool
    finishes: dict[str, str]
    options: dict[str, Any]
    clearance_front_mm: float
    clearance_back_mm: float
    clearance_label: str
    notes: str
    footprint_mm: list[tuple[float, float]]
    front_vector: tuple[float, float]
    front_midpoint_mm: tuple[float, float]
    clearance_polygon_mm: list[tuple[float, float]] | None


@dataclass
class JourneyModel:
    id: str
    name: str
    start_mm: tuple[float, float]
    end_mm: tuple[float, float]
    width_mm: float
    uncertainty_mm: float
    include_clearances: list[str]
    include_door_swings: list[str]
    measurements: list[str]
    notes: str


@dataclass
class CompiledHouse:
    schema_version: int
    house_name: str
    option_name: str
    revision: str
    basis: str
    market: str
    units: str
    currency: str
    north_deg: float
    wall_thickness_mm: float
    internal_wall_thickness_mm: float
    ceiling_mm: float
    rooms: list[RoomModel]
    walls: list[WallModel]
    openings: list[OpeningModel]
    furniture: list[FurnitureModel]
    journeys: list[JourneyModel]
    bounds_mm: tuple[float, float, float, float]
    total_area_m2: float
    total_cost: float
    walkable_floor_geojson: dict[str, Any]

    def room_by_id(self, room_id: str) -> RoomModel | None:
        for room in self.rooms:
            if room.id == room_id:
                return room
        return None


@dataclass
class _WallStrip:
    orientation: str  # "H" (horizontal along X) or "V" (vertical along Y)
    band_lo: float
    band_hi: float
    span_lo: float
    span_hi: float
    height_mm: float
    kind: str


def _parse_rooms(raw_rooms: Any, default_ceiling_mm: float) -> list[RoomModel]:
    if not isinstance(raw_rooms, list) or not raw_rooms:
        raise ValueError("'rooms' must be a non-empty list of room objects")
    rooms: list[RoomModel] = []
    seen_ids: set[str] = set()
    for idx, entry in enumerate(raw_rooms):
        if not isinstance(entry, dict):
            raise ValueError(f"rooms[{idx}] must be an object")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"rooms[{idx}] must include a non-empty 'name'")
        room_id = str(entry.get("id") or _slug(name, f"room_{idx + 1}")).strip()
        if not room_id:
            raise ValueError(f"rooms[{idx}] resolved to an empty id")
        if room_id in seen_ids:
            raise ValueError(f"Duplicate room id: {room_id!r}")
        seen_ids.add(room_id)

        ceiling_mm = _positive_number(entry.get("ceiling_mm", default_ceiling_mm), f"Room {room_id} ceiling_mm")
        rect_mm: tuple[float, float, float, float] | None = None
        if "rect_mm" in entry and entry["rect_mm"] is not None:
            raw_rect = entry["rect_mm"]
            if not isinstance(raw_rect, (list, tuple)) or len(raw_rect) != 4:
                raise ValueError(f"Room {room_id} rect_mm must be [x0, y0, x1, y1]")
            x0, y0, x1, y1 = (_finite_number(v, f"Room {room_id} rect_mm") for v in raw_rect)
            if x1 <= x0 or y1 <= y0:
                raise ValueError(f"Room {room_id} rect_mm must have x1 > x0 and y1 > y0 (got {raw_rect})")
            rect_mm = (x0, y0, x1, y1)
            poly = geom.rect_polygon(x0, y0, x1, y1)
        elif "polygon_mm" in entry and entry["polygon_mm"] is not None:
            raw_poly = entry["polygon_mm"]
            if not isinstance(raw_poly, list) or len(raw_poly) < 3:
                raise ValueError(f"Room {room_id} polygon_mm needs at least 3 [x, y] vertices")
            poly = geom.ensure_ccw([_point2(pt, f"Room {room_id} polygon_mm[{i}]") for i, pt in enumerate(raw_poly)])
            if abs(geom.signed_area(poly)) <= geom.EPS:
                raise ValueError(f"Room {room_id} polygon_mm has zero area")
        else:
            raise ValueError(f"Room {room_id} must provide either 'rect_mm' or 'polygon_mm'")

        open_edges_raw = entry.get("open_edges", [])
        if not isinstance(open_edges_raw, list):
            raise ValueError(f"Room {room_id} open_edges must be a list of edge names")
        open_edges = tuple(str(e).strip().lower() for e in open_edges_raw if str(e).strip())
        if rect_mm is not None:
            bad = set(open_edges) - VALID_CARDINAL_WALLS
            if bad:
                raise ValueError(
                    f"Room {room_id} has unknown open_edges {sorted(bad)}. "
                    f"Use: {', '.join(sorted(VALID_CARDINAL_WALLS))}"
                )

        area_m2 = round(abs(geom.signed_area(poly)) / 1_000_000.0, 3)
        centroid = geom.round_pt(geom.polygon_centroid(poly))
        bounds = geom.polygon_bounds(poly)
        rooms.append(
            RoomModel(
                id=room_id,
                name=name.strip(),
                category=str(entry.get("category") or "generic").strip().lower(),
                floor_finish=str(entry.get("floor_finish") or "oak").strip().lower(),
                ceiling_mm=ceiling_mm,
                polygon_mm=poly,
                rect_mm=rect_mm,
                open_edges=open_edges,
                area_m2=area_m2,
                centroid_mm=centroid,
                bounds_mm=bounds,
            )
        )
    return rooms


def _room_edge_spec(
    room: RoomModel,
    wall_name: str,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]:
    """Return `(edge_start, edge_end, tangent, inward_normal)` for a named edge of `room`.

    For rectangular rooms, South and North run West -> East (+X), and West and East run
    South -> North (+Y) so `offset_mm` is always intuitive along the positive coordinate axis.
    """
    edge_key = wall_name.strip().lower()
    if room.rect_mm is not None:
        x0, y0, x1, y1 = room.rect_mm
        if edge_key == "south":
            return ((x0, y0), (x1, y0), (1.0, 0.0), (0.0, 1.0))
        if edge_key == "north":
            return ((x0, y1), (x1, y1), (1.0, 0.0), (0.0, -1.0))
        if edge_key == "west":
            return ((x0, y0), (x0, y1), (0.0, 1.0), (1.0, 0.0))
        if edge_key == "east":
            return ((x1, y0), (x1, y1), (0.0, 1.0), (-1.0, 0.0))
        raise ValueError(
            f"Room {room.id} wall must be one of south, north, west, east (got {wall_name!r})"
        )

    match = re.fullmatch(r"edge_(\d+)", edge_key)
    if not match:
        raise ValueError(
            f"Polygon room {room.id} requires wall name 'edge_<index>' (got {wall_name!r})"
        )
    idx = int(match.group(1))
    pts = room.polygon_mm
    if idx < 0 or idx >= len(pts):
        raise ValueError(f"Room {room.id} edge index {idx} out of range (0..{len(pts) - 1})")
    p0 = pts[idx]
    p1 = pts[(idx + 1) % len(pts)]
    length = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    tx, ty = (p1[0] - p0[0]) / length, (p1[1] - p0[1]) / length
    # CCW polygon: interior is on the left of p0 -> p1.
    return (p0, p1, (tx, ty), (-ty, tx))


def _neighbour_gap_on_edge(
    room: RoomModel,
    edge: str,
    rooms: list[RoomModel],
    max_gap: float,
) -> tuple[float | None, RoomModel | None]:
    """Check if another rectangular room sits just across `edge` within `max_gap`."""
    if room.rect_mm is None:
        return (None, None)
    x0, y0, x1, y1 = room.rect_mm
    best_gap: float | None = None
    best_other: RoomModel | None = None
    for other in rooms:
        if other.id == room.id or other.rect_mm is None:
            continue
        ox0, oy0, ox1, oy1 = other.rect_mm
        if edge == "north":
            overlap = min(x1, ox1) - max(x0, ox0)
            gap = oy0 - y1
        elif edge == "south":
            overlap = min(x1, ox1) - max(x0, ox0)
            gap = y0 - oy1
        elif edge == "east":
            overlap = min(y1, oy1) - max(y0, oy0)
            gap = ox0 - x1
        elif edge == "west":
            overlap = min(y1, oy1) - max(y0, oy0)
            gap = x0 - ox1
        else:
            continue
        if overlap > geom.EPS and -geom.EPS <= gap <= max_gap + geom.EPS:
            clean_gap = max(0.0, gap)
            if best_gap is None or clean_gap < best_gap:
                best_gap = clean_gap
                best_other = other
    return (best_gap, best_other)


def _merge_strips(strips: list[_WallStrip]) -> list[_WallStrip]:
    """Merge collinear wall strips occupying the same perpendicular band."""
    grouped: dict[tuple[str, float, float], list[_WallStrip]] = {}
    for strip in strips:
        key = (strip.orientation, round(strip.band_lo, 2), round(strip.band_hi, 2))
        grouped.setdefault(key, []).append(strip)

    merged: list[_WallStrip] = []
    for (_, blo, bhi), items in grouped.items():
        items_sorted = sorted(items, key=lambda s: (s.span_lo, s.span_hi))
        cur = items_sorted[0]
        for nxt in items_sorted[1:]:
            if nxt.span_lo <= cur.span_hi + 1.0:
                cur = _WallStrip(
                    orientation=cur.orientation,
                    band_lo=blo,
                    band_hi=bhi,
                    span_lo=min(cur.span_lo, nxt.span_lo),
                    span_hi=max(cur.span_hi, nxt.span_hi),
                    height_mm=max(cur.height_mm, nxt.height_mm),
                    kind="exterior" if "exterior" in (cur.kind, nxt.kind) else "interior",
                )
            else:
                merged.append(cur)
                cur = nxt
        merged.append(cur)
    return merged


def _build_walls(
    rooms: list[RoomModel],
    explicit_walls: list[dict[str, Any]],
    wall_t: float,
    internal_t: float,
    default_ceiling_mm: float,
) -> list[WallModel]:
    """Synthesise clean, non-overlapping architectural walls from rooms and custom walls."""
    h_strips: list[_WallStrip] = []
    v_strips: list[_WallStrip] = []
    polygon_walls: list[WallModel] = []
    max_shared_gap = max(wall_t * 2.5, 450.0)

    for room in rooms:
        if room.rect_mm is not None:
            x0, y0, x1, y1 = room.rect_mm
            ext_west = wall_t if "west" not in room.open_edges else 0.0
            ext_east = wall_t if "east" not in room.open_edges else 0.0

            # Horizontal edges (south and north)
            for edge, y_face, sign in (("south", y0, -1.0), ("north", y1, 1.0)):
                if edge in room.open_edges:
                    continue
                gap, other = _neighbour_gap_on_edge(room, edge, rooms, max_shared_gap)
                if other is not None and gap is not None:
                    if gap < 1.0:
                        # Flush internal partition centred on the shared line
                        blo = y_face - internal_t / 2.0
                        bhi = y_face + internal_t / 2.0
                        kind = "interior"
                    else:
                        # Masonry wall filling exact gap between rooms
                        blo = min(y_face, y_face + sign * gap)
                        bhi = max(y_face, y_face + sign * gap)
                        kind = "exterior"
                    h_strips.append(
                        _WallStrip("H", blo, bhi, x0 - ext_west, x1 + ext_east, max(room.ceiling_mm, other.ceiling_mm), kind)
                    )
                else:
                    blo = y_face - wall_t if sign < 0 else y_face
                    bhi = y_face if sign < 0 else y_face + wall_t
                    h_strips.append(
                        _WallStrip("H", blo, bhi, x0 - ext_west, x1 + ext_east, room.ceiling_mm, "exterior")
                    )

            # Vertical edges (west and east)
            for edge, x_face, sign in (("west", x0, -1.0), ("east", x1, 1.0)):
                if edge in room.open_edges:
                    continue
                gap, other = _neighbour_gap_on_edge(room, edge, rooms, max_shared_gap)
                if other is not None and gap is not None:
                    if gap < 1.0:
                        blo = x_face - internal_t / 2.0
                        bhi = x_face + internal_t / 2.0
                        kind = "interior"
                    else:
                        blo = min(x_face, x_face + sign * gap)
                        bhi = max(x_face, x_face + sign * gap)
                        kind = "exterior"
                    v_strips.append(
                        _WallStrip("V", blo, bhi, y0, y1, max(room.ceiling_mm, other.ceiling_mm), kind)
                    )
                else:
                    blo = x_face - wall_t if sign < 0 else x_face
                    bhi = x_face if sign < 0 else x_face + wall_t
                    v_strips.append(
                        _WallStrip("V", blo, bhi, y0, y1, room.ceiling_mm, "exterior")
                    )
        else:
            pts = room.polygon_mm
            n = len(pts)
            for idx in range(n):
                if f"edge_{idx}" in room.open_edges:
                    continue
                p0 = pts[idx]
                p1 = pts[(idx + 1) % n]
                length = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                if length <= geom.EPS:
                    continue
                tx, ty = (p1[0] - p0[0]) / length, (p1[1] - p0[1]) / length
                yaw = math.degrees(math.atan2(ty, tx))
                # Outward normal for CCW polygon is (ty, -tx); place origin at outer face
                ox = p0[0] + ty * wall_t
                oy = p0[1] - tx * wall_t
                wid = _freecad_name(f"Wall_{room.id}_{idx}")
                poly = geom.wall_frame_polygon((ox, oy), yaw, length, wall_t)
                polygon_walls.append(
                    WallModel(
                        id=wid,
                        label=f"{room.name} wall {idx + 1}",
                        origin_mm=(round(ox, 3), round(oy, 3), 0.0),
                        yaw_deg=round(yaw, 4),
                        length_mm=round(length, 3),
                        thickness_mm=round(wall_t, 3),
                        height_mm=round(room.ceiling_mm, 3),
                        kind="exterior",
                        polygon_mm=poly,
                    )
                )

    merged_h = _merge_strips(h_strips)
    merged_v = _merge_strips(v_strips)

    # Subtract horizontal wall y-bands from vertical walls that intersect them so
    # vertical and horizontal solids NEVER overlap in 3D or FreeCAD.
    clipped_v: list[_WallStrip] = []
    for vs in merged_v:
        cuts = [
            (hs.band_lo, hs.band_hi)
            for hs in merged_h
            if hs.span_hi > vs.band_lo + geom.EPS and hs.span_lo < vs.band_hi - geom.EPS
        ]
        for s0, s1 in geom.subtract_intervals((vs.span_lo, vs.span_hi), cuts):
            clipped_v.append(
                _WallStrip("V", vs.band_lo, vs.band_hi, s0, s1, vs.height_mm, vs.kind)
            )

    walls: list[WallModel] = []
    for idx, hs in enumerate(sorted(merged_h, key=lambda s: (s.band_lo, s.span_lo)), 1):
        length = hs.span_hi - hs.span_lo
        thickness = hs.band_hi - hs.band_lo
        origin = (round(hs.span_lo, 3), round(hs.band_lo, 3), 0.0)
        wid = _freecad_name(f"Wall_H{idx}")
        walls.append(
            WallModel(
                id=wid,
                label=f"Horizontal wall {idx}",
                origin_mm=origin,
                yaw_deg=0.0,
                length_mm=round(length, 3),
                thickness_mm=round(thickness, 3),
                height_mm=round(hs.height_mm, 3),
                kind=hs.kind,
                polygon_mm=geom.wall_frame_polygon((origin[0], origin[1]), 0.0, length, thickness),
            )
        )

    for idx, vs in enumerate(sorted(clipped_v, key=lambda s: (s.band_lo, s.span_lo)), 1):
        length = vs.span_hi - vs.span_lo
        thickness = vs.band_hi - vs.band_lo
        # At yaw = 90 deg, local +X is +Y (North) and local +Y is -X (West), so
        # origin at (band_hi, span_lo) covers x in [band_lo, band_hi], y in [span_lo, span_hi].
        origin = (round(vs.band_hi, 3), round(vs.span_lo, 3), 0.0)
        wid = _freecad_name(f"Wall_V{idx}")
        walls.append(
            WallModel(
                id=wid,
                label=f"Vertical wall {idx}",
                origin_mm=origin,
                yaw_deg=90.0,
                length_mm=round(length, 3),
                thickness_mm=round(thickness, 3),
                height_mm=round(vs.height_mm, 3),
                kind=vs.kind,
                polygon_mm=geom.wall_frame_polygon((origin[0], origin[1]), 90.0, length, thickness),
            )
        )

    walls.extend(polygon_walls)

    # Optional explicit partition walls supplied directly by the spec
    seen_ids = {w.id for w in walls}
    for idx, raw_w in enumerate(explicit_walls):
        if not isinstance(raw_w, dict):
            raise ValueError(f"walls[{idx}] must be an object")
        start = _point2(raw_w.get("start_mm"), f"walls[{idx}].start_mm")
        end = _point2(raw_w.get("end_mm"), f"walls[{idx}].end_mm")
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        if length <= geom.EPS:
            raise ValueError(f"walls[{idx}] start_mm and end_mm must be distinct")
        thickness = _positive_number(raw_w.get("thickness_mm", internal_t), f"walls[{idx}].thickness_mm")
        height = _positive_number(raw_w.get("height_mm", default_ceiling_mm), f"walls[{idx}].height_mm")
        tx, ty = (end[0] - start[0]) / length, (end[1] - start[1]) / length
        yaw = math.degrees(math.atan2(ty, tx))
        # Centre wall thickness on start -> end line
        ox = start[0] + ty * (thickness / 2.0)
        oy = start[1] - tx * (thickness / 2.0)
        wid = _freecad_name(raw_w.get("id") or f"Wall_Custom_{idx + 1}")
        if wid in seen_ids:
            raise ValueError(f"Duplicate wall id: {wid!r}")
        seen_ids.add(wid)
        walls.append(
            WallModel(
                id=wid,
                label=str(raw_w.get("name") or wid),
                origin_mm=(round(ox, 3), round(oy, 3), 0.0),
                yaw_deg=round(yaw, 4),
                length_mm=round(length, 3),
                thickness_mm=round(thickness, 3),
                height_mm=round(height, 3),
                kind=str(raw_w.get("kind") or "interior"),
                polygon_mm=geom.wall_frame_polygon((ox, oy), yaw, length, thickness),
            )
        )

    return walls


def _match_opening_to_wall(
    jamb_start: tuple[float, float],
    jamb_end: tuple[float, float],
    inward_normal: tuple[float, float],
    walls: list[WallModel],
    opening_id: str,
) -> tuple[WallModel, float]:
    """Locate the WallModel that hosts an opening and return `(wall, offset_along_wall_mm)`."""
    mid = ((jamb_start[0] + jamb_end[0]) / 2.0, (jamb_start[1] + jamb_end[1]) / 2.0)
    # Probe point slightly into the wall thickness (opposite inward_normal).
    probe_offsets = (10.0, 50.0, 90.0, 0.0)
    open_len = math.hypot(jamb_end[0] - jamb_start[0], jamb_end[1] - jamb_start[1])
    otx = (jamb_end[0] - jamb_start[0]) / open_len
    oty = (jamb_end[1] - jamb_start[1]) / open_len

    best: tuple[WallModel, float] | None = None
    for wall in walls:
        rad = math.radians(wall.yaw_deg)
        wtx, wty = math.cos(rad), math.sin(rad)
        # Wall must be parallel to the opening edge
        dot = abs(wtx * otx + wty * oty)
        if dot < 0.99:
            continue
        wnx, wny = -wty, wtx
        # Check perpendicular distance from probe points to wall band [0, wall.thickness_mm]
        ox, oy = wall.origin_mm[0], wall.origin_mm[1]
        matched_v = False
        for dist in probe_offsets:
            px = mid[0] - inward_normal[0] * dist
            py = mid[1] - inward_normal[1] * dist
            v = (px - ox) * wnx + (py - oy) * wny
            if -2.0 <= v <= wall.thickness_mm + 2.0:
                matched_v = True
                break
        if not matched_v:
            continue
        u0 = (jamb_start[0] - ox) * wtx + (jamb_start[1] - oy) * wty
        u1 = (jamb_end[0] - ox) * wtx + (jamb_end[1] - oy) * wty
        lo_u, hi_u = min(u0, u1), max(u0, u1)
        if lo_u >= -2.0 and hi_u <= wall.length_mm + 2.0:
            best = (wall, max(0.0, round(lo_u, 3)))
            break
    if best is None:
        raise ValueError(
            f"Opening {opening_id!r} could not be matched to any wall. "
            "Check that its room edge is not listed in 'open_edges' and that its offset fits."
        )
    return best


def _parse_openings(
    raw_openings: Any,
    rooms: list[RoomModel],
    walls: list[WallModel],
) -> list[OpeningModel]:
    if raw_openings is None:
        raw_openings = []
    if not isinstance(raw_openings, list):
        raise ValueError("'openings' must be a list of opening objects")

    room_map = {r.id: r for r in rooms}
    openings: list[OpeningModel] = []
    seen_ids: set[str] = set()

    for idx, entry in enumerate(raw_openings):
        if not isinstance(entry, dict):
            raise ValueError(f"openings[{idx}] must be an object")
        name = str(entry.get("name") or f"Opening {idx + 1}").strip()
        oid = str(entry.get("id") or _slug(name, f"opening_{idx + 1}")).strip()
        if oid in seen_ids:
            raise ValueError(f"Duplicate opening id: {oid!r}")
        seen_ids.add(oid)

        kind = str(entry.get("kind") or "door").strip().lower()
        if kind not in VALID_OPENING_KINDS:
            raise ValueError(
                f"Opening {oid!r} has invalid kind {kind!r}. Choose from: {', '.join(sorted(VALID_OPENING_KINDS))}"
            )
        default_door_type = "hinged" if kind == "door" else ("archway" if kind == "archway" else "none")
        door_type = str(entry.get("door_type") or default_door_type).strip().lower()
        if door_type == "french":
            door_type = "double_hinged"
        if door_type not in VALID_DOOR_TYPES:
            raise ValueError(
                f"Opening {oid!r} has invalid door_type {door_type!r}. Choose from: {', '.join(sorted(VALID_DOOR_TYPES))}"
            )

        room_id = str(entry.get("room") or "").strip()
        if room_id not in room_map:
            raise ValueError(
                f"Opening {oid!r} references unknown room {room_id!r}. "
                f"Available rooms: {', '.join(room_map)}"
            )
        room = room_map[room_id]
        wall_name = str(entry.get("wall") or "").strip().lower()
        if wall_name in room.open_edges:
            raise ValueError(
                f"Opening {oid!r} targets {room_id}.{wall_name}, which is marked as an open edge"
            )

        edge_start, edge_end, tangent, inward_normal = _room_edge_spec(room, wall_name)
        edge_len = math.hypot(edge_end[0] - edge_start[0], edge_end[1] - edge_start[1])

        offset_room = _non_negative_number(entry.get("offset_mm", 0.0), f"Opening {oid} offset_mm")
        width_mm = _positive_number(entry.get("width_mm"), f"Opening {oid} width_mm")
        if offset_room + width_mm > edge_len + geom.EPS:
            raise ValueError(
                f"Opening {oid!r} (offset {offset_room:g} + width {width_mm:g} = {offset_room + width_mm:g} mm) "
                f"exceeds {room_id}.{wall_name} wall length ({edge_len:g} mm)"
            )

        default_sill = 900.0 if kind == "window" else 0.0
        sill_mm = _non_negative_number(entry.get("sill_mm", default_sill), f"Opening {oid} sill_mm")
        default_height = 1200.0 if kind == "window" else 2040.0
        height_mm = _positive_number(entry.get("height_mm", default_height), f"Opening {oid} height_mm")
        leaf_thickness = _positive_number(entry.get("leaf_thickness_mm", 44.0), f"Opening {oid} leaf_thickness_mm")

        raw_hinge = str(entry.get("hinge") or "start").strip().lower()
        if raw_hinge in {"start", "left"}:
            hinge = "start"
        elif raw_hinge in {"end", "right"}:
            hinge = "end"
        else:
            raise ValueError(f"Opening {oid!r} hinge must be start/left or end/right (got {raw_hinge!r})")

        swing = str(entry.get("swing") or "inward").strip().lower()
        if swing not in {"inward", "outward"}:
            raise ValueError(f"Opening {oid!r} swing must be 'inward' or 'outward' (got {swing!r})")

        open_angle = _finite_number(entry.get("open_angle_deg", 90.0), f"Opening {oid} open_angle_deg")
        if not 0.0 <= open_angle <= 180.0:
            raise ValueError(f"Opening {oid!r} open_angle_deg must be between 0 and 180")

        state = str(entry.get("state") or "open").strip().lower()
        if state not in {"open", "closed"}:
            raise ValueError(f"Opening {oid!r} state must be 'open' or 'closed'")

        panels = int(entry.get("panels", 2))
        if panels < 2 or panels > 6:
            raise ValueError(f"Opening {oid!r} panels must be between 2 and 6")
        raw_slide = str(entry.get("slide_to") or "end").strip().lower()
        slide_to = "start" if raw_slide in {"start", "left"} else "end"
        open_fraction = _finite_number(entry.get("open_fraction", 0.9), f"Opening {oid} open_fraction")
        if not 0.0 <= open_fraction <= 1.0:
            raise ValueError(f"Opening {oid!r} open_fraction must be between 0.0 and 1.0")

        include_leaf = bool(entry.get("include_leaf_in_routes", kind == "door" and door_type != "archway"))
        include_swing = bool(entry.get("include_swing_in_routes", False))

        jamb_start = geom.round_pt(
            (edge_start[0] + offset_room * tangent[0], edge_start[1] + offset_room * tangent[1])
        )
        jamb_end = geom.round_pt(
            (jamb_start[0] + width_mm * tangent[0], jamb_start[1] + width_mm * tangent[1])
        )

        wall, offset_along_wall = _match_opening_to_wall(jamb_start, jamb_end, inward_normal, walls, oid)
        if sill_mm + height_mm > wall.height_mm + geom.EPS:
            raise ValueError(
                f"Opening {oid!r} head ({sill_mm + height_mm:g} mm) exceeds wall height ({wall.height_mm:g} mm)"
            )

        # Build opening throat polygon through the wall thickness.
        wt = wall.thickness_mm
        far_start = (jamb_start[0] - inward_normal[0] * wt, jamb_start[1] - inward_normal[1] * wt)
        far_end = (jamb_end[0] - inward_normal[0] * wt, jamb_end[1] - inward_normal[1] * wt)
        throat_poly = [geom.round_pt(p) for p in geom.ensure_ccw([jamb_start, jamb_end, far_end, far_start])]

        # Detect whether the opening links two modelled rooms.
        probe_far = (
            (far_start[0] + far_end[0]) / 2.0 - inward_normal[0] * 40.0,
            (far_start[1] + far_end[1]) / 2.0 - inward_normal[1] * 40.0,
        )
        connects_rooms = any(
            other.id != room_id and geom.point_in_polygon(probe_far, other.polygon_mm)
            for other in rooms
        )

        # Compute leaves, fixed panels, and swing arcs in millimetres.
        leaf_polys: list[list[tuple[float, float]]] = []
        fixed_polys: list[list[tuple[float, float]]] = []
        swing_arcs: list[list[tuple[float, float]]] = []
        swing_zones: list[list[tuple[float, float]]] = []

        if kind == "door" and door_type in {"hinged", "double_hinged"}:
            swing_dir = inward_normal if swing == "inward" else (-inward_normal[0], -inward_normal[1])
            face_start = jamb_start if swing == "inward" else far_start
            face_end = jamb_end if swing == "inward" else far_end
            active_angle = open_angle if state == "open" else 0.0
            if door_type == "hinged":
                hinge_pt = face_start if hinge == "start" else face_end
                closed_dir = tangent if hinge == "start" else (-tangent[0], -tangent[1])
                leaf, arc, zone = geom.hinged_leaf_geometry(
                    hinge_pt, closed_dir, swing_dir, width_mm, leaf_thickness, active_angle
                )
                leaf_polys.append(leaf)
                if open_angle > 0:
                    _, full_arc, full_zone = geom.hinged_leaf_geometry(
                        hinge_pt, closed_dir, swing_dir, width_mm, leaf_thickness, open_angle
                    )
                    swing_arcs.append(full_arc)
                    swing_zones.append(full_zone)
            else:
                half_w = width_mm / 2.0
                for h_pt, c_dir in ((face_start, tangent), (face_end, (-tangent[0], -tangent[1]))):
                    leaf, _, _ = geom.hinged_leaf_geometry(
                        h_pt, c_dir, swing_dir, half_w, leaf_thickness, active_angle
                    )
                    leaf_polys.append(leaf)
                    if open_angle > 0:
                        _, full_arc, full_zone = geom.hinged_leaf_geometry(
                            h_pt, c_dir, swing_dir, half_w, leaf_thickness, open_angle
                        )
                        swing_arcs.append(full_arc)
                        swing_zones.append(full_zone)
        elif kind == "door" and door_type == "sliding":
            frac = open_fraction if state == "open" else 0.0
            fixed_polys, leaf_polys, _ = geom.sliding_door_geometry(
                jamb_start, tangent, inward_normal, width_mm, wt, leaf_thickness, panels, slide_to, frac
            )

        opening = OpeningModel(
            id=oid,
            name=name,
            kind=kind,
            door_type=door_type,
            room_id=room_id,
            wall_name=wall_name,
            offset_room_mm=offset_room,
            width_mm=width_mm,
            sill_mm=sill_mm,
            height_mm=height_mm,
            leaf_thickness_mm=leaf_thickness,
            hinge=hinge,
            swing=swing,
            open_angle_deg=open_angle,
            state=state,
            panels=panels,
            slide_to=slide_to,
            open_fraction=open_fraction,
            include_leaf_in_routes=include_leaf,
            include_swing_in_routes=include_swing,
            wall_id=wall.id,
            offset_along_wall_mm=offset_along_wall,
            wall_thickness_mm=wt,
            jamb_start_mm=jamb_start,
            jamb_end_mm=jamb_end,
            tangent=tangent,
            inward_normal=inward_normal,
            connects_rooms=connects_rooms,
            throat_polygon_mm=throat_poly,
            leaf_polygons_mm=leaf_polys,
            fixed_panel_polygons_mm=fixed_polys,
            swing_arcs_mm=swing_arcs,
            swing_zone_polygons_mm=swing_zones,
        )
        wall.openings.append(opening)
        openings.append(opening)

    # Validate non-overlapping openings per wall and compute 3D & 2D wall segments.
    for wall in walls:
        wall.openings.sort(key=lambda op: op.offset_along_wall_mm)
        for prev, nxt in zip(wall.openings, wall.openings[1:]):
            if prev.offset_along_wall_mm + prev.width_mm > nxt.offset_along_wall_mm + geom.EPS:
                raise ValueError(
                    f"Openings {prev.id!r} and {nxt.id!r} overlap on {wall.id}"
                )
        cuts = [
            (op.offset_along_wall_mm, op.width_mm, op.sill_mm, op.height_mm)
            for op in wall.openings
        ]
        wall.solid_segments_mm = geom.compute_wall_solid_segments(wall.length_mm, wall.height_mm, cuts)

        # 2D architectural plan cuts through all openings (doors, windows, archways)
        # so hatched masonry stops cleanly at window and door jambs.
        plan_cuts = [(op.offset_along_wall_mm, op.offset_along_wall_mm + op.width_mm) for op in wall.openings]
        wall.plan_segments_mm = [
            geom.wall_subbox_polygon(
                (wall.origin_mm[0], wall.origin_mm[1]),
                wall.yaw_deg,
                u0,
                u1,
                0.0,
                wall.thickness_mm,
            )
            for u0, u1 in geom.subtract_intervals((0.0, wall.length_mm), plan_cuts)
        ]

    return openings


def _parse_furniture(raw_furniture: Any, rooms: list[RoomModel]) -> list[FurnitureModel]:
    if raw_furniture is None:
        raw_furniture = []
    if not isinstance(raw_furniture, list):
        raise ValueError("'furniture' must be a list of furniture objects")

    room_map = {r.id: r for r in rooms}
    items: list[FurnitureModel] = []
    seen_ids: set[str] = set()

    for idx, entry in enumerate(raw_furniture):
        if not isinstance(entry, dict):
            raise ValueError(f"furniture[{idx}] must be an object")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"furniture[{idx}] must include a non-empty 'name'")
        fid = str(entry.get("id") or _slug(name, f"item_{idx + 1}")).strip()
        if fid in seen_ids:
            raise ValueError(f"Duplicate furniture id: {fid!r}")
        seen_ids.add(fid)

        asset = str(entry.get("asset") or "custom_block").strip().lower()
        sku = str(entry.get("sku") or f"SKU-{fid.upper()[:10]}").strip()
        room_id = str(entry.get("room") or rooms[0].id).strip()
        if room_id not in room_map:
            raise ValueError(
                f"Furniture {fid!r} references unknown room {room_id!r}. "
                f"Available rooms: {', '.join(room_map)}"
            )

        centre = _point2(entry.get("centre_mm"), f"Furniture {fid} centre_mm")
        raw_size = entry.get("size_mm")
        if not isinstance(raw_size, (list, tuple)) or len(raw_size) != 3:
            raise ValueError(f"Furniture {fid} size_mm must be [width_mm, depth_mm, height_mm]")
        size = (
            _positive_number(raw_size[0], f"Furniture {fid} width_mm"),
            _positive_number(raw_size[1], f"Furniture {fid} depth_mm"),
            _positive_number(raw_size[2], f"Furniture {fid} height_mm"),
        )
        yaw_deg = _finite_number(entry.get("yaw_deg", 0.0), f"Furniture {fid} yaw_deg")
        price = _non_negative_number(entry.get("price", 0.0), f"Furniture {fid} price")
        permission = str(entry.get("permission") or "reposition").strip().lower()
        if permission not in VALID_PERMISSIONS:
            raise ValueError(
                f"Furniture {fid!r} has invalid permission {permission!r}. "
                f"Choose from: {', '.join(sorted(VALID_PERMISSIONS))}"
            )

        options = dict(entry.get("options") or {})
        finishes = {str(k): str(v) for k, v in (entry.get("finishes") or {}).items()}
        default_obstacle = asset not in NON_OBSTACLE_ASSETS
        route_obstacle = bool(entry.get("route_obstacle", default_obstacle))

        default_elev = 0.0
        if asset == "pendant":
            default_elev = float(options.get("underside_mm", 1800.0))
        elif asset == "roller_blind":
            default_elev = float(options.get("head_mm", 2060.0))
        elevation_mm = _non_negative_number(entry.get("elevation_mm", default_elev), f"Furniture {fid} elevation_mm")

        clear_front = _non_negative_number(
            entry.get("clearance_front_mm", 0.0), f"Furniture {fid} clearance_front_mm"
        )
        clear_back = _non_negative_number(
            entry.get("clearance_back_mm", 0.0), f"Furniture {fid} clearance_back_mm"
        )
        clear_label = str(entry.get("clearance_label") or f"{name.strip()} (in use)").strip()

        footprint = geom.oriented_rect_polygon(centre, size[0], size[1], yaw_deg)
        front_vec = geom.rotate_vec(0.0, 1.0, yaw_deg)
        front_mid = geom.round_pt(geom.local_to_world(centre, yaw_deg, 0.0, size[1] / 2.0))
        clearance_poly: list[tuple[float, float]] | None = None
        if clear_front > geom.EPS or clear_back > geom.EPS:
            clearance_poly = geom.oriented_rect_polygon(
                centre,
                size[0],
                size[1],
                yaw_deg,
                extra_front_mm=clear_front,
                extra_back_mm=clear_back,
            )

        items.append(
            FurnitureModel(
                id=fid,
                sku=sku,
                name=name.strip(),
                asset=asset,
                room_id=room_id,
                centre_mm=geom.round_pt(centre),
                size_mm=size,
                elevation_mm=elevation_mm,
                yaw_deg=yaw_deg,
                price=round(price, 2),
                permission=permission,
                route_obstacle=route_obstacle,
                finishes=finishes,
                options=options,
                clearance_front_mm=clear_front,
                clearance_back_mm=clear_back,
                clearance_label=clear_label,
                notes=str(entry.get("notes") or "").strip(),
                footprint_mm=footprint,
                front_vector=(round(front_vec[0], 4), round(front_vec[1], 4)),
                front_midpoint_mm=front_mid,
                clearance_polygon_mm=clearance_poly,
            )
        )
    return items


def _parse_journeys(
    raw_journeys: Any,
    furniture: list[FurnitureModel],
    openings: list[OpeningModel],
) -> list[JourneyModel]:
    if raw_journeys is None:
        raw_journeys = []
    if not isinstance(raw_journeys, list):
        raise ValueError("'journeys' must be a list of journey objects")

    furn_ids = {f.id for f in furniture}
    opening_ids = {o.id for o in openings}
    journeys: list[JourneyModel] = []
    seen_ids: set[str] = set()

    for idx, entry in enumerate(raw_journeys):
        if not isinstance(entry, dict):
            raise ValueError(f"journeys[{idx}] must be an object")
        name = str(entry.get("name") or f"Journey {idx + 1}").strip()
        jid = str(entry.get("id") or _slug(name, f"journey_{idx + 1}")).strip()
        if jid in seen_ids:
            raise ValueError(f"Duplicate journey id: {jid!r}")
        seen_ids.add(jid)

        start = _point2(entry.get("start_mm"), f"Journey {jid} start_mm")
        end = _point2(entry.get("end_mm"), f"Journey {jid} end_mm")
        if math.hypot(start[0] - end[0], start[1] - end[1]) <= geom.EPS:
            raise ValueError(f"Journey {jid!r} start_mm and end_mm must be distinct")

        width_mm = _positive_number(entry.get("width_mm", 750.0), f"Journey {jid} width_mm")
        uncertainty_mm = _non_negative_number(entry.get("uncertainty_mm", 0.0), f"Journey {jid} uncertainty_mm")

        raw_inc = entry.get("include_clearances", [])
        if raw_inc == "all":
            inc_clearances = [f.id for f in furniture if f.clearance_polygon_mm is not None]
        elif isinstance(raw_inc, list):
            inc_clearances = [str(x).strip() for x in raw_inc if str(x).strip()]
            missing = [x for x in inc_clearances if x not in furn_ids]
            if missing:
                raise ValueError(
                    f"Journey {jid!r} include_clearances references unknown furniture id(s): {', '.join(missing)}"
                )
        else:
            raise ValueError(f"Journey {jid!r} include_clearances must be a list of furniture ids or 'all'")

        raw_swings = entry.get("include_door_swings", [])
        if raw_swings == "all":
            inc_swings = [o.id for o in openings if o.swing_zone_polygons_mm]
        elif isinstance(raw_swings, list):
            inc_swings = [str(x).strip() for x in raw_swings if str(x).strip()]
            missing_o = [x for x in inc_swings if x not in opening_ids]
            if missing_o:
                raise ValueError(
                    f"Journey {jid!r} include_door_swings references unknown opening id(s): {', '.join(missing_o)}"
                )
        else:
            raise ValueError(f"Journey {jid!r} include_door_swings must be a list of opening ids or 'all'")

        raw_meas = entry.get("measurements", [])
        if not isinstance(raw_meas, list) or not all(isinstance(m, str) and m.strip() for m in raw_meas):
            raise ValueError(f"Journey {jid!r} measurements must be a list of non-empty strings")

        journeys.append(
            JourneyModel(
                id=jid,
                name=name,
                start_mm=geom.round_pt(start),
                end_mm=geom.round_pt(end),
                width_mm=width_mm,
                uncertainty_mm=uncertainty_mm,
                include_clearances=inc_clearances,
                include_door_swings=inc_swings,
                measurements=[m.strip() for m in raw_meas],
                notes=str(entry.get("notes") or "").strip(),
            )
        )
    return journeys


def parse_house_spec(spec: dict[str, Any], *, units_override: str | None = None) -> CompiledHouse:
    """Validate and compile a raw `house_spec` JSON dictionary into a `CompiledHouse`."""
    if not isinstance(spec, dict):
        raise ValueError("house_spec must be a JSON object")

    version = spec.get("schema_version", SUPPORTED_SCHEMA_VERSION)
    if isinstance(version, bool) or version != SUPPORTED_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported schema_version {version!r}. Expected {SUPPORTED_SCHEMA_VERSION}."
        )

    house_name = spec.get("house_name")
    if not isinstance(house_name, str) or not house_name.strip():
        raise ValueError("house_spec must include a non-empty 'house_name'")

    market = units_mod.market_profile(spec.get("market", "UK"))
    if units_override is not None:
        active_units = units_mod.normalise_units(units_override)
    elif spec.get("units") is not None:
        active_units = units_mod.normalise_units(spec["units"])
    else:
        active_units = market.default_units

    currency = str(spec.get("currency") or market.currency).strip().upper()
    north_deg = _finite_number(spec.get("north_deg", 0.0), "north_deg")
    wall_t = _positive_number(spec.get("wall_thickness_mm", 180.0), "wall_thickness_mm")
    internal_t = _positive_number(spec.get("internal_wall_thickness_mm", 120.0), "internal_wall_thickness_mm")
    ceiling_mm = _positive_number(spec.get("ceiling_mm", 2450.0), "ceiling_mm")

    revision = str(spec.get("revision") or "R1").strip()
    if not revision:
        raise ValueError("revision must be non-empty")
    basis = str(spec.get("basis") or "Parametric house_spec architectural layout").strip()
    option_name = str(spec.get("option_name") or "Proposed layout").strip()

    rooms = _parse_rooms(spec.get("rooms"), ceiling_mm)
    explicit_walls = spec.get("walls") or []
    if not isinstance(explicit_walls, list):
        raise ValueError("'walls' must be a list when provided")
    walls = _build_walls(rooms, explicit_walls, wall_t, internal_t, ceiling_mm)
    openings = _parse_openings(spec.get("openings"), rooms, walls)
    furniture = _parse_furniture(spec.get("furniture"), rooms)
    journeys = _parse_journeys(spec.get("journeys"), furniture, openings)

    # Compute walkable floor GeoJSON for house_routes.py:
    # union of all room interiors + connecting doorway throats - solid wall segments.
    connecting_throats = [
        op.throat_polygon_mm
        for op in openings
        if op.kind in {"door", "archway"} and op.sill_mm <= geom.EPS and op.connects_rooms
    ]
    interior_wall_solids = [
        poly
        for wall in walls
        if wall.kind == "interior"
        for poly in wall.plan_segments_mm
    ]
    walkable_geojson = geom.build_walkable_floor_geojson(
        [r.polygon_mm for r in rooms],
        connecting_throats,
        interior_wall_solids,
    )

    all_pts = [pt for w in walls for pt in w.polygon_mm] + [pt for r in rooms for pt in r.polygon_mm]
    bounds = geom.polygon_bounds(all_pts)
    total_area = round(sum(r.area_m2 for r in rooms), 2)
    total_cost = round(sum(f.price for f in furniture), 2)

    return CompiledHouse(
        schema_version=SUPPORTED_SCHEMA_VERSION,
        house_name=house_name.strip(),
        option_name=option_name,
        revision=revision,
        basis=basis,
        market=market.code,
        units=active_units,
        currency=currency,
        north_deg=north_deg,
        wall_thickness_mm=wall_t,
        internal_wall_thickness_mm=internal_t,
        ceiling_mm=ceiling_mm,
        rooms=rooms,
        walls=walls,
        openings=openings,
        furniture=furniture,
        journeys=journeys,
        bounds_mm=bounds,
        total_area_m2=total_area,
        total_cost=total_cost,
        walkable_floor_geojson=walkable_geojson,
    )
