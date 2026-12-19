"""Native FreeCAD (`build_freecad.py`) and Blender (`build_blender.py`) script generators.

- `generate_freecad_script(house)` emits a standalone Python script runnable via
  `freecadcmd build_freecad.py` or FreeCAD MCP `execute_code`. It builds editable
  Part::Box + Part::Cut walls using the conventions of
  `skills/freecad-renovation/scripts/wall_openings.py`, floor slabs, furniture
  footprint proxies, IFC4 export, and JSON geometry read-back.
- `generate_blender_script(house)` emits a standalone Python script runnable via
  `blender --background --python build_blender.py` or Blender MCP
  `execute_blender_code`. It constructs the architectural shell in metres, imports
  `room_assets` (`skills/blender-interiors/scripts/room_assets`) to build and
  measure every furniture item at exact millimetres/yaw, sets natural daylight and
  named cameras, and writes a JSON read-back report.
"""

from __future__ import annotations

import json
import math
from typing import Any

from room_by_room.parametric import geometry as geom
from room_by_room.parametric.schema import CompiledHouse


def _freecad_spec_payload(house: CompiledHouse) -> dict[str, Any]:
    return {
        "house_name": house.house_name,
        "option_name": house.option_name,
        "revision": house.revision,
        "units": "mm",
        "rooms": [
            {
                "id": r.id,
                "name": r.name,
                "polygon_mm": [[round(x, 3), round(y, 3)] for x, y in r.polygon_mm],
                "ceiling_mm": r.ceiling_mm,
                "area_m2": r.area_m2,
            }
            for r in house.rooms
        ],
        "walls": [
            {
                "id": w.id,
                "label": w.label,
                "origin_mm": list(w.origin_mm),
                "yaw_deg": w.yaw_deg,
                "length_mm": w.length_mm,
                "thickness_mm": w.thickness_mm,
                "height_mm": w.height_mm,
                "openings": [
                    [
                        round(op.offset_along_wall_mm, 3),
                        round(op.width_mm, 3),
                        round(op.sill_mm, 3),
                        round(op.height_mm, 3),
                    ]
                    for op in w.openings
                ],
            }
            for w in house.walls
        ],
        "furniture": [
            {
                "id": f.id,
                "sku": f.sku,
                "name": f.name,
                "asset": f.asset,
                "room_id": f.room_id,
                "centre_mm": list(f.centre_mm),
                "size_mm": list(f.size_mm),
                "elevation_mm": f.elevation_mm,
                "yaw_deg": f.yaw_deg,
                "permission": f.permission,
            }
            for f in house.furniture
        ],
    }


