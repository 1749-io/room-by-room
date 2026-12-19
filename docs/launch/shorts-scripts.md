# Short-Form Video Scripts (30 to 45 seconds)

Three vertical (9:16, 1080 x 1920) or square (1:1, 1080 x 1080) teaser scripts ready to render through the [Room by Room film skill](../../skills/room-by-room-film/SKILL.md) using the visual brand in [brand.md](../../skills/room-by-room-film/references/brand.md): warm paper ground (`#f3f1eb`), deep green ink (`#1f3833`), accent (`#205d48`), trial flag (`#d9a441`), Georgia headlines, Segoe UI body, Consolas figures, no voiceover required (channel-thread cards with synthesised cues mastered to -14 LUFS).

Every figure matches [RUN-FIGURES.md](../../examples/ryecroft-film/RUN-FIGURES.md) and [lounge-door.md](../../examples/lounge-door.md).

---

## Short 1: "Caught a 756 mm kitchen door pinch"

- **Target length:** 36 seconds (9:16 vertical or 1:1 square)
- **Hook:** Real failure mode homeowners miss on empty floor plans
- **Audience:** Homeowners, `r/DIYUK`, X/Twitter, YouTube Shorts, LinkedIn native video

| Time | Card title | Call strip (Consolas) | Visual asset | On-screen caption |
| --- | --- | --- | --- | --- |
| 0:00 to 0:05 | **The floor plan looks fine** | `Shapely + NetworkX route check` | [existing-plan.jpg](../../examples/ryecroft-film/film/assets/existing-plan.jpg) | "Can we carry shopping through the kitchen door?" |
| 0:05 to 0:11 | **The requirement** | `750 mm person + 75 mm model uncertainty` | Zoom on kitchen doorway throat in [door-choice.jpg](../../examples/ryecroft-film/film/assets/door-choice.jpg) | **825 mm needed** to be sure the route clears. |
| 0:11 to 0:18 | **Measured as it stands** | `kitchen-door.result.json` | Highlight Route A in [door-choice.jpg](../../examples/ryecroft-film/film/assets/door-choice.jpg) (amber/rust callout) | **756 mm** at the existing kitchen door. 69 mm short. |
| 0:18 to 0:25 | **Widened opening** | `carry-shopping.result.json` | Highlight Route B in [door-choice.jpg](../../examples/ryecroft-film/film/assets/door-choice.jpg) (green callout) | **895 mm** with the doorway widened. Route clears. |
| 0:25 to 0:31 | **Built in 3D, verified back** | `FreeCAD -> Blender (0.005 mm read-back)` | Split frame: [CAM-KITCHEN-01.jpg](../../examples/ryecroft-film/film/assets/CAM-KITCHEN-01.jpg) -> [photo-kitchen.jpg](../../examples/ryecroft-film/film/assets/photo-kitchen.jpg) | Same opening, checked from CAD to concept photo. |
| 0:31 to 0:36 | **End card** | `room-by-room · MIT open source` | [room-by-room.svg](../brand/room-by-room.svg) + URL card | `roombyroom.1749.io/playground` · "Concepts to brief your professional team. Fictional example house." |

---

## Short 2: "Why AI room filters lie vs grounded CAD + Blender"

- **Target length:** 40 seconds (9:16 vertical or 1:1 square)
- **Hook:** Direct visual contrast between pixel guessing and reopened native geometry
- **Audience:** AI builders, interior designers, Blender/FreeCAD users, Show HN audience

