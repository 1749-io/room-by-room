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

NEW_COMMANDS = {"doctor", "demo", "compile", "studio", "mcp", "assets"}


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


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
