<div align="center">
  <img src="docs/brand/room-by-room.svg" width="88" alt="Room by Room floor plan logo">
  <h1>Room by Room</h1>
  <p><strong>An open-source AI architect that checks the physics in FreeCAD, Shapely, EnergyPlus and Blender before it renders a single concept photo.</strong></p>
  <p>
    <a href="https://roombyroom.1749.io/"><strong>Website &amp; 23 Guides</strong></a> ·
    <a href="https://roombyroom.1749.io/3d-gallery/"><strong>Live 3D, Cutaways &amp; IFC4</strong></a> ·
    <a href="https://roombyroom.1749.io/playground/#floor-plan-tracer"><strong>Trace Your Floor Plan</strong></a> ·
    <a href="https://roombyroom.1749.io/playground/#mep-calculator"><strong>Lighting &amp; Wet Zones</strong></a> ·
    <a href="https://roombyroom.1749.io/playground/#consents-screener"><strong>Planning &amp; Party Wall</strong></a> ·
    <a href="https://roombyroom.1749.io/playground/#budget-estimator"><strong>Budget Calculator</strong></a> ·
    <a href="https://roombyroom.1749.io/llms.txt"><code>llms.txt</code></a> ·
    <a href="https://roombyroom.1749.io/case-studies/ryecroft-road/">Ryecroft Road</a> ·
    <a href="https://roombyroom.1749.io/case-studies/orchard-fold/">Orchard Fold</a> ·
    <a href="https://roombyroom.1749.io/case-studies/alder-cottage/">Alder Cottage Packs</a>
  </p>
  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-163c32" alt="MIT licence"></a>
    <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12-205d48" alt="Python 3.11 or 3.12">
    <img src="https://img.shields.io/badge/MCP-24%20zero--dep%20tools-205d48" alt="Built-in zero-dependency MCP server with 24 tools">
    <img src="https://img.shields.io/badge/BIM-IFC4%20(IfcOpenShell%20verified)-205d48" alt="Zero-dependency ISO-10303-21 IFC4 BIM export verified with IfcOpenShell">
    <img src="https://img.shields.io/badge/Blender%20assets-54%20parametric%20(CI%20tested)-a65a2d" alt="54 parametric Blender assets tested in CI">
    <img src="https://img.shields.io/badge/evals-12%2F12%20cases-1f332c" alt="12-case automated agent evaluation suite">
    <img src="https://img.shields.io/badge/agents-Claude%20Code%20%7C%20Codex%20%7C%20Cursor%20%7C%20Antigravity-1f332c" alt="Works with Claude Code, Codex, Cursor and Antigravity">
  </p>
</div>

Most "AI interior design" apps paint a flattering picture over a room photo while silently moving walls, deleting doors and shrinking furniture until everything looks spacious. **Room by Room** does the opposite: give a coding agent a floor plan, property listing or sketch, and it builds exact millimetre geometry, tests door swings and walking routes, checks beams and seasonal heat, furnishes the room in 3D, and only then uses the verified camera to generate concept photographs and trade handover packs.

**Watch the Ryecroft Road renovation walkthrough (2 min 42 sec)**

https://github.com/user-attachments/assets/97d2bb5d-3ae1-4497-89ff-e56d9500a2bd

