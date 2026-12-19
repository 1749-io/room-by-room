# Reddit Launch Posts

Six distinct, community-native posts tailored to each subreddit's culture and moderation norms. Never cross-post verbatim across subreddits; stagger them over Launch Day through Day 4 as set out in [LAUNCH_KIT.md](LAUNCH_KIT.md).

---

## 1. `r/LocalLLaMA`

**Title:** `Room by Room v2 (MIT): open-source MCP server, FreeCAD/Blender agent pipeline, and a 9-case deterministic eval harness that fails agents on skipped holds`

**Body:**

Most agent demos fail silently when they hit physical constraints: the model agrees to remove a table you told it to keep, hallucinates that a cheaper fridge fits an opening that is 20 mm too narrow, or tells you to go ahead and order shelves even though the schedule says wall fixings still need an installer check.

We just released **Room by Room v2.0.0** (MIT licence), an open-source home renovation planning toolkit designed for local and coding agents (Claude Code, Codex, Cursor, Antigravity, or any MCP client).

**Repo:** https://github.com/1749-io/room-by-room
**Zero-install browser playground:** https://roombyroom.1749.io/playground/

### What may interest builders here

1. **Zero-dependency stdio MCP server (`room-by-room mcp`)**: Pure Python standard library JSON-RPC 2.0 server exposing 10 tools (`doctor`, `start_house`, `compile_floorplan`, `check_routes`, `list_assets`, `export_studio`, `convert_units`, etc.). Keeps local house records completely off third-party clouds.
2. **Closed-loop native read-back instead of trusting tool output**: When connected to local FreeCAD MCP and Blender MCP, the workflow saves native `.FCStd` and `.blend` files, closes and reopens them from disk, and verifies measured geometry before releasing a camera or downstream AI image edit. On the Ryecroft Road example run, FreeCAD-to-Blender transfer read back within **0.005 mm** across 45 objects.
3. **Executable 9-case deterministic agent eval benchmark (`evals/`)**: Instead of LLM-as-a-judge vibes, we wrote deterministic multi-axis graders (`scope`, `evidence`, `decision_owner`, `delivered_output`) that inspect both transcripts and delivered files on disk.
   - Hard-fail invariants: an invented approval, an unauthorised alteration (e.g. removing a protected table), or releasing a purchase past an active hold always fails the case, even when numerical values like prices (£84.50 x 2 = £169) are right.
   - Ships with `--mode reference` (9/9 pass), `--mode naive` (0/9 pass, proving the grader catches 18 real violations), and `--mode transcript --attempts run.json` to compare local models or system prompts head to head.

Quick local test (no FreeCAD/Blender needed):

```sh
git clone https://github.com/1749-io/room-by-room.git
cd room-by-room
pip install -e .
room-by-room demo --open
python -m evals.runner --mode both
```

All outputs are concepts to brief professionals (never a survey or structural sign-off). Curious how others here structure deterministic read-back gates for multi-tool local agents.

---

## 2. `r/ClaudeAI`

**Title:** `I built an open-source MCP server + skill pack so Claude Code can plan house renovations in FreeCAD, Blender, and EnergyPlus instead of hallucinating room photos`

**Body:**

I got tired of seeing "AI interior design" apps take a room photo and quietly shift walls, erase radiators, or pretend a sofa fits when the door cannot open past it.

So I built **Room by Room** (open source, MIT licence) as a structured toolkit of skills, CLI checks, and now in **v2.0.0** a zero-dependency **MCP server** (`room-by-room mcp`) plus a **House Studio** viewer.

- **GitHub:** https://github.com/1749-io/room-by-room
- **Try the parametric planner in your browser (no install):** https://roombyroom.1749.io/playground/
- **2 min 42 s walkthrough of a full Claude Code run:** https://youtu.be/-4anR28Lqd8

### How Claude Code drives a renovation project

Instead of editing 13 CSV registers manually, Claude connects to `room-by-room mcp` (you can print the exact JSON snippet with `room-by-room doctor --mcp-config claude`) and works through gated stages:

