"""Instant 30-second zero-install parametric demo runner.

Compiles the three curated example specifications from `examples/parametric-demo/`:
- `maple-cottage.json` -> `before/` (Baseline kitchen-diner with restricted route)
- `maple-cottage-fixed.json` -> `after/` (Rearranged within permissions, routes fit)
- `willow-terrace.json` -> `willow-terrace/` (Multi-room open-plan kitchen/dining/conservatory)

Writes a unified `manifest.json` and generates an offline visual Studio via
`room_by_room.studio.export_house_studio` when available, falling back cleanly
to a self-contained comparison `index.html`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
import webbrowser
from xml.sax.saxutils import escape

from room_by_room import units as units_mod
from room_by_room.parametric.compiler import compile_house

DEMO_SPECS_DIR = Path(__file__).resolve().parents[2] / "examples" / "parametric-demo"


def _load_spec(filename: str) -> dict[str, Any]:
    path = DEMO_SPECS_DIR / filename
    if not path.is_file():
        raise FileNotFoundError(f"Demo specification missing: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _build_fallback_index_html(summary: dict[str, Any]) -> str:
    """Fallback standalone offline comparison HTML if room_by_room.studio is unavailable."""
    before = summary["demos"]["maple_cottage_before"]
    after = summary["demos"]["maple_cottage_after"]
    willow = summary["demos"]["willow_terrace"]
    delta_mm = summary["comparison"]["carry_shopping_gain_mm"]
    delta_str = (
        units_mod.format_length(delta_mm, summary["units"], compact=True)
        if delta_mm is not None
        else "n/a"
    )

    def card_html(title: str, sub: str, folder: str, manifest: dict[str, Any]) -> str:
        route_rows = []
        for r in manifest["route_results"].values():
            cls = "pass" if r["status"] == "fits" else ("fail" if r["status"] == "restricted" else "warn")
            route_rows.append(
                f'<li><span class="badge {cls}">{escape(r["status"].upper())}</span> '
                f'{escape(r["name"])}: <strong>{escape(r["tested_formatted"])}</strong> '
                f'(target {escape(r["required_formatted"])}, beside {escape(str(r.get("beside") or "none"))})</li>'
            )
        routes_ul = "<ul class='routes'>" + "".join(route_rows) + "</ul>"
        return f"""
        <section class="card">
          <div class="card-head">
            <div>
              <h2>{escape(title)}</h2>
              <p class="sub">{escape(sub)} | {escape(manifest["total_area_formatted"])} | {manifest["item_count"]} items ({escape(manifest["total_cost_formatted"])})</p>
            </div>
            <div class="actions">
              <a href="{escape(folder)}/plan.svg" target="_blank">Open 2D SVG</a>
              <a href="{escape(folder)}/viewer_3d.html" target="_blank" class="primary">Open 3D Viewer</a>
            </div>
          </div>
          {routes_ul}
          <div class="media-grid">
            <object data="{escape(folder)}/plan.svg" type="image/svg+xml" class="plan-frame"></object>
            <iframe src="{escape(folder)}/viewer_3d.html" title="{escape(title)} 3D viewer" class="viewer-frame"></iframe>
          </div>
        </section>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Room by Room | Parametric Zero-Install Demo</title>
