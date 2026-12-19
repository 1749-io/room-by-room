"""Environment readiness checker and MCP config generator for Room by Room."""

from __future__ import annotations

import glob
import importlib.util
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

PYTHON_LIBS = (
    ("shapely", "routes", "Occupied 2D route clearances and door-swing geometry"),
    ("networkx", "routes", "Shortest walkable path graph across floor plans"),
    ("fitz", "packs", "PyMuPDF PDF rendering and inspection"),
    ("PIL", "packs", "Pillow image inspection and thumbnails"),
    ("xlsxwriter", "packs", "Editable shopping and cost workbooks"),
    ("openpyxl", "packs", "Workbook recalculation and read-back verification"),
    ("pptx", "packs", "Editable homeowner and architect presentation decks"),
    ("matplotlib", "dev", "Dimensioned architectural plan illustrations"),
    ("playwright", "dev", "Offline browser verification of handover packs"),
    ("pvlib", "optional", "Solar position, garden shading and rooftop PV yield"),
    ("ifcopenshell", "optional", "IFC4 BIM export and architect model inspection"),
    ("PyNite", "optional", "Trial structural beam and frame benchmark"),
)

DESKTOP_TOOLS = (
    ("blender", "Blender", "3D room assembly, asset read-back, cameras and walkthroughs"),
    ("freecadcmd", "FreeCAD CLI", "Headless parametric CAD model build and IFC export"),
    ("freecad", "FreeCAD GUI", "Interactive CAD editing and live FreeCAD MCP"),
    ("qgis_process", "QGIS", "Terrain and LiDAR surface obstruction profiles"),
    ("energyplus", "EnergyPlus", "Hourly whole-year thermal comfort simulation"),
    ("soffice", "LibreOffice", "Headless spreadsheet recalculation and slide rendering"),
    ("node", "Node.js", "Locked Graphviz workflow diagram rendering"),
)


def _locate_executable(name: str) -> str | None:
    env_key = name.upper()
    if os.environ.get(env_key):
        candidate = Path(os.environ[env_key])
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    patterns: dict[str, tuple[str, ...]] = {
        "blender": (
            r"C:\Program Files\Blender Foundation\Blender*\blender.exe",
            "/Applications/Blender.app/Contents/MacOS/Blender",
        ),
        "freecadcmd": (
            r"C:\Program Files\FreeCAD*\bin\FreeCADCmd.exe",
            r"C:\Program Files\FreeCAD*\bin\freecadcmd.exe",
            "/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd",
        ),
        "freecad": (
            r"C:\Program Files\FreeCAD*\bin\FreeCAD.exe",
            "/Applications/FreeCAD.app/Contents/MacOS/FreeCAD",
        ),
        "qgis_process": (
            r"C:\Program Files\QGIS*\bin\qgis_process*.bat",
            "/Applications/QGIS.app/Contents/MacOS/bin/qgis_process",
        ),
        "energyplus": (
            r"C:\EnergyPlus*\energyplus.exe",
            "/Applications/EnergyPlus*/energyplus",
        ),
        "soffice": (
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            "/Applications/LibreOffice.app/Contents/MacOS/soffice",
        ),
    }
    for pattern in patterns.get(name, ()):
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[-1]
    return None


