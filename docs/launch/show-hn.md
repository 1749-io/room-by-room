# Show HN Launch Copy

Target URL: `https://github.com/1749-io/room-by-room` (alternative: `https://roombyroom.1749.io/playground/` if you want readers to land directly in the interactive browser playground, linking GitHub in the first line of the comment).

## Title options

Pick one (all are under Hacker News's 80-character limit and avoid marketing hype):

1. **Recommended (69 chars):**
   `Show HN: Room by Room v2: AI home renovation via FreeCAD, Blender, MCP`
2. **Full toolkit angle (80 chars):**
   `Show HN: Room by Room (v2), open-source AI renovation toolkit on FreeCAD/Blender`
3. **Problem-led (76 chars):**
   `Show HN: Open-source AI renovation planner grounded in FreeCAD and EnergyPlus`
4. **Zero-install angle (77 chars):**
   `Show HN: Room by Room, open-source floor-plan, CAD, Blender and MCP toolkit`

> Note: option 1 (`Show HN: Room by Room v2: AI home renovation via FreeCAD, Blender, MCP`) is clean, scannable, names the real technical stack, and fits comfortably under 80 characters.

## First comment (post immediately after submission)

Hi HN,

I built **Room by Room** (MIT licence, with optional combined PDF tools using AGPLv3 fetched separately) because almost every "AI home renovation" tool I tried was an image filter in disguise. You upload a room photo, it paints a nice kitchen over it, and if you look closely it quietly shrank the radiator, moved a load-bearing doorway 200 mm to the left, or turned a swinging glazed door into a solid wall so an armchair looks like it fits.

Room by Room takes the opposite approach: the AI agent never gets to guess geometry from pixels. It drives real engineering and 3D tools, reopens the saved native files from disk to read dimensions back, and only generates an AI concept photograph *after* a furnished Blender camera passes geometry and clearance checks.

**Try it with zero installs first (new in v2):**
- Interactive browser playground: https://roombyroom.1749.io/playground/
- Local 30-second demo (pure Python, no FreeCAD or Blender required to start): `pip install -e . && room-by-room demo --open`
- 2 min 42 s walkthrough of a full fictional run (Ryecroft Road): https://youtu.be/-4anR28Lqd8

### How the pipeline actually works

1. **Parametric spec -> 2D SVG + offline 3D viewer (`room-by-room compile`)**: Start from a floor plan, listing, or rough JSON spec. Without installing CAD, v2 compiles dimensioned 2D architectural SVG plans, an interactive offline 3D WebGL/glTF viewer, Shapely/NetworkX continuous walking-route checks, and native FreeCAD + Blender builder scripts.
2. **Occupied routes, not empty rooms (Shapely + NetworkX)**: Checking furniture at rest misses real-life pinches. On the fictional Ryecroft Road house, carrying shopping through the existing kitchen door measured **756 mm** against an **825 mm** target (750 mm person plus 75 mm model uncertainty); widening the doorway brought it to **895 mm**. On a real lounge commission documented in the repo (`examples/lounge-door.md`), simply reversing which jamb carried the door hinges moved continuous clearance from **550 mm** (150 mm short of target) to **746 mm** (46 mm above target).
3. **Specialist physics when a question calls for it**:
   - *Wall removal*: For Ryecroft's fictional 2.68 m clear opening (2.83 m span, trial 203 x 133 UB), the agent runs two independent solvers: **PyNite** (2.30 mm deflection, 58.8 MPa mid-span stress) and **FreeCAD FEM / CalculiX** (2.51 mm deflection, 59.2 MPa), strictly labelled as a trial case to brief a structural engineer.
   - *Sun, trees, and overheating*: Using public Environment Agency LiDAR in **QGIS**, **pvlib**, and **EnergyPlus**, Ryecroft's existing conservatory peaked at **35.3 °C** with **85 summer hours above 28 °C** and stayed between 16 and 28 °C for only **39%** of waking hours (1,971 of 5,110). Rebuilding the roof in FreeCAD with 150 mm PIR insulation and U=1.2 glazing brought the peak to **29.3 °C**, cut hours above 28 °C from **85 to 8**, raised winter average to **16.2 °C**, and pushed comfortable waking hours to **90%** (4,592 of 5,110) at **1,631 kWh/year** of heating.
4. **Reopened CAD -> Blender -> verified AI photo -> trade handover packs**:
   - On Ryecroft, the FreeCAD-to-Blender transfer read back with **0.005 mm** worst-case error across 45 objects, and exported an **IFC4** file (45 elements in metres) verified back through IfcOpenShell.
   - v2 ships **54 deterministic parametric Blender room assets** tested in a pinned Blender build in CI, plus a local **House Studio** (`room-by-room studio`) and standalone offline handover ZIPs (decorator finishes, editable cost schedules, works programme, architect pack, buyer brief).
   - Final AI concept photos take the reviewed Blender camera as input and are checked side by side against it for drifted openings, altered furniture counts, or vanished door swings.
5. **Zero-dependency MCP server + deterministic agent evals (new in v2)**:
   - `room-by-room mcp` exposes 10 structured tools over stdio JSON-RPC 2.0 (`doctor`, `start_house`, `compile_floorplan`, `check_routes`, `list_assets`, `export_studio`, `convert_units`, etc.) for Claude Code, Codex, Cursor, and Antigravity, so agents do not have to hand-edit 13 CSV schemas.
   - Because agents happily cut corners when asked "can I order the shelves now?", v2 includes an executable **12-case deterministic evaluation suite** (`python -m evals.runner --mode both`) scoring `scope`, `evidence`, `decision_owner`, and `delivered_output` independently. An invented approval, unauthorised layout alteration, moving fixed plumbing, or releasing an order past an active trade hold (such as ordering £169 oak shelves before the installer checks wall fixings) is an automatic hard fail even if the price arithmetic is exact.

### Honest limitations

- **Not a survey, structural design, or building-regulations sign-off.** Everything produced is a grounded concept to brief an architect, structural engineer, joiner, or builder. Real walls are rarely square, load paths need site opening-up, and costs are allowances until quoted.
- **Full native round-tripping still requires desktop apps.** The zero-install compiler, browser playground, route solver, and House Studio run with Python alone, while live CAD/FEM and Cycles/Eevee rendering connect to local FreeCAD and Blender via their MCP add-ons.
- **AI image edits still drift.** Even when grounded in a Blender camera, image-to-image models occasionally invent sunlight or swap a sliding leaf for a hinged door. The toolkit catches that at review time rather than pretending image models are geometrically faithful.

Happy to answer questions about the Shapely/NetworkX continuous clearance checks, FreeCAD/Blender read-back verification, the EnergyPlus/pvlib scripts, or the deterministic agent eval harness.
