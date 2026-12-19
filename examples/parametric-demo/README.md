# Parametric Demo Examples

These three declarative `house_spec` JSON files exercise the zero-install
Room by Room parametric compiler (`room_by_room/parametric/`).

## Included Specifications

1. **`maple-cottage.json`** (Baseline / Before):
   A 4.80 m x 3.80 m cottage kitchen-diner where carrying shopping past the
   occupied south dining chairs and oak sideboard hits a realistic pinch below
   the 750 mm household target (`restricted`).
2. **`maple-cottage-fixed.json`** (Rearranged / After):
   Relocates the oak sideboard to the west wall and shifts the dining table and
   chairs 220 mm east within the recorded furniture permissions. Both household
   routes clear above 900 mm (`fits`).
3. **`willow-terrace.json`** (Multi-Room Open-Plan):
   A three-room open-plan kitchen, dining room and garden conservatory linked
   by 2.80 m sliding glazed doors, with a kitchen island, dining suite and
   conservatory rattan armchairs.

## Quick Commands

Run the 30-second zero-install demo across all three layouts:

```bash
python -m room_by_room.cli demo --output demo-output
```

Compile a single specification in metric or imperial units:

```bash
python -m room_by_room.cli compile examples/parametric-demo/maple-cottage.json --output demo-output/maple --units metric
python -m room_by_room.cli compile examples/parametric-demo/willow-terrace.json --output demo-output/willow --units imperial
```

## Schema Highlights (`schema_version: 1`)

- **Coordinates**: Right-handed millimetres (`+X` East, `+Y` North, `+Z` Up).
  Furniture `yaw_deg` rotates anticlockwise from `+Y`, matching `room_assets`
  and FreeCAD.
- **`rooms`**: List of spaces with `id`, `name`, `category`, `floor_finish`,
  `ceiling_mm`, `rect_mm` (`[x0, y0, x1, y1]`) or `polygon_mm`, and optional
  `open_edges` for open-plan transitions.
- **`openings`**: Doors (`hinged`, `double_hinged`, `sliding`), `window`, or
  `archway`, anchored to a room wall with `offset_mm`, `width_mm`, `sill_mm`,
  `height_mm`, swing/hinge direction, and sliding panel configuration.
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
