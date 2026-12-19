---
name: parametric-floorplan
description: Turn an uploaded floor plan image, PDF, sketch, or property listing into a validated parametric house_spec JSON, compile 2D SVG and offline 3D views, run instant clearance and physics pre-checks, export the visual House Studio, and promote cleanly into FreeCAD and Blender.
---

# Parametric Floorplan

Use this skill when starting from an uploaded floor plan PNG or PDF, a hand-drawn sketch, or a property listing (Rightmove, Zoopla, OnTheMarket, Zillow, Redfin, ImmoScout24, Domain) and you need a verified, millimetre-accurate 2D plan, interactive offline 3D viewer, continuous route checks, and ready-to-run FreeCAD and Blender scripts before opening desktop CAD.

Keep every internal coordinate in right-handed millimetres (`+X` East, `+Y` North, `+Z` Up; `yaw_deg` anticlockwise from `+Y`). Display units (`metric` or `imperial`) and currency (`GBP`, `USD`, `EUR`, `CAD`, `AUD`) are formatting layers controlled by `market`, `units`, and `currency`.

## Workflow

| Stage | Action | Tool or Command |
| --- | --- | --- |
| 1. Ground the inputs | Read stated room sizes verbatim, convert imperial feet/inches to millimetres, and separate measured facts from traced assumptions. | MCP `convert_units`, `start_house`, `doctor` |
| 2. Author `house_spec` v1 | Build rooms, openings, catalogued furniture, occupied clearances, and daily household journeys in JSON. | MCP `list_assets` or `python -m room_by_room.cli assets` |
| 3. Compile 2D, 3D and scripts | Generate `plan.svg`, `viewer_3d.html`, `scene.gltf`, `routes.routes.json`, `build_freecad.py`, `build_blender.py`, and `manifest.json`. | MCP `compile_floorplan` or `python -m room_by_room.cli compile` |
| 4. Run instant pre-checks | Verify continuous walking routes, door swings, accessible turning zones, and solar/thermal/structural triggers. | Live Shapely/NetworkX in `manifest.json` and MCP `check_routes` |
| 5. Export House Studio | Package the checked plans, 3D viewer, routes, and schedules into a single offline HTML studio for review. | MCP `export_studio` or `python -m room_by_room.cli studio` |
| 6. Promote to FreeCAD and Blender | Execute the generated CAD and Blender builders inside a saved house revision and verify read-back tolerances. | `freecadcmd build_freecad.py` and `blender --background --python build_blender.py` |

## 1. Extract grounded geometry from a plan or listing

1. Inspect the source image, PDF, or listing text for explicit overall room dimensions, ceiling heights, door positions, window spans, and compass north.
2. Convert imperial dimensions cleanly using MCP `convert_units` (`1 in = 25.4 mm`, `1 ft = 304.8 mm`). Never guess a missing dimension silently: set an explicit working value, record its basis in the spec's `basis` field (and in `cad-assumptions.csv` when working inside a house project), and flag the single measurement that could reverse the recommendation.
3. Preserve photographed doors, radiators, alcoves, chimney breasts, and stairs even if an inspiration image omits them.
4. Choose `market` (`UK`, `US`, `EU`, `CA`, `AU`) and `units` (`metric` or `imperial`). For example, use `market: "US"`, `units: "imperial"`, `currency: "USD"` for a US Zillow listing, or `market: "UK"`, `units: "metric"`, `currency: "GBP"` for a UK Rightmove listing.

## 2. Author a validated `house_spec` JSON (schema version 1)

Use the [parametric demo examples](../../examples/parametric-demo/README.md) as live templates for single-room before/after studies, multi-room open-plan homes, US imperial layouts, compact studios, and accessible wetrooms.

