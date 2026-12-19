"""Render the architectural-editorial Room by Room House Studio HTML.

Produces a 100% offline, self-contained HTML document with zero external CDN
requests, matching the Room by Room brand palette, typography and floor-plan
mark. Supports both live localhost server mode and portable offline export.
"""

from __future__ import annotations

import base64
import html
import json
import mimetypes
from pathlib import Path
from typing import Any
from urllib.parse import quote

from room_by_room import units as units_mod
from room_by_room.studio.snapshot import collect_house_snapshot

BRAND_SVG_FALLBACK = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 640" role="img" aria-hidden="true">
  <rect width="640" height="640" rx="40" fill="#163c32"/>
  <g transform="translate(80 80) scale(3)" fill="none" stroke="#fff8e8" stroke-width="9" stroke-linejoin="round">
    <path d="M24 134V28H134V134H98 M24 134H62 M78 29V72H133 M25 93H54"/>
    <path d="M61 134V98" stroke="#e7aa68" stroke-width="5"/>
    <path d="M61 98A36 36 0 0 1 97 134" stroke="#e7aa68" stroke-width="3"/>
  </g>
</svg>"""

GATE_LABELS: dict[str, str] = {
    "brief": "Brief",
    "existing-cad": "Existing CAD",
    "proposed-cad": "Proposed CAD",
    "blender": "Blender",
    "products": "Products",
    "final-ai": "Final AI",
    "handover": "Handover",
}

MAX_INLINE_BYTES = 4 * 1024 * 1024


def _load_brand_svg() -> str:
    from room_by_room import _pkgdata

    candidate = _pkgdata.find_brand_svg()
    if candidate is not None and candidate.is_file():
        try:
            raw = candidate.read_text(encoding="utf-8").strip()
            if "<svg" in raw:
                return raw.replace('role="img" aria-labelledby="title"', 'role="img" aria-hidden="true"').replace(
                    '<title id="title">Room by Room floor plan logo</title>', ""
                )
        except OSError:
            pass
    return BRAND_SVG_FALLBACK


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _safe_json_for_script(data: Any) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _safe_http_url(url: str) -> str:
    stripped = (url or "").strip()
    if stripped.startswith(("https://", "http://")):
        return stripped
    return ""


def _file_url_for_live(rel_posix: str) -> str:
    encoded = "/".join(quote(part, safe="") for part in rel_posix.split("/") if part)
    return f"/files/{encoded}"


def _read_data_uri(source_dir: Path, rel_posix: str, mime_hint: str = "") -> str:
    if not rel_posix:
        return ""
    try:
        root = source_dir.resolve()
        target = (root / rel_posix).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            return ""
        if target.stat().st_size > MAX_INLINE_BYTES:
            return ""
        raw = target.read_bytes()
    except OSError:
        return ""
    mime = mime_hint or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    encoded = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _read_html_srcdoc(source_dir: Path, rel_posix: str) -> str:
    if not rel_posix:
        return ""
    try:
        root = source_dir.resolve()
        target = (root / rel_posix).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            return ""
        if target.stat().st_size > MAX_INLINE_BYTES:
            return ""
        return target.read_text(encoding="utf-8-sig")
    except OSError:
        return ""


def _fmt_len(mm: float, display_units: str, *, compact: bool = False) -> str:
    try:
        return units_mod.format_length(float(mm), display_units, compact=compact)
    except ValueError:
        return f"{round(float(mm))} mm"


def _fmt_area(area_m2: float, display_units: str) -> str:
    try:
        return units_mod.format_area(float(area_m2), display_units)
    except ValueError:
        return f"{area_m2:.1f} m²"


def _fmt_money(amount: float | None, currency: str) -> str:
    if amount is None:
        return "TBC"
    try:
        return units_mod.format_currency(float(amount), currency)
    except ValueError:
        return f"{currency} {amount:,.2f}"


def _fmt_qty(qty: float) -> str:
    if abs(qty - round(qty)) < 1e-6:
        return str(int(round(qty)))
    return f"{qty:g}"


def _render_asset_url(source_dir: Path, rel_posix: str, *, live: bool, mime_hint: str = "") -> str:
    if not rel_posix:
        return ""
    if live:
        return _file_url_for_live(rel_posix)
    data_uri = _read_data_uri(source_dir, rel_posix, mime_hint=mime_hint)
    return data_uri or rel_posix


def _render_kpi_strip(snapshot: dict[str, Any]) -> str:
    proj = snapshot["project"]
    kpis = snapshot["kpis"]
    u = proj["units"]
    cur = proj["currency"]

    area_sub = (
        f'<span data-m2="{kpis["area_m2"]}">{_esc(_fmt_area(kpis["area_m2"], u))}</span> mapped floor area'
        if kpis["area_m2"] is not None
        else f'{kpis["revisions_count"]} saved revision{"s" if kpis["revisions_count"] != 1 else ""}'
    )

    stages_pct = int(round((kpis["stages_passed"] / kpis["stages_total"]) * 100)) if kpis["stages_total"] else 0
    routes_total = kpis["routes_total"]
    routes_pass = kpis["routes_passing"]
    routes_tone = "tone-pass" if routes_total and routes_pass == routes_total else ("tone-warn" if routes_total else "")
    routes_sub = (
        "All tested routes clear target"
        if routes_total and routes_pass == routes_total
        else (f"{routes_total - routes_pass} route(s) need attention" if routes_total else "No route study recorded yet")
    )

    if kpis["budget_high"] > 0 and kpis["budget_low"] != kpis["budget_high"]:
        budget_main = f'{_esc(_fmt_money(kpis["budget_low"], cur))} - {_esc(_fmt_money(kpis["budget_high"], cur))}'
    else:
        budget_main = _esc(_fmt_money(kpis["display_budget_total"], cur))

    shopping_sub = (
        f'Shopping schedule: {_esc(_fmt_money(kpis["shopping_total"], cur))}'
        if kpis["budget_high"] > 0 and kpis["shopping_total"] > 0
        else f'{len(snapshot["shopping"])} scheduled item{"s" if len(snapshot["shopping"]) != 1 else ""}'
    )

    holds = kpis["open_holds_count"]
    holds_tone = "tone-hold" if holds > 0 else "tone-pass"
    holds_sub = "Stage holds, fit checks and questions" if holds > 0 else "No active holds or open blockers"

    erg = snapshot.get("ergonomics")
    erg_kpi_html = ""
    if isinstance(erg, dict) and erg.get("checks"):
        e_score = int(erg.get("livability_score", 0))
        e_grade = str(erg.get("grade") or "")
        e_counts = erg.get("summary_counts") or {}
        e_pass = int(e_counts.get("pass", 0))
        e_adv = int(e_counts.get("advisory", 0))
        e_fail = int(e_counts.get("fail", 0))
        if e_score >= 85 and e_fail == 0:
            erg_tone, erg_badge_cls = "tone-pass", "status-pass"
        elif e_fail > 0 or e_score < 65:
            erg_tone, erg_badge_cls = "tone-warn", "status-hold"
        else:
            erg_tone, erg_badge_cls = "tone-hold", "status-order-held"
        erg_kpi_html = f"""
      <article class="kpi-card {erg_tone}" id="kpi-ergonomics">
        <span class="kpi-label">Livability &amp; ergonomics</span>
        <div class="kpi-value-row">
          <strong class="kpi-value mono">{e_score} / 100</strong>
          <span class="status-tag {erg_badge_cls}">{_esc(e_grade)}</span>
        </div>
        <div class="kpi-bar" aria-hidden="true"><span style="width:{e_score}%"></span></div>
        <span class="kpi-sub">{e_pass} pass, {e_adv} advisory, {e_fail} fail</span>
      </article>"""

    return f"""
    <section id="overview" class="kpi-strip" aria-label="Project overview metrics">
      <article class="kpi-card">
        <span class="kpi-label">Rooms</span>
        <strong class="kpi-value mono">{kpis["rooms_count"]}</strong>
        <span class="kpi-sub">{area_sub}</span>
      </article>
      <article class="kpi-card">
        <span class="kpi-label">Workflow stages</span>
        <strong class="kpi-value mono">{kpis["stages_passed"]} / {kpis["stages_total"]}</strong>
        <div class="kpi-bar" aria-hidden="true"><span style="width:{stages_pct}%"></span></div>
        <span class="kpi-sub">{stages_pct}% gates passed</span>
      </article>
      <article class="kpi-card {routes_tone}">
        <span class="kpi-label">Route clearances</span>
        <strong class="kpi-value mono">{routes_pass} / {routes_total}</strong>
        <span class="kpi-sub">{_esc(routes_sub)}</span>
      </article>{erg_kpi_html}
      <article class="kpi-card">
        <span class="kpi-label">{_esc(kpis["display_budget_label"])}</span>
        <strong class="kpi-value mono">{budget_main}</strong>
        <span class="kpi-sub">{shopping_sub}</span>
      </article>
      <article class="kpi-card {holds_tone}">
        <span class="kpi-label">Open holds &amp; decisions</span>
        <strong class="kpi-value mono">{holds}</strong>
        <span class="kpi-sub">{_esc(holds_sub)}</span>
      </article>
    </section>
    """


def _render_visual_workspace(snapshot: dict[str, Any], source_dir: Path, *, live: bool) -> str:
    visuals = snapshot["visuals"]
    plans = visuals["plans"]
    comparisons = visuals["comparisons"]
    gallery = visuals["gallery"]
    viewer_3d = visuals["viewer_3d"]

    # Tab 1: 2D Architectural Plan
    if plans:
        plan_buttons = "".join(
            f'<button type="button" class="pill-btn{" is-active" if idx == 0 else ""}" data-plan-select="{idx}">{_esc(plan["label"])}</button>'
            for idx, plan in enumerate(plans)
        )
        plan_panels = "".join(
            f'<div class="plan-svg-slot{" is-active" if idx == 0 else ""}" data-plan-panel="{idx}">{plan["svg"]}</div>'
            for idx, plan in enumerate(plans)
        )
        plan_tab_body = f"""
        <div class="workspace-toolbar">
          <div class="pill-group" role="group" aria-label="Select 2D plan">{plan_buttons}</div>
          <div class="zoom-controls" role="group" aria-label="Plan zoom controls">
            <button type="button" class="tool-btn" id="plan-zoom-out" title="Zoom out" aria-label="Zoom out">-</button>
            <span class="zoom-readout mono" id="plan-zoom-readout">100%</span>
            <button type="button" class="tool-btn" id="plan-zoom-in" title="Zoom in" aria-label="Zoom in">+</button>
            <button type="button" class="tool-btn" id="plan-zoom-reset" title="Reset zoom">Reset</button>
          </div>
        </div>
        <div class="plan-viewport" id="plan-viewport" tabindex="0" aria-label="Zoomable 2D architectural floor plan">
          <div class="plan-canvas" id="plan-canvas">{plan_panels}</div>
        </div>
        <p class="workspace-caption">Drag to pan or use the zoom controls to inspect wall dimensions, door swings and clearance corridors.</p>
        """
    else:
        plan_tab_body = """
        <div class="empty-state">
          <h3>No 2D SVG floor plan compiled yet</h3>
          <p>Run <code>room-by-room compile &lt;spec.json&gt; --output ...</code> or publish an SVG floor plan inside a saved revision to inspect it interactively here.</p>
        </div>
        """

    # Tab 2: Comparison Slider (or Gallery fallback)
    if comparisons:
        pair_buttons = "".join(
            f'<button type="button" class="pill-btn{" is-active" if idx == 0 else ""}" data-compare-select="{idx}">{_esc(comp["title"])}</button>'
            for idx, comp in enumerate(comparisons)
        )
        comp_panels = []
        for idx, comp in enumerate(comparisons):
            if comp["kind"] == "svg":
                before_markup = f'<div class="compare-svg-wrap">{comp["before_svg"]}</div>'
                after_markup = f'<div class="compare-svg-wrap">{comp["after_svg"]}</div>'
            else:
                b_src = _render_asset_url(source_dir, comp["before_path"], live=live)
                a_src = _render_asset_url(source_dir, comp["after_path"], live=live)
                before_markup = f'<img src="{_esc(b_src)}" alt="{_esc(comp["before_label"])}">'
                after_markup = f'<img src="{_esc(a_src)}" alt="{_esc(comp["after_label"])}">'
            comp_panels.append(
                f"""
                <div class="compare-item{" is-active" if idx == 0 else ""}" data-compare-panel="{idx}">
                  <div class="compare-stage" data-compare-stage style="--split:50%;">
                    <div class="compare-layer compare-after">{after_markup}</div>
                    <div class="compare-layer compare-before">{before_markup}</div>
                    <span class="compare-tag compare-tag-left">{_esc(comp["before_label"])}</span>
                    <span class="compare-tag compare-tag-right">{_esc(comp["after_label"])}</span>
                    <div class="compare-divider" aria-hidden="true">
                      <span class="compare-handle">&#8596;</span>
                    </div>
                  </div>
                  <div class="compare-slider-bar">
                    <span class="compare-end-label">{_esc(comp["before_label"])}</span>
                    <input type="range" class="compare-range" min="0" max="100" value="50"
                      aria-label="Compare {_esc(comp["before_label"])} against {_esc(comp["after_label"])}">
                    <span class="compare-end-label">{_esc(comp["after_label"])}</span>
                  </div>
                </div>
                """
            )
        compare_tab_body = f"""
        <div class="workspace-toolbar">
          <div class="pill-group" role="group" aria-label="Select comparison pair">{pair_buttons}</div>
          <span class="muted-note">Drag the divider or use the slider below</span>
        </div>
        {"".join(comp_panels)}
        """
    elif gallery:
        cards = []
        for idx, item in enumerate(gallery):
            src = _render_asset_url(source_dir, item["path"], live=live, mime_hint=item["mime"])
            cards.append(
                f"""
                <figure class="gallery-card">
                  <button type="button" class="gallery-thumb-btn" data-gallery-src="{_esc(src)}" data-gallery-caption="{_esc(item["label"])} ({_esc(item["path"])})">
                    <img src="{_esc(src)}" alt="{_esc(item["label"])}" loading="lazy">
                  </button>
                  <figcaption>
                    <strong>{_esc(item["label"])}</strong>
                    <span class="badge badge-neutral">{_esc(item["category"])}</span>
                  </figcaption>
                </figure>
                """
            )
        compare_tab_body = f"""
        <div class="workspace-toolbar">
          <span class="muted-note">Single-view visual gallery (add a Before/After plan or Camera + AI Concept pair to unlock the split comparison slider)</span>
        </div>
        <div class="gallery-grid">{"".join(cards)}</div>
        <div class="gallery-preview" id="gallery-preview" hidden>
          <div class="gallery-preview-head">
            <strong id="gallery-preview-caption"></strong>
            <button type="button" class="tool-btn" id="gallery-preview-close">Close preview</button>
          </div>
          <img id="gallery-preview-img" src="" alt="">
        </div>
        """
    else:
        compare_tab_body = """
        <div class="empty-state">
          <h3>No comparison pairs or rendered views yet</h3>
          <p>Save a Before/After floor plan pair or a Blender camera alongside its final AI concept photo to inspect them with the interactive split slider.</p>
        </div>
        """

    # Tab 3: Interactive 3D Viewer
    if viewer_3d["available"]:
        variants = viewer_3d["variants"]
        variant_btns = "".join(
            f'<button type="button" class="pill-btn{" is-active" if idx == 0 else ""}" data-viewer-select="{idx}">{_esc(v["label"])}</button>'
            for idx, v in enumerate(variants)
        )
        frames = []
        for idx, v in enumerate(variants):
            if live:
                url = _file_url_for_live(v["path"])
                frame_tag = (
                    f'<iframe class="viewer-frame{" is-active" if idx == 0 else ""}" data-viewer-frame="{idx}" '
                    f'title="{_esc(v["label"])}" src="{_esc(url)}" sandbox="allow-scripts allow-same-origin" loading="lazy"></iframe>'
                )
            else:
                srcdoc = _read_html_srcdoc(source_dir, v["path"])
                if srcdoc:
                    frame_tag = (
                        f'<iframe class="viewer-frame{" is-active" if idx == 0 else ""}" data-viewer-frame="{idx}" '
                        f'title="{_esc(v["label"])}" srcdoc="{_esc(srcdoc)}" sandbox="allow-scripts allow-same-origin" loading="lazy"></iframe>'
                    )
                else:
                    frame_tag = (
                        f'<div class="empty-state viewer-frame{" is-active" if idx == 0 else ""}" data-viewer-frame="{idx}">'
                        f'<p>Open standalone 3D viewer: <a href="{_esc(v["path"])}">{_esc(v["path"])}</a></p></div>'
                    )
            frames.append(frame_tag)
        primary_link = (
            f'<a class="tool-btn" href="{_esc(_file_url_for_live(viewer_3d["path"]))}" target="_blank" rel="noopener">Open 3D viewer in new tab</a>'
            if live
            else f'<span class="muted-note">Embedded offline from <code>{_esc(viewer_3d["path"])}</code></span>'
        )
        viewer_tab_body = f"""
        <div class="workspace-toolbar">
          <div class="pill-group" role="group" aria-label="Select 3D viewer variant">{variant_btns}</div>
          {primary_link}
        </div>
        <div class="viewer-stage">{"".join(frames)}</div>
        """
    else:
        viewer_tab_body = """
        <div class="empty-state">
          <h3>No interactive 3D viewer generated yet</h3>
          <p>Run <code>room-by-room compile &lt;spec.json&gt; --output ...</code> or <code>room-by-room demo</code> to generate an offline WebGL <code>viewer_3d.html</code>.</p>
        </div>
        """

    compare_badge = f" ({len(comparisons)})" if comparisons else (f" ({len(gallery)})" if gallery else "")
    default_tab = "plan" if plans else ("compare" if (comparisons or gallery) else ("viewer3d" if viewer_3d["available"] else "plan"))

    return f"""
    <section id="workspace" class="panel">
      <div class="section-head">
        <div>
          <span class="eyebrow">Visual Workspace</span>
          <h2>Plans, comparisons &amp; 3D inspection</h2>
        </div>
        <div class="tab-bar" role="tablist" aria-label="Visual workspace views">
          <button type="button" role="tab" class="tab-btn{" is-active" if default_tab == "plan" else ""}"
            aria-selected="{"true" if default_tab == "plan" else "false"}" data-tab-target="plan">2D Architectural Plan</button>
          <button type="button" role="tab" class="tab-btn{" is-active" if default_tab == "compare" else ""}"
            aria-selected="{"true" if default_tab == "compare" else "false"}" data-tab-target="compare">Comparison &amp; Renders{compare_badge}</button>
          <button type="button" role="tab" class="tab-btn{" is-active" if default_tab == "viewer3d" else ""}"
            aria-selected="{"true" if default_tab == "viewer3d" else "false"}" data-tab-target="viewer3d">Interactive 3D Viewer</button>
        </div>
      </div>
      <div class="tab-panel{" is-active" if default_tab == "plan" else ""}" role="tabpanel" data-tab-panel="plan">
        {plan_tab_body}
      </div>
      <div class="tab-panel{" is-active" if default_tab == "compare" else ""}" role="tabpanel" data-tab-panel="compare">
        {compare_tab_body}
      </div>
      <div class="tab-panel{" is-active" if default_tab == "viewer3d" else ""}" role="tabpanel" data-tab-panel="viewer3d">
        {viewer_tab_body}
      </div>
    </section>
    """


def _render_room_matrix(snapshot: dict[str, Any]) -> str:
    rooms = snapshot["rooms"]
    gates = snapshot["gates"]
    u = snapshot["project"]["units"]

    if not rooms:
        return """
        <section id="rooms" class="panel">
          <div class="section-head">
            <div>
              <span class="eyebrow">Room Gates</span>
              <h2>Room stage progress matrix</h2>
            </div>
          </div>
          <div class="empty-state">
            <p>No rooms registered yet. Add rooms with <code>room-by-room add-room</code> to track their seven review stages here.</p>
          </div>
        </section>
        """

    head_cells = "".join(f'<th scope="col">{_esc(GATE_LABELS.get(g, g))}</th>' for g in gates)
    rows_html: list[str] = []
    for r_idx, room in enumerate(rooms):
        area_chip = ""
        if room["area_m2"] is not None:
            area_chip = f'<span class="room-meta mono" data-m2="{room["area_m2"]}">{_esc(_fmt_area(room["area_m2"], u))}</span>'
        cells: list[str] = []
        for gate in gates:
            st = room["stages"][gate]
            status = st["status"]
            purchase_only = st.get("purchase_only", False)
            if purchase_only:
                cls = "status-order-held"
                label = "Order held"
            elif status == "pass":
                cls = "status-pass"
                label = "Pass"
            elif status == "hold":
                cls = "status-hold"
                label = "Hold"
            else:
                cls = "status-pending"
                label = "Pending"
            rev_tag = f' <span class="rev-chip mono">{_esc(st["revision"])}</span>' if st["revision"] else ""
            tip = st["finding"] or f"{room['name']} {GATE_LABELS.get(gate, gate)}: {label}"
            cells.append(
                f'<td><button type="button" class="stage-pill {cls}" '
                f'data-room-idx="{r_idx}" data-stage-key="{_esc(gate)}" title="{_esc(tip)}">'
                f'{_esc(label)}{rev_tag}</button></td>'
            )
        rows_html.append(
            f"""
            <tr>
              <th scope="row" class="room-cell">
                <button type="button" class="room-row-btn" data-room-idx="{r_idx}" data-stage-key="brief">
                  <span class="room-title">{_esc(room["name"])}</span>
                  {area_chip}
                  <span class="room-summary">{_esc(room["status_summary"])}</span>
                </button>
              </th>
              {"".join(cells)}
            </tr>
            """
        )

    return f"""
    <section id="rooms" class="panel">
      <div class="section-head">
        <div>
          <span class="eyebrow">Room Gates</span>
          <h2>Room stage progress matrix</h2>
        </div>
        <span class="muted-note">Hover or click any stage pill to inspect findings, evidence and layout checks</span>
      </div>
      <div class="table-wrap">
        <table class="matrix-table">
          <thead>
            <tr>
              <th scope="col">Room</th>
              {head_cells}
            </tr>
          </thead>
          <tbody>
            {"".join(rows_html)}
          </tbody>
        </table>
      </div>
      <div class="stage-inspector" id="stage-inspector" aria-live="polite">
        <div class="inspector-placeholder">Select any room or stage pill above to inspect its review finding, revision, evidence path and layout checks.</div>
      </div>
    </section>
    """


def _render_route_scorecard(snapshot: dict[str, Any]) -> str:
    routes = snapshot["routes"]
    u = snapshot["project"]["units"]

    if not routes:
        return """
        <section id="routes" class="panel">
          <div class="section-head">
            <div>
              <span class="eyebrow">Occupied Geometry</span>
              <h2>Route &amp; clearance scorecard</h2>
            </div>
          </div>
          <div class="empty-state">
            <p>No modelled route studies found yet. Add a <code>.routes.json</code> study or compile a parametric layout to verify walking clearances in millimetres.</p>
          </div>
        </section>
        """

    options = list(dict.fromkeys(r["option"] for r in routes if r["option"]))
    filter_bar = ""
    if len(options) > 1:
        pills = ['<button type="button" class="pill-btn is-active" data-route-opt="all">All options</button>']
        for opt in options:
            pills.append(f'<button type="button" class="pill-btn" data-route-opt="{_esc(opt.lower())}">{_esc(opt.title())}</button>')
        filter_bar = f'<div class="pill-group" role="group" aria-label="Filter routes by layout option">{"".join(pills)}</div>'

    cards: list[str] = []
    for route in routes:
        req = float(route["required_mm"] or 0.0)
        tested = float(route["tested_mm"] or 0.0)
        scale_max = max(req * 1.35, tested * 1.15, 1200.0)
        tested_pct = min(100.0, max(2.0, (tested / scale_max) * 100.0)) if scale_max > 0 else 0.0
        target_pct = min(98.0, max(4.0, (req / scale_max) * 100.0)) if scale_max > 0 else 0.0
        passes = route["passes"]
        bar_cls = "bar-pass" if passes else ("bar-warn" if route["status"] in {"measure", "review"} else "bar-fail")
        pill_cls = "status-pass" if passes else ("status-order-held" if route["status"] in {"measure", "review"} else "status-hold")
        delta = tested - req
        delta_prefix = "+" if delta >= 0 else "-"

        opt_badge = f'<span class="badge badge-neutral">{_esc(route["option"].title())}</span>' if route["option"] else ""
        room_badge = f'<span class="badge badge-stone">{_esc(route["room"])}</span>' if route["room"] else ""
        beside_html = (
            f'<div class="route-pinch"><strong>Tightest pinch beside:</strong> {_esc(route["beside"])}</div>'
            if route["beside"]
            else ""
        )
        finding_html = f'<p class="route-finding">{_esc(route["finding"])}</p>' if route["finding"] else ""

        cards.append(
            f"""
            <article class="route-card" data-route-option="{_esc(route["option"].lower())}">
              <div class="route-card-head">
                <div>
                  <h3>{_esc(route["name"])}</h3>
                  <div class="badge-row">{room_badge}{opt_badge}</div>
                </div>
                <span class="status-tag {pill_cls}">{_esc(route["status"].title())}</span>
              </div>
              <div class="clearance-numbers mono">
                <span>Measured: <strong data-mm="{tested}" data-compact="true">{_esc(_fmt_len(tested, u, compact=True))}</strong></span>
                <span>Target: <strong data-mm="{req}" data-compact="true">{_esc(_fmt_len(req, u, compact=True))}</strong></span>
                <span class="clearance-delta {bar_cls}">Margin: {delta_prefix}<span data-mm="{abs(delta)}" data-compact="true">{_esc(_fmt_len(abs(delta), u, compact=True))}</span></span>
              </div>
              <div class="clearance-track" role="img" aria-label="Measured {_esc(_fmt_len(tested, u, compact=True))} against target {_esc(_fmt_len(req, u, compact=True))}">
                <div class="clearance-fill {bar_cls}" style="width:{tested_pct:.1f}%"></div>
                <div class="clearance-target" style="left:{target_pct:.1f}%" title="Required target"></div>
              </div>
              {beside_html}
              {finding_html}
            </article>
            """
        )

    return f"""
    <section id="routes" class="panel">
      <div class="section-head">
        <div>
          <span class="eyebrow">Occupied Geometry</span>
          <h2>Route &amp; clearance scorecard</h2>
        </div>
        {filter_bar}
      </div>
      <div class="routes-grid">{"".join(cards)}</div>
    </section>
    """


_ERGONOMICS_LENGTH_CHECK_IDS = {
    "door_clear_width",
    "dining_chair_pullback",
    "kitchen_aisle_clearance",
    "living_coffee_table_reach",
    "bedroom_bed_access",
    "kitchen_work_triangle",
}


def _render_ergonomics_audit(snapshot: dict[str, Any]) -> str:
    erg = snapshot.get("ergonomics")
    if not isinstance(erg, dict) or not erg.get("checks"):
        return ""

    u = snapshot["project"]["units"]
    score = int(erg.get("livability_score", 0))
    grade = str(erg.get("grade") or "")
    counts = erg.get("summary_counts") or {}
    checks = list(erg.get("checks") or [])
    caveat = str(erg.get("caveat") or "")
    source = str(erg.get("source") or "")

    pass_n = int(counts.get("pass", 0))
    adv_n = int(counts.get("advisory", 0))
    fail_n = int(counts.get("fail", 0))
    na_n = int(counts.get("not_applicable", 0))
    applicable_n = pass_n + adv_n + fail_n

    if score >= 85 and fail_n == 0:
        grade_cls = "status-pass"
    elif fail_n > 0 or score < 65:
        grade_cls = "status-hold"
    else:
        grade_cls = "status-order-held"

    filter_pills = "".join(
        f'<button type="button" class="pill-btn{" is-active" if key == "all" else ""}" data-erg-filter="{key}">'
        f'{label} <span class="count-chip mono">{cnt}</span></button>'
        for key, label, cnt in (
            ("all", "All checks", len(checks)),
            ("applicable", "Applicable", applicable_n),
            ("pass", "Pass", pass_n),
            ("advisory", "Advisory", adv_n),
            ("fail", "Fail", fail_n),
        )
    )

    rows_html: list[str] = []
    for chk in checks:
        status = str(chk.get("status") or "not_applicable").lower()
        pill_cls, pill_label = {
            "pass": ("status-pass", "Pass"),
            "advisory": ("status-order-held", "Advisory"),
            "fail": ("status-hold", "Fail"),
        }.get(status, ("status-pending", "N/A"))

        cid = str(chk.get("id") or "")
        measured_mm = chk.get("measured_mm")
        measured_fmt = str(chk.get("measured_formatted") or chk.get("measured_value") or "n/a")
        if (
            measured_mm is not None
            and isinstance(measured_mm, (int, float))
            and measured_mm > 0
            and cid in _ERGONOMICS_LENGTH_CHECK_IDS
        ):
            measured_html = (
                f'<span class="mono erg-measured" data-mm="{measured_mm}" data-compact="true">'
                f'{_esc(_fmt_len(float(measured_mm), u, compact=True))}</span>'
            )
        else:
            measured_html = f'<span class="mono erg-measured">{_esc(measured_fmt)}</span>'

        rec_text = str(chk.get("recommendation") or "")
        rec_html = (
            f'<div class="item-meta"><strong>Next:</strong> {_esc(rec_text)}</div>'
            if rec_text and status != "not_applicable"
            else ""
        )

        rows_html.append(
            f"""
            <tr class="erg-row erg-status-{_esc(status)}" data-erg-status="{_esc(status)}">
              <td><span class="status-tag {pill_cls}">{pill_label}</span></td>
              <td>
                <div class="item-name">{_esc(chk.get("title") or cid)}</div>
                <div class="item-meta mono">{_esc(cid)}</div>
              </td>
              <td>{measured_html}</td>
              <td><span class="erg-target">{_esc(chk.get("target") or "-")}</span></td>
              <td>
                <div class="erg-finding">{_esc(chk.get("finding") or "")}</div>
                {rec_html}
              </td>
            </tr>
            """
        )

    source_note = (
        f'<span class="muted-note">Source: <code class="mono">{_esc(source)}</code></span>'
        if source
        else ""
    )
    na_note = f" ({na_n} not applicable to this room mix)" if na_n else ""

    return f"""
    <section id="ergonomics" class="panel">
      <div class="section-head">
        <div>
          <span class="eyebrow">Building-Code &amp; Ergonomics Pre-Check</span>
          <h2>Ergonomics &amp; Livability Audit</h2>
        </div>
        <div class="erg-score-badge">
          <span class="erg-score-num mono">{score} / 100</span>
          <span class="status-tag {grade_cls}">{_esc(grade)}</span>
        </div>
      </div>
      <div class="erg-toolbar">
        <div class="pill-group" role="group" aria-label="Filter ergonomics checks by status">{filter_pills}</div>
        <div class="erg-meta-right">
          <span class="muted-note">{pass_n} pass, {adv_n} advisory, {fail_n} fail{na_note}</span>
          {source_note}
        </div>
      </div>
      <div class="table-wrap">
        <table class="ledger-table erg-table">
          <thead>
            <tr>
              <th scope="col">Status</th>
              <th scope="col">Ergonomic check</th>
              <th scope="col">Measured</th>
              <th scope="col">Target</th>
              <th scope="col">Finding &amp; recommendation</th>
            </tr>
          </thead>
          <tbody id="erg-tbody">
            {"".join(rows_html)}
          </tbody>
        </table>
      </div>
      <div class="erg-caveat" role="note">
        <span class="status-tag status-order-held">Advisory pre-check</span>
        <span>{_esc(caveat)}</span>
      </div>
    </section>
    """


def _render_shopping_and_budget(snapshot: dict[str, Any]) -> str:
    shopping = snapshot["shopping"]
    budget = snapshot["budget"]
    proj = snapshot["project"]
    u = proj["units"]
    cur = proj["currency"]

    if shopping:
        rooms = sorted({item["room"] for item in shopping if item["room"]})
        room_options = '<option value="all">All rooms</option>' + "".join(
            f'<option value="{_esc(r)}">{_esc(r)}</option>' for r in rooms
        )
        counts = {
            "all": len(shopping),
            "buy": sum(1 for i in shopping if i["status_bucket"] == "buy"),
            "reuse": sum(1 for i in shopping if i["status_bucket"] == "reuse"),
            "shortlist": sum(1 for i in shopping if i["status_bucket"] == "shortlist"),
            "hold": sum(1 for i in shopping if i["status_bucket"] == "hold" or i["has_hold"]),
        }
        status_pills = "".join(
            f'<button type="button" class="pill-btn{" is-active" if key == "all" else ""}" data-shop-status="{key}">'
            f'{label} <span class="count-chip mono">{counts[key]}</span></button>'
            for key, label in (("all", "All"), ("buy", "Buy"), ("reuse", "Reuse"), ("shortlist", "Shortlist"), ("hold", "Hold"))
        )

        rows_html: list[str] = []
        for item in shopping:
            row_cls = " is-held" if item["has_hold"] else ""
            safe_url = _safe_http_url(item["supplier_url"])
            product_html = (
                f'<a href="{_esc(safe_url)}" target="_blank" rel="noopener">{_esc(item["product"])}</a>'
                if safe_url
                else _esc(item["product"])
            )
            finish_line = f'<div class="item-meta">{_esc(item["finish"])}</div>' if item["finish"] else ""
            if item["dimensions_mm"]:
                dims_attr = ",".join(str(v) for v in item["dimensions_mm"])
                dims_text = units_mod.format_dimensions_3d(item["dimensions_mm"], u)
                dims_html = f'<span class="mono" data-dims-mm="{_esc(dims_attr)}">{_esc(dims_text)}</span>'
            else:
                dims_html = f'<span class="mono">{_esc(item["dimensions"] or "-")}</span>'

            bucket_cls = {
                "buy": "status-pass",
                "reuse": "status-reuse",
                "shortlist": "status-pending",
                "hold": "status-hold",
            }.get(item["status_bucket"], "status-pending")

            hold_html = (
                f'<div class="hold-callout"><strong>Hold:</strong> {_esc(item["fit_hold"])}</div>'
                if item["fit_hold"]
                else ('<div class="hold-callout"><strong>On hold</strong></div>' if item["status_bucket"] == "hold" else '<span class="muted-note">Clear</span>')
            )
            search_blob = f'{item["item_id"]} {item["room"]} {item["product"]} {item["finish"]} {item["fit_hold"]} {item["status"]}'.lower()
            total_attr = "" if item["total_price"] is None else str(item["total_price"])

            rows_html.append(
                f"""
                <tr class="shop-row{row_cls}"
                    data-room="{_esc(item["room"])}"
                    data-bucket="{_esc(item["status_bucket"])}"
                    data-has-hold="{"true" if item["has_hold"] else "false"}"
                    data-total="{_esc(total_attr)}"
                    data-search="{_esc(search_blob)}">
                  <td class="mono">{_esc(item["item_id"])}</td>
                  <td>{_esc(item["room"])}</td>
                  <td>
                    <div class="item-name">{product_html}</div>
                    {finish_line}
                  </td>
                  <td>{dims_html}</td>
                  <td class="num mono">{_esc(_fmt_qty(item["quantity"]))}</td>
                  <td><span class="status-tag {bucket_cls}">{_esc(item["status"])}</span></td>
                  <td class="num mono">{_esc(_fmt_money(item["unit_price"], cur))}</td>
                  <td class="num mono"><strong>{_esc(_fmt_money(item["total_price"], cur))}</strong></td>
                  <td>{hold_html}</td>
                </tr>
                """
            )

        initial_subtotal = _fmt_money(snapshot["kpis"]["shopping_total"], cur)
        shopping_body = f"""
        <div class="shopping-controls">
          <div class="control-group">
            <label for="shop-room-filter" class="sr-only">Filter by room</label>
            <select id="shop-room-filter" class="select-input">{room_options}</select>
            <div class="pill-group" role="group" aria-label="Filter shopping by status">{status_pills}</div>
          </div>
          <div class="control-group">
            <label for="shop-search" class="sr-only">Search shopping schedule</label>
            <input type="search" id="shop-search" class="search-input" placeholder="Search item, finish or hold...">
            <div class="subtotal-box">
              <span class="subtotal-label">Filtered total</span>
              <strong class="mono" id="shop-subtotal">{_esc(initial_subtotal)}</strong>
              <span class="subtotal-meta" id="shop-count">{len(shopping)} shown</span>
            </div>
          </div>
        </div>
        <div class="table-wrap">
          <table class="ledger-table">
            <thead>
              <tr>
                <th scope="col">ID</th>
                <th scope="col">Room</th>
                <th scope="col">Product &amp; finish</th>
                <th scope="col">Dimensions</th>
                <th scope="col" class="num">Qty</th>
                <th scope="col">Status</th>
                <th scope="col" class="num">Unit</th>
                <th scope="col" class="num">Total</th>
                <th scope="col">Fit / purchase hold</th>
              </tr>
            </thead>
            <tbody id="shop-tbody">
              {"".join(rows_html)}
            </tbody>
          </table>
        </div>
        """
    else:
        shopping_body = """
        <div class="empty-state">
          <p>No shopping items recorded yet. Populate <code>shopping.csv</code> or compile a parametric layout with furniture items to filter and total them here.</p>
        </div>
        """

    budget_block = ""
    if budget:
        b_rows = []
        for row in budget:
            b_rows.append(
                f"""
                <tr>
                  <td><strong>{_esc(row["scope"])}</strong><div class="item-meta">{_esc(row["includes"])}</div></td>
                  <td>{_esc(row["room"] or "Whole house")}</td>
                  <td>{_esc(row["basis"])}</td>
                  <td class="num mono">{_esc(_fmt_money(row["low"], cur))}</td>
                  <td class="num mono">{_esc(_fmt_money(row["high"], cur))}</td>
                  <td>{_esc(row["decision"])}</td>
                </tr>
                """
            )
        budget_block = f"""
        <div class="subpanel">
          <h3>Budget allowances &amp; cost ranges</h3>
          <div class="table-wrap">
            <table class="ledger-table">
              <thead>
                <tr>
                  <th scope="col">Scope</th>
                  <th scope="col">Room</th>
                  <th scope="col">Basis</th>
                  <th scope="col" class="num">Low</th>
                  <th scope="col" class="num">High</th>
                  <th scope="col">Decision / hold</th>
                </tr>
              </thead>
              <tbody>{"".join(b_rows)}</tbody>
              <tfoot>
                <tr>
                  <th scope="row" colspan="3">Budget range total</th>
                  <td class="num mono"><strong>{_esc(_fmt_money(snapshot["kpis"]["budget_low"], cur))}</strong></td>
                  <td class="num mono"><strong>{_esc(_fmt_money(snapshot["kpis"]["budget_high"], cur))}</strong></td>
                  <td></td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>
        """

    return f"""
    <section id="shopping" class="panel">
      <div class="section-head">
        <div>
          <span class="eyebrow">Procurement &amp; Cost</span>
          <h2>Shopping &amp; budget board</h2>
        </div>
        <span class="muted-note">Currency: {_esc(cur)} ({_esc(proj["currency_symbol"])})</span>
      </div>
      {shopping_body}
      {budget_block}
    </section>
    """


def _render_decisions_and_revisions(snapshot: dict[str, Any], *, live: bool) -> str:
    decisions = snapshot["decisions"]
    revisions_list = snapshot["revisions"]
    open_drafts = snapshot["open_drafts"]
    checklist = snapshot["checklist"]
    proj = snapshot["project"]

    decision_rows_html = ""
    if decisions["rows"]:
        tr_list = []
        for row in decisions["rows"]:
            pill = (
                '<span class="status-tag status-order-held">Open</span>'
                if row["is_open"]
                else '<span class="status-tag status-pass">Recorded</span>'
            )
            tr_list.append(
                f"""
                <tr>
                  <td class="mono">{_esc(row["date"] or "-")}</td>
                  <td><strong>{_esc(row["topic"])}</strong></td>
                  <td>{_esc(row["why"])}</td>
                  <td>{_esc(row["affects"])}</td>
                  <td>{_esc(row["owner_next"])}</td>
                  <td>{pill}</td>
                </tr>
                """
            )
        decision_rows_html = f"""
        <div class="table-wrap">
          <table class="ledger-table">
            <thead>
              <tr>
                <th scope="col">Date</th>
                <th scope="col">Decision or open question</th>
                <th scope="col">Why it matters</th>
                <th scope="col">Affected rooms</th>
                <th scope="col">Owner &amp; next action</th>
                <th scope="col">State</th>
              </tr>
            </thead>
            <tbody>{"".join(tr_list)}</tbody>
          </table>
        </div>
        """
    else:
        decision_rows_html = '<p class="muted-note">No rows recorded in <code>decisions.md</code> yet.</p>'

    active_rev = decisions.get("active_revision") or ""
    if live:
        action_btn = '<button type="submit" class="primary-btn" id="answer-submit-btn">Record homeowner decision</button>'
        form_hint = "Saves a dated decision row directly to decisions.md (and records an active handover answer when applicable)."
    else:
        action_btn = '<button type="button" class="primary-btn" id="copy-reply-btn">Copy reply for your AI agent</button>'
        form_hint = "Offline studio export: copies a clean, dated homeowner instruction ready to paste into your AI renovation assistant."

    checklist_html = ""
    if checklist["available"] and checklist["summary_lines"]:
        items = "".join(f"<li>{_esc(line)}</li>" for line in checklist["summary_lines"])
        checklist_html = f"""
        <div class="checklist-card">
          <h3>Verified checklist digest</h3>
          <ul>{items}</ul>
        </div>
        """

    revisions_html = ""
    if revisions_list or open_drafts:
        draft_banner = (
            f'<div class="draft-banner">Open draft workspace(s): <strong class="mono">{_esc(", ".join(open_drafts))}</strong></div>'
            if open_drafts
            else ""
        )
        timeline_items = []
        for rev in revisions_list:
            q_html = f'<div class="rev-qa"><strong>Question:</strong> {_esc(rev["question"])}</div>' if rev["question"] else ""
            a_html = f'<div class="rev-qa rev-answer"><strong>Homeowner reply:</strong> {_esc(rev["answer"])}</div>' if rev["answer"] else ""
            timeline_items.append(
                f"""
                <li class="timeline-item">
                  <div class="timeline-head">
                    <span class="rev-badge mono">{_esc(rev["revision"])}</span>
                    <span class="muted-note">{_esc(rev["saved"][:19].replace("T", " "))} · {_esc(rev["author"])} · {rev["outputs_count"]} file(s)</span>
                  </div>
                  <p class="timeline-change">{_esc(rev["change"])}</p>
                  <div class="timeline-meta">
                    <span><strong>Why:</strong> {_esc(rev["why"])}</span>
                    <span><strong>Next:</strong> {_esc(rev["next_step"])}</span>
                  </div>
                  {q_html}{a_html}
                </li>
                """
            )
        revisions_html = f"""
        <div class="subpanel">
          <h3>Saved revision history</h3>
          {draft_banner}
          <ol class="timeline">{"".join(timeline_items) if timeline_items else '<li class="muted-note">No published revisions yet.</li>'}</ol>
        </div>
        """

    return f"""
    <section id="decisions" class="panel">
      <div class="section-head">
        <div>
          <span class="eyebrow">Homeowner Sign-Off</span>
          <h2>Decisions &amp; next action</h2>
        </div>
        <span class="muted-note">{_esc(proj["authority_note"])}</span>
      </div>
      <div class="decisions-layout">
        <div class="decision-focus">
          <div class="next-choice-card">
            <span class="eyebrow">Next homeowner choice</span>
            <p class="next-choice-text" id="next-choice-text">{_esc(decisions["next_choice"])}</p>
          </div>
          <form class="reply-form" id="homeowner-reply-form" data-live="{"true" if live else "false"}" data-revision="{_esc(active_rev)}">
            <label for="reply-topic">Topic or room (optional)</label>
            <input type="text" id="reply-topic" class="text-input" placeholder="e.g. Kitchen island clearance or paint finish">
            <label for="reply-text">Your decision or instruction</label>
            <textarea id="reply-text" class="textarea-input" rows="4" required
              placeholder="Write your decision, preferred option, measurement return or next instruction..."></textarea>
            <div class="form-footer">
              {action_btn}
              <span class="form-status" id="reply-status" role="status" aria-live="polite"></span>
            </div>
            <p class="muted-note">{_esc(form_hint)}</p>
          </form>
        </div>
        <div class="decision-log">
          <h3>Decision log</h3>
          {decision_rows_html}
          {checklist_html}
        </div>
      </div>
      {revisions_html}
    </section>
    """


STUDIO_CSS = """
:root {
  --paper: #f6f3eb;
  --paper-soft: #efeae0;
  --card: #fffdf9;
  --forest: #163c32;
  --forest-mid: #245446;
  --ink: #1f332c;
  --muted: #55675f;
  --amber: #c88a3b;
  --amber-bg: #fbf2e3;
  --rust: #a6462b;
  --rust-bg: #faeae5;
  --pass-bg: #e5f0eb;
  --line: #d4d7cd;
  --serif: Georgia, "Iowan Old Style", "Times New Roman", serif;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --mono: ui-monospace, "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: var(--sans);
  font-size: 15px;
  line-height: 1.55;
}
a { color: var(--forest); text-underline-offset: 0.2em; }
a:focus-visible, button:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible {
  outline: 2px solid var(--amber);
  outline-offset: 2px;
}
code {
  font-family: var(--mono);
  font-size: 0.88em;
  background: var(--paper-soft);
  padding: 0.1rem 0.35rem;
  border-radius: 3px;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  border: 0;
}
.mono {
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
}
.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  background: rgba(255, 253, 249, 0.96);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--line);
}
.topbar-inner {
  max-width: 1360px;
  margin: 0 auto;
  padding: 0.85rem clamp(1rem, 3vw, 2.2rem);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}
