# Parametric Demo Examples

These declarative `house_spec` JSON files exercise the zero-install Room by Room
parametric compiler (`room_by_room/parametric/`) across UK cottages, multi-room
terraces, US imperial brownstones, compact urban studio flats, and accessible
wetrooms. Every new example uses deterministic builders from the 54-asset
[room asset library](../../skills/blender-interiors/references/room-assets.md)
within validated catalogue bounds.

## Included Specifications

| Specification | Market / Units | Footprint | Highlights and Verified Routes |
| --- | --- | --- | --- |
| [Maple Cottage (Before)](maple-cottage.json) | UK / Metric (`GBP`) | 4.80 m x 3.80 m (18.2 m²) | Baseline kitchen-diner where carrying shopping past occupied dining chairs and the south oak sideboard hits a pinch below 750 mm (`restricted`). |
| [Maple Cottage (After)](maple-cottage-fixed.json) | UK / Metric (`GBP`) | 4.80 m x 3.80 m (18.2 m²) | Permitted rearrangement moving the oak sideboard to the west wall and shifting the dining table 220 mm east; both routes clear above 900 mm (`fits`). |
| [Willow Terrace](willow-terrace.json) | UK / Metric (`GBP`) | 3 open-plan rooms (44.5 m²) | Multi-room open-plan kitchen, dining room and garden conservatory linked by 2.80 m sliding glazed doors, kitchen island and rattan seating (`fits`). |
| [Brooklyn Brownstone](brooklyn-brownstone.json) | US / Imperial (`USD`) | 15' 9" x 31' 6" (496 sq ft / 46.1 m²) | Narrow 4,800 mm parlor-floor living, dining and L-shaped kitchen with island, stools, range, fridge, tall pantry, bookcase and outward French doors; both `groceries_to_island` (3' 4.4") and `living_to_garden_doors` (3' 7.1") clear the 36 in (915 mm) target (`fits`). |
| [Studio Flat Loft](studio-flat-loft.json) | UK / Metric (`GBP`) | 6.60 m x 5.00 m (33.0 m²) | Compact urban studio combining sleeping zone, WFH desk corner, sunlit lounge, round dining table and galley kitchen; both `entry_to_kitchen_and_desk` (1,034 mm) and `bed_to_entry_night_route` (895 mm) clear 750 mm (`fits`). |
| [Accessible Family Wetroom](accessible-bathroom.json) | UK / Metric (`GBP`) | 3.40 m x 2.80 m (9.5 m²) | Outward-opening 920 mm doorway (no inward fall-trap leaf), level-access walk-in shower, bath, accessible vanity, mirror, towel rail and comfort-height WC preserving an unobstructed 1,500 mm turning circle and 900+ mm routes (`door_to_shower` 970 mm, `door_to_wc_and_vanity` 1,034 mm, `fits`). |

## Quick Commands

Run the 30-second zero-install demo studio (Maple Cottage Before vs After and Willow Terrace):

```bash
python -m room_by_room.cli demo --output demo-output
```

Compile any specification in metric or imperial units:

```bash
python -m room_by_room.cli compile examples/parametric-demo/maple-cottage.json --output demo-output/maple --units metric
python -m room_by_room.cli compile examples/parametric-demo/brooklyn-brownstone.json --output demo-output/brownstone --units imperial
python -m room_by_room.cli compile examples/parametric-demo/studio-flat-loft.json --output demo-output/studio --units metric
python -m room_by_room.cli compile examples/parametric-demo/accessible-bathroom.json --output demo-output/wetroom --units metric
```

Browse the 54-asset parametric Blender catalogue before authoring a custom spec:

```bash
python -m room_by_room.cli assets
```

For step-by-step instructions on turning any listing, PDF, or sketch into a
compiled `house_spec`, see the [Parametric Floorplan skill](../../skills/parametric-floorplan/SKILL.md).

## Schema Highlights (`schema_version: 1`)

- **Coordinates**: Right-handed millimetres (`+X` East, `+Y` North, `+Z` Up).
  Furniture `yaw_deg` rotates anticlockwise from `+Y`, matching `room_assets`
  and FreeCAD.
- **`rooms`**: List of spaces with `id`, `name`, `category`, `floor_finish`,
  `ceiling_mm`, `rect_mm` (`[x0, y0, x1, y1]`) or `polygon_mm`, and optional
  `open_edges` for open-plan transitions.
- **`openings`**: Doors (`hinged`, `double_hinged`, `french`, `sliding`),
  `window`, or `archway`, anchored to a room wall with `offset_mm`, `width_mm`,
  `sill_mm`, `height_mm`, swing/hinge direction, and sliding panel settings.
- **`furniture`**: Catalogued or custom items with `sku`, `asset`, `centre_mm`,
  `size_mm`, `yaw_deg`, `price`, `permission` (`fixed`, `reposition`, `alter`,
  `optional`), and optional `clearance_front_mm` / `clearance_back_mm` activity
  envelopes.
- **`journeys`**: Continuous walking-route checks evaluated via Shapely and
  NetworkX (`room_by_room/house_routes.py`) with required width, uncertainty,
  and named occupied clearance envelopes.

## Generated Deliverables per Spec

- `plan.svg`: Dimensioned architectural 2D SVG plan with hatched walls, door
  swings, furniture front markers, clearance zones, walking routes, pinch
  callouts, north arrow, scale bar and drawing key.
- `scene.gltf`: Standard glTF 2.0 3D model with embedded base64 buffer.
- `viewer_3d.html`: Offline interactive Canvas 2D software 3D viewer with orbit,
  pan, zoom, camera presets, layer toggles, live metric/imperial switching and
  SKU tooltips.
- `routes.routes.json`: Route study directly compatible with `house_routes.py`.
- `build_freecad.py`: Runnable FreeCAD editable-wall builder with IFC4 export
  and JSON geometry read-back.
- `build_blender.py`: Runnable Blender interior builder using `room_assets`,
  natural daylight, named cameras and JSON tolerance read-back.
- `manifest.json`: Structured summary of areas, costs, routes and output files.
