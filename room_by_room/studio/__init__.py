"""Room by Room local visual House Studio.

Provides snapshot collection, self-contained offline HTML export, and a
localhost-only live HTTP workbench for standard house projects and compiled
parametric studies.
"""

from __future__ import annotations

from room_by_room.studio.render import export_house_studio, render_studio_html
from room_by_room.studio.server import create_server, serve_house_studio
from room_by_room.studio.snapshot import collect_house_snapshot

__all__ = [
    "collect_house_snapshot",
    "create_server",
    "export_house_studio",
    "render_studio_html",
    "serve_house_studio",
]
