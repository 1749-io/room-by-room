"""Self-contained offline interactive 3D Viewer (`viewer_3d.html`).

Renders a `CompiledHouse` and its live `route_results` using a pure HTML5
Canvas 2D software 3D projection engine (painter's algorithm, near-plane
clipping, directional + hemisphere shading, cutaway walls, translucent glazing,
floor grid, and crisp projected overlays) with ZERO external CDN dependencies
and ZERO WebGL driver requirements.
"""

from __future__ import annotations

import json
import math
from typing import Any
from xml.sax.saxutils import escape

from room_by_room.parametric import geometry as geom
from room_by_room.parametric.gltf_export import MATERIALS, build_scene_primitives
from room_by_room.parametric.schema import CompiledHouse


def _compute_camera_presets(house: CompiledHouse) -> dict[str, dict[str, Any]]:
    min_x, min_y, max_x, max_y = house.bounds_mm
    cx = (min_x + max_x) / 2.0
    cy = (min_y + max_y) / 2.0
    span = max(max_x - min_x, max_y - min_y, 3500.0)

    # Entry eye-level camera: positioned near first journey start or first hinged door, looking towards house centre.
    entry_x, entry_y = min_x + (max_x - min_x) * 0.16, min_y + (max_y - min_y) * 0.25
    if house.journeys:
        entry_x, entry_y = house.journeys[0].start_mm
    else:
        for op in house.openings:
            if op.kind == "door":
                mx = (op.jamb_start_mm[0] + op.jamb_end_mm[0]) / 2.0 + op.inward_normal[0] * 450.0
                my = (op.jamb_start_mm[1] + op.jamb_end_mm[1]) / 2.0 + op.inward_normal[1] * 450.0
                entry_x, entry_y = mx, my
                break
    entry_dx, entry_dy = cx - entry_x, cy - entry_y
    entry_yaw = math.atan2(entry_dx, entry_dy)

    # Seated camera: placed at first armchair or dining chair at seated eye height (1150 mm).
    seat_x, seat_y, seat_yaw = cx, cy - span * 0.22, 0.0
    for item in house.furniture:
        if item.asset in {"rattan_armchair", "block_armchair", "dining_chair"}:
            seat_x, seat_y = item.centre_mm
            # Look forward along the seat's facing vector (+Y rotated by yaw_deg)
            fx, fy = item.front_vector
            seat_yaw = math.atan2(fx, fy)
            break

    return {
        "isometric": {
            "label": "Isometric",
            "target": [round(cx, 1), round(cy, 1), 650.0],
            "yaw": round(math.radians(-36.0), 4),
            "pitch": round(math.radians(36.0), 4),
            "distance": round(span * 1.72, 1),
            "fov": 40.0,
            "cutaway": True,
        },
        "top": {
            "label": "Top Plan",
            "target": [round(cx, 1), round(cy, 1), 0.0],
            "yaw": 0.0,
            "pitch": round(math.radians(88.5), 4),
            "distance": round(span * 2.65, 1),
            "fov": 22.0,
            "cutaway": True,
        },
        "entry": {
            "label": "Eye-Level Entry",
            "target": [round(entry_x + math.sin(entry_yaw) * 1800.0, 1), round(entry_y + math.cos(entry_yaw) * 1800.0, 1), 1450.0],
            "yaw": round(entry_yaw, 4),
            "pitch": round(math.radians(5.0), 4),
            "distance": 1800.0,
            "fov": 58.0,
            "cutaway": False,
        },
        "seated": {
            "label": "Seated View",
            "target": [round(seat_x + math.sin(seat_yaw) * 1650.0, 1), round(seat_y + math.cos(seat_yaw) * 1650.0, 1), 1080.0],
            "yaw": round(seat_yaw, 4),
            "pitch": round(math.radians(3.0), 4),
            "distance": 1650.0,
            "fov": 56.0,
            "cutaway": False,
        },
    }


