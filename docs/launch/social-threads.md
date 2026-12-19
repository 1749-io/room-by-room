# Social Launch Copy: X / Twitter Thread & LinkedIn Post

All numbers match [RUN-FIGURES.md](../../examples/ryecroft-film/RUN-FIGURES.md), [Orchard Fold results.json](../../examples/conservatory/reference/results.json), and [lounge-door.md](../../examples/lounge-door.md). Visual asset paths point to real tracked files in this repository.

---

## X / Twitter Engineering Thread (7 posts)

### Post 1 (Hook + Social Preview / Walkthrough Video)

Most "AI home renovation" tools are image filters in disguise. They make a tight room look great by shrinking the sofa, shifting a doorway, or deleting a door swing.

We just released Room by Room v2.0 (open source, MIT): an AI agent toolkit grounded in FreeCAD, Blender, EnergyPlus, Shapely, and a zero-dependency MCP server.

Try it in your browser (zero install): https://roombyroom.1749.io/playground/
GitHub: https://github.com/1749-io/room-by-room

- **Attach:** Native upload of the Ryecroft Road film (2 min 42 s, or a 30 s cut) or PNG export of [social-preview.svg](../brand/social-preview.svg).

### Post 2 (Occupied Routes: 756 mm Kitchen Door Pinch)

Empty floor plans lie. A room looks fine until someone carries shopping through it or pulls out a dining chair.

On the fictional Ryecroft Road run, Shapely + NetworkX measured **756 mm** at the kitchen door against an **825 mm** requirement (750 mm person + 75 mm model uncertainty). Widening the doorway opened the route to **895 mm**.

On a real lounge commission in the repo, moving door hinges to the opposite jamb took clearance from **550 mm** to **746 mm**.

- **Attach:** [door-choice.jpg](../../examples/ryecroft-film/film/assets/door-choice.jpg)

### Post 3 (Two-Solver Structural Trial Case)

Can the kitchen wall come out? Instead of guessing, the agent flags load-bearing walls and runs a trial steel beam through two independent solvers:

- Clear opening: 2.68 m (2.83 m span, trial 203 x 133 UB)
- PyNite deflection: **2.30 mm** (58.8 MPa mid-span stress)
- FreeCAD FEM / CalculiX: **2.51 mm** (59.2 MPa)

Strictly labelled as a trial case to brief a structural engineer, never a compliance sign-off.

- **Attach:** [fem.jpg](../../examples/ryecroft-film/film/assets/fem.jpg) and [solver.jpg](../../examples/ryecroft-film/film/assets/solver.jpg)

### Post 4 (LiDAR + EnergyPlus Conservatory Study)

Why do UK conservatories bake in July and freeze in January?

Using Environment Agency LiDAR in QGIS (capturing 18 m neighbouring trees), pvlib, and EnergyPlus on Ryecroft:
- Before: **35.3 °C** peak, **85** summer hours > 28 °C, **7.1 °C** winter average (39% waking hours comfortable)
- After (150 mm PIR roof insulation + U=1.2 glazing, built live in FreeCAD): **29.3 °C** peak, **8** hours > 28 °C, **16.2 °C** winter average (**90%** comfortable, 1,631 kWh/yr heating)

- **Attach:** [trees.jpg](../../examples/ryecroft-film/film/assets/trees.jpg) and [after.jpg](../../examples/ryecroft-film/film/assets/after.jpg)

### Post 5 (Reopened CAD -> Blender -> Verified AI Photo)

The rule that stops AI hallucination: save, close, reopen the native files, and read geometry back from disk.

- FreeCAD -> Blender transfer on Ryecroft: **0.005 mm** worst difference across 45 objects
- IFC4 export (45 elements in metres) verified back via IfcOpenShell
- New in v2: **54 deterministic parametric Blender room assets** verified in pinned Blender in CI
- AI concept photos take the verified Blender camera as their sole visual input and get checked side by side against it

- **Attach (3-image carousel):** [cons-cad.jpg](../../examples/ryecroft-film/film/assets/cons-cad.jpg), [cons-blender.jpg](../../examples/ryecroft-film/film/assets/cons-blender.jpg), [cons-photo.jpg](../../examples/ryecroft-film/film/assets/cons-photo.jpg)

### Post 6 (Zero-Install v2: CLI, MCP Server, House Studio & Deterministic Evals)

You no longer need FreeCAD or Blender installed just to start. New in v2.0:

- `room-by-room demo --open`: 2D SVG plans + interactive offline 3D viewer in 30 seconds
- `room-by-room mcp`: zero-dependency stdio MCP server (10 tools) for Claude Code, Codex, Cursor, and Antigravity
- `room-by-room studio`: local House Studio dashboard + offline HTML export
- `evals/`: 12-case deterministic agent benchmark that fails any agent inventing an approval, moving fixed plumbing, or releasing an order past an active trade hold