<style>
  body {{ margin: 0; background: #f6f3eb; color: #1f332c; font-family: system-ui, -apple-system, sans-serif; }}
  header {{ background: #163c32; color: #f6f3eb; padding: 24px 32px; border-bottom: 3px solid #c88a3b; }}
  header h1 {{ margin: 0; font-family: Georgia, serif; font-size: 28px; }}
  header p {{ margin: 6px 0 0 0; color: #d3dfd9; font-size: 14px; }}
  main {{ max-width: 1360px; margin: 24px auto; padding: 0 24px 40px; display: flex; flex-direction: column; gap: 24px; }}
  .delta-banner {{ background: #fbf9f4; border: 1px solid #8fa396; border-left: 5px solid #205d48; border-radius: 6px; padding: 14px 18px; font-size: 14px; }}
  .card {{ background: #fbf9f4; border: 1px solid #d5ddd7; border-radius: 8px; padding: 18px 20px; }}
  .card-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }}
  .card h2 {{ margin: 0; font-family: Georgia, serif; color: #163c32; font-size: 20px; }}
  .sub {{ margin: 4px 0 0 0; font-size: 13px; color: #52665e; }}
  .actions {{ display: flex; gap: 8px; }}
  .actions a {{ text-decoration: none; font-size: 13px; font-weight: 600; padding: 7px 12px; border-radius: 5px; border: 1px solid #163c32; color: #163c32; }}
  .actions a.primary {{ background: #163c32; color: #f6f3eb; }}
  .routes {{ margin: 12px 0; padding-left: 18px; font-size: 13px; line-height: 1.7; }}
  .badge {{ display: inline-block; padding: 1px 7px; border-radius: 3px; font-size: 11px; font-weight: 700; color: #fff; margin-right: 4px; }}
  .badge.pass {{ background: #205d48; }}
  .badge.fail {{ background: #a6462b; }}
  .badge.warn {{ background: #c88a3b; color: #1f332c; }}
  .media-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 12px; }}
  .plan-frame, .viewer-frame {{ width: 100%; height: 420px; border: 1px solid #d5ddd7; border-radius: 6px; background: #f6f3eb; }}
  @media (max-width: 960px) {{ .media-grid {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
  <header>
    <h1>Room by Room Parametric Demo</h1>
    <p>Zero-install 2D architectural plans, offline interactive 3D viewers, Shapely/NetworkX walking-route checks, and native FreeCAD/Blender builders.</p>
  </header>
  <main>
    <div class="delta-banner">
      <strong>Maple Cottage Before vs After:</strong> Moving the oak sideboard to the west wall and shifting the dining table 220 mm east increases the shopping route clearance by <strong>+{escape(delta_str)}</strong>, turning a restricted pinch into a clear passing corridor.
    </div>
    {card_html("Maple Cottage: Baseline (Before)", "Restricted shopping route pinch beside occupied chairs and sideboard", "before", before)}
    {card_html("Maple Cottage: Rearranged (After)", "Permitted rearrangement clearing above 900 mm", "after", after)}
    {card_html("Willow Terrace: Multi-Room Open Plan", "Kitchen, dining room and garden conservatory with sliding glazed doors", "willow-terrace", willow)}
  </main>
</body>
</html>
"""


def run_demo(
    output_dir: Path,
    *,
    units: str = "metric",
    open_browser: bool = False,
) -> dict[str, Any]:
    """Compile all curated parametric demo specs and generate the offline studio."""
    display_units = units_mod.normalise_units(units)
    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)

    before_manifest = compile_house(
        _load_spec("maple-cottage.json"),
        out / "before",
        units=display_units,
    )
    after_manifest = compile_house(
        _load_spec("maple-cottage-fixed.json"),
        out / "after",
        units=display_units,
    )
    willow_manifest = compile_house(
        _load_spec("willow-terrace.json"),
        out / "willow-terrace",
        units=display_units,
    )

    before_shop = before_manifest["route_results"].get("carry_shopping", {})
    after_shop = after_manifest["route_results"].get("carry_shopping", {})
    gain_mm = None
    if before_shop.get("tested_mm") is not None and after_shop.get("tested_mm") is not None:
        gain_mm = after_shop["tested_mm"] - before_shop["tested_mm"]

    unified_manifest: dict[str, Any] = {
        "house_name": "Maple Cottage (Parametric Demo)",
        "summary": (
            "Zero-install demonstration comparing Maple Cottage before and after a permitted "
            "layout change, plus the Willow Terrace multi-room open-plan kitchen, dining and conservatory."
        ),
        "units": display_units,
        "market": "UK",
        "currency": "GBP",
        "comparison": {
            "before_status": before_shop.get("status"),
            "before_tested_mm": before_shop.get("tested_mm"),
            "after_status": after_shop.get("status"),
            "after_tested_mm": after_shop.get("tested_mm"),
            "carry_shopping_gain_mm": gain_mm,
        },
        "demos": {
            "maple_cottage_before": before_manifest,
            "maple_cottage_after": after_manifest,
            "willow_terrace": willow_manifest,
        },
        "variants": {
            "before": before_manifest,
            "after": after_manifest,
            "willow-terrace": willow_manifest,
        },
        "files": {
            "index_html": "index.html",
            "manifest_json": "manifest.json",
            "before_plan_svg": "before/plan.svg",
            "before_viewer_html": "before/viewer_3d.html",
            "after_plan_svg": "after/plan.svg",
            "after_viewer_html": "after/viewer_3d.html",
            "willow_plan_svg": "willow-terrace/plan.svg",
            "willow_viewer_html": "willow-terrace/viewer_3d.html",
        },
    }
    (out / "manifest.json").write_text(
        json.dumps(unified_manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    index_path = out / "index.html"
    studio_mode = "fallback"
    try:
        from room_by_room.studio import export_house_studio

        export_house_studio(out, index_path, units=display_units)
        studio_mode = "house_studio"
    except Exception:
        index_path.write_text(
            _build_fallback_index_html(unified_manifest), encoding="utf-8", newline="\n"
        )

    unified_manifest["studio_mode"] = studio_mode
    unified_manifest["output_dir"] = str(out)
    unified_manifest["index_html"] = str(index_path)
    (out / "manifest.json").write_text(
        json.dumps(unified_manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    if open_browser:
        webbrowser.open(index_path.as_uri())

    return unified_manifest
