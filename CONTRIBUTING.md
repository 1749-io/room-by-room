# Working on the renovation toolkit

## Try a release

Use Python 3.11 or 3.12 and Git. In a new virtual environment, run the following from the repository root. On Windows activate the environment with `.venv\Scripts\Activate.ps1`. On macOS or Linux use `source .venv/bin/activate`.

```sh
python -m venv .venv
# Activate .venv before the next command
python -m pip install -r requirements/dev.txt
python examples/trade-schedules/replay.py "../Alder demo"
```

Use a new output directory for each replay. Open the printed `Start here.html`. The house issue contains a room review, drawing, shopping workbook, three audience editions and three trade schedules. Each can be forwarded separately. The example uses fictional decisions and geometry. For a first run with standard Python only, try `python examples/whole-house-changes/replay.py quotes`.

## Where changes belong

| Location | Responsibility |
| --- | --- |
| [house.py](house.py) and [room_by_room/](room_by_room/) | Core project CLI (`room-by-room`), 24-tool zero-dependency MCP server (`mcp_server.py`), wheel runtime data helpers (`_pkgdata.py`), environment checker (`doctor.py`), metric/imperial units (`units.py`), listing dimension parser (`intake.py`), UK/US planning & consents pre-screener (`consents.py`), declarative parametric 2D/3D/IFC4/diff/Blender-cutaway compiler (`parametric/`), deterministic layout optimiser (`optimiser.py`), MEP pre-checks (`mep.py`), ergonomics auditor (`ergonomics.py`), multi-market budget estimator (`pricing.py`), pure-Python physics pre-checks (`physics/`), visual local House Studio (`studio/`), revision safety and route/opening checks. |
| [AGENTS.md](AGENTS.md), [CLAUDE.md](CLAUDE.md), [.claude-plugin/](.claude-plugin/) and [skills/](skills/) | Cross-harness agent instructions, plugin manifests and task-specific skills (including the 54-asset deterministic Blender library). |
| [templates/](templates/) | The house dashboard, brief, room files and registers created by the CLI. Keep existing houses readable when adding a field. |
| [tools/](tools/) and [site/](site/) | Static website generator (`build_site.py`), recipient pack renderers, and CI verification scripts (`check_docs.py`, `check_public_tree.py`, `check_workflow_changes.py`). |
| [examples/](examples/README.md) | Fictional inputs, expected outcomes, parametric demo specs (`examples/parametric-demo/`), executable replays and worked decisions. |
| [evals/](evals/README.md) | Executable 12-case agent evaluation benchmark suite with multi-axis deterministic graders. |
| [docs/](docs/agent-workflow.md) | Workflow maps, evidence requirements, tool setup, publishing docs and launch kit (`docs/launch/`). |
| [tests/](tests/) | Regression, Blender asset geometry, parametric compiler, House Studio, website/SEO, MCP/CLI, eval and offline Playwright browser checks. |

## Route a request

| When the homeowner asks for | Start here | Evidence for the handover |
| --- | --- | --- |
| A floor plan, listing or sketch turned into an instant 2D/3D layout | [Parametric floorplan](skills/parametric-floorplan/SKILL.md) | Validated `house_spec` JSON, 2D SVG plan, offline 3D viewer, route clearances and FreeCAD/Blender scripts |
| A change, trade-off or survey decision | [Renovation pack](skills/renovation-pack/SKILL.md) | Brief, permissions, responsible decision-maker and next evidence |
| A measured alteration or occupied layout | [FreeCAD renovation](skills/freecad-renovation/SKILL.md) | Reopened native geometry, checked plan and section where required |
| Does the furnished room work for the people using it? | [Living in the Room](skills/living-in-the-room/SKILL.md) | Occupied use, obstacle and photo findings |
| Furniture options or a furnished camera | [Blender interiors](skills/blender-interiors/SKILL.md) | Permitted study returned to CAD, or product-matched camera and scene read-back |
| A schedule, drawing, room, audience edition or house ZIP | [Pack delivery](skills/pack-delivery/SKILL.md) | Frozen commission, checked standalone files and a reader receipt |
| Existing and proposed property brochures | [Property comparison](skills/property-comparison-pack/SKILL.md) | Signed visual placements across the two tours and printed pages |
| A film or clip about the toolkit | [Room by Room film](skills/room-by-room-film/SKILL.md) | A fictional example run, a figure-to-source table and the checked delivered file |

## Verify a contribution

```sh
python -m unittest discover -s tests -v
python -m playwright install chromium
python tests/browser/comparison_pack.py
python tests/browser/component_pack.py
python tests/browser/audience_packs.py
python tests/browser/trade_schedules.py
```

On a minimal Linux installation, use `python -m playwright install --with-deps chromium` to install the browser and its system libraries. System package installation may require administrator access.

For changes to the [room asset library](skills/blender-interiors/references/room-assets.md), run `python -m unittest discover -s tests -p test_room_assets.py -v` with Blender installed, or set `BLENDER` to its executable. Its geometry tests skip without Blender. CI runs them in a pinned Blender release and fails if they are skipped. For changes to a workbook or editable deck, also run the matching browser script with `--office /path/to/soffice` to recalculate or render the edited file in LibreOffice. For changes to room workflow code, skills or review registers, update the room map or its review text and commit the regenerated SVGs. Pack-delivery changes use the pack map. Install the locked Graphviz renderer with `npm ci --prefix docs/graphviz --ignore-scripts`, then run `python docs/render_workflow.py`. CI compares a clean render with the published files and checks the PR diff for the corresponding diagram update. Use `python docs/render_workflow.py --check` and `python tools/check_workflow_changes.py origin/main` to repeat the checks locally on your commits. For native geometry or camera changes, follow the [tool readiness checks](docs/tools.md) on a scratch document and inspect the saved result.

Use a fictional example for a regression. Show the input, deciding observation and recipient file. Keep household sources, quotes, camera exports and revision archives in private storage. For changes to agent instructions, review the [behaviour cases](examples/agent-review.md) alongside the applicable software tests.

## Preparing a public revision

Start from the public toolkit's own history. Bring separately reviewed source changes into this checkout. Keep private project history, branches, issue exports, local agent folders and household backups in their owning storage.

Stage the intended changes, then run `python tools/check_docs.py` and `python tools/check_public_tree.py --history`. The second command checks all reachable commits for private paths, reads the Git index and checks binary content against [the asset inventory](examples/asset-inventory.json). For a new binary, inspect its contents, metadata, origin and redistribution terms, then record its path and SHA-256. For a pack, also reproduce it from its fictional inputs, open its nested Office files and compare its recipient files. Keep the licence notices with the work. [Dependency and asset terms](THIRD-PARTY.md)

Test a fresh clone in a path containing spaces. Run the suite and offline reader checks there. Scan the candidate's Git history and the clean tree, including nested archives, with the pinned scanner in [the privacy workflow](.github/workflows/checks.yml). Track local review evidence privately. At first publication apply the [main ruleset](.github/rulesets/main.json) and verify that the required check names match the jobs that actually ran. Enable the destination's available secret scanning, push protection and private reporting and check their settings there.