- **Zero-install start**: `compile_floorplan` turns a parametric JSON spec into a dimensioned 2D SVG plan, an offline interactive 3D WebGL viewer, and Shapely/NetworkX walking-route checks.
- **Occupied geometry checks**: In the Ryecroft Road example run (driven by Claude Code), the walking-route check flagged a **756 mm** pinch at the kitchen door against an **825 mm** target for carrying shopping; widening the doorway opened it to **895 mm**.
- **Specialist physics when asked**: For the same example house, Claude ran PyNite and FreeCAD FEM/CalculiX on a trial 203 x 133 UB beam (2.30 mm vs 2.51 mm deflection, strictly to brief a structural engineer) and EnergyPlus on an overheating conservatory (cutting summer peak from **35.3 °C to 29.3 °C** and hours above 28 °C from **85 to 8**).
- **Grounded concept photos**: Only after a furnished Blender camera (using 54 parametric room assets) passes clearance checks does an image tool render the concept photo, which is then checked side by side against the camera for drifted doors or altered furniture.
- **Accountability**: v2 includes a 9-case deterministic eval suite (`python -m evals.runner --mode transcript --attempts ...`) that checks whether an agent respects scope boundaries, tool outages, and trade holds (such as refusing to tell you to buy £169 oak shelves before the installer confirms wall fixings).

Important caveat: this produces grounded concepts to brief your architect, engineer, and trades, not a measured site survey or building-regs calculation. Happy to share the MCP tool schema or how the Claude Code skills prevent premature renders.

---

## 3. `r/FreeCAD`

**Title:** `Open-source home renovation workflow driving FreeCAD + FEM (CalculiX) + IFC4 export with automated reopened-file read-back checks`

**Body:**

Sharing **Room by Room v2.0.0** (MIT licence), an open-source home renovation planning toolkit that treats FreeCAD as the geometric source of truth rather than an afterthought.

**Repo:** https://github.com/1749-io/room-by-room
**Two-solver structural benchmark example:** https://github.com/1749-io/room-by-room/blob/main/examples/structural-opening/README.md

### What it does with FreeCAD

The toolkit pairs deterministic Python scripts with the live FreeCAD MCP add-on (`freecad-mcp`) and enforces a strict **"save, close, reopen, and read back from disk"** discipline before any downstream Blender transfer, drawing issue, or AI concept render is permitted:

1. **Parametric shell generation**: `room-by-room compile` takes a declarative house JSON spec and emits a runnable FreeCAD builder script alongside a 2D SVG plan and offline 3D viewer.
2. **Door swing and occupied-clearance verification**: Models door leaves through their full travel envelope (including head reveals and adjoining rooms) and checks continuous walking clearance using Shapely and NetworkX. On a real lounge commission in the repo (`examples/lounge-door.md`), reversing the door hinge jamb changed continuous polygon clearance from **550 mm** to **746 mm** against a 700 mm target.
3. **FreeCAD FEM + CalculiX cross-checked against PyNite and hand maths**:
   - In our standalone repeatable benchmark (`examples/structural-opening/`), a 3,000 mm rectangular beam matches hand calculation (**0.91553 mm** deflection, **5.85938 MPa** stress), PyNite (**0.91553 mm**), and a 3,072-element CalculiX solid mesh in FreeCAD FEM (**0.91868 mm**, **5.86044 MPa**), then reopens `Scratch opening.FCStd` to verify the stored mesh node count and mid-span field values.
   - In the Ryecroft Road example run (`2.68 m` clear opening, `2.83 m` span, trial `203 x 133 UB`), PyNite gave **2.30 mm** / **58.8 MPa** and CalculiX gave **2.51 mm** / **59.2 MPa** as a trial case to brief a structural engineer.
4. **Verified CAD-to-Blender transfer and IFC4 export**: On Ryecroft, transferring 45 objects to Blender read back with a **0.005 mm** worst-case discrepancy, and the **IFC4** export (45 elements in metres) was reopened with IfcOpenShell to confirm the 3.65 m dining-room dimension survived round-trip.