- **`rooms`**: Give each room a unique `id`, `name`, `category` (`kitchen`, `dining`, `kitchen_dining`, `living`, `conservatory`, `bedroom`, `bathroom`, `study`, `hallway`, `utility`), `floor_finish` (`oak`, `tile`, `terracotta`, `stone`, `carpet`, `slate`), `ceiling_mm`, and either `rect_mm: [x0, y0, x1, y1]` or `polygon_mm`. For open-plan transitions between touching rooms, declare matching `open_edges` (`north`, `south`, `east`, `west`) so no wall is drawn between them.
- **`openings`**: Anchor every `door`, `window`, or `archway` to `room` and `wall` with `offset_mm` measured along `+X` (for south/north walls) or `+Y` (for west/east walls). Set `door_type` (`hinged`, `double_hinged`, `french`, `sliding`), `hinge` (`start` or `end`), `swing` (`inward` or `outward`), and `include_leaf_in_routes: true` so open leaves are tested as real obstacles.
- **`furniture`**: Always pick real asset keys from the 54-asset [room asset library](../blender-interiors/references/room-assets.md) (`skills/blender-interiors/scripts/room_assets/catalogue.json`) using MCP `list_assets` or `python -m room_by_room.cli assets`. Keep every `size_mm` strictly within that asset's `[min, max]` limits and use palette keys defined in `room_assets/parts.py` so `build_blender.py` builds full parametric meshes with zero custom-block fallbacks.
  - Local `+Y` is the functional front (seat front, cupboard doors, breakfast-bar overhang, walk-in shower entry, bed foot). `yaw_deg: 0` faces North (`+Y`), `yaw_deg: -90` faces East (`+X`), `yaw_deg: 180` faces South (`-Y`), and `yaw_deg: 90` faces West (`-X`).
  - Set `route_obstacle: false` for overhead, floor-flat, or high wall items (`pendant`, `roller_blind`, `rug`, `wall_mirror`) and supply matching `elevation_mm` and `options` (such as `underside_mm`, `ceiling_mm`, or `base_mm`).
  - Add realistic `clearance_back_mm` on chairs and stools (typically `100` to `150 mm`) and `clearance_front_mm` on cupboards, wardrobes, and sideboards (typically `350` to `450 mm`).
  - Record `permission` (`fixed`, `reposition`, `alter`, `optional`) and realistic local `price` values so proposed rearrangements respect the homeowner's boundaries.
- **`journeys`**: Define concrete daily routines (`start_mm`, `end_mm`, `width_mm`, `uncertainty_mm`, `include_clearances`, optional `include_door_swings`). Never test an empty room; include occupied chair and storage clearances in `include_clearances`.

## 3. Compile with `compile_floorplan`

Run compilation immediately without waiting for desktop FreeCAD or Blender:

```bash
python -m room_by_room.cli compile path/to/house_spec.json --output path/to/out --units metric
```

Or invoke MCP tool `compile_floorplan` with `spec` (inline object) or `spec_path`, `output_dir`, and optional `units` (`metric` or `imperial`). Every successful run writes:

- `plan.svg`: Dimensioned 2D plan with hatched walls, door sweeps, functional fronts, occupied clearances, walking routes, pinch callouts, north arrow, scale bar, and drawing key.
- `viewer_3d.html` and `scene.gltf`: Offline interactive 3D viewer (orbit, pan, zoom, camera presets, layer toggles, live metric/imperial switching) and standard glTF 2.0 model.
- `routes.routes.json`: Continuous route study ready for `room_by_room/house_routes.py`.
- `build_freecad.py` and `build_blender.py`: Runnable native promotion scripts with JSON geometry read-back.
- `manifest.json`: Areas, itemised budget, route verdicts, and file index.

## 4. Run instant physics and spatial pre-checks

Check the compiled numbers before presenting any layout recommendation:

1. **Continuous occupied circulation**: Inspect `route_results` in `manifest.json` (or run MCP `check_routes` against a saved house revision). Confirm every journey returns `status == "fits"` with its measured `tested_mm` above `required_mm + uncertainty_mm`:
   - General household passing and carrying shopping: `>= 750 mm` (UK) or `>= 915 mm` / `36 in` (US ADA-comfortable aisle).
   - Accessible bathrooms and mobility routes: `>= 900 mm` clear approaches, outward-opening doorway (`>= 850` to `920 mm` clear leaf so a fallen user cannot block the door), and a verified unobstructed `1,500 mm` wheelchair turning circle outside all fixed sanitaryware.
   - Follow the [occupied route study](../freecad-renovation/references/route-studies.md) and [Living in the Room](../living-in-the-room/SKILL.md) to confirm seats, handles, and door leaves work in both directions.