def _probe_version(executable: str, flag: str = "--version") -> str | None:
    try:
        proc = subprocess.run(
            [executable, flag],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        output = (proc.stdout or proc.stderr or "").strip().splitlines()
        return output[0][:100] if output else None
    except (OSError, subprocess.SubprocessError):
        return None


def _probe_port(host: str, port: int, timeout: float = 0.2) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def diagnose(*, probe_ports: bool = False) -> dict[str, Any]:
    """Inspect Python, libraries, native tools and capabilities."""
    py_ok = sys.version_info >= (3, 11)
    libraries: dict[str, dict[str, Any]] = {}
    for module, group, purpose in PYTHON_LIBS:
        installed = importlib.util.find_spec(module) is not None
        libraries[module] = {"installed": installed, "group": group, "purpose": purpose}

    desktop: dict[str, dict[str, Any]] = {}
    for binary, label, purpose in DESKTOP_TOOLS:
        path = _locate_executable(binary)
        version = _probe_version(path) if path and binary in {"blender", "node"} else None
        desktop[binary] = {
            "label": label,
            "installed": path is not None,
            "path": path,
            "version": version,
            "purpose": purpose,
        }

    live_mcps = {}
    if probe_ports:
        live_mcps = {
            "blender_mcp_9876": _probe_port("127.0.0.1", 9876),
            "freecad_mcp_9875": _probe_port("127.0.0.1", 9875),
        }

    routes_ready = libraries["shapely"]["installed"] and libraries["networkx"]["installed"]
    packs_ready = all(libraries[k]["installed"] for k in ("fitz", "PIL", "xlsxwriter", "openpyxl", "pptx"))

    capabilities = {
        "instant_parametric_svg_and_3d_viewer": py_ok,
        "zero_dep_ifc4_bim_export": py_ok,
        "listing_dimension_parser": py_ok,
        "instant_physics_prechecks": py_ok,
        "ergonomics_mep_and_layout_optimiser": py_ok,
        "revision_diff_and_consents_screener": py_ok,
        "local_house_studio": py_ok,
        "room_by_room_mcp_server": py_ok,
        "occupied_route_analysis": routes_ready,
        "handover_packs_pdf_xlsx_pptx": packs_ready,
        "headless_blender_renders": desktop["blender"]["installed"],
        "headless_freecad_cad": desktop["freecadcmd"]["installed"],
        "thermal_comfort_simulation": desktop["energyplus"]["installed"],
        "lidar_terrain_profiles": desktop["qgis_process"]["installed"],
    }

    next_steps: list[str] = []
    if not routes_ready:
        next_steps.append("Install route geometry checks: python -m pip install -r requirements/routes.txt")
    if not packs_ready:
        next_steps.append("Install handover pack generators: python -m pip install -r requirements/packs.txt")
    if not desktop["blender"]["installed"]:
        next_steps.append("Optional 3D renders: install Blender (https://www.blender.org/download/) for native .blend scenes")
    if not desktop["freecadcmd"]["installed"] and not desktop["freecad"]["installed"]:
        next_steps.append("Optional editable CAD: install FreeCAD (https://www.freecad.org/downloads.php) for .FCStd & IFC4 models")

    return {
        "python": {
            "version": platform.python_version(),
            "executable": sys.executable,
            "supported": py_ok,
            "platform": platform.platform(),
        },
        "repo_root": str(ROOT),
        "libraries": libraries,
        "desktop_tools": desktop,
        "live_mcps": live_mcps,
        "capabilities": capabilities,
        "next_steps": next_steps,
    }


def mcp_config(client: str = "claude", *, python_exe: str | None = None, repo_root: Path | None = None) -> dict[str, Any]:
    """Generate a ready-to-paste MCP configuration block for major AI coding agents."""
    target = (client or "claude").strip().lower()
    py = python_exe or sys.executable
    root = str((repo_root or ROOT).resolve())
    server_entry = {
        "command": py,
        "args": ["-m", "room_by_room.mcp_server", "--root", root],
    }
    if target in {"claude", "claude-code", "cursor", "antigravity", "windsurf"}:
        return {"mcpServers": {"room-by-room": server_entry}}
    if target == "codex":
        return {
            "toml_snippet": (
                "[mcp_servers.room-by-room]\n"
                f'command = "{py.replace(chr(92), "/")}"\n'
                f'args = ["-m", "room_by_room.mcp_server", "--root", "{root.replace(chr(92), "/")}"]\n'
            ),
            "mcp_servers": {"room-by-room": server_entry},
        }
    raise ValueError("Choose --mcp-config from: claude, codex, cursor, antigravity")


def format_report(report: dict[str, Any]) -> str:
    """Format a human-readable doctor report."""
    lines = [
        "Room by Room doctor",
        "===================",
        f"Python: {report['python']['version']} ({'OK' if report['python']['supported'] else 'upgrade to 3.11+'})",
        f"Repo:   {report['repo_root']}",
        "",
        "Ready right now:",
    ]
    labels = {
        "instant_parametric_svg_and_3d_viewer": "Instant 2D architectural SVG plans & 3D WebGL viewer (zero desktop apps)",
        "instant_physics_prechecks": "Instant pure-Python physics pre-checks (solar/PV, UK/US beams, 8,760h thermal, phasing)",
        "ergonomics_mep_and_layout_optimiser": "Ergonomics auditor, MEP lighting/IP/plumbing pre-checks, multi-market budgets & layout optimiser",
        "local_house_studio": "Local House Studio web UI (room-by-room studio)",
        "room_by_room_mcp_server": "Built-in MCP server (room-by-room mcp)",
        "occupied_route_analysis": "Shapely + NetworkX occupied walking-route checks",
        "handover_packs_pdf_xlsx_pptx": "PDF, Excel and PowerPoint handover packs",
        "headless_blender_renders": "Headless & live Blender 3D room builds",
        "headless_freecad_cad": "Headless & live FreeCAD editable CAD & IFC4",
        "thermal_comfort_simulation": "EnergyPlus whole-year thermal simulation",
        "lidar_terrain_profiles": "QGIS LiDAR terrain & tree height profiles",
    }
    for key, text in labels.items():
        mark = "[OK]  " if report["capabilities"][key] else "[opt] "
        lines.append(f"  {mark}{text}")

    lines.append("")
    lines.append("Desktop tools:")
    for binary, info in report["desktop_tools"].items():
        status = info["path"] if info["installed"] else "not found"
        if info.get("version"):
            status = f"{info['version']} ({status})"
        lines.append(f"  {info['label']:<14} {status}")

    if report["next_steps"]:
        lines.append("")
        lines.append("Optional upgrades:")
        for step in report["next_steps"]:
            lines.append(f"  - {step}")
    lines.append("")
    lines.append("Run `python -m room_by_room.cli demo` to try the instant 2D/3D studio with zero extra apps.")
    lines.append("Run `python -m room_by_room.cli doctor --mcp-config claude` for copy-paste MCP config.")
    return "\n".join(lines)