| Time | Card title | Call strip (Consolas) | Visual asset | On-screen caption |
| --- | --- | --- | --- | --- |
| 0:00 to 0:06 | **Why AI room filters lie** | `Pixel-only edit vs measured model` | Split card with red/amber warning flag (`#d9a441`) | Upload a room photo to an image filter: walls drift, doors shrink, swings disappear. |
| 0:06 to 0:13 | **Step 1: FreeCAD geometry** | `FreeCAD MCP · reopened from disk` | [cons-cad.jpg](../../examples/ryecroft-film/film/assets/cons-cad.jpg) | Build the real openings first. Sliding doors: **1,540 mm** clear between parked leaves. |
| 0:13 to 0:21 | **Step 2: Blender at exact scale** | `45 objects · 0.005 mm max transfer diff` | [cons-blender.jpg](../../examples/ryecroft-film/film/assets/cons-blender.jpg) | Two **740 x 790 x 820 mm** armchairs. **130 mm** measured behind each chair to leaf travel. |
| 0:21 to 0:29 | **Step 3: Verified AI photo** | `Blender camera = sole image input` | Wipe from [cons-blender.jpg](../../examples/ryecroft-film/film/assets/cons-blender.jpg) to [cons-photo.jpg](../../examples/ryecroft-film/film/assets/cons-photo.jpg) | Checked side by side: 2 armchairs, sliding doors, level floor, matching mullions. |
| 0:29 to 0:35 | **Step 4: Handover pack** | `room-by-room demo --open · MCP server` | [pack-review.jpg](../../examples/ryecroft-film/film/assets/pack-review.jpg) | 2D SVG, 3D viewer, IFC4 export, and trade schedules with active holds. |
| 0:35 to 0:40 | **End card** | `github.com/1749-io/room-by-room` | [room-by-room.svg](../brand/room-by-room.svg) + URL card | `roombyroom.1749.io/playground` · "Open source. Concepts to brief your professional team." |

---

## Short 3: "Fixing a 35 °C conservatory with EnergyPlus + LiDAR"

- **Target length:** 42 seconds (9:16 vertical or 1:1 square)
- **Hook:** Turning an unusable glass conservatory into a year-round room using real open physics tools
- **Audience:** `r/DIYUK`, sustainability/building-physics crowd, YouTube Shorts, LinkedIn

| Time | Card title | Call strip (Consolas) | Visual asset | On-screen caption |
| --- | --- | --- | --- | --- |
| 0:00 to 0:06 | **Too hot in July, too cold in January** | `Ryecroft Road · fictional example house` | [comfort.jpg](../../examples/ryecroft-film/film/assets/comfort.jpg) | As it stands: **35 °C** peak (35.3 °C), **85** summer hours above 28 °C, **7.1 °C** winter average. |
| 0:06 to 0:13 | **Step 1: Real trees from LiDAR** | `QGIS + Environment Agency LiDAR + pvlib` | [trees.jpg](../../examples/ryecroft-film/film/assets/trees.jpg) | Tallest neighbouring trees: **18 m**. Low sun hits the seat 15:40 to 16:30 on 21 September. |
| 0:13 to 0:20 | **Step 2: Rebuild in FreeCAD** | `12 live FreeCAD build steps` | Sequence from `examples/ryecroft-film/film/assets/build/` + [cons-cad.jpg](../../examples/ryecroft-film/film/assets/cons-cad.jpg) | Solid roof with **150 mm PIR insulation**, **U=1.2** low-energy glazing, rooflight and heater. |
| 0:20 to 0:28 | **Step 3: Full-year EnergyPlus check** | `5,110 waking hours (09:00 to 22:00)` | [after.jpg](../../examples/ryecroft-film/film/assets/after.jpg) | Peak **29 °C** (was 35). Above 28 °C: **8 hours** (was 85). Winter: **16 °C** felt. |
| 0:28 to 0:35 | **The result** | `after-all-year.json` | [cons-photo.jpg](../../examples/ryecroft-film/film/assets/cons-photo.jpg) | **90%** of waking hours between 16 and 28 °C, up from **39%**. About **1,630 kWh/yr** heating. |
| 0:35 to 0:42 | **End card** | `room-by-room · MIT open source` | [room-by-room.svg](../brand/room-by-room.svg) + URL card | `roombyroom.1749.io/playground` · "Trial thermal study to brief your architect and engineer." |

---

## Production notes for `room-by-room-film`

- Maintain credit accuracy per [brand.md](../../skills/room-by-room-film/references/brand.md): note that Ryecroft is a fictional example house, list only the tools shown in that specific short, and credit Environment Agency LiDAR (OGL v3.0) and climate.onebuilding.org TMYx in Short 3.
- Keep captions readable on phone screens (minimum equivalent of 42 px at 1080p height) with high contrast on `#f3f1eb` warm paper.
- Do not recolour real tool charts (`door-choice.jpg`, `fem.jpg`, `after.jpg`); mount them cleanly inside warm paper cards.