.brand-cluster {
  display: flex;
  align-items: center;
  gap: 0.85rem;
}
.brand-mark {
  width: 42px;
  height: 42px;
  flex: 0 0 42px;
  border-radius: 6px;
  overflow: hidden;
  box-shadow: 0 1px 3px rgba(22, 60, 50, 0.16);
}
.brand-mark svg { width: 100%; height: 100%; display: block; }
.brand-eyebrow {
  display: block;
  font-size: 0.7rem;
  letter-spacing: 0.13em;
  text-transform: uppercase;
  color: var(--muted);
  font-weight: 600;
}
.brand-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.55rem;
}
.brand-title-row h1 {
  margin: 0;
  font-family: var(--serif);
  font-weight: 500;
  font-size: clamp(1.3rem, 2.2vw, 1.75rem);
  letter-spacing: -0.02em;
  color: var(--forest);
  line-height: 1.15;
}
.topbar-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.65rem;
}
.unit-toggle {
  display: inline-flex;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--paper);
  padding: 2px;
}
.unit-btn {
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 0.78rem;
  font-weight: 600;
  padding: 0.34rem 0.72rem;
  border-radius: 999px;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}
.unit-btn.is-active {
  background: var(--forest);
  color: #fffdf9;
}
.sync-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.42rem;
  font-size: 0.78rem;
  font-weight: 600;
  padding: 0.35rem 0.72rem;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--card);
  color: var(--muted);
}
.sync-pill.is-live {
  border-color: #b7d3c6;
  background: var(--pass-bg);
  color: var(--forest);
}
.sync-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--muted);
}
.sync-pill.is-live .sync-dot {
  background: #1f7a56;
  box-shadow: 0 0 0 3px rgba(31, 122, 86, 0.2);
}
.subnav {
  border-top: 1px solid #e7e5dc;
  background: var(--paper);
}
.subnav-inner {
  max-width: 1360px;
  margin: 0 auto;
  padding: 0.45rem clamp(1rem, 3vw, 2.2rem);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}
