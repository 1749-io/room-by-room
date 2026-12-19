# Room by Room (Claude Code Instructions)

Read [AGENTS.md](AGENTS.md) for the complete renovation workflow, review gates and house evidence rules.

## Fast Start for Claude Code

1. Run `python -m room_by_room.cli doctor` (or call the `doctor` MCP tool) to check installed libraries, Blender, FreeCAD, QGIS and EnergyPlus.
2. Prefer the built-in zero-dependency MCP server (`python -m room_by_room.mcp_server`) or `python -m room_by_room.cli` over hand-editing CSV schemas where a tool exists:
   - `start_house` / `add_room` / `house_status` manage house records cleanly.
   - `parse_listing_dimensions` converts pasted Rightmove/Zillow/EU room dimension text into a multi-room `house_spec` JSON with explicit `cad_assumptions`.
   - `compile_floorplan` and `export_ifc4` turn a declarative `house_spec` JSON into a dimensioned 2D SVG plan, an `IfcOpenShell`-verified ISO-10303-21 IFC4 BIM `.ifc` file, an interactive offline 3D WebGL viewer, `.routes.json` clearance checks, and native FreeCAD + Blender build scripts (plus headless cutaway PNGs via `render_blender_cutaway`).
   - `optimise_layout` and `audit_ergonomics` search valid furniture placements (keeping `"fixed"` plumbing/appliances locked) and score clearances, sightlines and turning circles.
   - `analyse_mep` and `physics_*` run zero-dependency pre-checks for lighting/wet zones/drainage/ventilation, trial steel beams, solar shading, PV, thermal comfort and phasing.
   - `diff_floorplans` compares before vs after `house_spec` revisions with red/green alteration SVGs and fixed-item violation checks, and `screen_planning_consents` pre-screens UK GPDO/Party Wall/Building Regs and US IRC/HOA permits.
   - `list_assets` queries the 54-asset deterministic Blender parametric furniture and fitting catalogue.
   - `export_studio` or `room-by-room studio` opens the live visual House Studio (with embedded Ergonomics & Livability audit badges) for the homeowner.
3. All task-specific skills live under `skills/` (routing table in [CONTRIBUTING.md](CONTRIBUTING.md#route-a-request)).
4. Keep every real property folder (`houses/`) private and never commit household data, listings, models or backups to Git.