def generate_freecad_script(house: CompiledHouse) -> str:
    """Return a clean, runnable FreeCAD Python builder script for `house`."""
    spec_json = json.dumps(_freecad_spec_payload(house), indent=2)
    return f'''"""Auto-generated FreeCAD renovation builder for {house.house_name} ({house.option_name}).

Run headless via:
    freecadcmd build_freecad.py
or execute directly inside FreeCAD MCP `execute_code`.

Uses editable Part::Box + Part::Cut walls following the conventions of
`skills/freecad-renovation/scripts/wall_openings.py`, exports IFC4 and `.FCStd`,
and writes verified geometry read-back to `freecad_readback.json`.
"""

from __future__ import annotations

import json
from math import isfinite
import os
from pathlib import Path
import re
import sys

import FreeCAD as App
import Part

HOUSE_DATA = json.loads(r"""{spec_json}""")


def _find_repo_scripts() -> Path | None:
    candidates = []
    if os.environ.get("ROOM_BY_ROOM_ROOT"):
        candidates.append(Path(os.environ["ROOM_BY_ROOM_ROOT"]) / "skills/freecad-renovation/scripts")
    here = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
    for parent in [here, *here.parents]:
        candidates.append(parent / "skills/freecad-renovation/scripts")
    for path in candidates:
        if (path / "wall_openings.py").is_file():
            return path
    return None


_SCRIPTS_DIR = _find_repo_scripts()
if _SCRIPTS_DIR is not None and str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

try:
    from wall_openings import build_wall, solid_spans
except ImportError:
    def build_wall(doc, name, origin, yaw, length, thickness, height, openings=()):
        """Fallback editable straight wall matching skills/freecad-renovation/scripts/wall_openings.py."""
        openings = list(openings)
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
            raise ValueError("Use a stable FreeCAD object name for the wall")
        if len(origin) != 3 or not all(isfinite(v) for v in (*origin, yaw, length, thickness, height)):
            raise ValueError("Supply finite wall dimensions, origin and yaw")
        if min(length, thickness, height) <= 0:
            raise ValueError("Wall dimensions must be positive")
        names = [f"{{name}}Blank"] if openings else []
        frame = App.Placement(App.Vector(*origin), App.Rotation(App.Vector(0, 0, 1), yaw))
        wall = doc.addObject("Part::Box", names[0] if openings else name)
        wall.Length, wall.Width, wall.Height = length, thickness, height
        wall.Placement = frame
        for i, (offset, width, sill, rise) in enumerate(openings, 1):
            tool = doc.addObject("Part::Box", f"{{name}}Opening{{i}}")
            tool.Length, tool.Width, tool.Height = width, thickness + 2, rise
            tool.Placement = frame.multiply(App.Placement(App.Vector(offset, -1, sill), App.Rotation()))
            cut = doc.addObject("Part::Cut", name if i == len(openings) else f"{{name}}Cut{{i}}")
            cut.Base, cut.Tool = wall, tool
            if getattr(wall, "ViewObject", None) is not None:
                wall.ViewObject.Visibility = False
            if getattr(tool, "ViewObject", None) is not None:
                tool.ViewObject.Visibility = False
            wall = cut
        doc.recompute()
        return wall

    def solid_spans(wall, origin, yaw, length, thickness, level):
        frame = App.Placement(App.Vector(*origin), App.Rotation(App.Vector(0, 0, 1), yaw))
        start = frame.multVec(App.Vector(-1, thickness / 2, level))
        end = frame.multVec(App.Vector(length + 1, thickness / 2, level))
        section = wall.Shape.common(Part.makeLine(start, end))
        inverse = frame.inverse()
        return sorted(sorted(inverse.multVec(v.Point).x for v in edge.Vertexes) for edge in section.Edges)


def _safe_fc_name(raw: str, prefix: str = "Obj") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", raw).strip("_")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"{{prefix}}_{{cleaned}}" if cleaned else prefix
    return cleaned


def build_house_document(output_dir: Path | None = None) -> dict:
    """Build the FreeCAD document, export IFC4/.FCStd, and return verified geometry read-back."""
    out = (output_dir or (Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd())).resolve()
    out.mkdir(parents=True, exist_ok=True)
    doc_name = _safe_fc_name(HOUSE_DATA["house_name"], "House")
    doc = App.newDocument(doc_name)

    export_objects = []
    wall_reports = []
    floor_reports = []
    furniture_reports = []

    # 1. Floor slabs (finished floor level at z = 0 mm, slab thickness 40 mm downward)
    for room in HOUSE_DATA["rooms"]:
        pts = [App.Vector(x, y, 0.0) for x, y in room["polygon_mm"]]
        pts.append(pts[0])
        wire = Part.makePolygon(pts)
        face = Part.Face(wire)
        slab_shape = face.extrude(App.Vector(0.0, 0.0, -40.0))
        obj = doc.addObject("Part::Feature", _safe_fc_name(f"Floor_{{room['id']}}", "Floor"))
        obj.Label = f"Floor | {{room['name']}}"
        obj.Shape = slab_shape
        export_objects.append(obj)
        floor_reports.append({{
            "id": room["id"],
            "name": room["name"],
            "area_m2": round(face.Area / 1_000_000.0, 3),
            "valid": bool(obj.Shape.isValid()),
        }})

    # 2. Editable walls with cut openings
    for w in HOUSE_DATA["walls"]:
        wall_obj = build_wall(
            doc,
            w["id"],
            tuple(w["origin_mm"]),
            float(w["yaw_deg"]),
            float(w["length_mm"]),
            float(w["thickness_mm"]),
            float(w["height_mm"]),
            [tuple(op) for op in w["openings"]],
        )
        wall_obj.Label = w["label"]
        export_objects.append(wall_obj)
        bb = wall_obj.Shape.BoundBox
        mid_spans = solid_spans(
            wall_obj,
            tuple(w["origin_mm"]),
            float(w["yaw_deg"]),
            float(w["length_mm"]),
            float(w["thickness_mm"]),
            min(1200.0, float(w["height_mm"]) * 0.5),
        )
        wall_reports.append({{
            "id": w["id"],
            "valid": bool(wall_obj.Shape.isValid()),
            "volume_mm3": round(float(wall_obj.Shape.Volume), 1),
            "bound_box_mm": [
                round(bb.XMin, 1), round(bb.YMin, 1), round(bb.ZMin, 1),
                round(bb.XMax, 1), round(bb.YMax, 1), round(bb.ZMax, 1),
            ],
            "solid_spans_at_1200mm": [[round(a, 1), round(b, 1)] for a, b in mid_spans],
        }})

    # 3. Furniture footprint proxies placed at exact millimetres and yaw
    for item in HOUSE_DATA["furniture"]:
        w_mm, d_mm, h_mm = (float(v) for v in item["size_mm"])
        cx, cy = (float(v) for v in item["centre_mm"])
        z0 = float(item["elevation_mm"])
        yaw = float(item["yaw_deg"])
        proxy = doc.addObject("Part::Box", _safe_fc_name(f"Furn_{{item['id']}}", "Furn"))
        proxy.Label = f"{{item['name']}} [{{item['sku']}}]"
        proxy.Length = w_mm
        proxy.Width = d_mm
        proxy.Height = h_mm
        centre_frame = App.Placement(App.Vector(cx, cy, z0), App.Rotation(App.Vector(0, 0, 1), yaw))
        local_shift = App.Placement(App.Vector(-w_mm / 2.0, -d_mm / 2.0, 0.0), App.Rotation())
        proxy.Placement = centre_frame.multiply(local_shift)
        for prop_name, prop_val in (
            ("SKU", item["sku"]),
            ("Asset", item["asset"]),
            ("Room", item["room_id"]),
            ("Permission", item["permission"]),
        ):
            proxy.addProperty("App::PropertyString", prop_name, "RoomByRoom")
            setattr(proxy, prop_name, str(prop_val))
        export_objects.append(proxy)

    doc.recompute()

    for item in HOUSE_DATA["furniture"]:
        proxy = doc.getObject(_safe_fc_name(f"Furn_{{item['id']}}", "Furn"))
        bb = proxy.Shape.BoundBox
        furniture_reports.append({{
            "id": item["id"],
            "sku": item["sku"],
            "name": item["name"],
            "requested_size_mm": item["size_mm"],
            "bound_box_mm": [
                round(bb.XMin, 1), round(bb.YMin, 1), round(bb.ZMin, 1),
                round(bb.XMax, 1), round(bb.YMax, 1), round(bb.ZMax, 1),
            ],
            "valid": bool(proxy.Shape.isValid()),
        }})

    fcstd_path = out / "scene.FCStd"
    doc.saveAs(str(fcstd_path))

    ifc_path = out / "scene.ifc"
    ifc_status = "skipped"
    try:
        import importIFC

        importIFC.export(export_objects, str(ifc_path))
        ifc_status = "exported"
    except Exception as exc:
        ifc_status = f"unavailable: {{exc}}"

    report = {{
        "house_name": HOUSE_DATA["house_name"],
        "option_name": HOUSE_DATA["option_name"],
        "revision": HOUSE_DATA["revision"],
        "units": "mm",
        "fcstd_path": str(fcstd_path),
        "ifc_path": str(ifc_path),
        "ifc_status": ifc_status,
        "floors": floor_reports,
        "walls": wall_reports,
        "furniture": furniture_reports,
    }}
    report_path = out / "freecad_readback.json"
    report_path.write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    result = build_house_document()
    print(json.dumps({{
        "house_name": result["house_name"],
        "walls": len(result["walls"]),
        "furniture": len(result["furniture"]),
        "ifc_status": result["ifc_status"],
    }}, indent=2))
'''