.subnav-links {
  display: flex;
  flex-wrap: wrap;
  gap: 1.15rem;
  font-size: 0.82rem;
  font-weight: 500;
}
.subnav-links a {
  text-decoration: none;
  color: var(--muted);
}
.subnav-links a:hover { color: var(--forest); }
.page {
  max-width: 1360px;
  margin: 0 auto;
  padding: 1.5rem clamp(1rem, 3vw, 2.2rem) 3.5rem;
  display: grid;
  gap: 1.5rem;
}
.intro-summary {
  margin: 0;
  max-width: 78ch;
  color: var(--muted);
  font-size: 0.96rem;
}
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 0.9rem;
}
.kpi-card {
  background: var(--card);
  border: 1px solid var(--line);
  border-top: 3px solid var(--forest);
  border-radius: 6px;
  padding: 1rem 1.1rem;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
.kpi-card.tone-hold { border-top-color: var(--amber); }
.kpi-card.tone-warn { border-top-color: var(--rust); }
.kpi-card.tone-pass { border-top-color: var(--forest); }
.kpi-label {
  font-size: 0.72rem;
  text-transform: uppercase;
  letter-spacing: 0.1em;
  color: var(--muted);
  font-weight: 600;
}
.kpi-value {
  font-size: clamp(1.3rem, 2vw, 1.7rem);
  font-weight: 600;
  color: var(--forest);
  line-height: 1.2;
}
.kpi-value-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem;
}
.kpi-card.tone-hold .kpi-value { color: #8c591a; }
.kpi-card.tone-warn .kpi-value { color: var(--rust); }
.kpi-sub {
  font-size: 0.8rem;
  color: var(--muted);
}
.kpi-bar {
  height: 5px;
  background: var(--paper-soft);
  border-radius: 999px;
  overflow: hidden;
  margin: 0.2rem 0;
}
.kpi-bar span {
  display: block;
  height: 100%;
  background: var(--forest);
}
.panel {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: clamp(1.1rem, 2.4vw, 1.65rem);
}
.subpanel {
  margin-top: 1.4rem;
  padding-top: 1.25rem;
  border-top: 1px solid var(--line);
}
.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 0.9rem;
  margin-bottom: 1.15rem;
  padding-bottom: 0.8rem;
  border-bottom: 1px solid var(--line);
}
.eyebrow {
  display: block;
  font-size: 0.7rem;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--amber);
  font-weight: 700;
  margin-bottom: 0.18rem;
}
h2 {
  margin: 0;
  font-family: var(--serif);
  font-weight: 500;
  font-size: clamp(1.3rem, 2.2vw, 1.68rem);
  letter-spacing: -0.02em;
  color: var(--forest);
}
h3 {
  margin: 0 0 0.6rem;
  font-family: var(--serif);
  font-weight: 500;
  font-size: 1.15rem;
  color: var(--forest);
}
.muted-note { font-size: 0.82rem; color: var(--muted); }
.badge {
  display: inline-flex;
  align-items: center;
  padding: 0.16rem 0.55rem;
  border-radius: 999px;
  font-size: 0.72rem;
  font-weight: 600;
  letter-spacing: 0.02em;
}
.badge-forest { background: var(--forest); color: #fffdf9; }
.badge-neutral { background: var(--paper-soft); color: var(--ink); border: 1px solid var(--line); }
.badge-stone { background: #e9ece4; color: var(--forest); }
.badge-row { display: flex; flex-wrap: wrap; gap: 0.35rem; margin-top: 0.25rem; }
.tab-bar {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 3px;
}
.tab-btn {
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 0.84rem;
  font-weight: 600;
  padding: 0.45rem 0.85rem;
  border-radius: 4px;
  cursor: pointer;
}
.tab-btn.is-active {
  background: var(--forest);
  color: #fffdf9;
}
.tab-panel { display: none; }
.tab-panel.is-active { display: block; }
.workspace-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.85rem;
}
.pill-group { display: flex; flex-wrap: wrap; gap: 0.38rem; }
.pill-btn {
  border: 1px solid var(--line);
  background: var(--paper);
  color: var(--ink);
  font-size: 0.8rem;
  font-weight: 500;
  padding: 0.36rem 0.72rem;
  border-radius: 999px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
}
.pill-btn.is-active {
  background: var(--forest);
  border-color: var(--forest);
  color: #fffdf9;
}
.count-chip {
  font-size: 0.72rem;
  opacity: 0.85;
}
.zoom-controls { display: inline-flex; align-items: center; gap: 0.35rem; }
.tool-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--line);
  background: var(--paper);
  color: var(--ink);
  font-size: 0.82rem;
  font-weight: 600;
  padding: 0.34rem 0.68rem;
  border-radius: 5px;
  cursor: pointer;
  text-decoration: none;
}
.tool-btn:hover { border-color: var(--forest); color: var(--forest); }
.zoom-readout { min-width: 3.4rem; text-align: center; font-size: 0.82rem; color: var(--muted); }
.plan-viewport {
  position: relative;
  height: min(64vh, 560px);
  min-height: 320px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background-color: #fbfaf5;
  background-image: radial-gradient(#d8dbd2 1px, transparent 1px);
  background-size: 20px 20px;
  overflow: hidden;
  cursor: grab;
  display: flex;
  align-items: center;
  justify-content: center;
}
.plan-viewport.is-dragging { cursor: grabbing; }
.plan-canvas {
  transform-origin: center center;
  transition: transform 0.08s ease-out;
  width: 92%;
  max-height: 92%;
  display: flex;
  align-items: center;
  justify-content: center;
}
.plan-svg-slot { display: none; width: 100%; }
.plan-svg-slot.is-active { display: flex; justify-content: center; }
.plan-svg-slot svg { max-width: 100%; max-height: 500px; height: auto; display: block; }
.workspace-caption { margin: 0.65rem 0 0; font-size: 0.8rem; color: var(--muted); }
.compare-item { display: none; }
.compare-item.is-active { display: block; }
.compare-stage {
  position: relative;
  width: 100%;
  aspect-ratio: 16 / 10;
  max-height: 540px;
  border: 1px solid var(--line);
  border-radius: 6px;
  overflow: hidden;
  background: #fbfaf5;
  user-select: none;
  touch-action: none;
  cursor: ew-resize;
}
.compare-layer {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}
.compare-layer img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}
.compare-svg-wrap {
  width: 100%;
  height: 100%;
  padding: 1rem;
  display: flex;
  align-items: center;
  justify-content: center;
}
.compare-svg-wrap svg {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}
.compare-before {
  clip-path: inset(0 calc(100% - var(--split, 50%)) 0 0);
  background: #fbfaf5;
}
.compare-divider {
  position: absolute;
  top: 0;
  bottom: 0;
  left: var(--split, 50%);
  width: 2px;
  background: var(--forest);
  transform: translateX(-1px);
  pointer-events: none;
}
.compare-handle {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: var(--forest);
  color: #fffdf9;
  border: 2px solid #fffdf9;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.25);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.95rem;
}
.compare-tag {
  position: absolute;
  top: 0.75rem;
  padding: 0.22rem 0.6rem;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  background: rgba(22, 60, 50, 0.88);
  color: #fffdf9;
  pointer-events: none;
}
.compare-tag-left { left: 0.75rem; }
.compare-tag-right { right: 0.75rem; background: rgba(200, 138, 59, 0.92); color: #1f332c; }
.compare-slider-bar {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  gap: 0.8rem;
  margin-top: 0.7rem;
}
.compare-end-label { font-size: 0.8rem; font-weight: 600; color: var(--muted); }
.compare-range { width: 100%; accent-color: var(--forest); }
.gallery-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 0.9rem;
}
.gallery-card {
  margin: 0;
  border: 1px solid var(--line);
  border-radius: 6px;
  overflow: hidden;
  background: var(--paper);
}
.gallery-thumb-btn {
  display: block;
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}
.gallery-card img {
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  display: block;
}
.gallery-card figcaption {
  padding: 0.55rem 0.7rem;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.4rem;
  font-size: 0.82rem;
}
.gallery-preview {
  margin-top: 1rem;
  padding: 0.9rem;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--paper);
}
.gallery-preview-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 0.65rem;
}
.gallery-preview img {
  max-width: 100%;
  max-height: 460px;
  margin: 0 auto;
  display: block;
  border-radius: 4px;
}
.viewer-stage {
  border: 1px solid var(--line);
  border-radius: 6px;
  overflow: hidden;
  background: #172721;
  min-height: 480px;
}
.viewer-frame {
  display: none;
  width: 100%;
  height: min(68vh, 580px);
  border: 0;
}
.viewer-frame.is-active { display: block; }
.empty-state {
  padding: 2rem 1.4rem;
  text-align: center;
  border: 1px dashed var(--line);
  border-radius: 6px;
  background: var(--paper);
  color: var(--muted);
}
.table-wrap { overflow-x: auto; }
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.88rem;
}
thead th {
  text-align: left;
  font-size: 0.73rem;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--muted);
  background: var(--paper);
  padding: 0.65rem 0.6rem;
  border-bottom: 1px solid var(--line);
  white-space: nowrap;
}
tbody td, tbody th, tfoot td, tfoot th {
  padding: 0.62rem 0.6rem;
  border-bottom: 1px solid #e7e5dc;
  vertical-align: top;
}
th.num, td.num { text-align: right; white-space: nowrap; }
.room-cell { min-width: 190px; text-align: left; }
.room-row-btn {
  border: 0;
  background: transparent;
  padding: 0;
  text-align: left;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 0.12rem;
  color: inherit;
}
.room-title { font-family: var(--serif); font-size: 1rem; color: var(--forest); font-weight: 500; }
.room-meta { font-size: 0.75rem; color: var(--amber); font-weight: 600; }
.room-summary { font-size: 0.76rem; color: var(--muted); font-weight: 400; }
.stage-pill {
  border: 1px solid transparent;
  border-radius: 999px;
  padding: 0.24rem 0.62rem;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 0.28rem;
}
.status-tag {
  display: inline-flex;
  align-items: center;
  border-radius: 999px;
  padding: 0.18rem 0.56rem;
  font-size: 0.74rem;
  font-weight: 600;
  white-space: nowrap;
}
.status-pass { background: var(--pass-bg); color: var(--forest); border-color: #bcd6ca; }
.status-hold { background: var(--rust-bg); color: var(--rust); border-color: #e4b5a7; }
.status-order-held { background: var(--amber-bg); color: #8c591a; border-color: #e5c696; }
.status-pending { background: var(--paper-soft); color: var(--muted); border-color: var(--line); }
.status-reuse { background: #e8eef0; color: #2b4c57; border-color: #c7d6dc; }
.rev-chip { font-size: 0.68rem; opacity: 0.85; }
.stage-inspector {
  margin-top: 1rem;
  padding: 1rem 1.15rem;
  border: 1px solid var(--line);
  border-left: 4px solid var(--forest);
  border-radius: 6px;
  background: var(--paper);
}
.inspector-placeholder { color: var(--muted); font-size: 0.86rem; }
.inspector-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.6rem;
  margin-bottom: 0.55rem;
}
.inspector-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 0.65rem;
  font-size: 0.84rem;
  margin-top: 0.55rem;
}
.routes-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 1rem;
}
.route-card {
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 1rem 1.05rem;
  background: var(--paper);
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
}
.route-card-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 0.65rem;
}
.route-card-head h3 { margin: 0; font-size: 1.04rem; }
.clearance-numbers {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.4rem 0.9rem;
  font-size: 0.8rem;
}
.clearance-delta.bar-pass { color: var(--forest); }
.clearance-delta.bar-warn { color: #8c591a; }
.clearance-delta.bar-fail { color: var(--rust); }
.clearance-track {
  position: relative;
  height: 12px;
  border-radius: 999px;
  background: #e4e1d7;
  overflow: visible;
}
.clearance-fill {
  height: 100%;
  border-radius: 999px;
}
.clearance-fill.bar-pass { background: var(--forest); }
.clearance-fill.bar-warn { background: var(--amber); }
.clearance-fill.bar-fail { background: var(--rust); }
.clearance-target {
  position: absolute;
  top: -4px;
  bottom: -4px;
  width: 2px;
  background: var(--ink);
}
.route-pinch {
  font-size: 0.82rem;
  padding: 0.42rem 0.6rem;
  border-radius: 4px;
  background: var(--card);
  border-left: 3px solid var(--amber);
}
.route-finding { margin: 0; font-size: 0.82rem; color: var(--muted); }
.erg-score-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.55rem;
  padding: 0.4rem 0.8rem;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: var(--paper);
}
.erg-score-num {
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--forest);
}
.erg-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.95rem;
}
.erg-meta-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
}
.erg-row.erg-status-fail td:first-child { border-left: 3px solid var(--rust); }
.erg-row.erg-status-fail { background: #fdf6f4; }
.erg-row.erg-status-advisory td:first-child { border-left: 3px solid var(--amber); }
.erg-row.erg-status-not_applicable { opacity: 0.72; }
.erg-measured { font-weight: 600; white-space: nowrap; color: var(--forest); }
.erg-row.erg-status-fail .erg-measured { color: var(--rust); }
.erg-row.erg-status-advisory .erg-measured { color: #8c591a; }
.erg-target { font-size: 0.82rem; color: var(--muted); }
.erg-finding { font-size: 0.85rem; color: var(--ink); }
.erg-caveat {
  margin-top: 1rem;
  padding: 0.72rem 0.95rem;
  border-radius: 6px;
  border: 1px solid #ead1a7;
  border-left: 4px solid var(--amber);
  background: var(--amber-bg);
  color: #5e3b0f;
  font-size: 0.82rem;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.55rem 0.75rem;
}
.shopping-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.85rem;
  margin-bottom: 1rem;
}
.control-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.6rem;
}
.select-input, .search-input, .text-input, .textarea-input {
  border: 1px solid var(--line);
  border-radius: 5px;
  background: var(--card);
  color: var(--ink);
  font-family: var(--sans);
  font-size: 0.86rem;
  padding: 0.45rem 0.7rem;
}
.search-input { min-width: 220px; }
.subtotal-box {
  display: inline-flex;
  align-items: baseline;
  gap: 0.55rem;
  padding: 0.42rem 0.8rem;
  border-radius: 6px;
  background: var(--paper);
  border: 1px solid var(--line);
}
.subtotal-label { font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); font-weight: 600; }
.subtotal-meta { font-size: 0.78rem; color: var(--muted); }
.shop-row.is-held td:first-child { border-left: 3px solid var(--amber); }
.shop-row.is-held { background: #fffbf2; }
.item-name { font-weight: 600; }
.item-meta { font-size: 0.78rem; color: var(--muted); margin-top: 0.14rem; }
.hold-callout {
  font-size: 0.8rem;
  color: #824911;
  background: var(--amber-bg);
  border: 1px solid #ead1a7;
  padding: 0.3rem 0.52rem;
  border-radius: 4px;
}
.decisions-layout {
  display: grid;
  grid-template-columns: minmax(290px, 0.95fr) minmax(320px, 1.35fr);
  gap: 1.4rem;
  align-items: start;
}
.next-choice-card {
  padding: 1rem 1.1rem;
  border-radius: 6px;
  background: var(--paper);
  border: 1px solid var(--line);
  border-left: 4px solid var(--forest);
  margin-bottom: 1rem;
}
.next-choice-text {
  margin: 0.25rem 0 0;
  font-size: 0.94rem;
  white-space: pre-line;
}
.reply-form {
  display: flex;
  flex-direction: column;
  gap: 0.55rem;
}
.reply-form label { font-size: 0.8rem; font-weight: 600; color: var(--forest); }
.textarea-input { resize: vertical; min-height: 92px; }
.form-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
  margin-top: 0.2rem;
}
.primary-btn {
  border: 0;
  border-radius: 5px;
  background: var(--forest);
  color: #fffdf9;
  font-size: 0.86rem;
  font-weight: 600;
  padding: 0.58rem 1.05rem;
  cursor: pointer;
}
.primary-btn:hover { background: var(--forest-mid); }
.form-status { font-size: 0.82rem; font-weight: 600; color: var(--forest); }
.form-status.is-error { color: var(--rust); }
.checklist-card {
  margin-top: 1.1rem;
  padding: 0.9rem 1rem;
  border-radius: 6px;
  background: var(--paper);
  border: 1px solid var(--line);
}
.checklist-card ul { margin: 0.35rem 0 0; padding-left: 1.2rem; font-size: 0.84rem; }
.draft-banner {
  margin-bottom: 0.8rem;
  padding: 0.55rem 0.8rem;
  border-radius: 5px;
  background: var(--amber-bg);
  border: 1px solid #ead1a7;
  font-size: 0.84rem;
}
.timeline {
  list-style: none;
  margin: 0;
  padding: 0 0 0 1rem;
  border-left: 2px solid var(--line);
  display: grid;
  gap: 0.95rem;
}
.timeline-item { position: relative; padding-left: 0.75rem; }
.timeline-item::before {
  content: "";
  position: absolute;
  left: -1.35rem;
  top: 0.35rem;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--forest);
  border: 2px solid var(--card);
}
.timeline-head { display: flex; flex-wrap: wrap; align-items: center; gap: 0.55rem; }
.rev-badge {
  background: var(--forest);
  color: #fffdf9;
  font-size: 0.75rem;
  font-weight: 700;
  padding: 0.12rem 0.5rem;
  border-radius: 4px;
}
.timeline-change { margin: 0.25rem 0; font-weight: 600; }
.timeline-meta { display: flex; flex-wrap: wrap; gap: 0.4rem 1.2rem; font-size: 0.82rem; color: var(--muted); }
.rev-qa { margin-top: 0.35rem; font-size: 0.82rem; padding: 0.35rem 0.55rem; background: var(--paper); border-radius: 4px; }
.rev-answer { background: var(--pass-bg); color: var(--forest); }
.studio-footer {
  max-width: 1360px;
  margin: 0 auto;
  padding: 0 2.2rem 2.2rem;
  font-size: 0.8rem;
  color: var(--muted);
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.6rem;
}
@media (max-width: 880px) {
  .decisions-layout { grid-template-columns: 1fr; }
  .routes-grid { grid-template-columns: 1fr; }
}
"""


STUDIO_JS = r"""
(function () {
  "use strict";

  var dataEl = document.getElementById("studio-data");
  if (!dataEl) return;
  var STUDIO = JSON.parse(dataEl.textContent);
  var MM_PER_INCH = 25.4;
  var SQM_PER_SQFT = 0.09290304;
  var CURRENCY_SYMBOLS = { GBP: "\u00a3", USD: "$", EUR: "\u20ac", CAD: "CA$", AUD: "A$" };

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatLength(mm, units, compact) {
    var num = Number(mm);
    if (!isFinite(num)) return "";
    if (units === "metric") {
      if (Math.abs(num) >= 1000 && !compact) {
        return (num / 1000).toFixed(2) + " m";
      }
      return Math.round(num).toLocaleString("en-GB") + " mm";
    }
    var totalIn = num / MM_PER_INCH;
    var sign = totalIn < 0 ? "-" : "";
    totalIn = Math.abs(totalIn);
    if (totalIn < 24.0) {
      return sign + totalIn.toFixed(1) + " in";
    }
    var feet = Math.floor(totalIn / 12);
    var rem = Math.round((totalIn - feet * 12) * 10) / 10;
    if (rem >= 12.0) {
      feet += 1;
      rem = 0;
    }
    var inchText = Math.abs(rem - Math.round(rem)) < 1e-6 ? String(Math.round(rem)) : rem.toFixed(1);
    return sign + feet + "' " + inchText + '"';
  }

  function formatArea(m2, units) {
    var num = Number(m2);
    if (!isFinite(num) || num < 0) return "";
    if (units === "metric") {
      return num.toFixed(1) + " m\u00b2";
    }
    return Math.round(num / SQM_PER_SQFT).toLocaleString("en-GB") + " sq ft";
  }

  function formatDims3d(csvNums, units) {
    var parts = String(csvNums).split(",").map(Number);
    if (parts.length !== 3 || parts.some(function (n) { return !isFinite(n); })) return "";
    if (units === "metric") {
      return parts.map(function (n) { return Math.round(n).toLocaleString("en-GB"); }).join(" \u00d7 ") + " mm";
    }
    return parts.map(function (n) { return (n / MM_PER_INCH).toFixed(1) + '"'; }).join(" \u00d7 ");
  }

  function formatCurrency(amount, currency) {
    var code = (currency || "GBP").toUpperCase();
    var symbol = CURRENCY_SYMBOLS[code] || (code + " ");
    var sign = amount < 0 ? "-" : "";
    var val = Math.abs(amount);
    if (Math.abs(val - Math.round(val)) < 1e-6) {
      return sign + symbol + Math.round(val).toLocaleString("en-GB");
    }
    return sign + symbol + val.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function applyUnits(units) {
    document.documentElement.dataset.units = units;
    document.querySelectorAll("[data-set-units]").forEach(function (btn) {
      var active = btn.getAttribute("data-set-units") === units;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    document.querySelectorAll("[data-mm]").forEach(function (el) {
      var compact = el.getAttribute("data-compact") === "true";
      el.textContent = formatLength(el.getAttribute("data-mm"), units, compact);
    });
    document.querySelectorAll("[data-m2]").forEach(function (el) {
      el.textContent = formatArea(el.getAttribute("data-m2"), units);
    });
    document.querySelectorAll("[data-dims-mm]").forEach(function (el) {
      el.textContent = formatDims3d(el.getAttribute("data-dims-mm"), units);
    });
  }

  document.querySelectorAll("[data-set-units]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      applyUnits(btn.getAttribute("data-set-units"));
    });
  });

  // Visual workspace tabs
  document.querySelectorAll("[data-tab-target]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var target = btn.getAttribute("data-tab-target");
      document.querySelectorAll("[data-tab-target]").forEach(function (b) {
        var on = b.getAttribute("data-tab-target") === target;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-selected", on ? "true" : "false");
      });
      document.querySelectorAll("[data-tab-panel]").forEach(function (panel) {
        panel.classList.toggle("is-active", panel.getAttribute("data-tab-panel") === target);
      });
    });
  });

  // 2D plan selector + zoom/pan
  var planCanvas = document.getElementById("plan-canvas");
  var planViewport = document.getElementById("plan-viewport");
  var zoomReadout = document.getElementById("plan-zoom-readout");
  var zoomScale = 1;
  var panX = 0;
  var panY = 0;

  function updatePlanTransform() {
    if (!planCanvas) return;
    planCanvas.style.transform = "translate(" + panX + "px, " + panY + "px) scale(" + zoomScale + ")";
    if (zoomReadout) zoomReadout.textContent = Math.round(zoomScale * 100) + "%";
  }

  document.querySelectorAll("[data-plan-select]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var idx = btn.getAttribute("data-plan-select");
      document.querySelectorAll("[data-plan-select]").forEach(function (b) {
        b.classList.toggle("is-active", b.getAttribute("data-plan-select") === idx);
      });
      document.querySelectorAll("[data-plan-panel]").forEach(function (p) {
        p.classList.toggle("is-active", p.getAttribute("data-plan-panel") === idx);
      });
    });
  });

  var zIn = document.getElementById("plan-zoom-in");
  var zOut = document.getElementById("plan-zoom-out");
  var zReset = document.getElementById("plan-zoom-reset");
  if (zIn) zIn.addEventListener("click", function () { zoomScale = Math.min(4, +(zoomScale + 0.25).toFixed(2)); updatePlanTransform(); });
  if (zOut) zOut.addEventListener("click", function () { zoomScale = Math.max(0.5, +(zoomScale - 0.25).toFixed(2)); updatePlanTransform(); });
  if (zReset) zReset.addEventListener("click", function () { zoomScale = 1; panX = 0; panY = 0; updatePlanTransform(); });

  if (planViewport) {
    var dragging = false;
    var startX = 0;
    var startY = 0;
    planViewport.addEventListener("pointerdown", function (ev) {
      dragging = true;
      startX = ev.clientX - panX;
      startY = ev.clientY - panY;
      planViewport.classList.add("is-dragging");
      planViewport.setPointerCapture(ev.pointerId);
    });
    planViewport.addEventListener("pointermove", function (ev) {
      if (!dragging) return;
      panX = ev.clientX - startX;
      panY = ev.clientY - startY;
      updatePlanTransform();
    });
    var endDrag = function () { dragging = false; planViewport.classList.remove("is-dragging"); };
    planViewport.addEventListener("pointerup", endDrag);
    planViewport.addEventListener("pointercancel", endDrag);
    planViewport.addEventListener("wheel", function (ev) {
      ev.preventDefault();
      var step = ev.deltaY < 0 ? 0.15 : -0.15;
      zoomScale = Math.min(4, Math.max(0.5, +(zoomScale + step).toFixed(2)));
      updatePlanTransform();
    }, { passive: false });
  }

  // Comparison slider (pointer drag + accessible range)
  document.querySelectorAll("[data-compare-select]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var idx = btn.getAttribute("data-compare-select");
      document.querySelectorAll("[data-compare-select]").forEach(function (b) {
        b.classList.toggle("is-active", b.getAttribute("data-compare-select") === idx);
      });
      document.querySelectorAll("[data-compare-panel]").forEach(function (p) {
        p.classList.toggle("is-active", p.getAttribute("data-compare-panel") === idx);
      });
    });
  });

  document.querySelectorAll(".compare-item").forEach(function (item) {
    var stage = item.querySelector("[data-compare-stage]");
    var range = item.querySelector(".compare-range");
    if (!stage || !range) return;

    function setSplit(pct) {
      var clamped = Math.max(0, Math.min(100, Number(pct)));
      stage.style.setProperty("--split", clamped + "%");
      range.value = String(Math.round(clamped));
    }

    range.addEventListener("input", function () { setSplit(range.value); });

    var active = false;
    function moveToPointer(ev) {
      var rect = stage.getBoundingClientRect();
      if (!rect.width) return;
      var pct = ((ev.clientX - rect.left) / rect.width) * 100;
      setSplit(pct);
    }
    stage.addEventListener("pointerdown", function (ev) {
      active = true;
      stage.setPointerCapture(ev.pointerId);
      moveToPointer(ev);
    });
    stage.addEventListener("pointermove", function (ev) {
      if (active) moveToPointer(ev);
    });
    stage.addEventListener("pointerup", function () { active = false; });
    stage.addEventListener("pointercancel", function () { active = false; });
  });

  // Gallery single-view preview
  var previewBox = document.getElementById("gallery-preview");
  var previewImg = document.getElementById("gallery-preview-img");
  var previewCap = document.getElementById("gallery-preview-caption");
  var previewClose = document.getElementById("gallery-preview-close");
  document.querySelectorAll(".gallery-thumb-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (!previewBox || !previewImg || !previewCap) return;
      previewImg.src = btn.getAttribute("data-gallery-src") || "";
      previewImg.alt = btn.getAttribute("data-gallery-caption") || "";
      previewCap.textContent = btn.getAttribute("data-gallery-caption") || "";
      previewBox.hidden = false;
    });
  });
  if (previewClose && previewBox) {
    previewClose.addEventListener("click", function () { previewBox.hidden = true; });
  }

  // 3D viewer variant selector
  document.querySelectorAll("[data-viewer-select]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var idx = btn.getAttribute("data-viewer-select");
      document.querySelectorAll("[data-viewer-select]").forEach(function (b) {
        b.classList.toggle("is-active", b.getAttribute("data-viewer-select") === idx);
      });
      document.querySelectorAll("[data-viewer-frame]").forEach(function (f) {
        f.classList.toggle("is-active", f.getAttribute("data-viewer-frame") === idx);
      });
    });
  });

  // Room stage inspector
  var inspector = document.getElementById("stage-inspector");
  function showStageInspector(roomIdx, stageKey) {
    if (!inspector) return;
    var room = STUDIO.rooms[Number(roomIdx)];
    if (!room) return;
    var st = room.stages[stageKey];
    if (!st) return;

    var evidenceHtml = "<span class=\"muted-note\">Not linked yet</span>";
    if (st.evidence) {
      if (STUDIO.live) {
        var encoded = st.evidence.split("/").map(encodeURIComponent).join("/");
        evidenceHtml = '<a href="/files/' + encoded + '" target="_blank" rel="noopener" class="mono">' + escapeHtml(st.evidence) + "</a>";
      } else {
        evidenceHtml = '<code class="mono">' + escapeHtml(st.evidence) + "</code>";
      }
    }

    var checksHtml = "";
    if (room.layout_checks && room.layout_checks.length) {
      var rows = room.layout_checks.map(function (c) {
        return "<tr><td>" + escapeHtml(c.kind) + "</td><td>" + escapeHtml(c.expectation) +
          "</td><td>" + escapeHtml(c.observed) + "</td><td><strong>" + escapeHtml(c.result) + "</strong></td></tr>";
      }).join("");
      checksHtml = '<div style="margin-top:0.85rem"><strong>Layout checks</strong><div class="table-wrap" style="margin-top:0.35rem">' +
        '<table><thead><tr><th>Kind</th><th>Expectation</th><th>Observed</th><th>Result</th></tr></thead><tbody>' + rows + "</tbody></table></div></div>";
    }

    var badgeText = st.purchase_only ? "Order held" : st.status.charAt(0).toUpperCase() + st.status.slice(1);
    inspector.innerHTML =
      '<div class="inspector-head">' +
        '<div><strong>' + escapeHtml(room.name) + "</strong> / " + escapeHtml(stageKey) + "</div>" +
        '<span class="badge badge-forest">' + escapeHtml(badgeText) + (st.revision ? " (" + escapeHtml(st.revision) + ")" : "") + "</span>" +
      "</div>" +
      (room.excerpt ? '<p class="muted-note" style="margin:0 0 0.5rem">' + escapeHtml(room.excerpt) + "</p>" : "") +
      '<div class="inspector-grid">' +
        '<div><strong>Finding:</strong> ' + escapeHtml(st.finding || "No finding recorded yet.") + "</div>" +
        '<div><strong>Reviewer:</strong> ' + escapeHtml(st.reviewer || "-") + "</div>" +
        '<div><strong>Evidence:</strong> ' + evidenceHtml + "</div>" +
        (st.hold_scope ? '<div><strong>Hold scope:</strong> ' + escapeHtml(st.hold_scope) + "</div>" : "") +
      "</div>" +
      checksHtml;
  }

  document.querySelectorAll("[data-room-idx][data-stage-key]").forEach(function (el) {
    el.addEventListener("click", function () {
      showStageInspector(el.getAttribute("data-room-idx"), el.getAttribute("data-stage-key"));
    });
    el.addEventListener("mouseenter", function () {
      showStageInspector(el.getAttribute("data-room-idx"), el.getAttribute("data-stage-key"));
    });
  });

  // Route variant filter
  document.querySelectorAll("[data-route-opt]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var wanted = btn.getAttribute("data-route-opt");
      document.querySelectorAll("[data-route-opt]").forEach(function (b) {
        b.classList.toggle("is-active", b.getAttribute("data-route-opt") === wanted);
      });
      document.querySelectorAll(".route-card").forEach(function (card) {
        var opt = card.getAttribute("data-route-option") || "";
        card.style.display = (wanted === "all" || opt === wanted) ? "" : "none";
      });
    });
  });

  // Ergonomics audit status filter
  document.querySelectorAll("[data-erg-filter]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var wanted = btn.getAttribute("data-erg-filter") || "all";
      document.querySelectorAll("[data-erg-filter]").forEach(function (b) {
        b.classList.toggle("is-active", b.getAttribute("data-erg-filter") === wanted);
      });
      document.querySelectorAll("#erg-tbody .erg-row").forEach(function (row) {
        var st = row.getAttribute("data-erg-status") || "";
        var visible =
          wanted === "all" ||
          (wanted === "applicable" ? st !== "not_applicable" : st === wanted);
        row.style.display = visible ? "" : "none";
      });
    });
  });

  // Shopping filters + dynamic subtotal
  var roomFilter = document.getElementById("shop-room-filter");
  var shopSearch = document.getElementById("shop-search");
  var shopSubtotal = document.getElementById("shop-subtotal");
  var shopCount = document.getElementById("shop-count");
  var activeShopStatus = "all";

  function filterShopping() {
    var rows = document.querySelectorAll("#shop-tbody .shop-row");
    if (!rows.length) return;
    var wantedRoom = roomFilter ? roomFilter.value : "all";
    var q = shopSearch ? shopSearch.value.trim().toLowerCase() : "";
    var total = 0;
    var shown = 0;
    var held = 0;

    rows.forEach(function (row) {
      var rRoom = row.getAttribute("data-room") || "";
      var bucket = row.getAttribute("data-bucket") || "";
      var hasHold = row.getAttribute("data-has-hold") === "true";
      var hay = row.getAttribute("data-search") || "";
      var lineTotal = parseFloat(row.getAttribute("data-total") || "");

      var roomOk = wantedRoom === "all" || rRoom === wantedRoom;
      var statusOk =
        activeShopStatus === "all" ||
        (activeShopStatus === "hold" ? (bucket === "hold" || hasHold) : bucket === activeShopStatus);
      var queryOk = !q || hay.indexOf(q) !== -1;

      var visible = roomOk && statusOk && queryOk;
      row.style.display = visible ? "" : "none";
      if (visible) {
        shown += 1;
        if (hasHold) held += 1;
        if (isFinite(lineTotal) && bucket !== "reuse") {
          total += lineTotal;
        }
      }
    });

    if (shopSubtotal) {
      shopSubtotal.textContent = formatCurrency(total, STUDIO.currency);
    }
    if (shopCount) {
      shopCount.textContent = shown + " shown" + (held ? " (" + held + " on hold)" : "");
    }
  }

  document.querySelectorAll("[data-shop-status]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      activeShopStatus = btn.getAttribute("data-shop-status") || "all";
      document.querySelectorAll("[data-shop-status]").forEach(function (b) {
        b.classList.toggle("is-active", b.getAttribute("data-shop-status") === activeShopStatus);
      });
      filterShopping();
    });
  });
  if (roomFilter) roomFilter.addEventListener("change", filterShopping);
  if (shopSearch) shopSearch.addEventListener("input", filterShopping);

  // Homeowner decision form (live POST or offline copy)
  var replyForm = document.getElementById("homeowner-reply-form");
  var replyText = document.getElementById("reply-text");
  var replyTopic = document.getElementById("reply-topic");
  var replyStatus = document.getElementById("reply-status");
  var copyBtn = document.getElementById("copy-reply-btn");

  function setStatus(msg, isError) {
    if (!replyStatus) return;
    replyStatus.textContent = msg;
    replyStatus.classList.toggle("is-error", Boolean(isError));
  }

  if (replyForm && STUDIO.live) {
    replyForm.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var text = replyText ? replyText.value.trim() : "";
      if (!text) {
        setStatus("Please enter your decision before saving.", true);
        return;
      }
      setStatus("Saving decision...", false);
      fetch("/api/answer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          reply: text,
          topic: replyTopic ? replyTopic.value.trim() : "",
          revision: replyForm.getAttribute("data-revision") || ""
        })
      })
        .then(function (res) {
          return res.json().then(function (body) { return { ok: res.ok, body: body }; });
        })
        .then(function (result) {
          if (!result.ok) {
            setStatus((result.body && result.body.error) || "Could not record decision.", true);
            return;
          }
          if (replyText) replyText.value = "";
          if (replyTopic) replyTopic.value = "";
          setStatus("Decision recorded. Refreshing studio...", false);
          window.setTimeout(function () { window.location.reload(); }, 450);
        })
        .catch(function () {
          setStatus("Connection lost while saving decision.", true);
        });
    });
  }

  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var text = replyText ? replyText.value.trim() : "";
      if (!text) {
        setStatus("Write your decision above before copying.", true);
        return;
      }
      var topic = replyTopic ? replyTopic.value.trim() : "";
      var rev = replyForm ? replyForm.getAttribute("data-revision") || "" : "";
      var today = new Date().toISOString().slice(0, 10);
      var lines = [
        "Room by Room Homeowner Reply",
        "House: " + STUDIO.houseName,
        "Date: " + today
      ];
      if (rev) lines.push("Revision: " + rev);
      if (topic) lines.push("Topic: " + topic);
      lines.push("Decision: " + text);
      var formatted = lines.join("\n");

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(formatted).then(function () {
          setStatus("Copied reply to clipboard for your AI agent.", false);
        }).catch(function () {
          setStatus("Copy failed. Select and copy your reply manually.", true);
        });
      } else {
        var helper = document.createElement("textarea");
        helper.value = formatted;
        document.body.appendChild(helper);
        helper.select();
        try {
          document.execCommand("copy");
          setStatus("Copied reply to clipboard for your AI agent.", false);
        } catch (err) {
          setStatus("Copy unavailable in this browser.", true);
        }
        document.body.removeChild(helper);
      }
    });
  }

  // Live sync polling (3-second interval)
  if (STUDIO.live) {
    var syncLabel = document.getElementById("sync-label");
    var knownHash = STUDIO.snapshotHash;
    window.setInterval(function () {
      fetch("/api/snapshot", { cache: "no-store" })
        .then(function (res) { return res.ok ? res.json() : null; })
        .then(function (fresh) {
          if (!fresh || !fresh.snapshot_hash) return;
          if (syncLabel) syncLabel.textContent = "Live synced";
          if (fresh.snapshot_hash !== knownHash) {
            knownHash = fresh.snapshot_hash;
            var focused = document.activeElement;
            var typing = focused && (focused.tagName === "TEXTAREA" || focused.tagName === "INPUT");
            if (!typing) {
              window.location.reload();
            } else if (syncLabel) {
              syncLabel.textContent = "Update ready";
            }
          }
        })
        .catch(function () {
          if (syncLabel) syncLabel.textContent = "Reconnecting...";
        });
    }, 3000);
  }
})();
"""


def render_studio_html(snapshot: dict[str, Any], *, live: bool = False) -> str:
    """Render a complete, offline-ready HTML document for a Studio snapshot."""
    proj = snapshot["project"]
    source_dir = Path(snapshot["source_dir"])
    display_units = proj["units"]
    kind_label = "House project" if snapshot["kind"] == "house" else "Parametric study"
    brand_svg = _load_brand_svg()

    client_payload = {
        "live": live,
        "houseName": proj["name"],
        "currency": proj["currency"],
        "units": display_units,
        "snapshotHash": snapshot["snapshot_hash"],
        "rooms": [
            {
                "slug": r["slug"],
                "name": r["name"],
                "excerpt": r["excerpt"],
                "stages": r["stages"],
                "layout_checks": r["layout_checks"],
            }
            for r in snapshot["rooms"]
        ],
    }

    sync_pill = (
        '<div class="sync-pill is-live" id="sync-pill"><span class="sync-dot" aria-hidden="true"></span>'
        '<span id="sync-label">Live synced</span></div>'
        if live
        else '<div class="sync-pill" id="sync-pill"><span class="sync-dot" aria-hidden="true"></span>'
        '<span id="sync-label">Offline export</span></div>'
    )

    intro_html = f'<p class="intro-summary">{_esc(proj["summary"])}</p>' if proj["summary"] else ""
    erg_nav_link = '\n          <a href="#ergonomics">Ergonomics</a>' if snapshot.get("ergonomics") else ""

    return f"""<!doctype html>
