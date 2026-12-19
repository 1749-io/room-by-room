"""Declarative Parametric House/Room Compiler and Zero-Install 2D/3D Engine.

Exports `compile_house` and `run_demo` for turning a clean `house_spec` JSON
into a dimensioned 2D architectural SVG plan, a glTF 2.0 3D scene, an offline
interactive 3D HTML viewer, live Shapely/NetworkX route checks, and runnable
FreeCAD and Blender builder scripts.
"""

from __future__ import annotations

from room_by_room.parametric.compiler import compile_house
from room_by_room.parametric.demo import run_demo
from room_by_room.parametric.diff import diff_house_specs, render_diff_svg
from room_by_room.parametric.ifc4 import export_ifc4, validate_ifc_step
from room_by_room.parametric.render_blender import render_cutaway
from room_by_room.parametric.schema import CompiledHouse, parse_house_spec

__all__ = [
    "CompiledHouse",
    "compile_house",
    "diff_house_specs",
    "export_ifc4",
    "parse_house_spec",
    "render_cutaway",
    "render_diff_svg",
    "run_demo",
    "validate_ifc_step",
]