def _blender_spec_payload(house: CompiledHouse) -> dict[str, Any]:
    min_x, min_y, max_x, max_y = house.bounds_mm
    cx = (min_x + max_x) / 2.0
    cy = (min_y + max_y) / 2.0

    # Entry eye-level camera point
    entry_x, entry_y = min_x + (max_x - min_x) * 0.16, min_y + (max_y - min_y) * 0.25
    if house.journeys:
        entry_x, entry_y = house.journeys[0].start_mm

    # Seated eye-level camera point
    seat_x, seat_y, seat_target = cx, cy - 1000.0, [cx, cy, 1050.0]
    for item in house.furniture:
        if item.asset in {"rattan_armchair", "block_armchair", "dining_chair"}:
            seat_x, seat_y = item.centre_mm
            fx, fy = item.front_vector
            seat_target = [round(seat_x + fx * 1800.0, 1), round(seat_y + fy * 1800.0, 1), 1080.0]
            break

    wall_blocks = []
    for w in house.walls:
        ox, oy = w.origin_mm[0], w.origin_mm[1]
        for idx, (u0, u1, z0, z1) in enumerate(w.solid_segments_mm):
            poly = geom.wall_subbox_polygon((ox, oy), w.yaw_deg, u0, u1, 0.0, w.thickness_mm)
            wall_blocks.append({
                "name": f"{w.id}_seg_{idx}",
                "poly_mm": [[round(x, 2), round(y, 2)] for x, y in poly],
                "z0_mm": round(z0, 2),
                "z1_mm": round(z1, 2),
                "kind": w.kind,
            })

    glazing_blocks = []
    door_blocks = []
    for op in house.openings:
        if op.kind == "window":
            d0, d1 = -op.wall_thickness_mm * 0.44, -op.wall_thickness_mm * 0.56
            poly = geom.ensure_ccw([
                (op.jamb_start_mm[0] + op.inward_normal[0] * d0, op.jamb_start_mm[1] + op.inward_normal[1] * d0),
                (op.jamb_end_mm[0] + op.inward_normal[0] * d0, op.jamb_end_mm[1] + op.inward_normal[1] * d0),
                (op.jamb_end_mm[0] + op.inward_normal[0] * d1, op.jamb_end_mm[1] + op.inward_normal[1] * d1),
                (op.jamb_start_mm[0] + op.inward_normal[0] * d1, op.jamb_start_mm[1] + op.inward_normal[1] * d1),
            ])
            glazing_blocks.append({
                "name": f"Glazing_{op.id}",
                "poly_mm": [[round(x, 2), round(y, 2)] for x, y in poly],
                "z0_mm": round(op.sill_mm, 2),
                "z1_mm": round(op.sill_mm + op.height_mm, 2),
            })
        elif op.kind == "door":
            target_list = glazing_blocks if op.door_type == "sliding" else door_blocks
            for idx, leaf_poly in enumerate(op.leaf_polygons_mm):
                target_list.append({
                    "name": f"Door_{op.id}_leaf_{idx}",
                    "poly_mm": [[round(x, 2), round(y, 2)] for x, y in leaf_poly],
                    "z0_mm": round(op.sill_mm, 2),
                    "z1_mm": round(op.sill_mm + op.height_mm, 2),
                })
            for idx, fixed_poly in enumerate(op.fixed_panel_polygons_mm):
                glazing_blocks.append({
                    "name": f"Door_{op.id}_fixed_{idx}",
                    "poly_mm": [[round(x, 2), round(y, 2)] for x, y in fixed_poly],
                    "z0_mm": round(op.sill_mm, 2),
                    "z1_mm": round(op.sill_mm + op.height_mm, 2),
                })

    return {
        "house_name": house.house_name,
        "option_name": house.option_name,
        "revision": house.revision,
        "north_deg": house.north_deg,
        "bounds_mm": [round(v, 2) for v in house.bounds_mm],
        "ceiling_mm": house.ceiling_mm,
        "rooms": [
            {
                "id": r.id,
                "name": r.name,
                "floor_finish": r.floor_finish,
                "polygon_mm": [[round(x, 2), round(y, 2)] for x, y in r.polygon_mm],
                "ceiling_mm": r.ceiling_mm,
            }
            for r in house.rooms
        ],
        "wall_blocks": wall_blocks,
        "glazing_blocks": glazing_blocks,
        "door_blocks": door_blocks,
        "furniture": [
            {
                "id": f.id,
                "sku": f.sku,
                "name": f.name,
                "asset": f.asset,
                "room_id": f.room_id,
                "centre_mm": [round(f.centre_mm[0], 2), round(f.centre_mm[1], 2)],
                "size_mm": [round(v, 2) for v in f.size_mm],
                "elevation_mm": round(f.elevation_mm, 2),
                "yaw_deg": round(f.yaw_deg, 2),
                "finishes": dict(f.finishes),
                "options": dict(f.options),
            }
            for f in house.furniture
        ],
        "cameras": {
            "centre_mm": [round(cx, 1), round(cy, 1)],
            "entry_mm": [round(entry_x, 1), round(entry_y, 1), 1600.0],
            "entry_target_mm": [round(cx, 1), round(cy, 1), 1150.0],
            "seated_mm": [round(seat_x, 1), round(seat_y, 1), 1150.0],
            "seated_target_mm": seat_target,
        },
    }