<html lang="en-GB" data-units="{_esc(display_units)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(proj["name"])} · Room by Room Studio</title>
  <style>{STUDIO_CSS}</style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand-cluster">
        <div class="brand-mark">{brand_svg}</div>
        <div>
          <span class="brand-eyebrow">Room by Room · House Studio</span>
          <div class="brand-title-row">
            <h1>{_esc(proj["name"])}</h1>
            <span class="badge badge-neutral">{_esc(kind_label)}</span>
            <span class="badge badge-stone">{_esc(proj["market"])} · {_esc(proj["currency"])} {_esc(proj["currency_symbol"])}</span>
          </div>
        </div>
      </div>
      <div class="topbar-controls">
        <div class="unit-toggle" id="unit-toggle" role="group" aria-label="Display measurement units">
          <button type="button" class="unit-btn{" is-active" if display_units == "metric" else ""}"
            data-set-units="metric" aria-pressed="{"true" if display_units == "metric" else "false"}">Metric (mm / m)</button>
          <button type="button" class="unit-btn{" is-active" if display_units == "imperial" else ""}"
            data-set-units="imperial" aria-pressed="{"true" if display_units == "imperial" else "false"}">Imperial (ft / in)</button>
        </div>
        {sync_pill}
      </div>
    </div>
    <nav class="subnav" aria-label="Studio sections">
      <div class="subnav-inner">
        <div class="subnav-links">
          <a href="#overview">Overview</a>
          <a href="#workspace">Visual Workspace</a>
          <a href="#rooms">Room Gates</a>
          <a href="#routes">Route Clearances</a>{erg_nav_link}
          <a href="#shopping">Shopping &amp; Budget</a>
          <a href="#decisions">Decisions</a>
        </div>
        <span class="muted-note">Snapshot <code class="mono">{_esc(snapshot["snapshot_hash"])}</code></span>
      </div>
    </nav>
  </header>

  <main class="page">
    {intro_html}
    {_render_kpi_strip(snapshot)}
    {_render_visual_workspace(snapshot, source_dir, live=live)}
    {_render_room_matrix(snapshot)}
    {_render_route_scorecard(snapshot)}
    {_render_ergonomics_audit(snapshot)}
    {_render_shopping_and_budget(snapshot)}
    {_render_decisions_and_revisions(snapshot, live=live)}
  </main>

  <footer class="studio-footer">
    <span>Room by Room Studio · 100% local architectural workbench</span>
    <span>Generated {_esc(snapshot["generated_at"][:19].replace("T", " "))} UTC</span>
  </footer>

  <script id="studio-data" type="application/json">{_safe_json_for_script(client_payload)}</script>
  <script>{STUDIO_JS}</script>
</body>
</html>
"""


def export_house_studio(
    target_dir: Path,
    output_html: Path,
    *,
    units: str | None = None,
) -> dict[str, Any]:
    """Build and write a self-contained offline HTML House Studio file."""
    source = Path(target_dir).expanduser().resolve()
    dest = Path(output_html).expanduser().resolve()
    snapshot = collect_house_snapshot(source, units=units)
    document = render_studio_html(snapshot, live=False)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(document, encoding="utf-8", newline="\n")
    return {
        "exported": True,
        "source": str(source),
        "output_html": str(dest),
        "house_name": snapshot["project"]["name"],
        "kind": snapshot["kind"],
        "units": snapshot["project"]["units"],
        "currency": snapshot["project"]["currency"],
        "rooms": snapshot["kpis"]["rooms_count"],
        "routes": snapshot["kpis"]["routes_total"],
        "shopping_items": len(snapshot["shopping"]),
        "livability_score": snapshot["kpis"].get("livability_score"),
        "bytes": len(document.encode("utf-8")),
        "snapshot_hash": snapshot["snapshot_hash"],
    }
