"""Main entry point for compiling a declarative `house_spec` JSON into all deliverables.

Produces:
- `plan.svg`: Publication-grade dimensioned 2D Architectural SVG Floor Plan
- `scene.gltf`: Valid glTF 2.0 3D model with embedded base64 geometry buffer
- `model.ifc`: Standards-compliant ISO-10303-21 IFC4 BIM file (zero external dependencies)
- `viewer_3d.html`: Self-contained offline interactive Canvas 2D software 3D viewer
- `routes.routes.json`: Route study strictly compatible with `room_by_room/house_routes.py`
- `build_freecad.py`: Standalone FreeCAD editable-wall builder with IFC4 and JSON read-back
- `build_blender.py`: Standalone Blender builder using `room_assets`, daylight and cameras
- `manifest.json`: Structured compilation report and file index
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from room_by_room import units as units_mod
from room_by_room.parametric.cad_scripts import generate_blender_script, generate_freecad_script
from room_by_room.parametric.gltf_export import build_gltf_document
from room_by_room.parametric.ifc4 import export_ifc4
from room_by_room.parametric.routes import build_routes_study, evaluate_routes
from room_by_room.parametric.schema import CompiledHouse, parse_house_spec
from room_by_room.parametric.svg_plan import render_plan_svg
from room_by_room.parametric.viewer_3d import render_viewer_html


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def _build_manifest(
    house: CompiledHouse,
    route_results: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    rooms_payload = [
        {
            "id": r.id,
            "name": r.name,
            "category": r.category,
            "floor_finish": r.floor_finish,
            "area_m2": r.area_m2,
            "area_formatted": units_mod.format_area(r.area_m2, house.units),
            "width_mm": round(r.width_mm, 1),
            "depth_mm": round(r.depth_mm, 1),
            "ceiling_mm": round(r.ceiling_mm, 1),
            "dimensions_mm": [round(r.width_mm, 1), round(r.depth_mm, 1), round(r.ceiling_mm, 1)],
            "bounds_mm": [round(v, 1) for v in r.bounds_mm],
        }
        for r in house.rooms
    ]

    furniture_payload = [
        {
            "id": f.id,
            "sku": f.sku,
            "name": f.name,
            "asset": f.asset,
            "room": house.room_by_id(f.room_id).name if house.room_by_id(f.room_id) else f.room_id,
            "room_id": f.room_id,
            "centre_mm": [round(f.centre_mm[0], 1), round(f.centre_mm[1], 1)],
            "size_mm": [round(v, 1) for v in f.size_mm],
            "dimensions": units_mod.format_dimensions_3d(f.size_mm, house.units),
            "yaw_deg": round(f.yaw_deg, 1),
            "price": f.price,
            "permission": f.permission,
            "notes": f.notes,
        }
        for f in house.furniture
    ]

    files = {
        "plan_svg": "plan.svg",
        "viewer_3d_html": "viewer_3d.html",
        "scene_gltf": "scene.gltf",
        "model_ifc": "model.ifc",
        "routes_json": "routes.routes.json",
        "freecad_script": "build_freecad.py",
        "blender_script": "build_blender.py",
        "manifest_json": "manifest.json",
    }

    return {
        "schema_version": house.schema_version,
        "house_name": house.house_name,
        "option_name": house.option_name,
        "revision": house.revision,
        "basis": house.basis,
        "units": house.units,
        "market": house.market,
        "currency": house.currency,
        "total_area_m2": house.total_area_m2,
        "total_area_formatted": units_mod.format_area(house.total_area_m2, house.units),
        "rooms": rooms_payload,
        "furniture": furniture_payload,
        "item_count": len(house.furniture),
        "total_cost": house.total_cost,
        "total_cost_formatted": units_mod.format_currency(house.total_cost, house.currency),
        "route_results": route_results,
        "routes": route_results,
        "files": files,
    }


def compile_house(
    spec: dict[str, Any],
    output_dir: Path,
    *,
    units: str | None = None,
) -> dict[str, Any]:
    """Compile a declarative `house_spec` JSON dictionary into 2D/3D/route/CAD outputs.

    Parameters
    ----------
    spec:
        Declarative parametric house specification dictionary (schema_version 1).
    output_dir:
        Destination directory where compiled deliverables will be written.
    units:
        Optional display unit override ('metric' or 'imperial'). Defaults to the
        spec's `units` field or the market profile's default system.

    Returns
    -------
    dict
        JSON-serialisable manifest containing metadata, computed room areas,
        item count, total cost, live route clearance results, and relative file paths.
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    house = parse_house_spec(spec, units_override=units)

    # 1. Build .routes.json and run live Shapely/NetworkX clearance evaluation
    routes_study, _ = build_routes_study(house)
    route_results = evaluate_routes(house, routes_study)
    _write_text(out / "routes.routes.json", json.dumps(routes_study, indent=2) + "\n")

    # 2. Render dimensioned 2D Architectural SVG Floor Plan
    svg_text = render_plan_svg(house, route_results)
    _write_text(out / "plan.svg", svg_text)

    # 3. Export glTF 2.0 3D scene with embedded base64 buffer
    gltf_doc = build_gltf_document(house)
    _write_text(out / "scene.gltf", json.dumps(gltf_doc, indent=2) + "\n")

    # 3b. Export standards-compliant ISO-10303-21 IFC4 BIM model
    ifc_result = export_ifc4(house, out / "model.ifc")

    # 4. Render self-contained offline interactive 3D Viewer
    viewer_html = render_viewer_html(house, route_results)
    _write_text(out / "viewer_3d.html", viewer_html)

    # 5. Generate runnable native FreeCAD and Blender builder scripts
    _write_text(out / "build_freecad.py", generate_freecad_script(house))
    _write_text(out / "build_blender.py", generate_blender_script(house))

    # 6. Write manifest.json and return the rich summary dict
    manifest = _build_manifest(house, route_results)
    manifest["ifc_counts"] = ifc_result["counts"]
    _write_text(out / "manifest.json", json.dumps(manifest, indent=2) + "\n")
    return manifest