def generate_blender_script(house: CompiledHouse) -> str:
    """Return a clean, runnable Blender Python builder script for `house`."""
    spec_json = json.dumps(_blender_spec_payload(house), indent=2)
    return f'''"""Auto-generated Blender interior builder for {house.house_name} ({house.option_name}).

Run headless via:
    blender --background --python build_blender.py
or execute directly inside Blender MCP `execute_blender_code`.

Builds the architectural shell in exact metres, imports `room_assets` from
`skills/blender-interiors/scripts/room_assets` to place and measure every
furniture item, configures natural daylight plus named overhead and eye-level
cameras, and writes `blender_readback.json`.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import sys

import bpy
from mathutils import Vector

HOUSE_DATA = json.loads(r"""{spec_json}""")


def _find_room_assets_parent() -> Path:
    candidates = []
    if os.environ.get("ROOM_BY_ROOM_ROOT"):
        candidates.append(Path(os.environ["ROOM_BY_ROOM_ROOT"]) / "skills/blender-interiors/scripts")
    here = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
    for parent in [here, *here.parents]:
        candidates.append(parent / "skills/blender-interiors/scripts")
    for path in candidates:
        if (path / "room_assets/__init__.py").is_file():
            return path
    raise FileNotFoundError(
        "Could not locate skills/blender-interiors/scripts/room_assets. "
        "Set ROOM_BY_ROOM_ROOT to the repository checkout path."
    )


_ASSETS_SCRIPTS = _find_room_assets_parent()
if str(_ASSETS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_ASSETS_SCRIPTS))

import room_assets
from room_assets import parts as ra_parts


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0


def _ensure_material(name: str, hex_colour: str, roughness: float = 0.7, alpha: float = 1.0):
    found = bpy.data.materials.get(name)
    if found is not None:
        return found
    mat = bpy.data.materials.new(name)
    if getattr(mat, "node_tree", None) is None:
        mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    rgb = ra_parts.linear(hex_colour)
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    if alpha < 0.99:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
    mat.diffuse_color = (*rgb, alpha)
    return mat


def _add_extruded_poly(name: str, poly_mm: list, z0_mm: float, z1_mm: float, mat, collection_name: str):
    outline = [(x / 1000.0, y / 1000.0) for x, y in poly_mm]
    n = len(outline)
    z0, z1 = z0_mm / 1000.0, z1_mm / 1000.0
    verts = [(x, y, z0) for x, y in outline] + [(x, y, z1) for x, y in outline]
    faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    ra_parts.collection(collection_name).objects.link(obj)
    return obj


def _custom_kitchen_unit(root, size, finishes, **_options):
    w, d, h = size
    hw, hd = w / 2.0, d / 2.0
    plinth = min(0.11, h * 0.14)
    top_t = min(0.04, h * 0.06)
    cab = finishes.get("cabinet", "white")
    top = finishes.get("worktop", "oak")
    ra_parts.box(root, "plinth", -hw + 0.03, -hd + 0.03, 0.0, hw - 0.03, hd - 0.03, plinth, "black")
    ra_parts.box(root, "carcass", -hw + 0.01, -hd + 0.01, plinth, hw - 0.01, hd - 0.01, h - top_t, cab)
    ra_parts.box(root, "worktop", -hw, -hd, h - top_t, hw, hd, h, top, bevel=0.004)


def _custom_block(root, size, finishes, **_options):
    w, d, h = size
    hw, hd = w / 2.0, d / 2.0
    finish = finishes.get("primary", "oak")
    ra_parts.box(root, "body", -hw, -hd, 0.0, hw, hd, h, finish, bevel=0.006)


def _fits_catalogue(kind: str, size_mm: list[float]) -> bool:
    entry = room_assets.ASSETS.get(kind)
    if entry is None:
        return False
    low = entry["size"]["min"]
    high = entry["size"]["max"]
    return all(lo <= val <= hi for val, lo, hi in zip(size_mm, low, high))


def _place_furniture_item(item: dict) -> dict:
    kind = item["asset"]
    size_mm = [float(v) for v in item["size_mm"]]
    yaw_deg = float(item["yaw_deg"])
    collection = f"Furniture | {{item['room_id']}}"
    tags = {{
        "furnishing_room": item["room_id"],
        "shopping_ref": item["sku"],
        "parametric_id": item["id"],
    }}
    obj_name = f"{{item['sku']}} {{item['name']}}"
    if obj_name in bpy.data.objects:
        obj_name = f"{{obj_name}} ({{item['id']}})"

    use_catalogue = False
    if kind in room_assets.ASSETS:
        if _fits_catalogue(kind, size_mm):
            use_catalogue = True
        elif kind == "dining_table" and _fits_catalogue(kind, [size_mm[1], size_mm[0], size_mm[2]]):
            # room_assets dining_table expects narrower width along local X and longer depth along local Y.
            size_mm = [size_mm[1], size_mm[0], size_mm[2]]
            yaw_deg += 90.0
            use_catalogue = True

    if use_catalogue:
        entry = room_assets.ASSETS[kind]
        valid_finishes = {{
            k: v for k, v in item.get("finishes", {{}}).items()
            if k in entry["finishes"] and v in ra_parts.PALETTE
        }}
        valid_options = {{
            k: v for k, v in item.get("options", {{}}).items()
            if k in entry["options"]
        }}
        if kind == "pendant":
            ceil_mm = float(HOUSE_DATA.get("ceiling_mm", 2450.0))
            valid_options.setdefault("ceiling_mm", ceil_mm)
            valid_options.setdefault("underside_mm", min(float(item.get("elevation_mm", 1800.0)), ceil_mm - size_mm[2] - 80.0))
        elif kind == "roller_blind":
            valid_options.setdefault("head_mm", max(float(item.get("elevation_mm", 2060.0)), size_mm[2] + 100.0))
        root = room_assets.build(
            kind,
            obj_name,
            size_mm=size_mm,
            collection=collection,
            finishes=valid_finishes or None,
            tags=tags,
            **valid_options,
        )
        floor_m = 0.0
    else:
        builder = _custom_kitchen_unit if kind in {{"kitchen_run", "kitchen_island"}} else _custom_block
        finishes = {{"cabinet": "white", "worktop": "oak", "primary": "white" if kind == "fridge" else "oak"}}
        root = room_assets.build_custom(
            builder,
            obj_name,
            size_mm=size_mm,
            collection=collection,
            finishes=finishes,
            tags=tags,
        )
        floor_m = float(item.get("elevation_mm", 0.0)) / 1000.0

    centre_m = (float(item["centre_mm"][0]) / 1000.0, float(item["centre_mm"][1]) / 1000.0)
    room_assets.place(root, centre_m=centre_m, yaw_deg=yaw_deg, floor_m=floor_m)
    return room_assets.measure(root)


def _add_camera(name: str, location_m: tuple, target_m: tuple, lens_mm: float = 28.0, ortho_scale: float | None = None):
    cam_data = bpy.data.cameras.new(name)
    if ortho_scale is not None:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho_scale
    else:
        cam_data.lens = lens_mm
    cam_obj = bpy.data.objects.new(name, cam_data)
    ra_parts.collection("Cameras").objects.link(cam_obj)
    cam_obj.location = Vector(location_m)
    direction = Vector(target_m) - Vector(location_m)
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return cam_obj


def _setup_lighting() -> None:
    world = bpy.data.worlds.new("Daylight World")
    bpy.context.scene.world = world
    if getattr(world, "node_tree", None) is None:
        world.use_nodes = True
    bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
    if bg is not None:
        bg.inputs["Color"].default_value = (0.85, 0.90, 0.96, 1.0)
        bg.inputs["Strength"].default_value = 0.65

    sun_data = bpy.data.lights.new("Natural Daylight Sun", type="SUN")
    sun_data.energy = 3.2
    sun_data.color = (1.0, 0.96, 0.90)
    sun_obj = bpy.data.objects.new("Natural Daylight Sun", sun_data)
    ra_parts.collection("Lighting").objects.link(sun_obj)
    az = math.radians(150.0 - float(HOUSE_DATA.get("north_deg", 0.0)))
    sun_obj.rotation_euler = (math.radians(48.0), 0.0, az)


def build_blender_scene(output_dir: Path | None = None, save_blend: bool = False) -> dict:
    """Build the full furnished Blender scene and write `blender_readback.json`."""
    out = (output_dir or (Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd())).resolve()
    out.mkdir(parents=True, exist_ok=True)
    _clear_scene()

    wall_ext_mat = _ensure_material("Arch | Wall Exterior", "#E5DFD2", roughness=0.88)
    wall_int_mat = _ensure_material("Arch | Wall Interior", "#ECE7DC", roughness=0.88)
    glass_mat = _ensure_material("Arch | Glazing", "#B8D8D6", roughness=0.05, alpha=0.22)
    door_mat = _ensure_material("Arch | Door Timber", "#C89C62", roughness=0.52)

    floor_colours = {{
        "oak": "#D4BC96",
        "tile": "#D7D2C6",
        "terracotta": "#C99C7C",
        "stone": "#C9C6BE",
        "carpet": "#D9D2C4",
        "slate": "#9BA4A0",
    }}

    # 1. Room floors
    for room in HOUSE_DATA["rooms"]:
        hex_c = floor_colours.get(room["floor_finish"], "#D4BC96")
        fmat = _ensure_material(f"Arch | Floor {{room['floor_finish']}}", hex_c, roughness=0.68)
        _add_extruded_poly(f"Floor_{{room['id']}}", room["polygon_mm"], -40.0, 0.0, fmat, "Architecture | Shell")

    # 2. Walls with openings, glazing and door leaves
    for blk in HOUSE_DATA["wall_blocks"]:
        wmat = wall_ext_mat if blk["kind"] == "exterior" else wall_int_mat
        _add_extruded_poly(blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], wmat, "Architecture | Shell")
    for blk in HOUSE_DATA["glazing_blocks"]:
        _add_extruded_poly(blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], glass_mat, "Architecture | Glazing")
    for blk in HOUSE_DATA["door_blocks"]:
        _add_extruded_poly(blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], door_mat, "Architecture | Doors")

    # 3. Furniture assets via room_assets with exact tolerance read-back
    asset_reports = [_place_furniture_item(item) for item in HOUSE_DATA["furniture"]]

    # 4. Natural daylight and named architectural cameras
    _setup_lighting()
    b0, b1, b2, b3 = [v / 1000.0 for v in HOUSE_DATA["bounds_mm"]]
    cx, cy = (b0 + b2) / 2.0, (b1 + b3) / 2.0
    span = max(b2 - b0, b3 - b1, 4.0)
    cams = HOUSE_DATA["cameras"]

    cam_over = _add_camera("Cam_Overhead_Plan", (cx, cy, span * 2.0), (cx, cy, 0.0), ortho_scale=span * 1.25)
    cam_iso = _add_camera("Cam_Isometric", (cx - span * 0.9, cy - span * 0.9, span * 0.85), (cx, cy, 0.8), lens_mm=35.0)
    cam_entry = _add_camera(
        "Cam_EyeLevel_Entry",
        tuple(v / 1000.0 for v in cams["entry_mm"]),
        tuple(v / 1000.0 for v in cams["entry_target_mm"]),
        lens_mm=24.0,
    )
    cam_seated = _add_camera(
        "Cam_Seated_View",
        tuple(v / 1000.0 for v in cams["seated_mm"]),
        tuple(v / 1000.0 for v in cams["seated_target_mm"]),
        lens_mm=26.0,
    )
    bpy.context.scene.camera = cam_iso

    blend_path = out / "scene.blend"
    if save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

    report = {{
        "house_name": HOUSE_DATA["house_name"],
        "option_name": HOUSE_DATA["option_name"],
        "revision": HOUSE_DATA["revision"],
        "units": "mm",
        "shell_walls": len(HOUSE_DATA["wall_blocks"]),
        "cameras": [cam_over.name, cam_iso.name, cam_entry.name, cam_seated.name],
        "all_within_tolerance": all(r["within_tolerance"] for r in asset_reports),
        "assets": asset_reports,
    }}
    (out / "blender_readback.json").write_text(json.dumps(report, indent=2) + "\\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    result = build_blender_scene(save_blend=("--save-blend" in sys.argv))
    print(json.dumps({{
        "house_name": result["house_name"],
        "asset_count": len(result["assets"]),
        "all_within_tolerance": result["all_within_tolerance"],
        "cameras": result["cameras"],
    }}, indent=2))
'''
