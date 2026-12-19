"""Zero-dependency Model Context Protocol (MCP) stdio server for Room by Room.

Exposes clean, validated renovation workflow tools, house resources and starter
prompts over JSON-RPC 2.0 on stdin/stdout so Claude Code, Codex, Cursor and
Antigravity can drive Room by Room without wrestling with 13 manual CSV schemas.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import house as house_cli
from room_by_room import _pkgdata
from room_by_room import doctor as doctor_mod
from room_by_room import house_checklist, house_revisions as revisions
from room_by_room import units as units_mod

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "room-by-room", "version": "2.3.0"}

try:
    ASSET_CATALOGUE_PATH = _pkgdata.find_asset_catalogue()
except FileNotFoundError:
    ASSET_CATALOGUE_PATH = (
        Path(__file__).resolve().parents[1]
        / "skills/blender-interiors/scripts/room_assets/catalogue.json"
    )


def _load_catalogue() -> dict[str, Any]:
    return json.loads(_pkgdata.find_asset_catalogue().read_text(encoding="utf-8"))


def _houses_dir(root: Path, houses_dir: Path | None) -> Path:
    return (houses_dir or (root / "houses")).resolve()


def _with_houses_dir(target: Path, fn):
    previous = house_cli.HOUSES
    house_cli.HOUSES = target
    try:
        return fn()
    finally:
        house_cli.HOUSES = previous


TOOLS: list[dict[str, Any]] = [
    {
        "name": "doctor",
        "description": "Check local Python libraries, FreeCAD, Blender, QGIS, EnergyPlus and ready-to-use capabilities.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "probe_ports": {"type": "boolean", "description": "Also probe localhost FreeCAD/Blender MCP sockets."},
            },
        },
    },
    {
        "name": "list_houses",
        "description": "List all local house projects in the active houses library.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "start_house",
        "description": "Create a new house project folder with its dashboard, brief, checklist and optional initial rooms.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Human name for the house, e.g. 'Maple Cottage'."},
                "rooms": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional starting room names.",
                },
                "units": {"type": "string", "enum": ["metric", "imperial"], "description": "Preferred display units."},
                "market": {"type": "string", "enum": ["UK", "US", "EU", "CA", "AU"], "description": "Property market."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "add_room",
        "description": "Add a named room brief and review registers to an existing house.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "house": {"type": "string"},
                "room": {"type": "string"},
            },
            "required": ["house", "room"],
        },
    },
    {
        "name": "house_status",
        "description": "Return room review stages, open drafts, latest revision and next homeowner choice for a house.",
        "inputSchema": {
            "type": "object",
            "properties": {"house": {"type": "string"}},
            "required": ["house"],
        },
    },
    {
        "name": "list_assets",
        "description": "Search the deterministic Blender parametric room asset catalogue by keyword or module.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional keyword filter across names and summaries."},
                "module": {"type": "string", "description": "Optional module filter (e.g. seating, kitchen, bathroom)."},
            },
        },
    },
    {
        "name": "compile_floorplan",
        "description": (
            "Compile a declarative parametric house/room JSON spec into a dimensioned 2D architectural SVG plan, "
            "an interactive offline 3D WebGL/glTF viewer, Shapely/NetworkX walking route checks, and native FreeCAD "
            "and Blender builder scripts."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "spec": {"type": "object", "description": "Parametric house_spec object (version 1)."},
                "spec_path": {"type": "string", "description": "Alternative path to a JSON spec file."},
                "output_dir": {"type": "string", "description": "Directory where compiled outputs should be written."},
                "units": {"type": "string", "enum": ["metric", "imperial"], "description": "Override display units."},
            },
            "required": ["output_dir"],
        },
    },
    {
        "name": "check_routes",
        "description": "Run Shapely and NetworkX continuous clearance checks on a saved .routes.json study.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "house": {"type": "string"},
                "study_path": {"type": "string", "description": "House-relative path to the .routes.json study."},
                "input_revision": {"type": "string", "description": "CAD revision identifier, e.g. R1."},
                "option": {"type": "string", "description": "Optional layout option name."},
            },
            "required": ["house", "study_path", "input_revision"],
        },
    },
    {
        "name": "export_studio",
        "description": "Export a self-contained offline HTML House Studio dashboard for a named house.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "house": {"type": "string"},
                "output_html": {"type": "string", "description": "Destination HTML file path."},
                "units": {"type": "string", "enum": ["metric", "imperial"]},
            },
            "required": ["house", "output_html"],
        },
    },
    {
        "name": "convert_units",
        "description": "Convert dimensions between millimetres and imperial feet/inches or square metres and square feet.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mm": {"type": "number"},
                "inches": {"type": "number"},
                "feet": {"type": "number"},
                "area_m2": {"type": "number"},
            },
        },
    },
    {
        "name": "physics_beam",
        "description": "Pure-Python Euler-Bernoulli trial steel beam pre-check across UK UB and US W-shape catalogues, with optional SVG diagram export. Trial feasibility only, not for construction.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "span_m": {"type": "number"},
                "udl_kn_m": {"type": "number"},
                "section": {"type": "string", "description": "UK UB (e.g. '203x133x30 UB') or US W-shape (e.g. 'W8x24')."},
                "standard": {"type": "string", "enum": ["UK", "US"]},
                "svg_path": {"type": "string", "description": "Optional path to write the 3-panel engineering SVG."},
            },
            "required": ["span_m", "udl_kn_m"],
        },
    },
    {
        "name": "physics_solar",
        "description": "Pure-Python NOAA/Meeus solar position and 3D tree/building shading & glare pre-check across seasons, with optional SVG export.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lat_deg": {"type": "number"},
                "lon_deg": {"type": "number"},
                "seat_xyz_m": {"type": "array", "items": {"type": "number"}},
                "obstructions": {"type": "array", "items": {"type": "object"}},
                "svg_path": {"type": "string"},
            },
            "required": ["lat_deg", "lon_deg", "seat_xyz_m"],
        },
    },
    {
        "name": "physics_pv",
        "description": "Pure-Python rooftop solar PV module packing, annual AC kWh generation and self-consumption/export estimate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lat_deg": {"type": "number"},
                "pitch_deg": {"type": "number"},
                "azimuth_deg": {"type": "number"},
                "roof_width_m": {"type": "number"},
                "roof_slope_m": {"type": "number"},
                "currency": {"type": "string"},
            },
            "required": ["lat_deg", "pitch_deg", "azimuth_deg", "roof_width_m", "roof_slope_m"],
        },
    },
    {
        "name": "physics_thermal",
        "description": "Pure-Python 8,760-hour room thermal comfort & overheating pre-check across 6 retrofit options and 10 UK/US/EU/AU cities, with optional SVG export.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "room_spec": {"type": "object"},
                "city": {"type": "string"},
                "svg_path": {"type": "string"},
            },
            "required": ["room_spec"],
        },
    },
    {
        "name": "physics_phasing",
        "description": "Critical Path Method (CPM) living-through-works schedule, daily essential-facility conflict audit and slip sensitivity check, with optional Gantt SVG export.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tasks": {"type": "array", "items": {"type": "object"}},
                "required_facilities": {"type": "array", "items": {"type": "string"}},
                "slip_task": {"type": "string"},
                "slip_days": {"type": "number"},
                "svg_path": {"type": "string"},
            },
            "required": ["tasks"],
        },
    },
    {
        "name": "audit_ergonomics",
        "description": "Run 10 millimetre-grounded architectural ergonomic and clearance checks (work triangle, island aisles, chair pull-back, door swings, 1,500 mm turning circle, glazing ratio) on any house_spec JSON, returning a livability score (0-100) and optional SVG scorecard.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "spec": {"type": "object", "description": "Parametric house_spec v1 object."},
                "spec_path": {"type": "string", "description": "Alternative path to a JSON spec file."},
                "svg_path": {"type": "string", "description": "Optional path to write the ergonomic scorecard SVG."},
            },
        },
    },
    {
        "name": "estimate_renovation_budget",
        "description": "Calculate dated multi-market (UK GBP, US USD, EU EUR, CA CAD, AU AUD) low/mid/high planning allowances across renovation work packages, professional fees, contingency reserve and VAT/tax, with optional SVG breakdown chart.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {"type": "object", "description": "Budget scope object (market, tier, packages, contingency_pct, include_professional_fees)."},
                "svg_path": {"type": "string", "description": "Optional path to write the budget breakdown SVG."},
            },
            "required": ["scope"],
        },
    },
    {
        "name": "analyse_mep",
        "description": "Run pure-Python CIBSE/IES lighting lux & LED grid sizing, BS 7671 bathroom IP wet-zone & 3.0 m socket checks, 1:40/1:80 plumbing drainage falls, and UK Part F / ASHRAE 62.2 extract ventilation pre-checks on any house_spec JSON, with optional Reflected Ceiling SVG.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "spec": {"type": "object", "description": "Parametric house_spec v1 object."},
                "spec_path": {"type": "string", "description": "Alternative path to a JSON spec file."},
                "svg_path": {"type": "string", "description": "Optional path to write the Reflected Ceiling & Wet-Zone SVG."},
            },
        },
    },
    {
        "name": "optimise_layout",
        "description": "Run deterministic geometric multi-option layout optimisation on any house_spec JSON while locking all fixed items, returning top 3 Pareto-optimal options scored by Shapely/NetworkX walking clearances and 10-check ergonomic livability, plus best_spec and optional before/after comparison SVG.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "spec": {"type": "object", "description": "Parametric house_spec v1 object."},
                "spec_path": {"type": "string", "description": "Alternative path to a JSON spec file."},
                "max_candidates": {"type": "integer", "description": "Maximum candidate layouts to explore (default 48)."},
                "output_spec_path": {"type": "string", "description": "Optional path to write best_spec JSON."},
                "svg_path": {"type": "string", "description": "Optional path to write the before/after comparison SVG."},
            },
        },
    },
    {
        "name": "export_ifc4",
        "description": "Export a standards-compliant ISO-10303-21 IFC4 BIM file (.ifc) with spaces, walls, openings, doors, windows and furnishing elements from any house_spec JSON with zero third-party dependencies.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "spec": {"type": "object", "description": "Parametric house_spec v1 object."},
                "spec_path": {"type": "string", "description": "Alternative path to a JSON spec file."},
                "output_path": {"type": "string", "description": "Optional destination .ifc file path."},
                "include_text": {"type": "boolean", "description": "Include raw STEP text in response (default true when output_path is omitted)."},
            },
        },
    },
    {
        "name": "parse_listing_dimensions",
        "description": "Parse pasted UK Rightmove/Zoopla, US Zillow/Redfin or EU property listing room dimensions into a valid multi-room house_spec v1 JSON with explicit cad_assumptions for missing wall thicknesses, door swings and bay qualifiers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Raw property listing room dimension text or Markdown table."},
                "house_name": {"type": "string", "description": "Project alias (default 'Parsed Property')."},
                "market": {"type": "string", "enum": ["UK", "US", "EU", "CA", "AU"]},
                "units": {"type": "string", "enum": ["metric", "imperial"]},
                "add_starter_furniture": {"type": "boolean", "description": "Add scaled starter furniture inside parsed rooms (default true)."},
                "output_spec_path": {"type": "string", "description": "Optional path to write the generated house_spec JSON."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "render_blender_cutaway",
        "description": "Render an architectural isometric dollhouse cutaway PNG of any house_spec JSON via headless Blender (using the 54-asset room library), or generate the deterministic Blender script when script_only is true.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "spec": {"type": "object", "description": "Parametric house_spec v1 object."},
                "spec_path": {"type": "string", "description": "Alternative path to a JSON spec file."},
                "output_png": {"type": "string", "description": "Output PNG file path."},
                "camera_angle": {"type": "string", "enum": ["iso_se", "iso_sw", "iso_ne", "iso_nw", "top_down"]},
                "width": {"type": "integer", "description": "Image width in pixels (default 1280)."},
                "height": {"type": "integer", "description": "Image height in pixels (default 800)."},
                "samples": {"type": "integer", "description": "EEVEE/Cycles samples (default 16)."},
                "output_blend": {"type": "string", "description": "Optional path to also save the .blend file."},
                "script_only": {"type": "boolean", "description": "Generate the deterministic Blender Python script without invoking Blender."},
            },
            "required": ["output_png"],
        },
    },
    {
        "name": "diff_floorplans",
        "description": "Compare two parametric house_spec v1 JSON revisions (before vs after) to detect demolished/new walls, opening edits, relocated furniture motion vectors, fixed-item governance violations, route clearance deltas and livability deltas, with optional red/green alteration SVG.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "before_spec": {"type": "object", "description": "Baseline house_spec v1 object."},
                "before_spec_path": {"type": "string", "description": "Alternative path to baseline JSON spec file."},
                "after_spec": {"type": "object", "description": "Proposed house_spec v1 object."},
                "after_spec_path": {"type": "string", "description": "Alternative path to proposed JSON spec file."},
                "units": {"type": "string", "enum": ["metric", "imperial"]},
                "svg_path": {"type": "string", "description": "Optional path to write the red/green alteration plan SVG."},
            },
        },
    },
    {
        "name": "screen_planning_consents",
        "description": "Run a zero-dependency UK (England GPDO / Scotland / Wales / NI) & US (IRC / HOA / historic district) planning permission, Permitted Development, Party Wall etc. Act 1996 and Building Regulations pre-screener, with optional SVG decision card.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "params": {"type": "object", "description": "Consents screening parameters (jurisdiction, property_type, works, rear_projection_m, loft_added_volume_m3, listed_building, conservation_area, cuts_into_party_wall, excavation_within_3m_of_neighbour, us_hoa, us_historic_district)."},
                "svg_path": {"type": "string", "description": "Optional path to write the editorial consents summary SVG."},
            },
            "required": ["params"],
        },
    },
]

PROMPTS: list[dict[str, Any]] = [
    {
        "name": "start_renovation",
        "description": "Start a grounded home renovation project from a listing, floor plan or rough sketch.",
        "arguments": [
            {"name": "house_name", "description": "Project alias, e.g. Maple Cottage", "required": True},
            {"name": "goal", "description": "What decision you want help with", "required": True},
            {"name": "market", "description": "UK, US, EU, CA or AU", "required": False},
        ],
    },
    {
        "name": "layout_check",
        "description": "Test whether furniture, door swings and daily walking routes actually fit in millimetres.",
        "arguments": [
            {"name": "house_name", "description": "Existing project name", "required": True},
            {"name": "room_name", "description": "Room under review", "required": True},
        ],
    },
    {
        "name": "conservatory_comfort",
        "description": "Evaluate seasonal overheating, winter cold and tree shading for a glazed room.",
        "arguments": [
            {"name": "house_name", "description": "Project name", "required": True},
            {"name": "orientation", "description": "Compass aspect, e.g. south-west", "required": False},
        ],
    },
]


class RoomByRoomMCPServer:
    """Pure-Python MCP JSON-RPC 2.0 request handler."""

    def __init__(self, root: Path | None = None, houses_dir: Path | None = None):
        self.root = (root or Path(__file__).resolve().parents[1]).resolve()
        self.houses = _houses_dir(self.root, houses_dir)

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params") or {}

        # Notifications carry no id and expect no response.
        if msg_id is None:
            return None

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": SERVER_INFO,
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self._call_tool(params.get("name", ""), params.get("arguments") or {})
            elif method == "resources/list":
                result = {"resources": self._list_resources()}
            elif method == "resources/read":
                result = self._read_resource(params.get("uri", ""))
            elif method == "prompts/list":
                result = {"prompts": PROMPTS}
            elif method == "prompts/get":
                result = self._get_prompt(params.get("name", ""), params.get("arguments") or {})
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            return {"jsonrpc": "2.0", "id": msg_id, "result": result}
        except Exception as exc:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        payload = self._dispatch_tool(name, args)
        return {
            "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
            "isError": False,
        }

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "doctor":
            return doctor_mod.diagnose(probe_ports=bool(args.get("probe_ports", False)))

        if name == "list_houses":
            def _run():
                items = []
                if self.houses.is_dir():
                    for meta in sorted(self.houses.glob("*/project.json")):
                        data = json.loads(meta.read_text(encoding="utf-8"))
                        rooms = sorted(p.parent.name for p in (meta.parent / "rooms").glob("*/review.csv"))
                        items.append({"id": data["id"], "name": data["name"], "rooms": rooms, "path": str(meta.parent)})
                return {"houses_dir": str(self.houses), "houses": items}

            return _with_houses_dir(self.houses, _run)

        if name == "start_house":
            house_name = args["name"]
            rooms = list(args.get("rooms") or [])
            market = units_mod.market_profile(args.get("market", "UK"))
            display_units = units_mod.normalise_units(args.get("units", market.default_units))

            def _run():
                dest = house_cli.initialise(house_name, None, rooms)
                meta_path = dest / "project.json"
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                meta["units"] = display_units
                meta["market"] = market.code
                meta["currency"] = market.currency
                meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
                return {
                    "created": True,
                    "house": meta,
                    "path": str(dest),
                    "rooms": [house_cli.identifier(r) for r in rooms],
                }

            return _with_houses_dir(self.houses, _run)

        if name == "add_room":
            def _run():
                path = house_cli.project(args["house"])
                house_cli.add_room(path, args["room"])
                return {"added": True, "house": args["house"], "room": house_cli.identifier(args["room"])}

            return _with_houses_dir(self.houses, _run)

        if name == "house_status":
            def _run():
                path = house_cli.project(args["house"])
                house_checklist.try_refresh(path)
                saved = revisions.records(path)
                drafts = revisions.open_drafts(path)
                return {
                    "house": args["house"],
                    "status_lines": house_cli.read_status(path),
                    "latest_revision": saved[-1]["revision"] if saved else None,
                    "open_drafts": drafts,
                    "next_choice": revisions.next_choice(path, saved, suggest=not drafts),
                }

            return _with_houses_dir(self.houses, _run)

        if name == "list_assets":
            catalogue = _load_catalogue()
            query = (args.get("query") or "").strip().lower()
            module = (args.get("module") or "").strip().lower()
            matches = {}
            for kind, entry in catalogue["assets"].items():
                if module and entry["module"].lower() != module:
                    continue
                haystack = f"{kind} {entry['module']} {entry['summary']}".lower()
                if query and query not in haystack:
                    continue
                matches[kind] = {
                    "module": entry["module"],
                    "summary": entry["summary"],
                    "default_mm": entry["size"]["default"],
                    "min_mm": entry["size"]["min"],
                    "max_mm": entry["size"]["max"],
                    "options": list(entry["options"]),
                    "finishes": entry["finishes"],
                }
            return {"count": len(matches), "units": catalogue["units"], "assets": matches}

        if name == "compile_floorplan":
            from room_by_room import parametric

            if "spec" in args and args["spec"] is not None:
                spec = args["spec"]
            elif args.get("spec_path"):
                spec = json.loads(Path(args["spec_path"]).read_text(encoding="utf-8-sig"))
            else:
                raise ValueError("Supply either 'spec' or 'spec_path'")
            out_dir = Path(args["output_dir"]).resolve()
            return parametric.compile_house(spec, out_dir, units=args.get("units"))

        if name == "check_routes":
            def _run():
                path = house_cli.project(args["house"])
                return house_cli.route_report(
                    path,
                    args["study_path"],
                    args["input_revision"],
                    option=args.get("option"),
                )

            return _with_houses_dir(self.houses, _run)

        if name == "export_studio":
            from room_by_room.studio import export_house_studio

            def _run():
                path = house_cli.project(args["house"])
                dest = Path(args["output_html"]).resolve()
                return export_house_studio(path, dest, units=args.get("units"))

            return _with_houses_dir(self.houses, _run)

        if name == "convert_units":
            out: dict[str, Any] = {}
            if "mm" in args:
                val = float(args["mm"])
                out["mm"] = val
                out["metric"] = units_mod.format_length(val, "metric")
                out["imperial"] = units_mod.format_length(val, "imperial")
                out["inches"] = round(units_mod.mm_to_inches(val), 2)
            if "inches" in args or "feet" in args:
                mm = units_mod.feet_inches_to_mm(float(args.get("feet", 0)), float(args.get("inches", 0)))
                out["from_imperial_mm"] = round(mm, 1)
                out["from_imperial_metric"] = units_mod.format_length(mm, "metric")
            if "area_m2" in args:
                area = float(args["area_m2"])
                out["area_metric"] = units_mod.format_area(area, "metric")
                out["area_imperial"] = units_mod.format_area(area, "imperial")
            return out

        if name == "physics_beam":
            from room_by_room import physics

            result = physics.analyse_beam(
                float(args["span_m"]),
                float(args["udl_kn_m"]),
                section=args.get("section", "203x133x30 UB"),
                point_loads=args.get("point_loads") or (),
                standard=args.get("standard"),
            )
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(physics.render_beam_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        if name == "physics_solar":
            from room_by_room import physics

            result = physics.analyse_shading(
                float(args["lat_deg"]),
                float(args["lon_deg"]),
                args["seat_xyz_m"],
                list(args.get("obstructions") or []),
            )
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(physics.render_sun_path_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        if name == "physics_pv":
            from room_by_room import physics

            return physics.estimate_rooftop_pv(
                float(args["lat_deg"]),
                float(args["pitch_deg"]),
                float(args["azimuth_deg"]),
                float(args["roof_width_m"]),
                float(args["roof_slope_m"]),
                currency=args.get("currency", "GBP"),
            )

        if name == "physics_thermal":
            from room_by_room import physics

            result = physics.simulate_room_year(
                args["room_spec"],
                city=args.get("city", "london"),
            )
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(physics.render_thermal_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        if name == "physics_phasing":
            from room_by_room import physics

            result = physics.analyse_programme(
                list(args["tasks"]),
                required_facilities=tuple(args.get("required_facilities") or ("wc", "shower", "kitchen")),
                slip_task=args.get("slip_task"),
                slip_days=float(args.get("slip_days", 0.0)),
            )
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(physics.render_gantt_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        if name == "audit_ergonomics":
            from room_by_room import ergonomics

            if "spec" in args and args["spec"] is not None:
                spec = args["spec"]
            elif args.get("spec_path"):
                spec = json.loads(Path(args["spec_path"]).read_text(encoding="utf-8-sig"))
            else:
                raise ValueError("Supply either 'spec' or 'spec_path'")
            result = ergonomics.audit_ergonomics(spec)
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(ergonomics.render_ergonomics_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        if name == "estimate_renovation_budget":
            from room_by_room import pricing

            result = pricing.estimate_renovation_budget(args["scope"])
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(pricing.render_budget_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        if name == "analyse_mep":
            from room_by_room import mep

            if "spec" in args and args["spec"] is not None:
                spec = args["spec"]
            elif args.get("spec_path"):
                spec = json.loads(Path(args["spec_path"]).read_text(encoding="utf-8-sig"))
            else:
                raise ValueError("Supply either 'spec' or 'spec_path'")
            result = mep.analyse_mep(spec)
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(mep.render_mep_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        if name == "optimise_layout":
            from room_by_room import optimiser

            if "spec" in args and args["spec"] is not None:
                spec = args["spec"]
            elif args.get("spec_path"):
                spec = json.loads(Path(args["spec_path"]).read_text(encoding="utf-8-sig"))
            else:
                raise ValueError("Supply either 'spec' or 'spec_path'")
            result = optimiser.optimise_layout(spec, max_candidates=int(args.get("max_candidates", 48)))
            if args.get("output_spec_path"):
                spec_dest = Path(args["output_spec_path"]).resolve()
                spec_dest.parent.mkdir(parents=True, exist_ok=True)
                spec_dest.write_text(json.dumps(result["best_spec"], indent=2) + "\n", encoding="utf-8")
                result["best_spec_written"] = str(spec_dest)
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(optimiser.render_optimisation_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        if name == "export_ifc4":
            from room_by_room.parametric.ifc4 import export_ifc4, validate_ifc_step

            if "spec" in args and args["spec"] is not None:
                spec = args["spec"]
            elif args.get("spec_path"):
                spec = json.loads(Path(args["spec_path"]).read_text(encoding="utf-8-sig"))
            else:
                raise ValueError("Supply either 'spec' or 'spec_path'")
            out_path = Path(args["output_path"]).resolve() if args.get("output_path") else None
            res = export_ifc4(spec, out_path)
            validation = validate_ifc_step(res["ifc_text"])
            include_text = args.get("include_text")
            if include_text is None:
                include_text = out_path is None
            payload = {
                "schema": res["schema"],
                "project_name": res["project_name"],
                "output_path": res["output_path"],
                "counts": res["counts"],
                "valid": validation["valid"],
                "caveat": res["caveat"],
            }
            if include_text:
                payload["ifc_text"] = res["ifc_text"]
            return payload

        if name == "parse_listing_dimensions":
            from room_by_room import intake

            res = intake.parse_listing_text(
                args["text"],
                house_name=args.get("house_name", "Parsed Property"),
                market=args.get("market", "UK"),
                unit_system=args.get("units"),
                add_starter_furniture=bool(args.get("add_starter_furniture", True)),
            )
            if args.get("output_spec_path"):
                spec_dest = Path(args["output_spec_path"]).resolve()
                spec_dest.parent.mkdir(parents=True, exist_ok=True)
                spec_dest.write_text(json.dumps(res["spec"], indent=2) + "\n", encoding="utf-8")
                res["spec_written"] = str(spec_dest)
            return res

        if name == "render_blender_cutaway":
            from room_by_room.parametric.render_blender import generate_cutaway_script, render_cutaway

            if "spec" in args and args["spec"] is not None:
                spec = args["spec"]
            elif args.get("spec_path"):
                spec = json.loads(Path(args["spec_path"]).read_text(encoding="utf-8-sig"))
            else:
                raise ValueError("Supply either 'spec' or 'spec_path'")
            camera = args.get("camera_angle", "iso_se")
            width = int(args.get("width", 1280))
            height = int(args.get("height", 800))
            samples = int(args.get("samples", 16))
            out_png = Path(args["output_png"]).resolve()
            out_blend = Path(args["output_blend"]).resolve() if args.get("output_blend") else None
            if args.get("script_only"):
                script = generate_cutaway_script(
                    spec,
                    out_png,
                    width=width,
                    height=height,
                    samples=samples,
                    camera_angle=camera,
                    output_blend=out_blend,
                )
                return {
                    "script_only": True,
                    "output_png": str(out_png),
                    "camera_angle": camera,
                    "script_length": len(script),
                    "script": script,
                }
            return render_cutaway(
                spec,
                out_png,
                width=width,
                height=height,
                samples=samples,
                camera_angle=camera,
                output_blend=out_blend,
            )

        if name == "diff_floorplans":
            from room_by_room.parametric import diff as diff_mod

            if "before_spec" in args and args["before_spec"] is not None:
                before = args["before_spec"]
            elif args.get("before_spec_path"):
                before = Path(args["before_spec_path"])
            else:
                raise ValueError("Supply either 'before_spec' or 'before_spec_path'")

            if "after_spec" in args and args["after_spec"] is not None:
                after = args["after_spec"]
            elif args.get("after_spec_path"):
                after = Path(args["after_spec_path"])
            else:
                raise ValueError("Supply either 'after_spec' or 'after_spec_path'")

            result = diff_mod.diff_house_specs(before, after, units=args.get("units"))
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(diff_mod.render_diff_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        if name == "screen_planning_consents":
            from room_by_room import consents

            result = consents.screen_consents(args.get("params") or {})
            if args.get("svg_path"):
                svg_dest = Path(args["svg_path"]).resolve()
                svg_dest.parent.mkdir(parents=True, exist_ok=True)
                svg_dest.write_text(consents.render_consents_svg(result), encoding="utf-8")
                result["svg_written"] = str(svg_dest)
            return result

        raise ValueError(f"Unknown tool: {name}")

    def _list_resources(self) -> list[dict[str, Any]]:
        resources = [
            {
                "uri": "room-by-room://catalogue/assets",
                "name": "Blender parametric room asset catalogue",
                "mimeType": "application/json",
            },
            {
                "uri": "room-by-room://doctor",
                "name": "Local environment readiness report",
                "mimeType": "application/json",
            },
        ]
        if self.houses.is_dir():
            for meta in sorted(self.houses.glob("*/project.json")):
                slug = meta.parent.name
                resources.append({
                    "uri": f"room-by-room://houses/{slug}/dashboard",
                    "name": f"{slug} dashboard",
                    "mimeType": "text/markdown",
                })
        return resources

    def _read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "room-by-room://catalogue/assets":
            return {
                "contents": [{
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": _pkgdata.find_asset_catalogue().read_text(encoding="utf-8"),
                }]
            }
        if uri == "room-by-room://doctor":
            return {
                "contents": [{
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(doctor_mod.diagnose(), indent=2),
                }]
            }
        prefix = "room-by-room://houses/"
        if uri.startswith(prefix) and uri.endswith("/dashboard"):
            slug = uri[len(prefix):-len("/dashboard")]
            target = (self.houses / house_cli.identifier(slug) / "README.md").resolve()
            if self.houses not in target.parents or not target.is_file():
                raise ValueError(f"House dashboard not found: {slug}")
            return {
                "contents": [{
                    "uri": uri,
                    "mimeType": "text/markdown",
                    "text": target.read_text(encoding="utf-8"),
                }]
            }
        raise ValueError(f"Unknown resource URI: {uri}")

    def _get_prompt(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "start_renovation":
            house = args.get("house_name", "Maple Cottage")
            goal = args.get("goal", "test the room layout and prepare a shopping list")
            market = args.get("market", "UK")
            text = (
                f"Start a Room by Room renovation project called {house} (market: {market}). "
                f"Goal: {goal}. First call `start_house` and `doctor`, summarise what we know vs "
                "what still needs measuring, build a declarative floorplan spec with `compile_floorplan` "
                "so I can inspect the 2D plan and 3D viewer immediately, and tell me the single "
                "measurement that could change your recommendation."
            )
            return {"description": "Start a new renovation project", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
        if name == "layout_check":
            house = args.get("house_name", "Maple Cottage")
            room = args.get("room_name", "Kitchen")
            text = (
                f"Review the occupied layout for {room} in {house}. Check door swings, chair pull-backs "
                "and continuous carrying-shopping walking routes in millimetres. Show the narrowest pinch "
                "and propose a permitted move if it falls below the household target."
            )
            return {"description": "Occupied layout review", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
        if name == "conservatory_comfort":
            house = args.get("house_name", "Orchard Fold")
            orientation = args.get("orientation", "south")
            text = (
                f"Run a seasonal glazed-room comfort review for the {orientation}-facing conservatory at {house}. "
                "Check summer overheating, winter cold, seated glare and surrounding tree shadows before furnishing."
            )
            return {"description": "Conservatory seasonal comfort review", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
        raise ValueError(f"Unknown prompt: {name}")

    def serve_stdio(self, stdin=None, stdout=None) -> None:
        in_stream = stdin or sys.stdin
        out_stream = stdout or sys.stdout
        for raw_line in in_stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                response = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                out_stream.write(json.dumps(response) + "\n")
                out_stream.flush()
                continue
            response = self.handle_message(message)
            if response is not None:
                out_stream.write(json.dumps(response) + "\n")
                out_stream.flush()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the Room by Room MCP stdio server.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--houses-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    server = RoomByRoomMCPServer(root=args.root, houses_dir=args.houses_dir)
    server.serve_stdio()


if __name__ == "__main__":
    main()
