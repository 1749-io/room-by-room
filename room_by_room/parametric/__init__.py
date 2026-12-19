"""Declarative Parametric House/Room Compiler and Zero-Install 2D/3D Engine.

Exports `compile_house` and `run_demo` for turning a clean `house_spec` JSON
into a dimensioned 2D architectural SVG plan, a glTF 2.0 3D scene, an offline
interactive 3D HTML viewer, live Shapely/NetworkX route checks, and runnable
FreeCAD and Blender builder scripts.
"""

from __future__ import annotations

from room_by_room.parametric.compiler import compile_house
from room_by_room.parametric.demo import run_demo
from room_by_room.parametric.schema import CompiledHouse, parse_house_spec

__all__ = [
    "CompiledHouse",
    "compile_house",
    "parse_house_spec",
    "run_demo",
]