2. **Opening sweeps and clearances**: Confirm hinged leaves do not trap seats or collide with cabinets, and sliding doors have adequate panel parking space. See [opening clearances](../freecad-renovation/references/opening-clearances.md).
3. **Solar, thermal, and structural triggers**: Inspect `north_deg`, glazing spans, and any proposed wall removals right after compilation. Large south- or west-facing glazed rooms trigger the [seasonal comfort review](../renovation-pack/references/glazed-rooms.md); opening walls, piers, or drainage moves trigger the [specialist request guide](../renovation-pack/references/specialist-design-tools.md#requests-that-trigger-a-specialist-study).
4. **Iterate within permissions**: If any route returns `restricted`, note the exact `pinch_mm` and `beside` obstacle. Adjust only items marked `reposition` or `alter`, save the improved layout as a separate revision (for example, R2 After alongside R1 Before), and recompile to report the exact clearance gain in millimetres. Never silently move `fixed` walls or services without homeowner approval.

## 5. Export the visual House Studio

Package the compiled layouts, route findings, and schedules into a standalone offline HTML dashboard for the homeowner:

```bash
python -m room_by_room.cli studio "House Name" --export path/to/studio.html --units metric
```

Or call MCP tool `export_studio` (`house`, `output_html`, optional `units`). To show a homeowner the full before-and-after workflow in 30 seconds before building their house, run `python -m room_by_room.cli demo --output demo-output`.

When presenting the studio, embed or point to the checked `plan.svg`, state which daily routes passed or failed in plain language, and name the single site measurement that would change the layout if it differs.

## 6. Promote cleanly into FreeCAD and Blender

When the homeowner approves a parametric option for detailed native CAD, IFC export, or photorealistic rendering:

1. Check installed desktop tooling with MCP `doctor` or `python -m room_by_room.cli doctor`. See [tool requirements](../../docs/tools.md).
2. Open a tracked house revision with `python house.py begin-revision` so outputs and backups follow [output history and recovery](../../docs/output-revisions.md).
3. **FreeCAD promotion**: Run `freecadcmd build_freecad.py` (or send it via FreeCAD MCP `execute_code`). Reopen `scene.FCStd`, inspect `freecad_readback.json` to confirm every wall and floor slab has `valid: true` and matches `solid_spans_at_1200mm`, and continue in the [FreeCAD renovation workflow](../freecad-renovation/SKILL.md).
4. **Blender promotion**: Run the generated builder headless or via Blender MCP `execute_blender_code`:

```bash
blender --background --factory-startup --python-exit-code 1 --python path/to/build_blender.py
```

Set `ROOM_BY_ROOM_ROOT` to the repository root if executing from an external folder. Inspect `blender_readback.json` and confirm `all_within_tolerance` is `true` (every asset within `1.0 mm` of its requested size) before dressing, adjusting lighting, or rendering cameras under the [Blender interiors workflow](../blender-interiors/SKILL.md).

## Related Skills and References

- [Renovation Pack](../renovation-pack/SKILL.md): Whole-house intake, checklists, decisions, budgets, and handover packs.
- [Living in the Room](../living-in-the-room/SKILL.md): Occupant-centred walk-through of doors, seats, and daily routines.
- [FreeCAD Renovation](../freecad-renovation/SKILL.md): Native editable walls, sections, IFC4 handovers, and route verification.
- [Blender Interiors](../blender-interiors/SKILL.md): Deterministic `room_assets` furnishing, lighting, palettes, and camera gates.
- [How a house moves from brief to handover](../../docs/agent-workflow.md): Full stage gates and specialist return loops.
