# Room by Room v2.0.0 Launch Kit

This folder holds the complete, fact-checked launch material for **Room by Room v2.0.0** (`1749-io/room-by-room`). Every numerical claim is traced to [examples/ryecroft-film/RUN-FIGURES.md](../../examples/ryecroft-film/RUN-FIGURES.md), [examples/conservatory/reference/results.json](../../examples/conservatory/reference/results.json), [examples/lounge-door.md](../../examples/lounge-door.md), [examples/structural-opening/README.md](../../examples/structural-opening/README.md), or the v2.0.0 repository modules.

Voice rule from [brand.md](../../skills/room-by-room-film/references/brand.md): plain British English, concrete measured figures with units and limits, no superlatives, and no promises about a finished home. The toolkit produces grounded concepts to brief a professional team.

## Contents

- [show-hn.md](show-hn.md): Show HN title candidates and first comment.
- [reddit-posts.md](reddit-posts.md): Six native posts for `r/LocalLLaMA`, `r/ClaudeAI`, `r/FreeCAD`, `r/blender`, `r/DIYUK`, and `r/InteriorDesign`.
- [social-threads.md](social-threads.md): X/Twitter engineering thread with exact repo visual assets, plus LinkedIn launch post.
- [shorts-scripts.md](shorts-scripts.md): Three 30 to 45 second teaser scripts formatted for the [Room by Room film skill](../../skills/room-by-room-film/SKILL.md).
- [awesome-lists.md](awesome-lists.md): Targeted pull-request snippets for five curated lists.
- [docs/brand/social-preview.svg](../brand/social-preview.svg): 1280 x 640 GitHub Social Preview graphic.

## Recommended GitHub repository metadata

**Repository description (157 characters):**

> Open-source AI home renovation toolkit: parametric floor plans, FreeCAD & Blender geometry, route & thermal checks, MCP server, and trade handover packs.

**Homepage URL:**

> `https://roombyroom.1749.io/`

**GitHub Topics (14 tags):**

`home-renovation`, `ai-agents`, `mcp`, `mcp-server`, `freecad`, `blender`, `architecture`, `cad`, `bim`, `ifc`, `energyplus`, `floor-plan`, `interior-design`, `open-source`

**Social preview image:**

Render [docs/brand/social-preview.svg](../brand/social-preview.svg) to a 1280 x 640 PNG (at 2x DPI if crispness helps, or exact 1280 x 640) and upload under **Settings -> General -> Social preview**.

## Release v2.0.0 pre-flight checklist

Complete every item before publishing the release or posting on Hacker News:

1. **Green CI on `main`**: Confirm all workflows in `.github/workflows/` pass, including `tests/test_evals.py`, `tools/check_docs.py`, `tools/check_public_tree.py`, and the pinned Blender room asset geometry checks.
2. **Zero-install demo smoke test**: Run `pip install -e .`, `room-by-room doctor`, and `room-by-room demo --open` on a clean environment and confirm the 2D SVG plan, 3D viewer, route checks, and House Studio open cleanly offline.
3. **MCP smoke test**: Run `room-by-room doctor --mcp-config claude` and `room-by-room doctor --mcp-config codex`, and confirm `room-by-room mcp` responds to `initialize` and `tools/list` over stdio.
4. **Live playground & site verification**: Confirm `https://roombyroom.1749.io/`, `https://roombyroom.1749.io/playground/`, and `https://youtu.be/-4anR28Lqd8` load quickly on desktop and mobile with no broken images or console errors.
5. **Eval benchmark verification**: Run `python -m evals.runner --mode both` and verify `builtin-reference` scores 9/9 and `builtin-naive` scores 0/9.
6. **GitHub Social Preview uploaded**: Upload the PNG export of [docs/brand/social-preview.svg](../brand/social-preview.svg) and verify the Open Graph card via a link preview check.
7. **GitHub Release `v2.0.0`**: Tag `v2.0.0`, paste concise engineering release notes (zero-install parametric compiler + 3D viewer, `room-by-room` CLI and MCP server, 54 parametric Blender assets, local House Studio, interactive browser playground, 9-case agent eval suite), and link the Ryecroft Road walkthrough video.
8. **Issue templates and discussions**: Ensure GitHub Issues is open and README quickstart commands copy-paste cleanly on macOS, Linux, and Windows.