[Watch on YouTube](https://youtu.be/-4anR28Lqd8) · [Read every verified figure in the film](examples/ryecroft-film/RUN-FIGURES.md) · [Explore the full Ryecroft case study](https://roombyroom.1749.io/case-studies/ryecroft-road/)

## One room, three verified stages

Every concept photograph is anchored to an editable CAD model and a product-matched Blender camera, never invented from thin air.

| 1. Editable FreeCAD model | 2. Furnished Blender camera | 3. Verified AI concept photo |
| :---: | :---: | :---: |
| ![Conservatory rebuilt in FreeCAD with low-energy glazing and 150 mm insulated roof](examples/ryecroft-film/film/assets/cons-cad.jpg) | ![Furnished Blender camera showing rattan armchairs and sliding doors at exact scale](examples/ryecroft-film/film/assets/cons-blender.jpg) | ![Final AI concept photo generated from the reviewed Blender camera and checked back against it](examples/ryecroft-film/film/assets/cons-photo.jpg) |
| Parametric walls, openings, insulation build-up and IFC4 export | 54 deterministic parametric assets placed to `< 1 mm` tolerance | Compared pixel-by-pixel against the Blender camera for drift |

## 60-second quickstart (zero desktop apps required)

Try the declarative parametric compiler, Shapely/NetworkX walking-route checker, offline 3D viewer and visual **House Studio** right now using Python alone. FreeCAD, Blender, EnergyPlus and QGIS are optional upgrades when you want native CAD, full 3D renders or physics simulations.

```sh
git clone https://github.com/1749-io/room-by-room.git
cd room-by-room
python -m venv .venv
# Activate .venv (Windows: .venv\Scripts\Activate.ps1 | macOS/Linux: source .venv/bin/activate)
python -m pip install -e ".[routes]"

# 1. Check installed libraries, Blender/FreeCAD paths and ready capabilities
room-by-room doctor

# 2. Run the 30-second demo: catches a 617 mm kitchen pinch, fixes it to 1,064 mm, and opens the 2D/3D House Studio
room-by-room demo --output ../room-demo --open
```

### Connect to Claude Code, Codex, Cursor or Antigravity (Built-in MCP)

Room by Room ships a **zero-dependency MCP stdio server** (`room-by-room-mcp`, Official MCP Registry `server.json` & `smithery.yaml`) with **24 typed tools** (`doctor`, `list_houses`, `start_house`, `add_room`, `house_status`, `compile_floorplan`, `export_ifc4`, `diff_floorplans`, `parse_listing_dimensions`, `render_blender_cutaway`, `screen_planning_consents`, `list_assets`, `check_routes`, `export_studio`, `convert_units`, `audit_ergonomics`, `estimate_renovation_budget`, `analyse_mep`, `optimise_layout`, plus pure-Python `physics_beam`, `physics_solar`, `physics_pv`, `physics_thermal`, and `physics_phasing`) and native Claude Code plugin metadata (`.claude-plugin/plugin.json`).

```sh
# Print a copy-paste MCP config block for your coding agent
room-by-room doctor --mcp-config claude
room-by-room doctor --mcp-config codex
room-by-room doctor --mcp-config cursor
room-by-room doctor --mcp-config antigravity
```

Or try it **directly in your browser with zero installation**:
- **[Interactive Browser Playground (`roombyroom.1749.io/playground/`)](https://roombyroom.1749.io/playground/):** Paste UK/US/EU property listing dimensions or trace a floor plan privately in your browser, hit **Auto-Optimise Layout**, download an architectural SVG, copy a zero-server shareable room link, pre-screen UK Permitted Development / Party Wall / US permits, check lighting & wet zones, or estimate multi-market renovation budgets.
- **[Live 3D, Studio Cutaways & IFC4 BIM Gallery (`roombyroom.1749.io/3d-gallery/`)](https://roombyroom.1749.io/3d-gallery/):** Inspect studio-lit Blender 5.3 isometric cutaways, orbit 6 real compiled rooms in 3D, view live Ergonomics Scorecards, and download `IfcOpenShell`-verified **IFC4 `.ifc` BIM files** for FreeCAD, Revit, ArchiCAD or Bonsai.

Prefer standard Python without editable install? Run `python -m room_by_room.cli doctor`, `python -m room_by_room.cli demo --open`, or `python -m room_by_room.mcp_server`.

## Why grounded CAD beats AI room filters

| Capability | AI photo filter apps | Raw coding agent | **Room by Room** |
| --- | --- | --- | --- |
| Preserves real walls, windows & door swings | Often hallucinates or deletes openings | Ad-hoc scripts per prompt | **Measured FreeCAD & parametric 2D/3D compiler** |
| Tests walking routes while people sit & open doors | Never | Manual guesswork | **Shapely + NetworkX continuous clearance solver** |
| Checks beam deflection, sun shade & overheating | Never | Unstructured one-offs | **PyNite + CalculiX, QGIS LiDAR, pvlib & EnergyPlus** |
| Furnishes to real product sizes | Resizes items to look good | Boxy grey cubes | **54 deterministic Blender assets (CI-verified to `< 1 mm`)** |
| Visual dashboard for homeowners | Static gallery | Raw Markdown/CSVs | **Local House Studio (2D plan, 3D viewer, sliders, budget)** |
| Works in Metric & Imperial (UK / US / EU / CA / AU) | Varies | Inconsistent | **Exact mm core + live `mm / m` <-> `ft / in` & currency UI** |
| Trade-ready deliverables | Single JPEG | Scattered files | **Offline HTML, PDF, XLSX, PPTX & IFC4 handover packs** |

## Real engineering outputs from the toolkit

Every image below comes from a real run of the named open-source tools on fictional example houses ([Ryecroft figures](examples/ryecroft-film/RUN-FIGURES.md) · [Orchard Fold study](examples/conservatory/README.md)).

| Dual-solver trial beam (PyNite + CalculiX) | Occupied doorway width (Shapely + NetworkX) | Public 1 m LiDAR sun & tree study (QGIS) |
| :---: | :---: | :---: |
| ![CalculiX finite-element beam check on the kitchen wall removal](examples/ryecroft-film/film/assets/fem.jpg) | ![Occupied kitchen-diner plan showing widened 895 mm doorway route](examples/ryecroft-film/film/assets/proposed-plan.jpg) | ![18 m neighbouring trees traced from Environment Agency LiDAR](examples/ryecroft-film/film/assets/trees.jpg) |
| 2.30 mm (PyNite) vs 2.51 mm (CalculiX) trial check for the structural engineer | Carrying shopping route: 756 mm existing -> 895 mm widened | Traces low afternoon sun at seated eye height across seasons |

| Whole-year conservatory comfort (EnergyPlus) | Furnished Blender camera read-back | Pixel-checked AI concept photo |
| :---: | :---: | :---: |
| ![Before and after EnergyPlus conservatory temperatures](examples/ryecroft-film/film/assets/comfort.jpg) | ![Reopened Blender dining room camera with 20 verified items](examples/ryecroft-film/film/assets/CAM-DINING-01.jpg) | ![Final AI concept photograph checked against the Blender camera](examples/ryecroft-film/film/assets/after.jpg) |
| Peak cut from 35 °C to 29 °C; waking hours in comfort band up from 39% to 90% | 0.005 mm worst CAD-to-Blender transfer error across 45 objects | 6 chairs, 2 pendants and retained fireplace verified against the camera |

## Flagship case study: Orchard Fold conservatory

[![Furnished concept for Orchard Fold, with a breakfast table looking out through green-framed windows towards the trees](examples/conservatory/reference/concept.png)](https://roombyroom.1749.io/case-studies/orchard-fold/)

*What would it take to eat breakfast here in January and still enjoy the orchard view in July?* At the fictional Orchard Fold, a field maple shades the reading chair late in the day, while the glass roof overheats the room by lunchtime. Explore the [interactive 8,760-hour thermal explorer](https://roombyroom.1749.io/case-studies/orchard-fold/), download the native `.FCStd` and `.blend` models, or watch the 45-second walkthrough below.

https://github.com/user-attachments/assets/2b56c71a-fcbd-4ecf-aa00-cb0d9256ff42

[Explore Orchard Fold files](examples/conservatory/README.md) · [Download Alder Cottage handover packs](https://roombyroom.1749.io/case-studies/alder-cottage/#downloads) · [Browse all worked examples](examples/README.md)

## What is inside v2

- **Declarative Parametric Compiler & Zero-Dependency IFC4 BIM Exporter ([room_by_room/parametric/](room_by_room/parametric/), [ifc4.py](room_by_room/parametric/ifc4.py)) & [parametric-floorplan skill](skills/parametric-floorplan/SKILL.md):** Write one clean `house_spec` JSON (rooms, walls, hinged/sliding doors, windows, furniture, household journeys) and compile it in one step to a dimensioned **2D architectural SVG plan**, a valid **glTF 2.0 3D model**, a standards-compliant **ISO-10303-21 IFC4 BIM `.ifc` file** (verified with `IfcOpenShell` EXPRESS rules), a zero-CDN **interactive 3D HTML viewer**, verified **`.routes.json`** clearance checks, runnable **FreeCAD & Blender Python build scripts**, and headless **Blender 5.3 isometric dollhouse cutaway PNGs** ([render_blender.py](room_by_room/parametric/render_blender.py)). Ships 6 worked specs across UK & US markets in [examples/parametric-demo/](examples/parametric-demo/README.md).
- **Property Listing Dimension Parser ([intake.py](room_by_room/intake.py)):** Converts pasted UK Rightmove/Zoopla, US Zillow/Redfin, and EU ImmoScout/Idealista room dimension lists (`15' 6" x 11' 2" (4.72m x 3.40m)`, `4,50 m × 3,20 m`, `"into bay"`, `"max"`) into a connected multi-room `house_spec` JSON with explicit `cad_assumptions` tracking for every unmeasured wall thickness, door swing, or bay qualifier.
- **Pure-Python Physics Pre-Check Engines ([room_by_room/physics/](room_by_room/physics/)):** Zero-dependency engineering pre-checks running in `< 100 ms` with architectural SVG diagrams: NOAA/Meeus solar shading & rooftop PV (`<= 0.004°` vs `pvlib`), Euler-Bernoulli UK UB & US W-shape trial steel beam solver, 8,760-hour thermal comfort & overheating screener across 10 UK/US/EU/AU cities, and CPM living-through-works phasing with slip sensitivity.
- **54-Asset Deterministic Blender Library ([room-assets.md](skills/blender-interiors/references/room-assets.md)):** Covers seating, dining/living storage, full kitchens (units, islands, fridge, cooker, sink, dishwasher), bathrooms (bath, walk-in shower, vanity, toilet, towel rail), bedrooms, architectural fittings (doors, radiators, fireplaces, curtains, rugs, mirrors, lamps) and gardens. Every asset builds from pure Python with zero third-party downloads and is tested in pinned **Blender 5.3.0 CI** at min, default and max sizes to within `1.0 mm`.
- **Visual House Studio ([room_by_room/studio/](room_by_room/studio/)):** Run `room-by-room studio "Maple Cottage"` (or `--export studio.html`) for a local editorial web app featuring 2D zoomable plans, interactive 3D orbit views, live Ergonomics & Livability audit badges, before/after and Blender-vs-AI comparison sliders, live Metric/Imperial toggling, a filterable shopping & budget board, and homeowner decision cards.
- **Deterministic Spatial Layout Optimiser ([optimiser.py](room_by_room/optimiser.py)):** Searches valid furniture moves and 90-degree rotations while keeping `"fixed"` plumbing and appliances locked (`0.0 mm` shift), scoring candidates via Shapely/NetworkX routes and `audit_ergonomics` to lift pinched rooms (e.g. Maple Cottage `carry_shopping` from `617 mm` to `1,165 mm` and livability from `78` to `94/100` in under 1 second) and emit a Before vs Optimised SVG.
- **Zero-Dependency MEP Pre-Check Engine ([mep.py](room_by_room/mep.py)):** Computes CIBSE/IES room ambient and task lux, suggested 600 lm LED downlight grids, BS 7671 Section 701 bathroom IP wet zones (`Zone 0 IPX7`, `Zone 1/2 IPX4`, `3.0 m` socket exclusion), 1:40 / 1:80 drainage falls, UK Part F / ASHRAE 62.2 extract fan rates, and a Reflected Ceiling & Wet-Zone SVG.
- **Ergonomics Auditor & Multi-Market Budget Estimator ([ergonomics.py](room_by_room/ergonomics.py), [pricing.py](room_by_room/pricing.py)):** Runs 10 millimetre-grounded architectural checks (kitchen work triangle, island aisle, chair pull-back, door swings, 1,500 mm turning circle, glazing overheating ratio) with a 0 to 100 livability score + SVG scorecard, plus dated UK/US/EU/CA/AU low/mid/high planning allowances including fees, contingency and VAT/tax.
- **Architectural Before/After Diff Engine ([diff.py](room_by_room/parametric/diff.py)):** Compares any two `house_spec` JSON revisions to classify demolished vs new walls, opening changes, relocated furniture motion vectors, fixed-item governance violations, route deltas and livability deltas, emitting a red/green architectural alteration plan SVG (`room-by-room diff`).
- **UK & US Planning, Permitted Development & Party Wall Pre-Screener ([consents.py](room_by_room/consents.py)):** Deterministic pre-check covering England GPDO Class A/B/E limits, Prior Approval, Listed Building Consent, Conservation Area/Article 4 triggers, Scotland/Wales/NI statutory frameworks, Party Wall etc. Act 1996 notice timelines, Building Regulations Parts A/B/F/L/M/P, and US IRC/HOA/Historic District permits (`room-by-room consents`).
- **Zero-Dependency MCP Server ([mcp_server.py](room_by_room/mcp_server.py)) & Wheel Packaging ([pyproject.toml](pyproject.toml), [server.json](server.json)):** Exposes 24 typed tools across house management, parametric compilation, native IFC4 BIM export, architectural diffing, planning consents pre-screening, listing dimension parsing, Blender isometric cutaway rendering, layout optimisation, MEP pre-checks, ergonomics auditing, budget estimation, route checking, unit conversion and pure-Python physics pre-checks for Claude Code, Codex, Cursor and Antigravity.
- **Executable Agent Eval Suite ([evals/](evals/README.md)):** Evaluates 12 handover, structural-caveat, optimiser-lock and wet-zone governance cases (`python -m evals.runner --mode both`) checking scope discipline, evidence linkage, decision owners and hold enforcement.
- **AI-Readable Documentation (`llms.txt` & `llms-full.txt`):** The static site generator builds 23 illustrated renovation guides (30 canonical pages) plus `/llms.txt` and `/llms-full.txt` at [roombyroom.1749.io/llms.txt](https://roombyroom.1749.io/llms.txt) for AI coding assistants and search engines.

## Start a project

Open this repository in your coding agent (or try the [online prompt builder](https://roombyroom.1749.io/playground/#prompt-builder)). Give it the listing, floor plan, sketch or brief you already have and tell it which decision you want help with:

> Start a house called Maple Cottage. Here is the floor plan. Turn the spare room into a listening room, keep my turntable and speakers, check that the door still clears the chair, and show me an interactive 2D/3D layout plus a UK shopping list. Tell me what I should measure on the next viewing.

Or for a kitchen-diner reconfiguration (metric or imperial):

> Start Willow Terrace (US market, imperial units). Move the kitchen into the dining room and turn the old kitchen into a pantry/utility. Check carrying groceries past seated diners, show me the 2D/3D House Studio before rendering, and flag anything a structural engineer needs to check.

**A useful first response from the agent** creates the house, runs `doctor`, gives the homeowner their visual House Studio link alongside a short reading of the brief, lists affected rooms, starts compiling an initial parametric plan from available dimensions, and names the single measurement that could change a decision.

### What to send

Send the material you already have (Rightmove, Zillow, Redfin, ImmoScout listing, estate-agent floor plan, survey PDF, room photos or a hand sketch) and the decision you want to make. The [homeowner intake guide](docs/intake.md) includes a copy-paste brief template, examples of permitted changes and what to gather at a viewing.

- **Working from a property listing:** Keep the listing URL and date, map photos to rooms and ask for the deciding fit measurement ([docs/intake.md](docs/intake.md#if-the-starting-point-is-rightmove)).
- **How agents fill gaps:** Observed fabric, homeowner choices, agent proposals and unmeasured assumptions always stay separated ([docs/intake.md](docs/intake.md#how-agents-fill-gaps)).
- **Whole-house commissions:** Coordinate shared structure, consent enquiries, tenders and living through the works with the [whole-house guide](skills/renovation-pack/references/whole-house.md).

## Explore the workflow

[**Specialist workflow diagrams: when each tool is triggered**](docs/specialist-workflows.md) · [Interactive full workflow SVG](docs/workflow.svg) · [Quick tool map](docs/workflow-quick.svg) · [Pack delivery workflow](docs/pack-delivery.svg)

[![Room workflow showing tasks, review decisions and return paths](docs/workflow-preview.svg)](docs/workflow.svg)

## Design and review stages

Every house follows the same ordered seven-stage room register (`review.csv`). A buyer feasibility check or CAD-only layout review finishes cleanly at its commissioned stage; a full furnished pack runs through all seven:

| Stage | What gets verified before advancing |
| --- | --- |
| `brief` | Household routines, retained pieces, change permissions, market/units and open questions reconciled against original sources. |
| `existing-cad` | Editable existing model, dimensioned plan and baseline routes compared with source photos; unmeasured assumptions flagged in `cad-assumptions.csv`. |
| `proposed-cad` | Separate proposal checked for **intent**, **use**, **journey** (Shapely/NetworkX routes), **whole-room** simultaneous use and 3D door swings/heads (plus seasonal comfort for glazed rooms). |
| `blender` | Reviewed CAD transferred at exact scale, furnished from the schedule, walked through with [Living in the Room](skills/living-in-the-room/SKILL.md) and checked from main + reverse cameras. |
| `products` | Every scene object reconciled to shopping IDs, variants, quantities, lighting tests and a whole-room palette review. |
| `final-ai` | Generated directly from the reviewed furnished Blender camera and checked side-by-side for altered openings, missing doors, scale drift or colour shifts. |
| `handover` | Reopened native files, checked drawings, reconciled budgets and verified offline HTML/PDF/XLSX/PPTX handover packs for homeowner, buyer, architect or trades ([deliverables by audience](skills/renovation-pack/references/deliverables.md)). |

<details>
<summary><strong>Agent operating instructions, CLI commands &amp; desktop connector checks</strong></summary>

Read [AGENTS.md](AGENTS.md) (or [CLAUDE.md](CLAUDE.md) for Claude Code) and the named house's `CHECKLIST.md`, dashboard and `history`. Run commands from the repository root with Python 3.11 or 3.12.

```sh
# High-level v2 CLI
room-by-room doctor                                   # Check Python, FreeCAD, Blender, QGIS, EnergyPlus
room-by-room demo --output ../demo --open             # Run 30-second parametric before/after demo
room-by-room compile spec.json --output ./out         # Compile spec -> SVG, glTF, IFC4 BIM, 3D viewer, routes, CAD/Blender scripts
room-by-room ifc spec.json --output model.ifc         # Export zero-dep ISO-10303-21 IFC4 BIM file
room-by-room parse-listing listing.txt --market UK --output-spec spec.json  # Parse Rightmove/Zillow/EU room dimensions
room-by-room render spec.json --output cutaway.png    # Render headless Blender isometric dollhouse cutaway PNG
room-by-room diff before.json after.json --svg diff.svg  # Red/green architectural demolition & alteration diff SVG
room-by-room consents --jurisdiction UK_ENGLAND --works rear_extension internal_structural_wall --rear-projection-m 4.5 --party-wall --svg consents.svg  # Planning, PD & Party Wall pre-screener
room-by-room studio "Maple Cottage" --open            # Launch live local House Studio (127.0.0.1:8749)
room-by-room assets --query kitchen                   # Search the 54 parametric Blender assets
room-by-room physics beam --span 2.83 --udl 12.0      # Trial UK UB / US W-shape beam pre-check
room-by-room physics thermal --city london            # 8,760-hour thermal comfort & overheating pre-check
room-by-room physics pv --lat 51.5 --width 6 --slope 4.2  # Rooftop solar panel fit & annual yield
room-by-room audit examples/parametric-demo/accessible-bathroom.json  # 10-check ergonomic livability audit
room-by-room mep examples/parametric-demo/accessible-bathroom.json --svg mep.svg  # Lighting, IP wet-zones, drainage & extract ventilation
room-by-room optimise examples/parametric-demo/maple-cottage.json --svg optimised.svg  # Multi-option geometric layout optimiser (locks fixed plumbing)
room-by-room budget --market UK --tier mid_range --kitchen-m2 18 --beam-span-m 2.83  # Multi-market planning allowances

# Core house registers, revisions & release gates (also available via `python house.py ...`)
python house.py start "Maple Cottage" --room "Listening room"
python house.py add-room "Maple Cottage" "Hall"
python house.py status "Maple Cottage"
python house.py checklist "Maple Cottage"
python house.py check-study "Maple Cottage" "Listening room" --input-revision R3
python house.py check-layout "Maple Cottage" "Listening room" --input-revision R3
python house.py check-render "Maple Cottage" "Listening room" blender --input-revision R3
python house.py check-render "Maple Cottage" "Listening room" final-ai --input-revision R3
python house.py check-decorator "Maple Cottage" "Listening room" --input-revision R3
```

### Verify the design tools on a new computer

Start with `room-by-room doctor` and the [tool requirements guide](docs/tools.md). Headless builds run via `blender --background` and `freecadcmd`; for live interactive sessions:

| Tool | Readiness check |
| --- | --- |
| Live FreeCAD MCP | Start the desktop add-on on localhost, register its MCP server ([neka-nat/freecad-mcp](https://github.com/neka-nat/freecad-mcp)), call `get_rpc_status` and `list_documents`, build/reopen a scratch feature and measure its shape. |
| Live Blender MCP | Register the server ([ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender#quickstart)), call `get_addon_status` and `get_scene_info`, verify metre scale (`1.0`) and test a scratch transfer. |
| Final AI image | Confirm the active agent has a reference-image editing tool that accepts the actual reviewed Blender camera PNG as an input. Keep `final-ai` pending if absent. |

Private house data lives under `houses/<house>/` (ignored by Git). Use `begin-revision` and `save-revision` so every published revision is backed up in a verified private ZIP ([output-revisions.md](docs/output-revisions.md)).

</details>

## Using the toolkit on a real property

Use the plans, calculations, prices and AI images to explore options and brief your professional team. Worked examples use fictional dimensions and costs, and a passing software check records only what the model showed for those inputs. **Before ordering materials, altering a building or relying on any drawing for construction, have site dimensions, structure, services, costs and local permissions verified by qualified professionals and authorities.** AI images can subtly shift openings, clearances or finishes; always verify against the measured plan and product specification.

Keep real household briefs, listing photos, floor plans, native models and backups in private storage. Saved backups are unencrypted ZIPs. Use fictional data or material you have permission to redistribute in public issues, pull requests and examples.

## Contributing & launching

See [CONTRIBUTING.md](CONTRIBUTING.md) for local test commands, Blender 5.3 asset verification, Playwright browser tests and PR hygiene, [evals/README.md](evals/README.md) to benchmark agents, and [docs/launch/LAUNCH_KIT.md](docs/launch/LAUNCH_KIT.md) for community guides and release assets.

## More projects from 1749

**[1749 Ltd.](https://1749.io/)** builds Bayesian marketing science software, custom analytical tools, and grounded AI agents:

- [1749.io](https://1749.io/) is the company hub, open-source directory, and consultancy overview.
- [Simba website](https://getsimba.ai/) introduces the Bayesian marketing mix modelling platform, custom models and product films ([open the Simba app](https://demo.simba-mmm.com/)).
- [Simba documentation](https://docs.simba-mmm.com/) walks through building a first model, adding experiment evidence and comparing budgets.
- [Simba MCP on GitHub](https://github.com/1749-io/simba-mcp) connects an AI assistant to Simba models, budgets and studies ([connect an assistant](https://getsimba.ai/mcp-server/)).
- [PyMC-Marketing](https://github.com/pymc-labs/pymc-marketing) is the open-source Python library underpinning Simba's marketing mix models.

## Licence

The original code, agent skills, documentation, templates and original example assets are available under the [MIT licence](LICENSE). External software, services, trademarks and material supplied for a house retain their respective terms.

The combined PDF tools use the GNU Affero General Public License version 3 (AGPLv3); the Python installer fetches the PDF engine separately. See [THIRD-PARTY.md](THIRD-PARTY.md#pdf-tools) and [LICENSES/AGPL-3.0.txt](LICENSES/AGPL-3.0.txt).

<!-- mcp-name: io.github.1749-io/room-by-room -->