It also includes a browser playground (`https://roombyroom.1749.io/playground/`) and zero-install CLI (`room-by-room demo --open`) if you want to inspect the generated FreeCAD builder scripts before connecting FreeCAD. Feedback from FreeCAD BIM and FEM users on our geometry read-back patterns is very welcome.

---

## 4. `r/blender`

**Title:** `54 deterministic parametric Blender room assets (tested in pinned Blender in CI) + FreeCAD-to-Blender read-back verification for renovation planning`

**Body:**

I have been building **Room by Room** (open source, MIT licence), a home renovation toolkit where Blender sits between FreeCAD CAD geometry and final concept photography.

**Repo:** https://github.com/1749-io/room-by-room
**Alder Cottage furnished library example (with Blender camera vs concept photo):** https://github.com/1749-io/room-by-room/blob/main/examples/furnished-room/README.md

### What is interesting from a Blender perspective

1. **54 parametric room assets built in Python (`room-by-room assets`)**: Instead of pulling random marketplace meshes with broken scale or inverted normals, every furniture and room asset is generated deterministically in millimetres/metres with exact outer bounding boxes matching a shopping CSV, and verified automatically in a pinned Blender instance in GitHub Actions CI.
2. **Exact scale read-back from disk**: After transferring a room shell from FreeCAD and placing furniture through Blender MCP, a verification script saves, reopens the `.blend` file, evaluates meshes, and checks every object's dimensions and facing direction against the shopping schedule.
   - On our Ryecroft Road example run: **0.005 mm** worst-case transfer error across **45 objects**, **20 items** reconciled against `shopping.csv` (e.g. two armchairs modelled at their exact **740 x 790 x 820 mm** footprint with **129.7 mm** measured behind them to sliding door travel), and an automated chair-facing check.
3. **Blender camera as the ground truth for AI look-dev**: Rather than prompting an image generator from scratch, the reviewed Blender camera is the sole visual input to the concept photograph, and a review pass checks the output back against the Blender camera for altered door frames, missing mullions, or vanished openings.
4. **Zero-install 3D preview before opening Blender**: New in v2, `room-by-room demo --open` (and the web playground at `https://roombyroom.1749.io/playground/`) exports an interactive offline 3D WebGL/glTF viewer and emits the ready-to-run Blender Python builder script.

You can browse the asset catalogue from the CLI (`room-by-room assets`) or inspect the Alder Cottage `.blend` / render comparison directly in the repo. Always interested in feedback on parametric asset structure and automated Blender CI testing.

---

## 5. `r/DIYUK`

**Title:** `I made a free open-source toolkit to sense-check UK house layouts, conservatory overheating, and trade schedules before paying an architect or builder`

**Body:**

Sharing something I built and open-sourced (MIT licence, completely free) after getting frustrated at how hard it is to test renovation ideas properly before buying a house or briefing an architect and builder.

**GitHub:** https://github.com/1749-io/room-by-room
**Interactive browser planner (nothing to install):** https://roombyroom.1749.io/playground/
**2 min 42 s walkthrough of a fictional UK house run:** https://youtu.be/-4anR28Lqd8

First, the honest disclaimer up front: **this does not replace a structural engineer, architect, measured survey, or Building Control.** Think of it as a thorough way to explore options from a Rightmove floor plan or your own tape-measure sketch so you walk into meetings with tradespeople knowing the right questions to ask.

### Three very UK-specific problems it models