- **Attach:** [pack-start.jpg](../../examples/ryecroft-film/film/assets/pack-start.jpg)

### Post 7 (Honest Boundaries + CTA)

Everything Room by Room produces is a grounded concept pack to brief your architect, structural engineer, joiner, and builder. Never a site survey, structural design, or building-regs approval.

- Interactive playground: https://roombyroom.1749.io/playground/
- Repo & worked examples (MIT): https://github.com/1749-io/room-by-room
- Full 2m 42s walkthrough: https://youtu.be/-4anR28Lqd8

---

## LinkedIn Launch Post (Niall / 1749 Technical Founder Angle)

**Attach:** Side-by-side composite or carousel of [cons-cad.jpg](../../examples/ryecroft-film/film/assets/cons-cad.jpg), [cons-blender.jpg](../../examples/ryecroft-film/film/assets/cons-blender.jpg), and [cons-photo.jpg](../../examples/ryecroft-film/film/assets/cons-photo.jpg) (or [library-camera.png](../../examples/furnished-room/reference/library-camera.png) beside [library-concept.png](../../examples/furnished-room/reference/library-concept.png)).

**Post body:**

We just released **Room by Room v2.0.0**, an open-source home renovation planning toolkit built at 1749 (MIT licence).

Most AI interior design tools work backwards. They start with a photograph, run an image filter, and produce something persuasive that quietly breaks physics: doors shrink, radiators disappear, and armchairs sit inside door swings.

Room by Room puts deterministic geometry and engineering checks first, and treats AI imagery as the last step rather than the source of truth.

When an AI coding agent (Claude Code, Codex, Cursor, or Antigravity) works on a house in Room by Room, it uses real tools and reopens every saved file from disk to verify what was built:

1. **Occupied circulation, not empty rooms (Shapely + NetworkX).** On our fictional Ryecroft Road example house, carrying shopping through the existing kitchen door measured **756 mm** against an **825 mm** target; widening the doorway reached **895 mm**. On a real lounge commission documented in the repository, simply changing which jamb carried the hinges moved continuous clearance from **550 mm** to **746 mm**.
2. **Specialist physics when the brief asks for it.** For Ryecroft's fictional 2.68 m kitchen opening, the agent cross-checked a trial 203 x 133 UB beam across **PyNite** (2.30 mm deflection) and **FreeCAD FEM / CalculiX** (2.51 mm) as a briefing case for a structural engineer. For the overheating conservatory, public Environment Agency LiDAR in **QGIS**, **pvlib**, and **EnergyPlus** showed a **35.3 °C** summer peak and **85 hours** above 28 °C; modelling a rebuilt insulated roof (150 mm PIR, U=1.2 glazing) cut the peak to **29.3 °C**, reduced hot hours to **8**, and lifted comfortable waking hours from **39% to 90%**.
3. **CAD-to-Blender precision and verified photography.** On Ryecroft, transferring 45 objects from FreeCAD to Blender read back within **0.005 mm**, exported an **IFC4** model verified with IfcOpenShell, and fed reviewed Blender cameras into concept photos checked side by side for drifted openings or missing furniture.
4. **What is new in v2.0.0:**
   - A **zero-install browser playground** (`https://roombyroom.1749.io/playground/`) and a 30-second local CLI demo (`room-by-room demo --open`) generating dimensioned 2D SVGs and an interactive offline 3D viewer without installing CAD first.
   - A **zero-dependency MCP server** (`room-by-room mcp`) exposing 10 validated workflow tools directly to coding agents.
   - **54 deterministic parametric Blender room assets**, verified automatically in a pinned Blender build in CI.
   - A local **House Studio** (`room-by-room studio`) and a **12-case deterministic agent evaluation benchmark** (`evals/`) that hard-fails any agent that invents an approval, alters protected furniture, moves fixed plumbing, or releases a purchase past an active trade hold (such as ordering £169 oak shelves before the installer checks wall fixings).

One boundary we keep front and centre across the repo and every handover pack: none of this is a site survey, structural design, or compliance sign-off. It gives homeowners and small practices grounded concepts, models, and trade schedules to brief their architect, engineer, joiner, and builder properly.

Explore the playground, run the demo, or inspect the worked examples:
- Interactive playground: https://roombyroom.1749.io/playground/
- GitHub repository: https://github.com/1749-io/room-by-room
- 2 min 42 s Ryecroft Road walkthrough: https://youtu.be/-4anR28Lqd8
