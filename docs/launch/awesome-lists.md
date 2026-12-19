# Awesome Lists Pull-Request Snippets

Submit polite, minimal, single-entry PRs **5 to 7 days after** the `v2.0.0` release is live and CI is green on `main`. Check each repository's `CONTRIBUTING.md` for alphabetical sorting, icon conventions, and description length limits before opening the PR.

---

## 1. `awesome-mcp-servers`

- **Target repos:** `punkpeye/awesome-mcp-servers` and `wong2/awesome-mcp-servers`
- **Suggested section:** `Art & Culture` or `3D / Design / CAD` or `Developer Tools` (follow existing repo category)
- **Entry snippet:**

```markdown
- [1749-io/room-by-room](https://github.com/1749-io/room-by-room) 🐍 🏠 - Zero-dependency Python MCP stdio server (`room-by-room mcp`) for home renovation planning: parametric floor-plan compilation (2D SVG + offline 3D viewer), Shapely/NetworkX walking-route clearance checks, 54 parametric Blender assets, and trade handover packs.
```

- **PR title:** `Add Room by Room MCP server (home renovation, CAD & floor-plan planning)`
- **PR body:**

```markdown
Adds [Room by Room](https://github.com/1749-io/room-by-room) (`room-by-room mcp`), a zero-dependency Python stdio MCP server (MIT licence) for AI-assisted home renovation planning.

- Exposes 10 structured tools over JSON-RPC 2.0 (`doctor`, `list_houses`, `start_house`, `add_room`, `house_status`, `list_assets`, `compile_floorplan`, `check_routes`, `export_studio`, `convert_units`).
- Pairs with local FreeCAD MCP and Blender MCP for full CAD/3D round-trip verification, and runs standalone with Python alone for parametric 2D SVG plans and interactive 3D previews.
- Includes a 12-case deterministic agent evaluation suite (`evals/`).
```

---

## 2. `awesome-freecad`

- **Target repo:** Community Awesome FreeCAD lists (e.g. `FreeCAD` ecosystem / macro / workflow lists)
- **Suggested section:** `BIM / Architecture` or `Automation & Scripting`
- **Entry snippet:**

```markdown
- [Room by Room](https://github.com/1749-io/room-by-room) - Open-source home renovation planning toolkit (MIT) driving FreeCAD, FreeCAD FEM (CalculiX), and IFC4 export with automated reopened-file read-back checks, occupied door-swing clearance studies, and CAD-to-Blender verification.
```

- **PR title:** `Add Room by Room (open-source renovation workflow for FreeCAD, FEM, and IFC4)`
- **PR body:**

```markdown
Adds [Room by Room](https://github.com/1749-io/room-by-room), an MIT-licensed open-source renovation planning toolkit built around FreeCAD as geometric source of truth.

- Generates editable FreeCAD builder scripts from declarative JSON room specs (`room-by-room compile`).
- Includes a reproducible FreeCAD FEM + CalculiX vs PyNite structural opening benchmark (`examples/structural-opening/`) and IFC4 round-trip read-back verification with IfcOpenShell.
- Enforces closing, reopening, and re-measuring saved `.FCStd` models before downstream Blender transfer or drawing release.
```

---

## 3. `awesome-blender`

- **Target repo:** Community Awesome Blender lists (e.g. `agmmnn/awesome-blender` or similar Python/ArchViz lists)
- **Suggested section:** `Architecture & Interior` or `Scripting & Automation`
- **Entry snippet:**

```markdown
- [Room by Room](https://github.com/1749-io/room-by-room) - Open-source home renovation toolkit (MIT) featuring 54 deterministic parametric Python room assets (verified in pinned Blender in CI), FreeCAD-to-Blender read-back checks, and Blender-camera-grounded concept review.
```

- **PR title:** `Add Room by Room (54 deterministic parametric Blender room assets & archviz workflow)`
- **PR body:**

```markdown
Adds [Room by Room](https://github.com/1749-io/room-by-room), an MIT-licensed Python toolkit for architectural renovation planning in Blender.

- Ships 54 deterministic parametric furniture and room assets (`skills/blender-interiors/scripts/room_assets/`) verified automatically in a pinned Blender build in CI.
- Reopens saved `.blend` scenes to verify exact product dimensions, chair facing directions, and CAD-to-Blender scale transfer against a room shopping schedule.
- Uses reviewed Blender cameras as the sole geometric input for downstream concept photos.
```

---

## 4. `awesome-ai-agents`

- **Target repos:** `e2b-dev/awesome-ai-agents`, `kyrolabs/awesome-agents`, or `Shubhamsaboo/awesome-llm-apps`
- **Suggested section:** `Open-Source Vertical Agents` or `Engineering / CAD / Architecture`
- **Entry snippet:**

```markdown
- [Room by Room](https://github.com/1749-io/room-by-room) - Open-source AI agent toolkit (MIT) for grounded home renovation planning across FreeCAD, IFC4 BIM, Blender, Shapely/NetworkX, QGIS, EnergyPlus, and an offline House Studio, complete with a 24-tool stdio MCP server and a 12-case deterministic governance evaluation benchmark (`evals/`).
```

- **PR title:** `Add Room by Room (open-source CAD, Blender, and building-physics agent toolkit + eval suite)`
- **PR body:**

```markdown
Adds [Room by Room](https://github.com/1749-io/room-by-room), an MIT-licensed toolkit and MCP server for coding agents (Claude Code, Codex, Cursor, Antigravity) planning house renovations.

- Grounds agent outputs in deterministic geometry and physics tools (FreeCAD, Blender, Shapely/NetworkX, PyNite/CalculiX, QGIS/pvlib/EnergyPlus) instead of pixel-only image filters.
- Includes a zero-install interactive playground (`https://roombyroom.1749.io/playground/`) and local CLI demo (`room-by-room demo --open`).
- Ships an executable 12-case deterministic evaluation benchmark (`evals/`) scoring scope, evidence, decision ownership, and delivered artefacts independently.
```

---

## 5. `awesome-open-source-architecture`

- **Target repos:** Open-source architecture / AEC / BIM lists (e.g. `OSArch` curated lists / `awesome-aec` / `awesome-bim`)
- **Suggested section:** `Workflows, Planning & Simulation`
- **Entry snippet:**

```markdown
- [Room by Room](https://github.com/1749-io/room-by-room) - MIT-licensed home renovation planning workflow combining parametric 2D SVG/3D WebGL compilation, FreeCAD BIM/FEM, IfcOpenShell IFC4 verification, Shapely/NetworkX occupied-route analysis, QGIS/pvlib/EnergyPlus glazed-room thermal studies, Blender interiors, and standalone offline trade handover packs.
```

- **PR title:** `Add Room by Room (open-source FreeCAD, IFC4, EnergyPlus, and Blender renovation workflow)`
- **PR body:**

```markdown
Adds [Room by Room](https://github.com/1749-io/room-by-room), an open-source (MIT) renovation planning toolkit designed to produce grounded concept models and briefing packs for architects, engineers, and tradespeople.

- Connects open AEC tools end to end: parametric JSON -> 2D SVG + 3D WebGL -> FreeCAD -> IFC4 (IfcOpenShell) -> PyNite/CalculiX -> QGIS/pvlib/EnergyPlus -> Blender -> offline homeowner, architect, buyer, and decorator handover packs.
- Includes worked reproducible examples (`examples/conservatory/`, `examples/structural-opening/`, `examples/furnished-room/`, `examples/trade-schedules/`) and a browser playground at `https://roombyroom.1749.io/playground/`.
```
