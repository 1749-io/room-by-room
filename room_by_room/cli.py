"""Unified friendly CLI for Room by Room (`room-by-room`).

Adds high-level ergonomic commands (`doctor`, `demo`, `compile`, `studio`,
`mcp`, `assets`) while seamlessly delegating every house register and revision
subcommand to `house.py`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import house as house_cli
from room_by_room import doctor as doctor_mod

NEW_COMMANDS = {
    "doctor",
    "demo",
    "compile",
    "studio",
    "mcp",
    "assets",
    "physics",
    "audit",
    "budget",
    "mep",
    "optimise",
    "ifc",
    "parse-listing",
    "render",
    "diff",
    "consents",
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="room-by-room",
        description=(
            "Open-source AI home renovation toolkit: parametric floor plans, "
            "verified FreeCAD/Blender geometry, interactive 3D studio, and trade handover packs."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Check installed tools, capabilities and generate MCP config snippets")
    p_doc.add_argument("--json", action="store_true", help="Print structured JSON output")
    p_doc.add_argument("--probe-ports", action="store_true", help="Probe local FreeCAD/Blender MCP sockets")
    p_doc.add_argument(
        "--mcp-config",
        choices=("claude", "codex", "cursor", "antigravity"),
        help="Print a copy-paste MCP config block for the chosen agent harness",
    )

    p_demo = sub.add_parser("demo", help="Run the 30-second zero-install parametric demo & 3D studio")
    p_demo.add_argument(
        "--output",
        type=Path,
        default=Path("demo-output"),
        help="Output folder for the generated plans, 3D viewer and studio (default: ./demo-output)",
    )
    p_demo.add_argument("--units", choices=("metric", "imperial"), default="metric")
    p_demo.add_argument("--open", action="store_true", help="Open the generated studio in your default browser")

    p_comp = sub.add_parser("compile", help="Compile a parametric house_spec JSON into 2D SVG, 3D viewer, routes & CAD/Blender scripts")
    p_comp.add_argument("spec", type=Path, help="Path to a parametric house_spec JSON file")
    p_comp.add_argument("--output", type=Path, required=True, help="Output directory")
    p_comp.add_argument("--units", choices=("metric", "imperial"), default=None)

    p_studio = sub.add_parser("studio", help="Launch or export the local visual House Studio for a project")
    p_studio.add_argument("house", help="House project name (e.g. 'Maple Cottage') or path to a demo output directory")
    p_studio.add_argument("--houses-dir", type=Path, default=None)
    p_studio.add_argument("--units", choices=("metric", "imperial"), default=None)
    p_studio.add_argument("--port", type=int, default=8749)
    p_studio.add_argument("--export", type=Path, default=None, help="Write a self-contained offline HTML file instead of serving")
    p_studio.add_argument("--open", action="store_true", help="Open the studio in your default browser")

    p_mcp = sub.add_parser("mcp", help="Start the zero-dependency Room by Room MCP stdio server")
    p_mcp.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    p_mcp.add_argument("--houses-dir", type=Path, default=None)

    p_assets = sub.add_parser("assets", help="Browse the deterministic Blender parametric room asset catalogue")
    p_assets.add_argument("--query", default="", help="Filter by keyword")
    p_assets.add_argument("--module", default="", help="Filter by category module")
    p_assets.add_argument("--json", action="store_true", help="Print JSON output")

    p_phys = sub.add_parser("physics", help="Run zero-install pure-Python physics pre-checks (beam, solar, pv, thermal, phasing)")
    phys_sub = p_phys.add_subparsers(dest="physics_cmd", required=True)

    pb = phys_sub.add_parser("beam", help="Euler-Bernoulli trial steel beam pre-check (UK UB & US W-shapes)")
    pb.add_argument("--span", type=float, required=True, help="Clear/effective span in metres")
    pb.add_argument("--udl", type=float, required=True, help="Uniformly distributed load in kN/m")
    pb.add_argument("--section", default="203x133x30 UB", help="Section name (e.g. '203x133x30 UB' or 'W8x24')")
    pb.add_argument("--standard", choices=("UK", "US"), default=None)
    pb.add_argument("--svg", type=Path, default=None, help="Optional SVG output file path")

    ppv = phys_sub.add_parser("pv", help="Rooftop solar PV module packing and annual yield pre-check")
    ppv.add_argument("--lat", type=float, required=True)
    ppv.add_argument("--pitch", type=float, default=35.0)
    ppv.add_argument("--azimuth", type=float, default=180.0, help="Roof azimuth in degrees (180 = South)")
    ppv.add_argument("--width", type=float, required=True, help="Usable roof width in metres")
    ppv.add_argument("--slope", type=float, required=True, help="Usable roof slope length in metres")
    ppv.add_argument("--currency", default="GBP")

    pth = phys_sub.add_parser("thermal", help="8,760-hour room thermal comfort & conservatory overheating pre-check")
    pth.add_argument("--city", default="london", help="City climate profile (london, new_york, austin, berlin, sydney, ...)")
    pth.add_argument("--width", type=float, default=5.4, help="Room width in metres")
    pth.add_argument("--depth", type=float, default=3.6, help="Room depth in metres")
    pth.add_argument("--height", type=float, default=2.6, help="Ceiling height in metres")
    pth.add_argument("--glazing-area", type=float, default=14.0, help="Vertical glazing area in m2")
    pth.add_argument("--svg", type=Path, default=None, help="Optional SVG output file path")

    p_aud = sub.add_parser("audit", help="Run the 10-check architectural ergonomics and clearance audit on a house_spec JSON")
    p_aud.add_argument("spec", type=Path, help="Path to a parametric house_spec JSON file")
    p_aud.add_argument("--svg", type=Path, default=None, help="Optional path to write the ergonomic scorecard SVG")

    p_bud = sub.add_parser("budget", help="Calculate dated multi-market low/mid/high renovation planning allowances")
    p_bud.add_argument("--market", choices=("UK", "US", "EU", "CA", "AU"), default="UK")
    p_bud.add_argument("--tier", choices=("economy", "mid_range", "bespoke"), default="mid_range")
    p_bud.add_argument("--kitchen-m2", type=float, default=0.0, help="Kitchen refit area in m2")
    p_bud.add_argument("--bathroom-m2", type=float, default=0.0, help="Bathroom/wetroom area in m2")
    p_bud.add_argument("--beam-span-m", type=float, default=0.0, help="Structural wall-removal span in metres")
    p_bud.add_argument("--conservatory-m2", type=float, default=0.0, help="Conservatory insulated-roof/glazing upgrade area in m2")
    p_bud.add_argument("--decorate-m2", type=float, default=0.0, help="Plaster and decorating floor area in m2")
    p_bud.add_argument("--contingency", type=float, default=15.0, help="Contingency percentage (default: 15)")
    p_bud.add_argument("--svg", type=Path, default=None, help="Optional path to write the budget breakdown SVG")

    p_mep = sub.add_parser("mep", help="Run CIBSE/IES lighting, BS 7671 bathroom IP wet-zone, plumbing fall & Part F extract pre-checks")
    p_mep.add_argument("spec", type=Path, help="Path to a parametric house_spec JSON file")
    p_mep.add_argument("--svg", type=Path, default=None, help="Optional path to write the Reflected Ceiling & Wet-Zone SVG")

    p_opt = sub.add_parser("optimise", help="Automatically find permitted furniture arrangements that resolve route pinches and maximise livability")
    p_opt.add_argument("spec", type=Path, help="Path to a parametric house_spec JSON file")
    p_opt.add_argument("--max-candidates", type=int, default=48)
    p_opt.add_argument("--output-spec", type=Path, default=None, help="Optional path to write the winning best_spec JSON")
    p_opt.add_argument("--svg", type=Path, default=None, help="Optional path to write the Before vs Optimised comparison SVG")

    p_ifc = sub.add_parser("ifc", help="Export a zero-dependency ISO-10303-21 IFC4 BIM file (.ifc) from a house_spec JSON")
    p_ifc.add_argument("spec", type=Path, help="Path to a parametric house_spec JSON file")
    p_ifc.add_argument("--output", "-o", type=Path, default=None, help="Destination .ifc file path")

    p_parse = sub.add_parser("parse-listing", help="Parse UK Rightmove / US Zillow / EU property listing room dimensions into a house_spec JSON")
    p_parse.add_argument("input_file", nargs="?", type=Path, default=None, help="Optional text file containing pasted listing dimensions")
    p_parse.add_argument("--text", default=None, help="Inline listing text with room dimensions")
    p_parse.add_argument("--house-name", default="Parsed Property")
    p_parse.add_argument("--market", choices=("UK", "US", "EU", "CA", "AU"), default="UK")
    p_parse.add_argument("--units", choices=("metric", "imperial"), default=None)
    p_parse.add_argument("--no-furniture", action="store_true", help="Do not add starter scaled furniture")
    p_parse.add_argument("--output-spec", type=Path, default=None, help="Optional path to write the generated house_spec JSON")

    p_ren = sub.add_parser("render", help="Render an architectural isometric cutaway dollhouse PNG via headless Blender")
    p_ren.add_argument("spec", type=Path, help="Path to a parametric house_spec JSON file")
    p_ren.add_argument("--output", "-o", type=Path, required=True, help="Output PNG path")
    p_ren.add_argument("--camera", choices=("iso_se", "iso_sw", "iso_ne", "iso_nw", "top_down"), default="iso_se")
    p_ren.add_argument("--width", type=int, default=1280)
    p_ren.add_argument("--height", type=int, default=800)
    p_ren.add_argument("--samples", type=int, default=16)
    p_ren.add_argument("--blend", type=Path, default=None, help="Optional path to also save the generated .blend file")

    p_diff = sub.add_parser("diff", help="Compare before vs after house_spec JSON revisions and generate a red/green alteration SVG")
    p_diff.add_argument("before", type=Path, help="Path to baseline house_spec JSON")
    p_diff.add_argument("after", type=Path, help="Path to proposed house_spec JSON")
    p_diff.add_argument("--units", choices=("metric", "imperial"), default=None)
    p_diff.add_argument("--svg", type=Path, default=None, help="Optional path to write the red/green alteration plan SVG")

    p_con = sub.add_parser("consents", help="Run UK (GPDO / Party Wall / Building Regs) & US (IRC / HOA) planning & consents pre-screening")
    p_con.add_argument("--jurisdiction", choices=("UK", "UK_ENGLAND", "UK_SCOTLAND", "UK_WALES", "UK_NI", "US"), default="UK_ENGLAND")
    p_con.add_argument("--property-type", choices=("detached", "semi_detached", "terraced", "flat_or_maisonette"), default="semi_detached")
    p_con.add_argument("--works", nargs="+", default=["rear_extension"], help="Work types (e.g. rear_extension internal_structural_wall loft_conversion)")
    p_con.add_argument("--rear-projection-m", type=float, default=0.0)
    p_con.add_argument("--loft-volume-m3", type=float, default=0.0)
    p_con.add_argument("--listed", action="store_true")
    p_con.add_argument("--conservation", action="store_true")
    p_con.add_argument("--article-4", action="store_true")
    p_con.add_argument("--party-wall", action="store_true")
    p_con.add_argument("--excavation-3m", action="store_true")
    p_con.add_argument("--hoa", action="store_true")
    p_con.add_argument("--historic-district", action="store_true")
    p_con.add_argument("--svg", type=Path, default=None, help="Optional path to write the consents decision SVG")

    return parser


def main(argv: list[str] | None = None) -> None:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list or args_list[0] in {"-h", "--help"}:
        _build_parser().print_help()
        print("\nAll house.py workflow commands (start, add-room, status, check-routes, build-pack, ...) also work via:")
        print("  room-by-room <house-command> [args]   or   python house.py --help")
        return

    if args_list[0] not in NEW_COMMANDS:
        # Delegate seamlessly to house.py
        old_argv = sys.argv
        try:
            sys.argv = ["house.py", *args_list]
            house_cli.main()
        finally:
            sys.argv = old_argv
        return

    args = _build_parser().parse_args(args_list)

    if args.command == "doctor":
        if args.mcp_config:
            cfg = doctor_mod.mcp_config(args.mcp_config)
            if args.mcp_config == "codex":
                print(cfg["toml_snippet"])
            else:
                print(json.dumps(cfg, indent=2))
            return
        report = doctor_mod.diagnose(probe_ports=args.probe_ports)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(doctor_mod.format_report(report))
        return

    if args.command == "demo":
        from room_by_room.parametric.demo import run_demo

        result = run_demo(args.output.resolve(), units=args.units, open_browser=args.open)
        print(json.dumps(result, indent=2))
        return

    if args.command == "compile":
        from room_by_room.parametric import compile_house

        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        result = compile_house(spec, args.output.resolve(), units=args.units)
        print(json.dumps(result, indent=2))
        return

    if args.command == "studio":
        from room_by_room.studio import export_house_studio, serve_house_studio

        candidate = Path(args.house)
        if candidate.is_dir():
            target = candidate.resolve()
        else:
            prev = house_cli.HOUSES
            if args.houses_dir:
                house_cli.HOUSES = args.houses_dir.resolve()
            try:
                target = house_cli.project(args.house)
            finally:
                house_cli.HOUSES = prev
        if args.export:
            result = export_house_studio(target, args.export.resolve(), units=args.units)
            print(json.dumps(result, indent=2))
        else:
            serve_house_studio(target, port=args.port, units=args.units, open_browser=args.open)
        return

    if args.command == "mcp":
        from room_by_room.mcp_server import RoomByRoomMCPServer

        RoomByRoomMCPServer(root=args.root, houses_dir=args.houses_dir).serve_stdio()
        return

    if args.command == "assets":
        from room_by_room.mcp_server import _load_catalogue

        catalogue = _load_catalogue()
        q = args.query.strip().lower()
        m = args.module.strip().lower()
        rows = []
        for kind, entry in catalogue["assets"].items():
            if m and entry["module"].lower() != m:
                continue
            if q and q not in f"{kind} {entry['module']} {entry['summary']}".lower():
                continue
            rows.append((kind, entry["module"], entry["size"]["default"], entry["summary"]))
        if args.json:
            print(json.dumps([{"asset": k, "module": mod, "default_mm": sz, "summary": s} for k, mod, sz, s in rows], indent=2))
            return
        print(f"Room by Room parametric Blender asset catalogue ({len(rows)} assets):")
        for kind, mod, sz, summary in rows:
            print(f"  {kind:<22} [{mod:<12}] {sz[0]}x{sz[1]}x{sz[2]} mm  {summary}")
        return

    if args.command == "physics":
        from room_by_room import physics

        if args.physics_cmd == "beam":
            result = physics.analyse_beam(args.span, args.udl, section=args.section, standard=args.standard)
            if args.svg:
                args.svg.parent.mkdir(parents=True, exist_ok=True)
                args.svg.write_text(physics.render_beam_svg(result), encoding="utf-8")
                result["svg_written"] = str(args.svg.resolve())
            print(json.dumps(result, indent=2))
            return
        if args.physics_cmd == "pv":
            result = physics.estimate_rooftop_pv(args.lat, args.pitch, args.azimuth, args.width, args.slope, currency=args.currency)
            print(json.dumps(result, indent=2))
            return
        if args.physics_cmd == "thermal":
            room_spec = {
                "name": f"Glazed room ({args.width:.1f} x {args.depth:.1f} m)",
                "floor_area_m2": args.width * args.depth,
                "volume_m3": args.width * args.depth * args.height,
                "glazing_area_m2": args.glazing_area,
                "roof_area_m2": args.width * args.depth,
            }
            result = physics.simulate_room_year(room_spec, city=args.city)
            if args.svg:
                args.svg.parent.mkdir(parents=True, exist_ok=True)
                args.svg.write_text(physics.render_thermal_svg(result), encoding="utf-8")
                result["svg_written"] = str(args.svg.resolve())
            print(json.dumps(result, indent=2))
            return
        return

    if args.command == "audit":
        from room_by_room import ergonomics

        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        result = ergonomics.audit_ergonomics(spec)
        if args.svg:
            args.svg.parent.mkdir(parents=True, exist_ok=True)
            args.svg.write_text(ergonomics.render_ergonomics_svg(result), encoding="utf-8")
            result["svg_written"] = str(args.svg.resolve())
        print(json.dumps(result, indent=2))
        return

    if args.command == "budget":
        from room_by_room import pricing

        packages: dict[str, dict] = {}
        if args.kitchen_m2 > 0:
            packages["kitchen_refit"] = {"area_m2": args.kitchen_m2, "include_appliances": True}
        if args.bathroom_m2 > 0:
            packages["bathroom_refit"] = {"area_m2": args.bathroom_m2}
        if args.beam_span_m > 0:
            packages["structural_opening"] = {"span_m": args.beam_span_m, "load_bearing": True}
        if args.conservatory_m2 > 0:
            packages["conservatory_upgrade"] = {"area_m2": args.conservatory_m2, "insulated_roof": True, "low_g_glazing": True}
        if args.decorate_m2 > 0:
            packages["plaster_and_decorate"] = {"area_m2": args.decorate_m2}
        if not packages:
            packages = {"kitchen_refit": {"area_m2": 16.0, "include_appliances": True}, "plaster_and_decorate": {"area_m2": 45.0}}
        result = pricing.estimate_renovation_budget({
            "market": args.market,
            "tier": args.tier,
            "contingency_pct": args.contingency,
            "packages": packages,
        })
        if args.svg:
            args.svg.parent.mkdir(parents=True, exist_ok=True)
            args.svg.write_text(pricing.render_budget_svg(result), encoding="utf-8")
            result["svg_written"] = str(args.svg.resolve())
        print(json.dumps(result, indent=2))
        return

    if args.command == "mep":
        from room_by_room import mep

        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        result = mep.analyse_mep(spec)
        if args.svg:
            args.svg.parent.mkdir(parents=True, exist_ok=True)
            args.svg.write_text(mep.render_mep_svg(result), encoding="utf-8")
            result["svg_written"] = str(args.svg.resolve())
        print(json.dumps(result, indent=2))
        return

    if args.command == "optimise":
        from room_by_room import optimiser

        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        result = optimiser.optimise_layout(spec, max_candidates=args.max_candidates)
        if args.output_spec:
            args.output_spec.parent.mkdir(parents=True, exist_ok=True)
            args.output_spec.write_text(json.dumps(result["best_spec"], indent=2) + "\n", encoding="utf-8")
            result["best_spec_written"] = str(args.output_spec.resolve())
        if args.svg:
            args.svg.parent.mkdir(parents=True, exist_ok=True)
            args.svg.write_text(optimiser.render_optimisation_svg(result), encoding="utf-8")
            result["svg_written"] = str(args.svg.resolve())
        print(json.dumps(result, indent=2))
        return

    if args.command == "ifc":
        from room_by_room.parametric.ifc4 import export_ifc4, validate_ifc_step

        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        result = export_ifc4(spec, args.output)
        validation = validate_ifc_step(result["ifc_text"])
        summary = {
            "schema": result["schema"],
            "project_name": result["project_name"],
            "output_path": result["output_path"],
            "counts": result["counts"],
            "valid": validation["valid"],
            "caveat": result["caveat"],
        }
        print(json.dumps(summary, indent=2))
        return

    if args.command == "parse-listing":
        from room_by_room import intake

        if args.text is not None:
            raw_text = args.text
        elif args.input_file is not None:
            raw_text = args.input_file.read_text(encoding="utf-8-sig")
        else:
            raw_text = sys.stdin.read()
        result = intake.parse_listing_text(
            raw_text,
            house_name=args.house_name,
            market=args.market,
            unit_system=args.units,
            add_starter_furniture=not args.no_furniture,
        )
        if args.output_spec:
            args.output_spec.parent.mkdir(parents=True, exist_ok=True)
            args.output_spec.write_text(json.dumps(result["spec"], indent=2) + "\n", encoding="utf-8")
            result["spec_written"] = str(args.output_spec.resolve())
        print(json.dumps(result, indent=2))
        return

    if args.command == "render":
        from room_by_room.parametric.render_blender import render_cutaway

        result = render_cutaway(
            args.spec,
            args.output,
            width=args.width,
            height=args.height,
            samples=args.samples,
            camera_angle=args.camera,
            output_blend=args.blend,
        )
        print(json.dumps(result, indent=2))
        return

    if args.command == "diff":
        from room_by_room.parametric import diff as diff_mod

        result = diff_mod.diff_house_specs(args.before, args.after, units=args.units)
        if args.svg:
            args.svg.parent.mkdir(parents=True, exist_ok=True)
            args.svg.write_text(diff_mod.render_diff_svg(result), encoding="utf-8")
            result["svg_written"] = str(args.svg.resolve())
        print(json.dumps(result, indent=2))
        return

    if args.command == "consents":
        from room_by_room import consents

        result = consents.screen_consents({
            "jurisdiction": args.jurisdiction,
            "property_type": args.property_type,
            "works": list(args.works),
            "rear_projection_m": args.rear_projection_m,
            "loft_added_volume_m3": args.loft_volume_m3,
            "listed_building": args.listed,
            "conservation_area": args.conservation,
            "article_4_direction": args.article_4,
            "cuts_into_party_wall": args.party_wall,
            "excavation_within_3m_of_neighbour": args.excavation_3m,
            "us_hoa": args.hoa,
            "us_historic_district": args.historic_district,
        })
        if args.svg:
            args.svg.parent.mkdir(parents=True, exist_ok=True)
            args.svg.write_text(consents.render_consents_svg(result), encoding="utf-8")
            result["svg_written"] = str(args.svg.resolve())
        print(json.dumps(result, indent=2))
        return


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