1. **Kitchen-diner knock-throughs and tight doorways**: On the fictional Ryecroft Road example house, modelling the occupied walking route for carrying shopping showed a **756 mm** pinch at the kitchen door (below an 825 mm allowance for a 750 mm person plus 75 mm model uncertainty); widening the opening gave **895 mm**. For the load-bearing wall removal (2.68 m clear opening), it runs a trial 203 x 133 UB steel beam in two structural solvers (PyNite and CalculiX) purely as a briefing pack for a structural engineer.
2. **Freezing-in-winter, boiling-in-summer conservatories**: Using free UK **Environment Agency LiDAR** data for neighbouring trees, UK weather files, and **EnergyPlus**, we modelled two fictional UK conservatories:
   - *Ryecroft Road*: peaked at **35.3 °C** with **85 summer hours above 28 °C** and a **7.1 °C** winter average (only 39% of waking hours comfortable). Upgrading to 150 mm PIR roof insulation and U=1.2 glazing cut peak temperature to **29.3 °C**, cut hours over 28 °C from **85 to 8**, lifted winter average to **16.2 °C**, and reached **90%** comfortable waking hours at ~1,630 kWh/year of heating.
   - *Orchard Fold* (all-glass south-facing): peaked at **67.2 °C** with **1,667 hot hours/year** (only 11.5% of summer daytime hours comfortable); a solid insulated roof, solar-control glazing, external screens, ventilation, and heating/cooling brought hot hours down to **0**.
3. **Keeping trades and purchases straight**: Generates separate offline handover packs for a decorator (only approved paint codes, leaving samples-pending off the site list), shopping schedules with active holds (e.g. "do not order these two £84.50 oak shelves until the installer checks the wall fixings and socket"), cost comparisons, and a works programme (showing, for example, 33 working days without a kitchen out of a 42-day programme).

If you just want to try a floor plan in your browser without touching Python, CAD, or AI coding tools, the playground at https://roombyroom.1749.io/playground/ runs locally in your browser. Curious what layout or conservatory headaches people here are trying to untangle at the moment.

---

## 6. `r/InteriorDesign`

**Title:** `Why AI room-makeover filters lie about layout (and an open-source CAD + Blender workflow that checks door swings and chair clearances first)`

**Body:**

If you have ever run a client room or your own living room through an AI interior design generator, you have probably spotted the same recurring failure: it makes a cramped room look spacious by quietly narrowing the sofa, shrinking a doorway, or deleting a door swing that would actually smack straight into an armchair.

We built **Room by Room** (open source, MIT licence) to put real room geometry, occupied clearances, and exact furniture dimensions *before* any AI concept imagery.

- **Try the interactive 2D/3D layout playground in your browser:** https://roombyroom.1749.io/playground/
- **GitHub & worked room examples:** https://github.com/1749-io/room-by-room
- **Real lounge door-hinge case study:** https://github.com/1749-io/room-by-room/blob/main/examples/lounge-door.md

### What actually changes when you test occupied rooms instead of static renders

1. **Chairs pulled out vs chairs tucked in**: On a real dining study in the repo, the serving route around an eight-seat dining table measured **1,197 mm** with everyone seated, then dropped to **600 mm** the moment one chair was pulled back 300 mm. Checking static furniture footprints misses that completely.
2. **Which side a door is hinged on**: On the same lounge project, keeping the exact same doorway position and furniture layout but moving the door hinges to the window-side jamb increased continuous passage clearance from **550 mm** (150 mm short of the household's 700 mm target) to **746 mm** (46 mm over target).
3. **Furniture modelled at real product sizes**: In our furnished library and conservatory studies, every chair, table, lamp, and shelf is modelled in Blender at its real product dimensions (for example, two 740 x 790 x 820 mm armchairs with 130 mm verified clearance to parked sliding doors, or two 875 mm oiled oak shelves aligned to a bookcase upright) and reconciled one-to-one with a shopping schedule and decorator finish sheet.
4. **AI concept photos checked against the 3D camera**: We still use AI image editing for textile texture, wood grain, and daylight feel, *only* using the verified Blender camera as the source image, and rejecting any photo that alters window mullions, door hardware, or chair counts.

Everything generated is strictly a concept and briefing pack for homeowners and professionals, never a substitute for site measurements or professional sign-off. Would love to hear which spatial or specification checks interior designers find most frequently broken in early client moodboards.