## Coordinated launch timing sequence

Aim for a **Tuesday or Wednesday** (avoiding major AI model drop days and UK/US public holidays). All times below are UTC / UK (GMT/BST).

| Window | Channel | Action | Goal |
| --- | --- | --- | --- |
| T-24h | GitHub | Publish `v2.0.0` release, upload social preview PNG, verify `https://roombyroom.1749.io/playground/` | Clean landing page before traffic arrives |
| T+0h (13:30 UTC / 08:30 EST) | **Hacker News (Show HN)** | Post Show HN linking `https://github.com/1749-io/room-by-room` (or `https://roombyroom.1749.io/playground/`), post the first comment within 2 minutes, stay online for 4 hours answering engineering questions directly | Deep technical discussion and GitHub stars |
| T+1h (14:30 UTC) | **X / Twitter** | Post the 7-post engineering thread from [social-threads.md](social-threads.md) with attached CAD/Blender/photo proof stills | Visual reach across AI agent, CAD, and Blender builders |
| T+1.5h (15:00 UTC) | **LinkedIn** | Publish the founder post from [social-threads.md](social-threads.md) with the 3-way CAD / Blender / AI photo comparison image and link in the post or first comment | Architecture, engineering, and technical founder audience |
| T+4h (17:30 UTC) | **Reddit Wave 1** | Post tailored engineering write-ups to `r/LocalLLaMA` and `r/ClaudeAI` (staggered by 30 min, zero cross-posting spam) | Agentic MCP and local-tooling builders |
| Day 2 (13:00 UTC) | **Reddit Wave 2** | Post CAD and 3D-focused write-ups to `r/FreeCAD` and `r/blender`, focusing on read-back verification and 54 parametric assets | Open-source CAD and Blender contributors |
| Day 3 (10:00 UTC) | **YouTube Shorts + LinkedIn native clip** | Publish Short 1 ("Caught a 756 mm kitchen door pinch") from [shorts-scripts.md](shorts-scripts.md) | Short-form visual discovery |
| Day 4 (11:00 UTC) | **Reddit Wave 3** | Post homeowner-oriented write-ups to `r/DIYUK` (Ryecroft conservatory + wall removal workflow, clearly caveated as concepts for a structural engineer) and `r/InteriorDesign` (why AI room filters mislead on door swings and furniture scale) | Real homeowners and renovation planners |
| Day 5 to Day 7 | **Awesome Lists** | Open polite, minimal PRs from [awesome-lists.md](awesome-lists.md) only after `v2.0.0` is live and CI is green | Long-tail developer discovery |
| Week 2 | **YouTube Shorts 2 & 3** | Publish Short 2 ("Why AI room filters lie") and Short 3 ("Fixing a 35 °C conservatory") | Sustained momentum after launch week |

## Community reply principles

- **Answer sceptics with numbers and limits.** If someone asks whether it replaces a structural engineer or architect, agree immediately: no. The PyNite/CalculiX beam check (2.30 mm vs 2.51 mm deflection on the fictional 2.68 m opening) is a trial case to brief an engineer, never a compliance calculation.
- **Own the failure modes openly.** Mention that AI image models still move doors, invent sunlight, and break jambs when left unchecked, which is why the toolkit enforces side-by-side Blender camera verification and deterministic eval holds (`evals/`).
- **Point straight to zero-install proof.** When commenters ask "do I need FreeCAD and Blender just to try it?", point them to `https://roombyroom.1749.io/playground/` and `room-by-room demo --open`.
