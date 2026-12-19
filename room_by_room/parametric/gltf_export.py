"""Standard glTF 2.0 3D scene generator with embedded base64 binary buffer.

Generates a self-contained `.gltf` 2.0 JSON file using exact metres in glTF's
right-handed Y-up coordinate system:
    (x_mm, y_mm, z_mm) -> (x_mm / 1000, z_mm / 1000, -y_mm / 1000)

Also exposes `build_scene_primitives(house)` so both the glTF 2.0 exporter and
the offline interactive 3D Canvas viewer share identical multi-part geometry.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import math
import struct
from typing import Any

from room_by_room.parametric import geometry as geom
from room_by_room.parametric.schema import CompiledHouse, FurnitureModel, OpeningModel, RoomModel, WallModel


# Material library: (hex_colour, roughness, metallic, alpha)
MATERIALS: dict[str, tuple[str, float, float, float]] = {
    "wall_ext": ("#e5dfd2", 0.88, 0.0, 1.0),
    "wall_int": ("#ece7dc", 0.88, 0.0, 1.0),
    "wall_cut": ("#163c32", 0.9, 0.0, 1.0),
    "floor_oak": ("#d4bc96", 0.65, 0.0, 1.0),
    "floor_tile": ("#d7d2c6", 0.55, 0.0, 1.0),
    "floor_terracotta": ("#c99c7c", 0.72, 0.0, 1.0),
    "floor_stone": ("#c9c6be", 0.78, 0.0, 1.0),
    "floor_carpet": ("#d9d2c4", 0.92, 0.0, 1.0),
    "floor_slate": ("#9ba4a0", 0.68, 0.0, 1.0),
    "door_wood": ("#c89c62", 0.52, 0.0, 1.0),
    "frame_dark": ("#1f332c", 0.45, 0.1, 1.0),
    "glass": ("#b8d8d6", 0.08, 0.0, 0.34),
    "oak": ("#b8905f", 0.48, 0.0, 1.0),
    "linen": ("#ded5c5", 0.88, 0.0, 1.0),
    "oatmeal": ("#dfd5c2", 0.92, 0.0, 1.0),
    "rattan": ("#c99a5b", 0.55, 0.0, 1.0),
    "cane": ("#d9b278", 0.62, 0.0, 1.0),
    "rust": ("#a6462b", 0.84, 0.0, 1.0),
    "forest": ("#163c32", 0.72, 0.0, 1.0),
    "sage": ("#8fa396", 0.75, 0.0, 1.0),
    "brass": ("#c88a3b", 0.32, 0.75, 1.0),
    "black": ("#242b28", 0.45, 0.2, 1.0),
    "white": ("#f2efe8", 0.55, 0.0, 1.0),
    "worktop": ("#e9e4d9", 0.38, 0.0, 1.0),
    "cabinet": ("#3a574d", 0.6, 0.0, 1.0),
    "appliance": ("#cfd6d3", 0.35, 0.45, 1.0),
}


@dataclass
class PrismPart:
    """An extruded 2D polygon prism in world millimetres."""

    polygon_mm: list[tuple[float, float]]
    z0_mm: float
    z1_mm: float
    material: str
    layer: str  # "floor", "wall", "glazing", "door", "furniture"
    group_id: str
    label: str = ""
    extras: dict[str, Any] | None = None


def _hex_to_rgba_linear(hex_str: str, alpha: float = 1.0) -> list[float]:
    clean = hex_str.lstrip("#")
    srgb = [int(clean[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [
        round(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4, 5)
        for c in srgb
    ]
    return [*lin, round(float(alpha), 4)]


def _local_box_poly(
    centre_mm: tuple[float, float],
    yaw_deg: float,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
) -> list[tuple[float, float]]:
    pts = [
        geom.local_to_world(centre_mm, yaw_deg, x0, y0),
        geom.local_to_world(centre_mm, yaw_deg, x1, y0),
        geom.local_to_world(centre_mm, yaw_deg, x1, y1),
        geom.local_to_world(centre_mm, yaw_deg, x0, y1),
    ]
    return [geom.round_pt(p) for p in geom.ensure_ccw(pts)]


def _circle_poly(
    centre_mm: tuple[float, float],
    radius_mm: float,
    segments: int = 16,
) -> list[tuple[float, float]]:
    cx, cy = centre_mm
    return [
        geom.round_pt(
            (
                cx + radius_mm * math.cos(2.0 * math.pi * i / segments),
                cy + radius_mm * math.sin(2.0 * math.pi * i / segments),
            )
        )
        for i in range(segments)
    ]


def _pick_mat(finishes: dict[str, str], keys: tuple[str, ...], default: str) -> str:
    for key in keys:
        val = finishes.get(key, "").strip().lower()
        if val in MATERIALS:
            return val
    return default


def _furniture_parts(item: FurnitureModel) -> list[PrismPart]:
    """Build detailed multi-part 3D geometry for a furniture item in world millimetres."""
    w, d, h = item.size_mm
    hw, hd = w / 2.0, d / 2.0
    c = item.centre_mm
    yaw = item.yaw_deg
    z_base = item.elevation_mm
    parts: list[PrismPart] = []

    def add_box(x0: float, y0: float, x1: float, y1: float, z0: float, z1: float, mat: str) -> None:
        if x1 <= x0 + 1e-3 or y1 <= y0 + 1e-3 or z1 <= z0 + 1e-3:
            return
        parts.append(
            PrismPart(
                polygon_mm=_local_box_poly(c, yaw, x0, y0, x1, y1),
                z0_mm=z_base + z0,
                z1_mm=z_base + z1,
                material=mat,
                layer="furniture",
                group_id=item.id,
                label=item.name,
            )
        )

    asset = item.asset
    if asset == "dining_table":
        top_mat = _pick_mat(item.finishes, ("top",), "oak")
        leg_mat = _pick_mat(item.finishes, ("legs", "frame"), top_mat)
        top_t = min(45.0, h * 0.08)
        leg_s = min(68.0, min(w, d) * 0.1)
        inset = min(70.0, min(w, d) * 0.1)
        add_box(-hw, -hd, hw, hd, h - top_t, h, top_mat)
        for sx in (-1, 1):
            for sy in (-1, 1):
                lx = sx * (hw - inset - leg_s / 2.0)
                ly = sy * (hd - inset - leg_s / 2.0)
                add_box(lx - leg_s / 2.0, ly - leg_s / 2.0, lx + leg_s / 2.0, ly + leg_s / 2.0, 0.0, h - top_t, leg_mat)

    elif asset == "dining_chair":
        frame_mat = _pick_mat(item.finishes, ("frame",), "oak")
        pad_mat = _pick_mat(item.finishes, ("pad", "cushion"), "linen")
        seat_h = min(float(item.options.get("seat_height_mm", 470.0)), h * 0.6)
        leg_s = min(38.0, min(w, d) * 0.1)
        back_t = min(44.0, d * 0.12)
        # 4 legs
        for sx in (-1, 1):
            for sy in (-1, 1):
                lx = sx * (hw - leg_s / 2.0)
                ly = sy * (hd - leg_s / 2.0)
                add_box(lx - leg_s / 2.0, ly - leg_s / 2.0, lx + leg_s / 2.0, ly + leg_s / 2.0, 0.0, seat_h - 35.0, frame_mat)
        # Seat cushion + backrest along -Y (front is +Y)
        add_box(-hw, -hd, hw, hd, seat_h - 45.0, seat_h, pad_mat)
        add_box(-hw, -hd, hw, -hd + back_t, seat_h, h, frame_mat)

    elif asset in {"rattan_armchair", "block_armchair"}:
        default_frame = "rattan" if asset == "rattan_armchair" else "rust"
        default_cush = "oatmeal" if asset == "rattan_armchair" else "linen"
        frame_mat = _pick_mat(item.finishes, ("frame", "upholstery", "weave"), default_frame)
        cush_mat = _pick_mat(item.finishes, ("cushions", "cushion"), default_cush)
        foot_mat = _pick_mat(item.finishes, ("feet",), "oak")
        seat_h = min(float(item.options.get("seat_height_mm", 460.0)), h * 0.6)
        arm_h = min(float(item.options.get("arm_height_mm", 620.0)), h * 0.85)
        arm_w = min(115.0, w * 0.18)
        back_d = min(145.0, d * 0.22)
        base_z = 90.0
        # 4 feet
        for sx in (-1, 1):
            for sy in (-1, 1):
                lx = sx * (hw - 65.0)
                ly = sy * (hd - 65.0)
                add_box(lx - 26.0, ly - 26.0, lx + 26.0, ly + 26.0, 0.0, base_z, foot_mat)
        # Plinth base, backrest, left/right arms, loose seat cushion
        add_box(-hw, -hd, hw, hd, base_z, seat_h - 90.0, frame_mat)
        add_box(-hw, -hd, hw, -hd + back_d, seat_h - 90.0, h, frame_mat)
        add_box(-hw, -hd + back_d, -hw + arm_w, hd, seat_h - 90.0, arm_h, frame_mat)
        add_box(hw - arm_w, -hd + back_d, hw, hd, seat_h - 90.0, arm_h, frame_mat)
        add_box(-hw + arm_w + 8.0, -hd + back_d + 8.0, hw - arm_w - 8.0, hd - 10.0, seat_h - 90.0, seat_h, cush_mat)

    elif asset == "sideboard":
        body_mat = _pick_mat(item.finishes, ("carcass", "top"), "oak")
        leg_mat = _pick_mat(item.finishes, ("legs",), "black")
        leg_h = min(float(item.options.get("leg_height_mm", 150.0)), h * 0.25)
        add_box(-hw, -hd, hw, hd, leg_h, h, body_mat)
        # Sledge legs near ends
        for sx in (-1, 1):
            lx = sx * (hw - 120.0)
            add_box(lx - 22.0, -hd + 30.0, lx + 22.0, hd - 30.0, 0.0, leg_h, leg_mat)

    elif asset == "side_table":
        top_mat = _pick_mat(item.finishes, ("top",), "oak")
        stem_mat = _pick_mat(item.finishes, ("stem", "legs"), "black")
        r = min(w, d) / 2.0
        parts.append(
            PrismPart(_circle_poly(c, r, 16), z_base + h - 32.0, z_base + h, top_mat, "furniture", item.id, item.name)
        )
        parts.append(
            PrismPart(_circle_poly(c, max(25.0, r * 0.14), 10), z_base + 20.0, z_base + h - 32.0, stem_mat, "furniture", item.id, item.name)
        )
        parts.append(
            PrismPart(_circle_poly(c, r * 0.55, 14), z_base, z_base + 20.0, stem_mat, "furniture", item.id, item.name)
        )

    elif asset in {"kitchen_run", "kitchen_island"}:
        cab_mat = _pick_mat(item.finishes, ("cabinet", "carcass"), "cabinet")
        top_mat = _pick_mat(item.finishes, ("worktop", "top"), "worktop")
        plinth_h = 110.0
        top_t = 40.0
        add_box(-hw + 35.0, -hd + 35.0, hw - 35.0, hd - 35.0, 0.0, plinth_h, "black")
        add_box(-hw + 12.0, -hd + 12.0, hw - 12.0, hd - 12.0, plinth_h, h - top_t, cab_mat)
        add_box(-hw, -hd, hw, hd, h - top_t, h, top_mat)

    elif asset == "fridge":
        body_mat = _pick_mat(item.finishes, ("body", "carcass"), "appliance")
        add_box(-hw, -hd, hw, hd, 0.0, h, body_mat)

    elif asset == "pendant":
        shade_mat = _pick_mat(item.finishes, ("shade",), "brass")
        r = min(w, d) / 2.0
        parts.append(
            PrismPart(_circle_poly(c, r, 14), z_base, z_base + h, shade_mat, "furniture", item.id, item.name)
        )
        ceil_h = float(item.options.get("ceiling_mm", 2450.0))
        if ceil_h > z_base + h + 20.0:
            parts.append(
                PrismPart(_circle_poly(c, 10.0, 8), z_base + h, ceil_h, "black", "furniture", item.id, item.name)
            )

    elif asset == "roller_blind":
        cass_mat = _pick_mat(item.finishes, ("cassette",), "white")
        add_box(-hw, -hd, hw, hd, 0.0, h, cass_mat)

    else:
        mat = _pick_mat(item.finishes, ("primary", "carcass", "frame"), "oak")
        add_box(-hw, -hd, hw, hd, 0.0, h, mat)

    return parts


def build_scene_primitives(house: CompiledHouse) -> list[PrismPart]:
    """Generate all 3D architectural and furniture prisms for a `CompiledHouse`."""
    prisms: list[PrismPart] = []

    # 1. Room floor slabs (top surface exactly at z = 0 mm, thickness 40 mm below floor)
    for room in house.rooms:
        floor_mat = f"floor_{room.floor_finish}"
        if floor_mat not in MATERIALS:
            floor_mat = "floor_oak"
        prisms.append(
            PrismPart(
                polygon_mm=room.polygon_mm,
                z0_mm=-40.0,
                z1_mm=0.0,
                material=floor_mat,
                layer="floor",
                group_id=f"floor_{room.id}",
                label=room.name,
                extras={"kind": "room_floor", "room_id": room.id, "area_m2": room.area_m2},
            )
        )

    # 2. Walls split into clean solid segments around every door and window cutout
    for wall in house.walls:
        mat = "wall_ext" if wall.kind == "exterior" else "wall_int"
        ox, oy = wall.origin_mm[0], wall.origin_mm[1]
        for idx, (u0, u1, z0, z1) in enumerate(wall.solid_segments_mm):
            seg_poly = geom.wall_subbox_polygon((ox, oy), wall.yaw_deg, u0, u1, 0.0, wall.thickness_mm)
            prisms.append(
                PrismPart(
                    polygon_mm=seg_poly,
                    z0_mm=z0,
                    z1_mm=z1,
                    material=mat,
                    layer="wall",
                    group_id=f"{wall.id}_seg_{idx}",
                    label=wall.label,
                    extras={"kind": "wall", "wall_id": wall.id},
                )
            )

    # 3. Door leaves and window glazing panels
    for op in house.openings:
        if op.kind == "window":
            d0 = -op.wall_thickness_mm * 0.44
            d1 = -op.wall_thickness_mm * 0.56
            glass_poly = geom.ensure_ccw(
                [
                    (op.jamb_start_mm[0] + op.inward_normal[0] * d0, op.jamb_start_mm[1] + op.inward_normal[1] * d0),
                    (op.jamb_end_mm[0] + op.inward_normal[0] * d0, op.jamb_end_mm[1] + op.inward_normal[1] * d0),
                    (op.jamb_end_mm[0] + op.inward_normal[0] * d1, op.jamb_end_mm[1] + op.inward_normal[1] * d1),
                    (op.jamb_start_mm[0] + op.inward_normal[0] * d1, op.jamb_start_mm[1] + op.inward_normal[1] * d1),
                ]
            )
            prisms.append(
                PrismPart(
                    polygon_mm=glass_poly,
                    z0_mm=op.sill_mm,
                    z1_mm=op.sill_mm + op.height_mm,
                    material="glass",
                    layer="glazing",
                    group_id=f"glass_{op.id}",
                    label=op.name,
                    extras={"kind": "window_glazing", "opening_id": op.id},
                )
            )
        elif op.kind == "door":
            mat = "glass" if op.door_type == "sliding" else "door_wood"
            layer = "glazing" if op.door_type == "sliding" else "door"
            for idx, leaf_poly in enumerate(op.leaf_polygons_mm):
                prisms.append(
                    PrismPart(
                        polygon_mm=leaf_poly,
                        z0_mm=op.sill_mm,
                        z1_mm=op.sill_mm + op.height_mm,
                        material=mat,
                        layer=layer,
                        group_id=f"door_{op.id}_leaf_{idx}",
                        label=op.name,
                        extras={"kind": "door_leaf", "opening_id": op.id},
                    )
                )
            for idx, fixed_poly in enumerate(op.fixed_panel_polygons_mm):
                prisms.append(
                    PrismPart(
                        polygon_mm=fixed_poly,
                        z0_mm=op.sill_mm,
                        z1_mm=op.sill_mm + op.height_mm,
                        material="glass",
                        layer="glazing",
                        group_id=f"door_{op.id}_fixed_{idx}",
                        label=op.name,
                        extras={"kind": "sliding_fixed_panel", "opening_id": op.id},
                    )
                )

    # 4. Multi-part furniture assemblies
    for item in house.furniture:
        for part in _furniture_parts(item):
            part.extras = {
                "kind": "furniture",
                "id": item.id,
                "sku": item.sku,
                "name": item.name,
                "asset": item.asset,
                "room": item.room_id,
                "size_mm": list(item.size_mm),
                "price": item.price,
            }
            prisms.append(part)

    return prisms


def _point_in_tri(
    p: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
) -> bool:
    def cross(u: tuple[float, float], v: tuple[float, float], w: tuple[float, float]) -> float:
        return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])

    c1 = cross(a, b, p)
    c2 = cross(b, c, p)
    c3 = cross(c, a, p)
    return c1 >= -1e-6 and c2 >= -1e-6 and c3 >= -1e-6


def _triangulate_ccw(poly: list[tuple[float, float]]) -> list[tuple[int, int, int]]:
    """Ear-clipping triangulation for a simple anticlockwise 2D polygon."""
    n = len(poly)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]
    indices = list(range(n))
    tris: list[tuple[int, int, int]] = []
    guard = 0
    while len(indices) > 3 and guard < n * n + 10:
        guard += 1
        ear_found = False
        m = len(indices)
        for i in range(m):
            prev_i = indices[(i - 1) % m]
            curr_i = indices[i]
            next_i = indices[(i + 1) % m]
            a, b, c = poly[prev_i], poly[curr_i], poly[next_i]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-6:
                continue
            if any(_point_in_tri(poly[other], a, b, c) for other in indices if other not in (prev_i, curr_i, next_i)):
                continue
            tris.append((prev_i, curr_i, next_i))
            indices.pop(i)
            ear_found = True
            break
        if not ear_found:
            break
    if len(indices) == 3:
        tris.append((indices[0], indices[1], indices[2]))
    return tris


def _to_gltf_xyz(x_mm: float, y_mm: float, z_mm: float) -> tuple[float, float, float]:
    """Map world millimetres (Z-up) to glTF right-handed Y-up metres."""
    return (x_mm / 1000.0, z_mm / 1000.0, -y_mm / 1000.0)


def _prism_to_mesh_buffers(
    prisms: list[PrismPart],
) -> tuple[list[float], list[float], list[int]]:
    """Triangulate a list of PrismParts sharing one material into flat POSITION/NORMAL/INDEX arrays."""
    positions: list[float] = []
    normals: list[float] = []
    indices: list[int] = []
    v_offset = 0

    for prism in prisms:
        poly = geom.ensure_ccw(prism.polygon_mm)
        n = len(poly)
        if n < 3 or prism.z1_mm <= prism.z0_mm + 1e-4:
            continue
        tris = _triangulate_ccw(poly)
        if not tris:
            continue

        # Top face (normal +Y in glTF)
        top_start = v_offset
        for x, y in poly:
            gx, gy, gz = _to_gltf_xyz(x, y, prism.z1_mm)
            positions.extend((gx, gy, gz))
            normals.extend((0.0, 1.0, 0.0))
        v_offset += n
        for a, b, c in tris:
            indices.extend((top_start + a, top_start + b, top_start + c))

        # Bottom face (normal -Y in glTF, reversed winding)
        bot_start = v_offset
        for x, y in poly:
            gx, gy, gz = _to_gltf_xyz(x, y, prism.z0_mm)
            positions.extend((gx, gy, gz))
            normals.extend((0.0, -1.0, 0.0))
        v_offset += n
        for a, b, c in tris:
            indices.extend((bot_start + a, bot_start + c, bot_start + b))

        # Side quads (each side gets dedicated vertices for crisp flat shading normals)
        for i in range(n):
            j = (i + 1) % n
            x0, y0 = poly[i]
            x1, y1 = poly[j]
            dx, dy = x1 - x0, y1 - y0
            seg_len = math.hypot(dx, dy)
            if seg_len <= 1e-6:
                continue
            # Outward normal in world Z-up is (dy, -dx, 0); in glTF Y-up -> (dy, 0, dx)
            nx, ny, nz = dy / seg_len, 0.0, dx / seg_len
            b0 = _to_gltf_xyz(x0, y0, prism.z0_mm)
            b1 = _to_gltf_xyz(x1, y1, prism.z0_mm)
            t1 = _to_gltf_xyz(x1, y1, prism.z1_mm)
            t0 = _to_gltf_xyz(x0, y0, prism.z1_mm)
            s_start = v_offset
            for vx, vy, vz in (b0, b1, t1, t0):
                positions.extend((vx, vy, vz))
                normals.extend((nx, ny, nz))
            v_offset += 4
            indices.extend((s_start, s_start + 1, s_start + 2, s_start, s_start + 2, s_start + 3))

    return positions, normals, indices


def build_gltf_document(house: CompiledHouse) -> dict[str, Any]:
    """Build a valid glTF 2.0 JSON document with embedded base64 binary geometry buffer."""
    prisms = build_scene_primitives(house)

    # Group prisms by logical node (`group_id`) so furniture/walls/rooms stay addressable in 3D viewers.
    grouped: dict[str, list[PrismPart]] = {}
    for prism in prisms:
        grouped.setdefault(prism.group_id, []).append(prism)

    # Build material table
    used_mat_names = sorted({p.material for p in prisms})
    mat_index_map = {name: idx for idx, name in enumerate(used_mat_names)}
    gltf_materials: list[dict[str, Any]] = []
    for name in used_mat_names:
        hex_col, rough, metal, alpha = MATERIALS.get(name, ("#cccccc", 0.7, 0.0, 1.0))
        entry: dict[str, Any] = {
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": _hex_to_rgba_linear(hex_col, alpha),
                "metallicFactor": round(float(metal), 4),
                "roughnessFactor": round(float(rough), 4),
            },
        }
        if alpha < 0.99:
            entry["alphaMode"] = "BLEND"
            entry["doubleSided"] = True
        gltf_materials.append(entry)

    binary = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    meshes: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []

    def append_bytes(data: bytes, target: int) -> int:
        # Ensure 4-byte alignment per glTF 2.0 specification
        pad = (-len(binary)) % 4
        if pad:
            binary.extend(b"\x00" * pad)
        offset = len(binary)
        binary.extend(data)
        view_idx = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": offset,
                "byteLength": len(data),
                "target": target,
            }
        )
        return view_idx

    for group_id, group_prisms in grouped.items():
        # Sub-group within the node by material so each primitive carries one material
        by_mat: dict[str, list[PrismPart]] = {}
        for p in group_prisms:
            by_mat.setdefault(p.material, []).append(p)

        mesh_primitives: list[dict[str, Any]] = []
        for mat_name, mat_prisms in by_mat.items():
            pos, norm, idx = _prism_to_mesh_buffers(mat_prisms)
            if not idx:
                continue
            v_count = len(pos) // 3
            xs = pos[0::3]
            ys = pos[1::3]
            zs = pos[2::3]

            pos_bytes = struct.pack(f"<{len(pos)}f", *pos)
            norm_bytes = struct.pack(f"<{len(norm)}f", *norm)
            use_u32 = v_count > 65535
            idx_fmt = f"<{len(idx)}I" if use_u32 else f"<{len(idx)}H"
            idx_comp = 5125 if use_u32 else 5123
            idx_bytes = struct.pack(idx_fmt, *idx)

            pos_bv = append_bytes(pos_bytes, 34962)  # ARRAY_BUFFER
            norm_bv = append_bytes(norm_bytes, 34962)
            idx_bv = append_bytes(idx_bytes, 34963)  # ELEMENT_ARRAY_BUFFER

            pos_acc = len(accessors)
            accessors.append(
                {
                    "bufferView": pos_bv,
                    "componentType": 5126,  # FLOAT
                    "count": v_count,
                    "type": "VEC3",
                    "min": [round(min(xs), 6), round(min(ys), 6), round(min(zs), 6)],
                    "max": [round(max(xs), 6), round(max(ys), 6), round(max(zs), 6)],
                }
            )
            norm_acc = len(accessors)
            accessors.append(
                {
                    "bufferView": norm_bv,
                    "componentType": 5126,
                    "count": v_count,
                    "type": "VEC3",
                }
            )
            idx_acc = len(accessors)
            accessors.append(
                {
                    "bufferView": idx_bv,
                    "componentType": idx_comp,
                    "count": len(idx),
                    "type": "SCALAR",
                    "min": [min(idx)],
                    "max": [max(idx)],
                }
            )
            mesh_primitives.append(
                {
                    "attributes": {"POSITION": pos_acc, "NORMAL": norm_acc},
                    "indices": idx_acc,
                    "material": mat_index_map[mat_name],
                }
            )

        if not mesh_primitives:
            continue
        mesh_idx = len(meshes)
        label = group_prisms[0].label or group_id
        meshes.append({"name": label, "primitives": mesh_primitives})
        node: dict[str, Any] = {"name": label, "mesh": mesh_idx}
        if group_prisms[0].extras:
            node["extras"] = group_prisms[0].extras
        nodes.append(node)

    b64_uri = "data:application/octet-stream;base64," + base64.b64encode(bytes(binary)).decode("ascii")
    return {
        "asset": {
            "version": "2.0",
            "generator": "Room by Room Parametric Compiler",
            "extras": {
                "house_name": house.house_name,
                "option_name": house.option_name,
                "revision": house.revision,
                "units": "metres",
            },
        },
        "scene": 0,
        "scenes": [{"name": house.house_name, "nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": gltf_materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(binary), "uri": b64_uri}],
    }