def _build_viewer_payload(house: CompiledHouse, route_results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    prisms = build_scene_primitives(house)
    mat_colours = {k: {"hex": v[0], "alpha": v[3]} for k, v in MATERIALS.items()}

    prism_data = [
        {
            "poly": [[round(x, 1), round(y, 1)] for x, y in p.polygon_mm],
            "z0": round(p.z0_mm, 1),
            "z1": round(p.z1_mm, 1),
            "mat": p.material,
            "layer": p.layer,
            "groupId": p.group_id,
            "label": p.label,
        }
        for p in prisms
    ]

    furniture_meta = {
        f.id: {
            "id": f.id,
            "sku": f.sku,
            "name": f.name,
            "asset": f.asset,
            "room": house.room_by_id(f.room_id).name if house.room_by_id(f.room_id) else f.room_id,
            "centre_mm": [round(f.centre_mm[0], 1), round(f.centre_mm[1], 1)],
            "size_mm": [round(v, 1) for v in f.size_mm],
            "elevation_mm": round(f.elevation_mm, 1),
            "yaw_deg": round(f.yaw_deg, 1),
            "price": f.price,
            "permission": f.permission,
            "notes": f.notes,
        }
        for f in house.furniture
    }

    clearances = [
        {
            "id": f.id,
            "label": f.clearance_label,
            "poly": [[round(x, 1), round(y, 1)] for x, y in f.clearance_polygon_mm],
        }
        for f in house.furniture
        if f.clearance_polygon_mm is not None
    ]

    door_arcs = [
        {
            "id": op.id,
            "name": op.name,
            "arcs": [[[round(x, 1), round(y, 1)] for x, y in arc] for arc in op.swing_arcs_mm],
            "zones": [[[round(x, 1), round(y, 1)] for x, y in z] for z in op.swing_zone_polygons_mm],
        }
        for op in house.openings
        if op.swing_arcs_mm
    ]

    rooms_summary = [
        {
            "id": r.id,
            "name": r.name,
            "area_m2": r.area_m2,
            "width_mm": round(r.width_mm, 1),
            "depth_mm": round(r.depth_mm, 1),
            "ceiling_mm": round(r.ceiling_mm, 1),
            "centroid_mm": [round(r.centroid_mm[0], 1), round(r.centroid_mm[1], 1)],
            "poly": [[round(x, 1), round(y, 1)] for x, y in r.polygon_mm],
        }
        for r in house.rooms
    ]

    routes_list = [
        {
            "id": jid,
            "name": r["name"],
            "status": r["status"],
            "required_mm": r["required_mm"],
            "tested_mm": r.get("tested_mm"),
            "beside": r.get("beside"),
            "pinch_mm": r.get("pinch_mm"),
            "path_mm": r.get("path_mm") or [],
            "start_mm": r.get("start_mm"),
            "end_mm": r.get("end_mm"),
        }
        for jid, r in route_results.items()
    ]

    return {
        "house_name": house.house_name,
        "option_name": house.option_name,
        "revision": house.revision,
        "market": house.market,
        "units": house.units,
        "currency": house.currency,
        "north_deg": house.north_deg,
        "ceiling_mm": house.ceiling_mm,
        "total_area_m2": house.total_area_m2,
        "total_cost": house.total_cost,
        "bounds_mm": [round(v, 1) for v in house.bounds_mm],
        "materials": mat_colours,
        "prisms": prism_data,
        "furniture": furniture_meta,
        "rooms": rooms_summary,
        "clearances": clearances,
        "door_arcs": door_arcs,
        "routes": routes_list,
        "cameras": _compute_camera_presets(house),
    }


def render_viewer_html(house: CompiledHouse, route_results: dict[str, dict[str, Any]]) -> str:
    """Return a self-contained offline interactive 3D HTML viewer string."""
    payload = _build_viewer_payload(house, route_results)
    payload_json = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    title_text = escape(f"{house.house_name} | 3D Architectural Viewer")
    house_title = escape(house.house_name)
    option_text = escape(f"{house.option_name} | Rev {house.revision}")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{title_text}</title>
<style>
  :root {{
    --paper: #f6f3eb;
    --card: #fbf9f4;
    --forest: #163c32;
    --ink: #1f332c;
    --muted: #52665e;
    --amber: #c88a3b;
    --rust: #a6462b;
    --pass: #205d48;
    --sage: #8fa396;
    --border: #d5ddd7;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0; height: 100%; overflow: hidden;
    background: var(--paper); color: var(--ink);
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  }}
  .app {{
    display: grid;
    grid-template-rows: 58px 1fr;
    grid-template-columns: 1fr 310px;
    height: 100vh;
    width: 100vw;
  }}
  header {{
    grid-column: 1 / -1;
    display: flex; align-items: center; justify-content: space-between;
    padding: 0 18px;
    background: var(--forest); color: var(--paper);
    border-bottom: 2px solid #0e2922;
    gap: 14px;
  }}
  .brand {{ display: flex; align-items: baseline; gap: 12px; min-width: 0; }}
  .brand h1 {{
    margin: 0; font-family: Georgia, "Times New Roman", serif;
    font-size: 19px; font-weight: 700; white-space: nowrap;
  }}
  .brand .sub {{
    font-size: 12px; color: #c9d8d1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .toolbar {{ display: flex; align-items: center; gap: 8px; flex-wrap: nowrap; }}
  .btn-group {{
    display: inline-flex; background: rgba(255,255,255,0.1);
    border-radius: 6px; padding: 2px; gap: 2px;
  }}
  .btn {{
    border: none; background: transparent; color: var(--paper);
    padding: 6px 10px; border-radius: 4px; font-size: 12px; font-weight: 600;
    cursor: pointer; transition: background 0.15s ease;
  }}
  .btn:hover {{ background: rgba(255,255,255,0.18); }}
  .btn.active {{ background: var(--amber); color: #172721; }}
  .stage-wrap {{
    position: relative; background: var(--paper); overflow: hidden;
    user-select: none; touch-action: none;
  }}
  canvas#viewport {{
    display: block; width: 100%; height: 100%; cursor: grab;
  }}
  canvas#viewport.dragging {{ cursor: grabbing; }}
  .hud-bottom-left {{
    position: absolute; left: 14px; bottom: 14px;
    background: rgba(251, 249, 244, 0.92);
    border: 1px solid var(--sage); border-radius: 6px;
    padding: 7px 11px; font-size: 11.5px; color: var(--muted);
    pointer-events: none;
  }}
  .hud-zoom {{
    position: absolute; right: 14px; bottom: 14px;
    display: flex; flex-direction: column; gap: 4px;
  }}
  .hud-zoom button {{
    width: 32px; height: 32px; border-radius: 6px;
    border: 1px solid var(--sage); background: var(--card); color: var(--forest);
    font-size: 16px; font-weight: 700; cursor: pointer;
  }}
  .hud-zoom button:hover {{ background: #ece8dc; }}
  .tooltip {{
    position: absolute; pointer-events: none; display: none;
    background: rgba(22, 60, 50, 0.96); color: var(--paper);
    border: 1px solid var(--amber); border-radius: 6px;
    padding: 9px 11px; font-size: 12px; min-width: 195px; max-width: 260px;
    box-shadow: 0 8px 22px rgba(22, 60, 50, 0.24); z-index: 20;
  }}
  .tooltip .tt-title {{ font-weight: 700; font-size: 13px; color: #fff; margin-bottom: 2px; }}
  .tooltip .tt-sku {{ font-size: 11px; color: #e8c78d; margin-bottom: 5px; }}
  .tooltip .tt-row {{ font-size: 11.5px; color: #dbe6e0; line-height: 1.4; }}
  aside.sidebar {{
    background: var(--card); border-left: 1px solid var(--border);
    padding: 14px; overflow-y: auto; display: flex; flex-direction: column; gap: 14px;
  }}
  .panel {{
    background: var(--paper); border: 1px solid var(--border);
    border-radius: 7px; padding: 11px 12px;
  }}
  .panel h2 {{
    margin: 0 0 8px 0; font-size: 11px; letter-spacing: 0.8px;
    text-transform: uppercase; color: var(--forest);
  }}
  .layer-list {{ display: flex; flex-direction: column; gap: 6px; }}
  .layer-row {{
    display: flex; align-items: center; justify-content: space-between;
    font-size: 12.5px; cursor: pointer;
  }}
  .layer-row input {{ accent-color: var(--forest); width: 15px; height: 15px; cursor: pointer; }}
  .stat-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
  .stat {{
    background: var(--card); border: 1px solid var(--border);
    border-radius: 5px; padding: 7px 8px;
  }}
  .stat .k {{ font-size: 10px; text-transform: uppercase; color: var(--muted); }}
  .stat .v {{ font-family: Georgia, serif; font-size: 15px; font-weight: 700; color: var(--forest); margin-top: 2px; }}
  .route-card {{
    background: var(--card); border-left: 4px solid var(--pass);
    border-radius: 4px; padding: 8px 9px; margin-bottom: 7px; font-size: 12px;
  }}
  .route-card.restricted {{ border-left-color: var(--rust); }}
  .route-card.measure {{ border-left-color: var(--amber); }}
  .route-head {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; font-weight: 700; }}
  .pill {{
    font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 3px;
    color: #fff; background: var(--pass);
  }}
  .pill.restricted {{ background: var(--rust); }}
  .pill.measure {{ background: var(--amber); color: #1b2a24; }}
  .route-meta {{ font-size: 11px; color: var(--muted); margin-top: 4px; line-height: 1.35; }}
  .room-row {{
    display: flex; justify-content: space-between; font-size: 12px;
    padding: 4px 0; border-bottom: 1px dashed var(--border);
  }}
  .room-row:last-child {{ border-bottom: none; }}
  .inspector-empty {{ font-size: 12px; color: var(--muted); line-height: 1.4; }}
  .inspector-kv {{ font-size: 12px; line-height: 1.5; }}
  .inspector-kv strong {{ color: var(--forest); }}
  .links-bar {{ display: flex; gap: 6px; flex-wrap: wrap; }}
  .links-bar a {{
    font-size: 11.5px; color: var(--forest); text-decoration: none;
    border: 1px solid var(--sage); padding: 4px 8px; border-radius: 4px; background: var(--card);
  }}
  .links-bar a:hover {{ background: #e6ebe7; }}
  @media (max-width: 900px) {{
    .app {{ grid-template-columns: 1fr; grid-template-rows: 58px 56vh 1fr; }}
    aside.sidebar {{ border-left: none; border-top: 1px solid var(--border); }}
  }}
</style>
</head>
<body>
<div class="app">
  <header>
    <div class="brand">
      <h1>{house_title}</h1>
      <span class="sub">{option_text}</span>
    </div>
    <div class="toolbar">
      <div class="btn-group" id="camera-buttons" role="group" aria-label="Camera views">
        <button class="btn active" data-cam="isometric">Isometric</button>
        <button class="btn" data-cam="top">Top Plan</button>
        <button class="btn" data-cam="entry">Eye-Level Entry</button>
        <button class="btn" data-cam="seated">Seated View</button>
      </div>
      <div class="btn-group" id="unit-buttons" role="group" aria-label="Units">
        <button class="btn" data-unit="metric">Metric</button>
        <button class="btn" data-unit="imperial">Imperial</button>
      </div>
    </div>
  </header>

  <main class="stage-wrap" id="stage-wrap">
    <canvas id="viewport"></canvas>
    <div class="tooltip" id="tooltip"></div>
    <div class="hud-bottom-left" id="hud-hint">
      Drag to orbit | Shift+drag or right-drag to pan | Scroll to zoom | Hover furniture for SKU details
    </div>
    <div class="hud-zoom">
      <button type="button" id="zoom-in" title="Zoom in">+</button>
      <button type="button" id="zoom-out" title="Zoom out">-</button>
      <button type="button" id="reset-cam" title="Reset view">R</button>
    </div>
  </main>

  <aside class="sidebar">
    <section class="panel">
      <h2>Summary</h2>
      <div class="stat-grid">
        <div class="stat"><div class="k">Floor Area</div><div class="v" id="stat-area"></div></div>
        <div class="stat"><div class="k">Furnishing</div><div class="v" id="stat-budget"></div></div>
      </div>
      <div id="rooms-list" style="margin-top:8px;"></div>
    </section>

    <section class="panel">
      <h2>Layers</h2>
      <div class="layer-list">
        <label class="layer-row"><span>Walls</span><input type="checkbox" id="layer-walls" checked/></label>
        <label class="layer-row"><span>Roof / Cutaway</span><input type="checkbox" id="layer-cutaway" checked/></label>
        <label class="layer-row"><span>Furniture Labels</span><input type="checkbox" id="layer-labels" checked/></label>
        <label class="layer-row"><span>Clearance Zones</span><input type="checkbox" id="layer-clearances" checked/></label>
        <label class="layer-row"><span>Walking Routes</span><input type="checkbox" id="layer-routes" checked/></label>
      </div>
    </section>

    <section class="panel">
      <h2>Walking Route Checks</h2>
      <div id="routes-panel"></div>
    </section>

    <section class="panel">
      <h2>Selected Item</h2>
      <div id="inspector" class="inspector-empty">Click or hover any piece of furniture in the 3D scene to inspect SKU, exact dimensions, price and move permissions.</div>
    </section>

    <section class="panel">
      <h2>Exported Files</h2>
      <div class="links-bar">
        <a href="plan.svg" target="_blank">2D Floor Plan (SVG)</a>
        <a href="scene.gltf" download>3D Model (glTF 2.0)</a>
      </div>
    </section>
  </aside>
</div>

<script type="application/json" id="scene-data">{payload_json}</script>
<script>
(() => {{
  const SCENE = JSON.parse(document.getElementById("scene-data").textContent);
  const canvas = document.getElementById("viewport");
  const ctx = canvas.getContext("2d");
  const tooltip = document.getElementById("tooltip");
  const inspector = document.getElementById("inspector");

  const MM_PER_IN = 25.4;
  const SQM_PER_SQFT = 0.09290304;
  const CURRENCY_SYM = {{ GBP: "\u00a3", USD: "$", EUR: "\u20ac", CAD: "CA$", AUD: "A$" }};

  let activeUnits = SCENE.units || "metric";
  let activeCamKey = "isometric";
  let hoveredItemId = null;
  let selectedItemId = null;

  const layers = {{
    walls: true,
    cutaway: true,
    labels: true,
    clearances: true,
    routes: true
  }};

  const cam = {{
    target: [...SCENE.cameras.isometric.target],
    yaw: SCENE.cameras.isometric.yaw,
    pitch: SCENE.cameras.isometric.pitch,
    distance: SCENE.cameras.isometric.distance,
    fov: SCENE.cameras.isometric.fov
  }};

  function formatLength(mm, compact) {{
    if (mm === null || mm === undefined || !isFinite(mm)) return "n/a";
    if (activeUnits === "metric") {{
      if (Math.abs(mm) >= 1000 && !compact) return (mm / 1000).toFixed(2) + " m";
      return Math.round(mm).toLocaleString("en-GB") + " mm";
    }}
    const totalIn = Math.abs(mm) / MM_PER_IN;
    const sign = mm < 0 ? "-" : "";
    if (totalIn < 24) return sign + totalIn.toFixed(1) + " in";
    let ft = Math.floor(totalIn / 12);
    let rem = Math.round((totalIn - ft * 12) * 10) / 10;
    if (rem >= 12) {{ ft += 1; rem = 0; }}
    const remTxt = Math.abs(rem - Math.round(rem)) < 1e-5 ? String(Math.round(rem)) : rem.toFixed(1);
    return sign + ft + "' " + remTxt + '"';
  }}

  function formatDims3D(size) {{
    if (activeUnits === "metric") {{
      return size.map(v => Math.round(v).toLocaleString("en-GB")).join(" x ") + " mm";
    }}
    return size.map(v => (v / MM_PER_IN).toFixed(1) + '"').join(" x ");
  }}

  function formatArea(areaM2) {{
    if (activeUnits === "metric") return areaM2.toFixed(1) + " m\u00b2";
    return Math.round(areaM2 / SQM_PER_SQFT).toLocaleString("en-GB") + " sq ft";
  }}

  function formatMoney(val) {{
    const sym = CURRENCY_SYM[SCENE.currency] || (SCENE.currency + " ");
    if (Math.abs(val - Math.round(val)) < 1e-5) return sym + Math.round(val).toLocaleString("en-GB");
    return sym + val.toLocaleString("en-GB", {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }});
  }}

  function hexToRgb(hex) {{
    const c = hex.replace("#", "");
    return [parseInt(c.slice(0, 2), 16), parseInt(c.slice(2, 4), 16), parseInt(c.slice(4, 6), 16)];
  }}

  function shadeHex(hex, normal, alpha) {{
    const rgb = hexToRgb(hex);
    // Warm architectural daylight + cool sky bounce
    const sun = [0.46, 0.34, 0.82];
    const dot = Math.max(0, normal[0] * sun[0] + normal[1] * sun[1] + normal[2] * sun[2]);
    const hemi = 0.5 + 0.5 * normal[2];
    const light = 0.44 + 0.42 * dot + 0.16 * hemi;
    const r = Math.min(255, Math.round(rgb[0] * light));
    const g = Math.min(255, Math.round(rgb[1] * light));
    const b = Math.min(255, Math.round(rgb[2] * light));
    return alpha < 0.99 ? `rgba(${{r}},${{g}},${{b}},${{alpha}})` : `rgb(${{r}},${{g}},${{b}})`;
  }}

  function vecSub(a, b) {{ return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }}
  function vecDot(a, b) {{ return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }}
  function vecCross(a, b) {{
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  }}
  function vecNorm(v) {{
    const l = Math.hypot(v[0], v[1], v[2]) || 1;
    return [v[0] / l, v[1] / l, v[2] / l];
  }}

  function buildCameraBasis() {{
    const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const sy = Math.sin(cam.yaw), cy = Math.cos(cam.yaw);
    const pos = [
      cam.target[0] - cp * sy * cam.distance,
      cam.target[1] - cp * cy * cam.distance,
      cam.target[2] + sp * cam.distance
    ];
    const forward = vecNorm(vecSub(cam.target, pos));
    const upRef = Math.abs(forward[2]) > 0.992 ? [sy, cy, 0] : [0, 0, 1];
    const right = vecNorm(vecCross(forward, upRef));
    const up = vecNorm(vecCross(right, forward));
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.width / dpr;
    const h = canvas.height / dpr;
    const f = (Math.min(w, h) * 0.62) / Math.tan((cam.fov * Math.PI) / 360);
    return {{ pos, forward, right, up, w, h, f }};
  }}

  function toCamSpace(pt, basis) {{
    const r = vecSub(pt, basis.pos);
    return [vecDot(r, basis.right), vecDot(r, basis.up), vecDot(r, basis.forward)];
  }}

  function clipNearPlane(camPts, nearZ) {{
    const out = [];
    for (let i = 0; i < camPts.length; i++) {{
      const a = camPts[i];
      const b = camPts[(i + 1) % camPts.length];
      const aIn = a[2] >= nearZ;
      const bIn = b[2] >= nearZ;
      if (aIn && bIn) {{
        out.push(b);
      }} else if (aIn && !bIn) {{
        const t = (nearZ - a[2]) / (b[2] - a[2]);
        out.push([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), nearZ]);
      }} else if (!aIn && bIn) {{
        const t = (nearZ - a[2]) / (b[2] - a[2]);
        out.push([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), nearZ]);
        out.push(b);
      }}
    }}
    return out;
  }}

  function projectCamPt(cp, basis) {{
    return [
      basis.w * 0.5 + (cp[0] / cp[2]) * basis.f,
      basis.h * 0.5 - (cp[1] / cp[2]) * basis.f
    ];
  }}

  function projectWorldPt(pt, basis) {{
    const cp = toCamSpace(pt, basis);
    if (cp[2] < 80) return null;
    return [basis.w * 0.5 + (cp[0] / cp[2]) * basis.f, basis.h * 0.5 - (cp[1] / cp[2]) * basis.f, cp[2]];
  }}

  // Maintain latest projected furniture hit polygons for hover/click picking
  let hitPolygons = [];

  function drawScene() {{
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const cw = Math.max(100, Math.floor(rect.width));
    const ch = Math.max(100, Math.floor(rect.height));
    if (canvas.width !== Math.floor(cw * dpr) || canvas.height !== Math.floor(ch * dpr)) {{
      canvas.width = Math.floor(cw * dpr);
      canvas.height = Math.floor(ch * dpr);
    }}
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Warm paper backdrop with gentle top studio wash
    const grad = ctx.createLinearGradient(0, 0, 0, ch);
    grad.addColorStop(0, "#edeae0");
    grad.addColorStop(0.45, "#f6f3eb");
    grad.addColorStop(1, "#efeade");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, cw, ch);

    const basis = buildCameraBasis();
    const nearZ = 95;
    const cutHeight = 1150;

    // 1. Subtle architectural 500 mm floor grid
    const [bx0, by0, bx1, by1] = SCENE.bounds_mm;
    const gx0 = Math.floor((bx0 - 500) / 500) * 500;
    const gx1 = Math.ceil((bx1 + 500) / 500) * 500;
    const gy0 = Math.floor((by0 - 500) / 500) * 500;
    const gy1 = Math.ceil((by1 + 500) / 500) * 500;
    ctx.strokeStyle = "rgba(143, 163, 150, 0.24)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = gx0; x <= gx1; x += 500) {{
      const a = projectWorldPt([x, gy0, -2], basis);
      const b = projectWorldPt([x, gy1, -2], basis);
      if (a && b) {{ ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); }}
    }}
    for (let y = gy0; y <= gy1; y += 500) {{
      const a = projectWorldPt([gx0, y, -2], basis);
      const b = projectWorldPt([gx1, y, -2], basis);
      if (a && b) {{ ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); }}
    }}
    ctx.stroke();

    // 2. Collect faces from prisms
    const floorFaces = [];
    const solidFaces = [];
    const glassFaces = [];

    for (const prism of SCENE.prisms) {{
      if ((prism.layer === "wall" || prism.layer === "glazing" || prism.layer === "door") && !layers.walls) {{
        continue;
      }}
      let z0 = prism.z0;
      let z1 = prism.z1;
      let matKey = prism.mat;
      let cutTop = false;

      if (layers.cutaway && (prism.layer === "wall" || prism.layer === "glazing" || prism.layer === "door")) {{
        if (z0 >= cutHeight) continue;
        if (z1 > cutHeight) {{
          z1 = cutHeight;
          cutTop = prism.layer === "wall";
        }}
      }}
      if (layers.cutaway && prism.layer === "furniture") {{
        const meta = SCENE.furniture[prism.groupId];
        if (meta && meta.asset === "roller_blind") continue;
      }}

      const matInfo = SCENE.materials[matKey] || {{ hex: "#cccccc", alpha: 1 }};
      const poly = prism.poly;
      const n = poly.length;
      const isGlass = matInfo.alpha < 0.99;
      const itemId = prism.layer === "furniture" ? prism.groupId : null;

      function pushFace(worldPts, normal, hexCol, alpha, isFloor) {{
        // Backface cull opaque solids against camera position
        if (!isGlass && !isFloor) {{
          const toCam = vecSub(basis.pos, worldPts[0]);
          if (vecDot(toCam, normal) <= 0) return;
        }}
        const camPts = worldPts.map(p => toCamSpace(p, basis));
        const clipped = clipNearPlane(camPts, nearZ);
        if (clipped.length < 3) return;
        const screenPts = clipped.map(cp => projectCamPt(cp, basis));
        let depthSum = 0;
        for (const cp of clipped) depthSum += cp[2];
        const depth = depthSum / clipped.length;
        const faceObj = {{
          pts: screenPts,
          depth,
          fill: shadeHex(hexCol, normal, alpha),
          stroke: isFloor ? "rgba(143,163,150,0.45)" : (isGlass ? "rgba(22,60,50,0.38)" : "rgba(22,60,50,0.28)"),
          itemId,
          layer: prism.layer
        }};
        if (isFloor) floorFaces.push(faceObj);
        else if (isGlass) glassFaces.push(faceObj);
        else solidFaces.push(faceObj);
      }}

      // Top face
      const topPts = poly.map(p => [p[0], p[1], z1]);
      pushFace(topPts, [0, 0, 1], cutTop ? "#163c32" : matInfo.hex, matInfo.alpha, prism.layer === "floor");

      // Side faces
      for (let i = 0; i < n; i++) {{
        const a = poly[i];
        const b = poly[(i + 1) % n];
        const dx = b[0] - a[0], dy = b[1] - a[1];
        const sl = Math.hypot(dx, dy);
        if (sl < 1e-4) continue;
        const norm = [dy / sl, -dx / sl, 0];
        pushFace(
          [[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1]],
          norm,
          matInfo.hex,
          matInfo.alpha,
          false
        );
      }}
    }}

    function strokeFillPoly(face) {{
      ctx.beginPath();
      ctx.moveTo(face.pts[0][0], face.pts[0][1]);
      for (let i = 1; i < face.pts.length; i++) ctx.lineTo(face.pts[i][0], face.pts[i][1]);
      ctx.closePath();
      ctx.fillStyle = face.fill;
      ctx.fill();
      const highlighted = face.itemId && (face.itemId === hoveredItemId || face.itemId === selectedItemId);
      ctx.strokeStyle = highlighted ? "#c88a3b" : face.stroke;
      ctx.lineWidth = highlighted ? 2.1 : 0.85;
      ctx.stroke();
    }}

    // Draw floors first
    floorFaces.sort((a, b) => b.depth - a.depth);
    for (const f of floorFaces) strokeFillPoly(f);

    // 3. Clearance zones and door swing arcs projected on the floor (z = 12 mm)
    if (layers.clearances) {{
      for (const cl of SCENE.clearances) {{
        const camPts = cl.poly.map(p => toCamSpace([p[0], p[1], 12], basis));
        const clipped = clipNearPlane(camPts, nearZ);
        if (clipped.length < 3) continue;
        const pts = clipped.map(cp => projectCamPt(cp, basis));
        ctx.beginPath();
        ctx.moveTo(pts[0][0], pts[0][1]);
        for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
        ctx.closePath();
        ctx.fillStyle = "rgba(200, 138, 59, 0.18)";
        ctx.fill();
        ctx.save();
        ctx.setLineDash([5, 4]);
        ctx.strokeStyle = "#c88a3b";
        ctx.lineWidth = 1.4;
        ctx.stroke();
        ctx.restore();
      }}
      for (const door of SCENE.door_arcs) {{
        for (const arc of door.arcs) {{
          ctx.save();
          ctx.setLineDash([4, 3]);
          ctx.strokeStyle = "#c88a3b";
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          let started = false;
          for (const p of arc) {{
            const pr = projectWorldPt([p[0], p[1], 16], basis);
            if (!pr) {{ started = false; continue; }}
            if (!started) {{ ctx.moveTo(pr[0], pr[1]); started = true; }}
            else ctx.lineTo(pr[0], pr[1]);
          }}
          ctx.stroke();
          ctx.restore();
        }}
      }}
    }}

    // 4. Continuous walking routes on floor (z = 26 mm)
    if (layers.routes) {{
      for (const route of SCENE.routes) {{
        const col = route.status === "fits" ? "#205d48" : (route.status === "restricted" ? "#a6462b" : "#c88a3b");
        if (route.path_mm && route.path_mm.length >= 2) {{
          ctx.save();
          ctx.lineCap = "round";
          ctx.lineJoin = "round";
          ctx.strokeStyle = col;
          ctx.globalAlpha = 0.22;
          ctx.lineWidth = 16;
          ctx.beginPath();
          let started = false;
          for (const pt of route.path_mm) {{
            const pr = projectWorldPt([pt[0], pt[1], 24], basis);
            if (!pr) {{ started = false; continue; }}
            if (!started) {{ ctx.moveTo(pr[0], pr[1]); started = true; }}
            else ctx.lineTo(pr[0], pr[1]);
          }}
          ctx.stroke();
          ctx.globalAlpha = 1;
          ctx.setLineDash([8, 5]);
          ctx.lineWidth = 2.8;
          ctx.stroke();
          ctx.restore();
        }}
        for (const [key, badge] of [["start_mm", "S"], ["end_mm", "E"]]) {{
          if (!route[key]) continue;
          const pr = projectWorldPt([route[key][0], route[key][1], 32], basis);
          if (!pr) continue;
          ctx.fillStyle = badge === "S" ? "#fbf9f4" : col;
          ctx.strokeStyle = col;
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(pr[0], pr[1], 9, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.fillStyle = badge === "S" ? col : "#fbf9f4";
          ctx.font = "700 10px system-ui, sans-serif";
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(badge, pr[0], pr[1] + 0.5);
        }}
      }}
    }}

    // 5. Depth-sorted solid walls, doors and furniture (painter's order)
    solidFaces.sort((a, b) => b.depth - a.depth);
    hitPolygons = [];
    for (const f of solidFaces) {{
      strokeFillPoly(f);
      if (f.itemId) hitPolygons.push(f);
    }}

    // 6. Translucent glazing panels
    glassFaces.sort((a, b) => b.depth - a.depth);
    for (const f of glassFaces) strokeFillPoly(f);

    // 7. Translucent roofline / eaves wireframe when Roof / Cutaway is in full-wall mode
    if (layers.walls && !layers.cutaway) {{
      const cz = SCENE.ceiling_mm;
      const eaves = [[bx0, by0, cz], [bx1, by0, cz], [bx1, by1, cz], [bx0, by1, cz]];
      ctx.save();
      ctx.setLineDash([6, 5]);
      ctx.strokeStyle = "rgba(22, 60, 50, 0.35)";
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      let started = false;
      for (let i = 0; i <= eaves.length; i++) {{
        const pr = projectWorldPt(eaves[i % eaves.length], basis);
        if (!pr) {{ started = false; continue; }}
        if (!started) {{ ctx.moveTo(pr[0], pr[1]); started = true; }}
        else ctx.lineTo(pr[0], pr[1]);
      }}
      ctx.stroke();
      ctx.restore();
    }}

    // 8. Projected Furniture Labels
    if (layers.labels) {{
      ctx.font = "600 11px system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      for (const item of Object.values(SCENE.furniture)) {{
        if (layers.cutaway && item.asset === "roller_blind") continue;
        const pr = projectWorldPt([item.centre_mm[0], item.centre_mm[1], item.elevation_mm + item.size_mm[2] + 95], basis);
        if (!pr) continue;
        const isFocus = item.id === hoveredItemId || item.id === selectedItemId;
        const label = item.name.length > 20 ? item.name.slice(0, 18) + "..." : item.name;
        const tw = ctx.measureText(label).width + 12;
        ctx.fillStyle = isFocus ? "#163c32" : "rgba(251, 249, 244, 0.88)";
        ctx.strokeStyle = isFocus ? "#c88a3b" : "#8fa396";
        ctx.lineWidth = isFocus ? 1.5 : 0.9;
        ctx.beginPath();
        ctx.roundRect ? ctx.roundRect(pr[0] - tw / 2, pr[1] - 10, tw, 20, 4) : ctx.rect(pr[0] - tw / 2, pr[1] - 10, tw, 20);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = isFocus ? "#fbf9f4" : "#1f332c";
        ctx.fillText(label, pr[0], pr[1] + 0.5);
      }}
    }}

    // 9. Projected walking-route pinch callout badges (drawn above furniture labels so warnings stay crisp)
    if (layers.routes) {{
      for (const route of SCENE.routes) {{
        if (!route.pinch_mm) continue;
        const pr = projectWorldPt([route.pinch_mm[0], route.pinch_mm[1], 140], basis);
        if (!pr) continue;
        const col = route.status === "fits" ? "#205d48" : (route.status === "restricted" ? "#a6462b" : "#c88a3b");
        ctx.fillStyle = col;
        ctx.beginPath();
        ctx.arc(pr[0], pr[1], 5, 0, Math.PI * 2);
        ctx.fill();
        const text = (route.status === "fits" ? "PASS " : "PINCH ") + formatLength(route.tested_mm, true);
        ctx.font = "700 11px system-ui, sans-serif";
        const tw = ctx.measureText(text).width + 14;
        const bx = pr[0] - tw / 2;
        const by = pr[1] - 32;
        ctx.fillStyle = "rgba(251, 249, 244, 0.96)";
        ctx.strokeStyle = col;
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.roundRect ? ctx.roundRect(bx, by, tw, 21, 4) : ctx.rect(bx, by, tw, 21);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = col;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(text, pr[0], by + 10.5);
      }}
    }}

    // 10. Live compass rose HUD in top-right of canvas
    drawCompass(cw - 40, 40, -cam.yaw + (SCENE.north_deg * Math.PI) / 180);
  }}

  function drawCompass(cx, cy, angle) {{
    ctx.save();
    ctx.translate(cx, cy);
    ctx.fillStyle = "rgba(251, 249, 244, 0.92)";
    ctx.strokeStyle = "#163c32";
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.arc(0, 0, 22, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.rotate(angle);
    ctx.fillStyle = "#163c32";
    ctx.beginPath();
    ctx.moveTo(0, -15); ctx.lineTo(5, 4); ctx.lineTo(0, 1); ctx.lineTo(-5, 4);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "#8fa396";
    ctx.beginPath();
    ctx.moveTo(0, 15); ctx.lineTo(4, 3); ctx.lineTo(0, 1); ctx.lineTo(-4, 3);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "#163c32";
    ctx.font = "700 9.5px Georgia, serif";
    ctx.textAlign = "center";
    ctx.fillText("N", 0, -18);
    ctx.restore();
  }}

  function pointIn2DPoly(px, py, pts) {{
    let inside = false;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {{
      const xi = pts[i][0], yi = pts[i][1];
      const xj = pts[j][0], yj = pts[j][1];
      if (((yi > py) !== (yj > py)) && (px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-12) + xi)) {{
        inside = !inside;
      }}
    }}
    return inside;
  }}

  function pickItemAt(mx, my) {{
    // Reverse order because later faces in hitPolygons are closer to camera
    for (let i = hitPolygons.length - 1; i >= 0; i--) {{
      if (pointIn2DPoly(mx, my, hitPolygons[i].pts)) return hitPolygons[i].itemId;
    }}
    return null;
  }}

  function renderSidebar() {{
    document.getElementById("stat-area").textContent = formatArea(SCENE.total_area_m2);
    document.getElementById("stat-budget").textContent = formatMoney(SCENE.total_cost);

    const roomsList = document.getElementById("rooms-list");
    roomsList.innerHTML = SCENE.rooms.map(r => (
      `<div class="room-row"><span>${{r.name}}</span><span>${{formatArea(r.area_m2)}} (${{formatLength(r.width_mm)}} x ${{formatLength(r.depth_mm)}})</span></div>`
    )).join("");

    const routesPanel = document.getElementById("routes-panel");
    if (!SCENE.routes.length) {{
      routesPanel.innerHTML = '<div class="inspector-empty">No household journeys in this layout.</div>';
    }} else {{
      routesPanel.innerHTML = SCENE.routes.map(r => {{
        const statusCls = r.status === "restricted" ? "restricted" : (r.status === "measure" ? "measure" : "");
        const label = r.status === "fits" ? "FITS" : (r.status === "restricted" ? "RESTRICTED" : "MEASURE");
        return `<div class="route-card ${{statusCls}}">
          <div class="route-head"><span>${{r.name}}</span><span class="pill ${{statusCls}}">${{label}}</span></div>
          <div class="route-meta">Tested <strong>${{formatLength(r.tested_mm, true)}}</strong> vs ${{formatLength(r.required_mm, true)}} target<br/>Pinch beside: ${{r.beside || "none"}}</div>
        </div>`;
      }}).join("");
    }}

    updateInspector();
    document.querySelectorAll("#unit-buttons .btn").forEach(btn => {{
      btn.classList.toggle("active", btn.dataset.unit === activeUnits);
    }});
  }}

  function updateInspector() {{
    const id = selectedItemId || hoveredItemId;
    if (!id || !SCENE.furniture[id]) {{
      inspector.className = "inspector-empty";
      inspector.textContent = "Click or hover any piece of furniture in the 3D scene to inspect SKU, exact dimensions, price and move permissions.";
      return;
    }}
    const item = SCENE.furniture[id];
    inspector.className = "inspector-kv";
    inspector.innerHTML = `
      <div><strong>${{item.name}}</strong></div>
      <div>SKU: <code>${{item.sku}}</code> | Asset: <code>${{item.asset}}</code></div>
      <div>Room: ${{item.room}}</div>
      <div>Size: <strong>${{formatDims3D(item.size_mm)}}</strong></div>
      <div>Price: <strong>${{formatMoney(item.price)}}</strong></div>
      <div>Permission: ${{item.permission}}</div>
      ${{item.notes ? `<div style="margin-top:4px;color:var(--muted);">${{item.notes}}</div>` : ""}}
    `;
  }}

  function showTooltip(itemId, mx, my) {{
    if (!itemId || !SCENE.furniture[itemId]) {{
      tooltip.style.display = "none";
      return;
    }}
    const item = SCENE.furniture[itemId];
    tooltip.innerHTML = `
      <div class="tt-title">${{item.name}}</div>
      <div class="tt-sku">${{item.sku}} | ${{item.asset}}</div>
      <div class="tt-row">Size: ${{formatDims3D(item.size_mm)}}</div>
      <div class="tt-row">Room: ${{item.room}} | ${{formatMoney(item.price)}}</div>
      <div class="tt-row">Permission: ${{item.permission}}</div>
    `;
    tooltip.style.display = "block";
    const wrap = document.getElementById("stage-wrap").getBoundingClientRect();
    const tx = Math.min(wrap.width - 230, mx + 16);
    const ty = Math.min(wrap.height - 120, Math.max(10, my + 12));
    tooltip.style.left = tx + "px";
    tooltip.style.top = ty + "px";
  }}

  function applyPreset(key) {{
    const preset = SCENE.cameras[key];
    if (!preset) return;
    activeCamKey = key;
    cam.target = [...preset.target];
    cam.yaw = preset.yaw;
    cam.pitch = preset.pitch;
    cam.distance = preset.distance;
    cam.fov = preset.fov;
    layers.cutaway = !!preset.cutaway;
    document.getElementById("layer-cutaway").checked = layers.cutaway;
    document.querySelectorAll("#camera-buttons .btn").forEach(b => {{
      b.classList.toggle("active", b.dataset.cam === key);
    }});
    drawScene();
  }}

  // Mouse & touch controls
  let dragMode = null;
  let lastX = 0, lastY = 0, movedDist = 0;
  let pinchDist = null;

  canvas.addEventListener("contextmenu", e => e.preventDefault());
  canvas.addEventListener("mousedown", e => {{
    dragMode = (e.button === 2 || e.shiftKey) ? "pan" : "orbit";
    lastX = e.clientX; lastY = e.clientY; movedDist = 0;
    canvas.classList.add("dragging");
  }});

  window.addEventListener("mousemove", e => {{
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    if (dragMode) {{
      const dx = e.clientX - lastX;
      const dy = e.clientY - lastY;
      movedDist += Math.hypot(dx, dy);
      lastX = e.clientX; lastY = e.clientY;
      if (dragMode === "orbit") {{
        cam.yaw -= dx * 0.008;
        cam.pitch = Math.max(-0.2, Math.min(1.545, cam.pitch + dy * 0.008));
      }} else {{
        const panScale = cam.distance * 0.0014;
        const sy = Math.sin(cam.yaw), cy = Math.cos(cam.yaw);
        cam.target[0] -= (dx * cy - dy * sy) * panScale;
        cam.target[1] += (dx * sy + dy * cy) * panScale;
      }}
      tooltip.style.display = "none";
      drawScene();
      return;
    }}
    if (mx >= 0 && my >= 0 && mx <= rect.width && my <= rect.height) {{
      const hit = pickItemAt(mx, my);
      if (hit !== hoveredItemId) {{
        hoveredItemId = hit;
        drawScene();
        updateInspector();
      }}
      showTooltip(hit, mx, my);
    }}
  }});

  window.addEventListener("mouseup", e => {{
    if (!dragMode) return;
    const wasClick = movedDist < 5;
    dragMode = null;
    canvas.classList.remove("dragging");
    if (wasClick) {{
      const rect = canvas.getBoundingClientRect();
      const hit = pickItemAt(e.clientX - rect.left, e.clientY - rect.top);
      selectedItemId = hit;
      drawScene();
      updateInspector();
    }}
  }});

  canvas.addEventListener("wheel", e => {{
    e.preventDefault();
    const factor = e.deltaY > 0 ? 1.1 : 0.91;
    cam.distance = Math.max(700, Math.min(28000, cam.distance * factor));
    drawScene();
  }}, {{ passive: false }});

  canvas.addEventListener("touchstart", e => {{
    if (e.touches.length === 1) {{
      dragMode = "orbit";
      lastX = e.touches[0].clientX;
      lastY = e.touches[0].clientY;
      movedDist = 0;
    }} else if (e.touches.length === 2) {{
      dragMode = "pinch";
      pinchDist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY
      );
      lastX = (e.touches[0].clientX + e.touches[1].clientX) / 2;
      lastY = (e.touches[0].clientY + e.touches[1].clientY) / 2;
    }}
  }}, {{ passive: true }});

  canvas.addEventListener("touchmove", e => {{
    e.preventDefault();
    if (e.touches.length === 1 && dragMode === "orbit") {{
      const dx = e.touches[0].clientX - lastX;
      const dy = e.touches[0].clientY - lastY;
      lastX = e.touches[0].clientX; lastY = e.touches[0].clientY;
      cam.yaw -= dx * 0.009;
      cam.pitch = Math.max(-0.2, Math.min(1.545, cam.pitch + dy * 0.009));
      drawScene();
    }} else if (e.touches.length === 2) {{
      const dist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY
      );
      if (pinchDist && dist > 10) {{
        cam.distance = Math.max(700, Math.min(28000, cam.distance * (pinchDist / dist)));
      }}
      pinchDist = dist;
      const mx = (e.touches[0].clientX + e.touches[1].clientX) / 2;
      const my = (e.touches[0].clientY + e.touches[1].clientY) / 2;
      const dx = mx - lastX, dy = my - lastY;
      lastX = mx; lastY = my;
      const panScale = cam.distance * 0.0014;
      const sy = Math.sin(cam.yaw), cy = Math.cos(cam.yaw);
      cam.target[0] -= (dx * cy - dy * sy) * panScale;
      cam.target[1] += (dx * sy + dy * cy) * panScale;
      drawScene();
    }}
  }}, {{ passive: false }});

  canvas.addEventListener("touchend", () => {{ dragMode = null; pinchDist = null; }});

  // Toolbar and layer bindings
  document.querySelectorAll("#camera-buttons .btn").forEach(btn => {{
    btn.addEventListener("click", () => applyPreset(btn.dataset.cam));
  }});
  document.querySelectorAll("#unit-buttons .btn").forEach(btn => {{
    btn.addEventListener("click", () => {{
      activeUnits = btn.dataset.unit;
      renderSidebar();
      drawScene();
    }});
  }});
  for (const [id, key] of [
    ["layer-walls", "walls"],
    ["layer-cutaway", "cutaway"],
    ["layer-labels", "labels"],
    ["layer-clearances", "clearances"],
    ["layer-routes", "routes"]
  ]) {{
    document.getElementById(id).addEventListener("change", e => {{
      layers[key] = e.target.checked;
      drawScene();
    }});
  }}
  document.getElementById("zoom-in").addEventListener("click", () => {{
    cam.distance = Math.max(700, cam.distance * 0.84);
    drawScene();
  }});
  document.getElementById("zoom-out").addEventListener("click", () => {{
    cam.distance = Math.min(28000, cam.distance * 1.18);
    drawScene();
  }});
  document.getElementById("reset-cam").addEventListener("click", () => applyPreset(activeCamKey));

  window.addEventListener("resize", drawScene);
  renderSidebar();
  drawScene();
}})();
</script>
</body>
</html>
"""
