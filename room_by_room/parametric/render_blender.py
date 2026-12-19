"""Headless Blender architectural isometric cutaway and dollhouse renderer.

Turns any declarative `house_spec` v1 JSON (or compiled `CompiledHouse`) into a
crisp studio-lit PNG cutaway render via headless `blender --background`.

Key capabilities:
- Uses the repository's 54-asset deterministic Blender furniture library
  (`skills/blender-interiors/scripts/room_assets/`), with graceful fallbacks
  for aliases (`fridge` -> `fridge_freezer`), detailed modular kitchen runs,
  and bevelled architectural blocks for unknown custom items.
- Applies architectural cutaway visibility by lowering the two front
  camera-facing exterior walls to `cutaway_wall_height_mm` (default 450 mm)
  while preserving the full footprint, base plinth, interior rooms, and back
  full-height walls with framed windows and doors.
- Auto-detects the installed Blender render engine (`BLENDER_EEVEE_NEXT` on
  Blender 4.2 to 4.x, `BLENDER_EEVEE` on Blender 5.x, or `CYCLES` CPU fallback)
  with AgX or Filmic colour management and three-point studio lighting.
- Zero third-party Python dependencies (standard library plus `room_by_room.*`).
"""

from __future__ import annotations

import glob
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any

from room_by_room.parametric import geometry as geom
from room_by_room.parametric.schema import CompiledHouse, WallModel, parse_house_spec

VALID_CAMERA_ANGLES: tuple[str, ...] = ("iso_se", "iso_sw", "iso_ne", "iso_nw", "top_down")
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 800
DEFAULT_SAMPLES = 16
DEFAULT_CAMERA_ANGLE = "iso_se"
DEFAULT_CUTAWAY_WALL_HEIGHT_MM = 450
SUMMARY_PREFIX = "CUTAWAY_SUMMARY_JSON:"

CUTAWAY_CAVEAT = (
    "Diagrammatic architectural cutaway visualisation generated deterministically "
    "from the declarative house_spec. Useful for layout, massing, and clearance "
    "communication; not a certified construction drawing, photometric simulation, "
    "or structural specification."
)

# Unit XY vectors pointing from the house centre toward the camera for each preset.
_CAMERA_XY_VECTORS: dict[str, tuple[float, float]] = {
    "iso_se": (math.sqrt(0.5), -math.sqrt(0.5)),
    "iso_sw": (-math.sqrt(0.5), -math.sqrt(0.5)),
    "iso_ne": (math.sqrt(0.5), math.sqrt(0.5)),
    "iso_nw": (-math.sqrt(0.5), math.sqrt(0.5)),
    "top_down": (0.0, 0.0),
}

# Cardinal sides facing the camera for each camera angle preset.
CAMERA_CUTAWAY_SIDES: dict[str, tuple[str, ...]] = {
    "iso_se": ("south", "east"),
    "iso_sw": ("south", "west"),
    "iso_ne": ("north", "east"),
    "iso_nw": ("north", "west"),
    "top_down": (),
}

# Wall-mounted assets that should be hidden when their host wall is cut away below them.
_WALL_MOUNTED_ASSETS: frozenset[str] = frozenset({
    "towel_rail",
    "wall_mirror",
    "framed_artwork",
    "radiator",
    "kitchen_wall_unit",
    "roller_blind",
    "curtain_pair",
})


# Cache whether a given Blender binary advertises the `--gpu-backend` CLI option.
_GPU_BACKEND_SUPPORT_CACHE: dict[str, bool] = {}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _default_room_assets_scripts_dir() -> Path:
    from room_by_room import _pkgdata

    try:
        return _pkgdata.find_room_assets_scripts_dir()
    except FileNotFoundError:
        return _repo_root() / "skills" / "blender-interiors" / "scripts"


def _normalise_camera_angle(camera_angle: str) -> str:
    if not isinstance(camera_angle, str):
        raise ValueError(
            f"camera_angle must be a string. Choose from: {', '.join(VALID_CAMERA_ANGLES)}"
        )
    key = camera_angle.strip().lower()
    if key not in VALID_CAMERA_ANGLES:
        raise ValueError(
            f"Unsupported camera_angle {camera_angle!r}. "
            f"Choose from: {', '.join(VALID_CAMERA_ANGLES)}"
        )
    return key


def _resolve_candidate_blender(raw: str | Path) -> Path | None:
    text = str(raw).strip()
    if not text:
        return None
    candidate = Path(text).expanduser()
    if candidate.is_file():
        return candidate.resolve()
    if candidate.is_dir():
        for exe_name in ("blender.exe", "blender", "Blender"):
            nested = candidate / exe_name
            if nested.is_file():
                return nested.resolve()
    which_hit = shutil.which(text)
    if which_hit:
        return Path(which_hit).resolve()
    return None


def find_blender_executable(explicit_path: str | Path | None = None) -> Path | None:
    """Locate a Blender executable cleanly across Windows, macOS, and Linux.

    Lookup order:
    1. `explicit_path` (if supplied, returns `None` when not found rather than
       silently falling back to another installation).
    2. `BLENDER` environment variable.
    3. `blender` on `PATH` via `shutil.which`.
    4. Standard Windows, macOS, and Linux installation paths (newest version first).
    """
    if explicit_path is not None:
        return _resolve_candidate_blender(explicit_path)

    env_blender = os.environ.get("BLENDER", "").strip()
    if env_blender:
        resolved = _resolve_candidate_blender(env_blender)
        if resolved is not None:
            return resolved

    which_hit = shutil.which("blender")
    if which_hit:
        return Path(which_hit).resolve()

    home = Path.home()
    glob_patterns = (
        r"C:\Program Files\Blender Foundation\Blender*\blender.exe",
        str(home / "AppData" / "Local" / "Programs" / "Blender Foundation" / "Blender*" / "blender.exe"),
        "/Applications/Blender.app/Contents/MacOS/Blender",
        str(home / "Applications" / "Blender.app" / "Contents" / "MacOS" / "Blender"),
        "/usr/bin/blender",
        "/usr/local/bin/blender",
        "/snap/bin/blender",
    )
    for pattern in glob_patterns:
        matches = sorted(glob.glob(pattern))
        for match in reversed(matches):
            path = Path(match)
            if path.is_file():
                return path.resolve()
    return None


def _wall_outward_normal(wall: WallModel, house: CompiledHouse) -> tuple[float, float] | None:
    """Return the outward unit normal of a pure exterior wall, or `None` for shared/interior walls."""
    if wall.kind != "exterior":
        return None
    rad = math.radians(wall.yaw_deg)
    tx, ty = math.cos(rad), math.sin(rad)
    # Local +Y is left of tangent (-ty, tx); local -Y is right of tangent (ty, -tx).
    n_pos = (-ty, tx)
    n_neg = (ty, -tx)
    ox, oy = wall.origin_mm[0], wall.origin_mm[1]
    half_t = wall.thickness_mm * 0.5
    probe_dist = half_t + 75.0

    room_on_pos = False
    room_on_neg = False
    for frac in (0.2, 0.5, 0.8):
        u = wall.length_mm * frac
        cx = ox + u * tx + half_t * n_pos[0]
        cy = oy + u * ty + half_t * n_pos[1]
        p_pos = (cx + n_pos[0] * probe_dist, cy + n_pos[1] * probe_dist)
        p_neg = (cx + n_neg[0] * probe_dist, cy + n_neg[1] * probe_dist)
        for room in house.rooms:
            if not room_on_pos and geom.point_in_polygon(p_pos, room.polygon_mm):
                room_on_pos = True
            if not room_on_neg and geom.point_in_polygon(p_neg, room.polygon_mm):
                room_on_neg = True

    if room_on_pos and room_on_neg:
        # Shared wall between two rooms (e.g. dining and conservatory): keep full height.
        return None
    if room_on_pos:
        return n_neg
    if room_on_neg:
        return n_pos

    # Detached exterior wall fallback: pick the normal pointing away from the house centroid.
    b0, b1, b2, b3 = house.bounds_mm
    hcx, hcy = (b0 + b2) * 0.5, (b1 + b3) * 0.5
    wcx = ox + wall.length_mm * 0.5 * tx + half_t * n_pos[0]
    wcy = oy + wall.length_mm * 0.5 * ty + half_t * n_pos[1]
    vx, vy = wcx - hcx, wcy - hcy
    return n_pos if (vx * n_pos[0] + vy * n_pos[1]) >= 0.0 else n_neg


def select_cutaway_walls(house: CompiledHouse, camera_angle: str = DEFAULT_CAMERA_ANGLE) -> set[str]:
    """Identify exterior walls facing the camera that should be lowered for cutaway visibility.

    For `iso_se`, South and East exterior walls are selected; for `iso_sw`, South and West;
    for `iso_ne`, North and East; for `iso_nw`, North and West. For `top_down`, no walls
    are lowered because orthographic top-down projection has no wall occlusion.
    """
    angle = _normalise_camera_angle(camera_angle)
    cam_vx, cam_vy = _CAMERA_XY_VECTORS[angle]
    if cam_vx == 0.0 and cam_vy == 0.0:
        return set()

    selected: set[str] = set()
    for wall in house.walls:
        outward = _wall_outward_normal(wall, house)
        if outward is None:
            continue
        dot = outward[0] * cam_vx + outward[1] * cam_vy
        if dot > 0.25:
            selected.add(wall.id)
    return selected


def _wall_mounted_bottom_mm(asset: str, size_mm: tuple[float, float, float], elevation_mm: float, options: dict[str, Any]) -> float:
    if asset in {"towel_rail", "wall_mirror", "radiator", "kitchen_wall_unit"}:
        if "base_mm" in options:
            return float(options["base_mm"])
        if elevation_mm > 0:
            return float(elevation_mm)
        defaults = {
            "towel_rail": 700.0,
            "wall_mirror": 1050.0,
            "radiator": 120.0,
            "kitchen_wall_unit": 1400.0,
        }
        return defaults[asset]
    if asset == "framed_artwork":
        centre_z = float(options.get("centre_height_mm", elevation_mm or 1500.0))
        return max(0.0, centre_z - size_mm[2] * 0.5)
    if asset == "roller_blind":
        head_mm = float(options.get("head_mm", elevation_mm or 2060.0))
        drop_mm = float(options.get("drop_mm", 0.0))
        return max(0.0, head_mm - size_mm[2] - drop_mm)
    if asset == "curtain_pair":
        return float(options.get("bottom_mm", 20.0))
    return float(elevation_mm)


def _is_mounted_on_cutaway_wall(
    centre_mm: tuple[float, float],
    size_mm: tuple[float, float, float],
    yaw_deg: float,
    cutaway_walls: list[WallModel],
) -> bool:
    """Return True if a wall-mounted fitting's rear face sits immediately against a cutaway wall."""
    if not cutaway_walls:
        return False
    # Rear face of wall-mounted asset is at local -Y.
    back_pt = geom.local_to_world(centre_mm, yaw_deg, 0.0, -size_mm[1] * 0.5)
    for wall in cutaway_walls:
        rad = math.radians(wall.yaw_deg)
        wtx, wty = math.cos(rad), math.sin(rad)
        wnx, wny = -wty, wtx
        ox, oy = wall.origin_mm[0], wall.origin_mm[1]
        u = (back_pt[0] - ox) * wtx + (back_pt[1] - oy) * wty
        v = (back_pt[0] - ox) * wnx + (back_pt[1] - oy) * wny
        if -120.0 <= u <= wall.length_mm + 120.0 and -120.0 <= v <= wall.thickness_mm + 120.0:
            return True
    return False


def _opening_frame_box(
    jamb_start: tuple[float, float],
    tangent: tuple[float, float],
    inward_normal: tuple[float, float],
    u0: float,
    u1: float,
    v0: float,
    v1: float,
) -> list[list[float]]:
    pts = [
        (
            jamb_start[0] + u * tangent[0] + v * inward_normal[0],
            jamb_start[1] + u * tangent[1] + v * inward_normal[1],
        )
        for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
    ]
    return [[round(x, 2), round(y, 2)] for x, y in geom.ensure_ccw(pts)]


def _build_cutaway_payload(
    house: CompiledHouse,
    *,
    width: int,
    height: int,
    samples: int,
    camera_angle: str,
    cutaway_wall_height_mm: float,
    output_png: Path,
    output_blend: Path | None,
) -> dict[str, Any]:
    cutaway_ids = select_cutaway_walls(house, camera_angle)
    wall_by_id = {w.id: w for w in house.walls}
    cutaway_wall_models = [w for w in house.walls if w.id in cutaway_ids]

    plinth_blocks: list[dict[str, Any]] = []
    floor_blocks: list[dict[str, Any]] = []
    wall_blocks: list[dict[str, Any]] = []
    frame_blocks: list[dict[str, Any]] = []
    sill_blocks: list[dict[str, Any]] = []
    glazing_blocks: list[dict[str, Any]] = []
    door_blocks: list[dict[str, Any]] = []
    hardware_blocks: list[dict[str, Any]] = []

    # 1. Room finished floor slabs (-24 mm .. 0 mm) and solid architectural base plinth (-120 mm .. -24 mm)
    for room in house.rooms:
        poly = [[round(x, 2), round(y, 2)] for x, y in room.polygon_mm]
        floor_blocks.append({
            "name": f"Floor_{room.id}",
            "poly_mm": poly,
            "z0_mm": -24.0,
            "z1_mm": 0.0,
            "finish": room.floor_finish,
        })
        plinth_blocks.append({
            "name": f"Plinth_Room_{room.id}",
            "poly_mm": poly,
            "z0_mm": -120.0,
            "z1_mm": -24.0,
        })

    # 2. Walls (full height on back walls, lowered to cutaway_wall_height_mm on front camera-facing walls)
    for wall in house.walls:
        is_cut = wall.id in cutaway_ids
        eff_top = min(wall.height_mm, cutaway_wall_height_mm) if is_cut else wall.height_mm
        ox, oy = wall.origin_mm[0], wall.origin_mm[1]

        # Solid architectural base plinth directly beneath exterior walls so the model sits cleanly.
        if wall.kind == "exterior":
            plinth_blocks.append({
                "name": f"Plinth_{wall.id}",
                "poly_mm": [[round(x, 2), round(y, 2)] for x, y in wall.polygon_mm],
                "z0_mm": -120.0,
                "z1_mm": 0.0,
            })

        if eff_top <= 1.0:
            continue

        for idx, (u0, u1, z0, z1) in enumerate(wall.solid_segments_mm):
            if z0 >= eff_top - 0.5:
                continue
            cz1 = min(z1, eff_top)
            if cz1 - z0 <= 1.0:
                continue
            poly = geom.wall_subbox_polygon((ox, oy), wall.yaw_deg, u0, u1, 0.0, wall.thickness_mm)
            is_top_cut = abs(cz1 - eff_top) < 1.0
            wall_blocks.append({
                "name": f"{wall.id}_seg_{idx}",
                "poly_mm": [[round(x, 2), round(y, 2)] for x, y in poly],
                "z0_mm": round(z0, 2),
                "z1_mm": round(cz1, 2),
                "kind": wall.kind,
                "is_cutaway": is_cut,
                "has_top_cap": is_top_cut,
            })

    # 3. Openings: crisp frames, sills, mullions, glazing, thresholds, and door leaves
    for op in house.openings:
        host = wall_by_id.get(op.wall_id)
        is_cut = op.wall_id in cutaway_ids
        wall_top = (
            min(host.height_mm, cutaway_wall_height_mm)
            if (host is not None and is_cut)
            else (host.height_mm if host is not None else house.ceiling_mm)
        )
        wt = op.wall_thickness_mm

        # Doorway/archway threshold strip across the wall thickness at floor level.
        if op.kind in {"door", "archway"} and op.sill_mm <= 1.0 and op.throat_polygon_mm:
            floor_blocks.append({
                "name": f"Threshold_{op.id}",
                "poly_mm": [[round(x, 2), round(y, 2)] for x, y in op.throat_polygon_mm],
                "z0_mm": -24.0,
                "z1_mm": -1.0,
                "finish": "oak",
            })

        if op.kind == "window":
            wz0 = op.sill_mm
            wz1 = min(op.sill_mm + op.height_mm, wall_top)
            if wz1 - wz0 < 35.0:
                continue
            has_head = (op.sill_mm + op.height_mm) <= wall_top + 1.0
            frame_w = min(46.0, op.width_mm * 0.12)
            sill_h = min(24.0, (wz1 - wz0) * 0.22)
            fv0, fv1 = -wt * 0.68, -wt * 0.32
            gv0, gv1 = -wt * 0.53, -wt * 0.47

            # Interior warm pine/oak window board sitting cleanly on top of the sill wall.
            sill_blocks.append({
                "name": f"WinSill_{op.id}",
                "poly_mm": _opening_frame_box(
                    op.jamb_start_mm, op.tangent, op.inward_normal, 0.0, op.width_mm, -wt * 0.65, 22.0
                ),
                "z0_mm": round(wz0, 2),
                "z1_mm": round(wz0 + sill_h, 2),
            })

            inner_z0 = wz0 + sill_h
            inner_z1 = wz1 - frame_w if has_head else wz1
            if inner_z1 > inner_z0 + 10.0:
                # Left and right jamb frames
                frame_blocks.append({
                    "name": f"WinJambL_{op.id}",
                    "poly_mm": _opening_frame_box(
                        op.jamb_start_mm, op.tangent, op.inward_normal, 0.0, frame_w, fv0, fv1
                    ),
                    "z0_mm": round(inner_z0, 2),
                    "z1_mm": round(wz1, 2),
                })
                frame_blocks.append({
                    "name": f"WinJambR_{op.id}",
                    "poly_mm": _opening_frame_box(
                        op.jamb_start_mm, op.tangent, op.inward_normal, op.width_mm - frame_w, op.width_mm, fv0, fv1
                    ),
                    "z0_mm": round(inner_z0, 2),
                    "z1_mm": round(wz1, 2),
                })
                # Bottom sash rail
                bot_z1 = min(inner_z0 + frame_w * 0.75, inner_z1)
                frame_blocks.append({
                    "name": f"WinRailB_{op.id}",
                    "poly_mm": _opening_frame_box(
                        op.jamb_start_mm, op.tangent, op.inward_normal, frame_w, op.width_mm - frame_w, fv0, fv1
                    ),
                    "z0_mm": round(inner_z0, 2),
                    "z1_mm": round(bot_z1, 2),
                })
                if has_head:
                    frame_blocks.append({
                        "name": f"WinHead_{op.id}",
                        "poly_mm": _opening_frame_box(
                            op.jamb_start_mm, op.tangent, op.inward_normal, frame_w, op.width_mm - frame_w, fv0, fv1
                        ),
                        "z0_mm": round(inner_z1, 2),
                        "z1_mm": round(wz1, 2),
                    })
                # Vertical mullions for wide windows
                mullions = 2 if op.width_mm >= 2200.0 else (1 if op.width_mm >= 1100.0 else 0)
                if mullions and inner_z1 > bot_z1 + 20.0:
                    m_half = 18.0
                    for m_idx in range(1, mullions + 1):
                        mu = op.width_mm * (m_idx / (mullions + 1))
                        frame_blocks.append({
                            "name": f"WinMullion_{op.id}_{m_idx}",
                            "poly_mm": _opening_frame_box(
                                op.jamb_start_mm,
                                op.tangent,
                                op.inward_normal,
                                mu - m_half,
                                mu + m_half,
                                fv0 + 6.0,
                                fv1 - 6.0,
                            ),
                            "z0_mm": round(bot_z1, 2),
                            "z1_mm": round(inner_z1, 2),
                        })
                # Glass pane
                if inner_z1 > bot_z1 + 10.0:
                    glazing_blocks.append({
                        "name": f"WinGlass_{op.id}",
                        "poly_mm": _opening_frame_box(
                            op.jamb_start_mm, op.tangent, op.inward_normal, frame_w, op.width_mm - frame_w, gv0, gv1
                        ),
                        "z0_mm": round(bot_z1, 2),
                        "z1_mm": round(inner_z1, 2),
                    })

        elif op.kind == "door":
            dz0 = op.sill_mm
            dz1 = min(op.sill_mm + op.height_mm, wall_top)
            if dz1 - dz0 < 35.0:
                continue
            has_head = (op.sill_mm + op.height_mm) <= wall_top + 1.0
            casing_w = 55.0
            casing_d = 14.0

            # Architrave casing proud of both wall faces (zero collision with door leaves).
            for face_tag, v0, v1 in (("In", 0.0, casing_d), ("Out", -wt - casing_d, -wt)):
                frame_blocks.append({
                    "name": f"DoorCasingL_{op.id}_{face_tag}",
                    "poly_mm": _opening_frame_box(
                        op.jamb_start_mm, op.tangent, op.inward_normal, -casing_w, 0.0, v0, v1
                    ),
                    "z0_mm": round(dz0, 2),
                    "z1_mm": round(dz1, 2),
                })
                frame_blocks.append({
                    "name": f"DoorCasingR_{op.id}_{face_tag}",
                    "poly_mm": _opening_frame_box(
                        op.jamb_start_mm, op.tangent, op.inward_normal, op.width_mm, op.width_mm + casing_w, v0, v1
                    ),
                    "z0_mm": round(dz0, 2),
                    "z1_mm": round(dz1, 2),
                })
                if has_head:
                    frame_blocks.append({
                        "name": f"DoorCasingTop_{op.id}_{face_tag}",
                        "poly_mm": _opening_frame_box(
                            op.jamb_start_mm,
                            op.tangent,
                            op.inward_normal,
                            -casing_w,
                            op.width_mm + casing_w,
                            v0,
                            v1,
                        ),
                        "z0_mm": round(dz1, 2),
                        "z1_mm": round(min(dz1 + casing_w, wall_top), 2),
                    })

            if op.door_type == "sliding":
                # Glazed sliding panels framed cleanly on their track.
                for idx, poly in enumerate(op.fixed_panel_polygons_mm):
                    glazing_blocks.append({
                        "name": f"Door_{op.id}_fixed_{idx}",
                        "poly_mm": [[round(x, 2), round(y, 2)] for x, y in poly],
                        "z0_mm": round(dz0 + 4.0, 2),
                        "z1_mm": round(dz1, 2),
                    })
                for idx, poly in enumerate(op.leaf_polygons_mm):
                    glazing_blocks.append({
                        "name": f"Door_{op.id}_slide_{idx}",
                        "poly_mm": [[round(x, 2), round(y, 2)] for x, y in poly],
                        "z0_mm": round(dz0 + 4.0, 2),
                        "z1_mm": round(dz1, 2),
                    })
            else:
                for idx, leaf_poly in enumerate(op.leaf_polygons_mm):
                    door_blocks.append({
                        "name": f"Door_{op.id}_leaf_{idx}",
                        "poly_mm": [[round(x, 2), round(y, 2)] for x, y in leaf_poly],
                        "z0_mm": round(dz0 + 4.0, 2),
                        "z1_mm": round(dz1, 2),
                    })
                    # Add subtle brass handle block on full-height door leaves.
                    if dz1 - dz0 >= 1200.0 and len(leaf_poly) == 4:
                        # Find the latch end (furthest pair of corners from the wall face).
                        xs = [pt[0] for pt in leaf_poly]
                        ys = [pt[1] for pt in leaf_poly]
                        cx_leaf = sum(xs) / 4.0
                        cy_leaf = sum(ys) / 4.0
                        # Place a neat compact brass lever cube at 1,000 mm height near the leaf centre-latch.
                        # Pick the longest edge direction of the leaf rectangle.
                        e01 = math.hypot(leaf_poly[1][0] - leaf_poly[0][0], leaf_poly[1][1] - leaf_poly[0][1])
                        e12 = math.hypot(leaf_poly[2][0] - leaf_poly[1][0], leaf_poly[2][1] - leaf_poly[1][1])
                        if e01 >= e12:
                            lx, ly = (leaf_poly[1][0] - leaf_poly[0][0]) / e01, (leaf_poly[1][1] - leaf_poly[0][1]) / e01
                            l_len, t_len = e01, e12
                        else:
                            lx, ly = (leaf_poly[2][0] - leaf_poly[1][0]) / e12, (leaf_poly[2][1] - leaf_poly[1][1]) / e12
                            l_len, t_len = e12, e01
                        nx, ny = -ly, lx
                        # Offset 32% along the leaf towards one end for visual handle placement.
                        hx = cx_leaf + lx * (l_len * 0.34)
                        hy = cy_leaf + ly * (l_len * 0.34)
                        h_poly = _opening_frame_box(
                            (hx, hy), (lx, ly), (nx, ny), -55.0, 55.0, -(t_len * 0.5 + 32.0), t_len * 0.5 + 32.0
                        )
                        hardware_blocks.append({
                            "name": f"DoorHandle_{op.id}_{idx}",
                            "poly_mm": h_poly,
                            "z0_mm": round(dz0 + 990.0, 2),
                            "z1_mm": round(dz0 + 1018.0, 2),
                        })

    # 4. Furniture items (omitting wall-mounted fittings that would float above a cutaway wall)
    furniture_items: list[dict[str, Any]] = []
    hidden_fittings: list[str] = []
    for item in house.furniture:
        if item.asset in _WALL_MOUNTED_ASSETS and cutaway_wall_models:
            bottom_mm = _wall_mounted_bottom_mm(item.asset, item.size_mm, item.elevation_mm, item.options)
            if bottom_mm > cutaway_wall_height_mm + 20.0 and _is_mounted_on_cutaway_wall(
                item.centre_mm, item.size_mm, item.yaw_deg, cutaway_wall_models
            ):
                hidden_fittings.append(item.id)
                continue
        furniture_items.append({
            "id": item.id,
            "sku": item.sku,
            "name": item.name,
            "asset": item.asset,
            "room_id": item.room_id,
            "centre_mm": [round(item.centre_mm[0], 2), round(item.centre_mm[1], 2)],
            "size_mm": [round(v, 2) for v in item.size_mm],
            "elevation_mm": round(item.elevation_mm, 2),
            "yaw_deg": round(item.yaw_deg, 2),
            "finishes": dict(item.finishes),
            "options": dict(item.options),
        })

    return {
        "house_name": house.house_name,
        "option_name": house.option_name,
        "revision": house.revision,
        "bounds_mm": [round(v, 2) for v in house.bounds_mm],
        "ceiling_mm": round(house.ceiling_mm, 2),
        "width": int(width),
        "height": int(height),
        "samples": int(samples),
        "camera_angle": camera_angle,
        "cutaway_wall_height_mm": round(float(cutaway_wall_height_mm), 2),
        "cutaway_walls": sorted(cutaway_ids),
        "hidden_cutaway_fittings": hidden_fittings,
        "output_png": str(output_png.resolve()),
        "output_blend": str(output_blend.resolve()) if output_blend is not None else None,
        "plinth_blocks": plinth_blocks,
        "floor_blocks": floor_blocks,
        "wall_blocks": wall_blocks,
        "frame_blocks": frame_blocks,
        "sill_blocks": sill_blocks,
        "glazing_blocks": glazing_blocks,
        "door_blocks": door_blocks,
        "hardware_blocks": hardware_blocks,
        "furniture": furniture_items,
    }


def generate_cutaway_script(
    spec: dict[str, Any] | CompiledHouse,
    output_png: str | Path,
    *,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    samples: int = DEFAULT_SAMPLES,
    camera_angle: str = DEFAULT_CAMERA_ANGLE,
    cutaway_wall_height_mm: int = DEFAULT_CUTAWAY_WALL_HEIGHT_MM,
    output_blend: str | Path | None = None,
) -> str:
    """Generate a self-contained deterministic Blender cutaway rendering script.

    Runnable inside Blender 4.2 through 5.3+ via:
        `blender --background --factory-startup --python cutaway.py`
    """
    angle = _normalise_camera_angle(camera_angle)
    if isinstance(width, bool) or not isinstance(width, int) or width < 64:
        raise ValueError(f"width must be an integer >= 64 (got {width!r})")
    if isinstance(height, bool) or not isinstance(height, int) or height < 64:
        raise ValueError(f"height must be an integer >= 64 (got {height!r})")
    if isinstance(samples, bool) or not isinstance(samples, int) or samples < 1:
        raise ValueError(f"samples must be an integer >= 1 (got {samples!r})")
    if isinstance(cutaway_wall_height_mm, bool) or not isinstance(cutaway_wall_height_mm, (int, float)):
        raise ValueError("cutaway_wall_height_mm must be a non-negative number")
    if not math.isfinite(cutaway_wall_height_mm) or cutaway_wall_height_mm < 0:
        raise ValueError(f"cutaway_wall_height_mm must be >= 0 (got {cutaway_wall_height_mm!r})")

    house = spec if isinstance(spec, CompiledHouse) else parse_house_spec(spec)
    out_png = Path(output_png)
    out_blend = Path(output_blend) if output_blend is not None else None

    payload = _build_cutaway_payload(
        house,
        width=width,
        height=height,
        samples=samples,
        camera_angle=angle,
        cutaway_wall_height_mm=float(cutaway_wall_height_mm),
        output_png=out_png,
        output_blend=out_blend,
    )

    payload_literal = repr(json.dumps(payload, separators=(",", ":")))
    scripts_dir_literal = repr(str(_default_room_assets_scripts_dir()))
    summary_prefix_literal = repr(SUMMARY_PREFIX)

    return _CUTAWAY_SCRIPT_TEMPLATE.format(
        house_name=house.house_name.replace('"""', "'''"),
        option_name=house.option_name.replace('"""', "'''"),
        payload_literal=payload_literal,
        scripts_dir_literal=scripts_dir_literal,
        summary_prefix_literal=summary_prefix_literal,
    )


def _supports_gpu_backend_flag(blender_path: Path) -> bool:
    key = str(blender_path)
    if key in _GPU_BACKEND_SUPPORT_CACHE:
        return _GPU_BACKEND_SUPPORT_CACHE[key]
    supported = False
    try:
        probe = subprocess.run(
            [key, "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        supported = "--gpu-backend" in (probe.stdout + probe.stderr)
    except (OSError, subprocess.SubprocessError):
        supported = False
    _GPU_BACKEND_SUPPORT_CACHE[key] = supported
    return supported


def _blender_gpu_backend_args(blender_path: Path) -> list[str]:
    override = os.environ.get("RBR_BLENDER_GPU_BACKEND", "").strip().lower()
    if override == "auto":
        return []
    if not _supports_gpu_backend_flag(blender_path):
        return []
    backend = override if override in {"opengl", "vulkan"} else "opengl"
    return ["--gpu-backend", backend]


def _extract_blender_version(stdout: str, summary: dict[str, Any] | None) -> str:
    if summary and isinstance(summary.get("blender_version"), str) and summary["blender_version"]:
        return summary["blender_version"]
    match = re.search(r"Blender\s+(\d+\.\d+(?:\.\d+)?)", stdout)
    if match:
        return match.group(1)
    return "unknown"


def _parse_summary_line(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.splitlines()):
        stripped = line.strip()
        if stripped.startswith(SUMMARY_PREFIX):
            raw_json = stripped[len(SUMMARY_PREFIX):].strip()
            return json.loads(raw_json)
    return None


def render_cutaway(
    spec: dict[str, Any] | str | Path,
    output_png: str | Path,
    *,
    blender_exe: str | Path | None = None,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    samples: int = DEFAULT_SAMPLES,
    camera_angle: str = DEFAULT_CAMERA_ANGLE,
    cutaway_wall_height_mm: int = DEFAULT_CUTAWAY_WALL_HEIGHT_MM,
    output_blend: str | Path | None = None,
    timeout_s: int = 180,
) -> dict[str, Any]:
    """Render an architectural isometric cutaway PNG of `spec` using headless Blender.

    Parameters
    ----------
    spec:
        Declarative `house_spec` dictionary or path to a JSON file.
    output_png:
        Destination path for the rendered PNG image.
    blender_exe:
        Optional explicit path to the Blender executable.
    width, height:
        Output image resolution in pixels (default 1280x800).
    samples:
        Render sample count (default 16).
    camera_angle:
        One of `iso_se`, `iso_sw`, `iso_ne`, `iso_nw`, or `top_down`.
    cutaway_wall_height_mm:
        Height in millimetres for camera-facing cutaway exterior walls (default 450).
    output_blend:
        Optional path to also save the generated `.blend` scene file.
    timeout_s:
        Subprocess timeout in seconds (default 180).

    Returns
    -------
    dict
        Structured render metadata including `output_png`, `blender_version`,
        `render_engine`, `width`, `height`, `object_count`, `camera_angle`,
        and `caveat`.
    """
    if isinstance(spec, (str, Path)):
        spec_path = Path(spec)
        if not spec_path.is_file():
            raise FileNotFoundError(f"house_spec file not found: {spec_path}")
        spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
    elif isinstance(spec, dict):
        spec_data = spec
    else:
        raise TypeError("spec must be a house_spec dictionary or path to a JSON file")

    blender_path = find_blender_executable(blender_exe)
    if blender_path is None:
        hint = (
            f"Explicit Blender executable not found: {blender_exe}"
            if blender_exe is not None
            else (
                "Blender executable not found. Install Blender 4.2 or newer from "
                "https://www.blender.org/download/ or set the BLENDER environment "
                "variable to the Blender executable path."
            )
        )
        raise FileNotFoundError(hint)

    out_png = Path(output_png).resolve()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    out_blend = Path(output_blend).resolve() if output_blend is not None else None
    if out_blend is not None:
        out_blend.parent.mkdir(parents=True, exist_ok=True)

    angle = _normalise_camera_angle(camera_angle)
    script_text = generate_cutaway_script(
        spec_data,
        out_png,
        width=width,
        height=height,
        samples=samples,
        camera_angle=angle,
        cutaway_wall_height_mm=cutaway_wall_height_mm,
        output_blend=out_blend,
    )

    env = os.environ.copy()
    env.setdefault("ROOM_BY_ROOM_ROOT", str(_repo_root()))

    with tempfile.TemporaryDirectory(prefix="rbr_cutaway_") as tmp_dir:
        script_path = Path(tmp_dir) / "render_cutaway_scene.py"
        script_path.write_text(script_text, encoding="utf-8", newline="\n")
        cmd = [
            str(blender_path),
            "--background",
            "--factory-startup",
            *_blender_gpu_backend_args(blender_path),
            "--python-exit-code",
            "1",
            "--python",
            str(script_path),
        ]
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            env=env,
        )

    if completed.returncode != 0:
        tail_out = completed.stdout[-2500:]
        tail_err = completed.stderr[-2500:]
        raise RuntimeError(
            f"Blender exited with status {completed.returncode} while rendering {out_png}.\n"
            f"STDOUT:\n{tail_out}\nSTDERR:\n{tail_err}"
        )

    if not out_png.is_file() or out_png.stat().st_size == 0:
        tail_out = completed.stdout[-2000:]
        tail_err = completed.stderr[-2000:]
        raise RuntimeError(
            f"Blender finished without writing a non-empty PNG at {out_png}.\n"
            f"STDOUT:\n{tail_out}\nSTDERR:\n{tail_err}"
        )

    summary = _parse_summary_line(completed.stdout) or {}
    blender_version = _extract_blender_version(completed.stdout, summary)

    return {
        "house_name": summary.get("house_name", spec_data.get("house_name", "")),
        "output_png": str(out_png),
        "output_blend": str(out_blend) if out_blend is not None else None,
        "file_size_bytes": out_png.stat().st_size,
        "blender_executable": str(blender_path),
        "blender_version": blender_version,
        "render_engine": summary.get("render_engine", "unknown"),
        "width": int(summary.get("width", width)),
        "height": int(summary.get("height", height)),
        "samples": int(summary.get("samples", samples)),
        "object_count": int(summary.get("object_count", 0)),
        "furniture_count": int(summary.get("furniture_count", 0)),
        "camera_angle": summary.get("camera_angle", angle),
        "cutaway_wall_height_mm": int(round(float(summary.get("cutaway_wall_height_mm", cutaway_wall_height_mm)))),
        "cutaway_walls": list(summary.get("cutaway_walls", [])),
        "bounds_m": list(summary.get("bounds_m", [])),
        "caveat": CUTAWAY_CAVEAT,
    }


_CUTAWAY_SCRIPT_TEMPLATE = '''"""Auto-generated Blender architectural cutaway renderer for {house_name} ({option_name}).

Runs headless inside Blender 4.2 through 5.3+:
    blender --background --factory-startup --python cutaway.py
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import sys

import bpy
from mathutils import Vector

CUTAWAY_DATA = json.loads({payload_literal})
FALLBACK_SCRIPTS_DIR = {scripts_dir_literal}
SUMMARY_PREFIX = {summary_prefix_literal}

ASSET_ALIASES = {{
    "fridge": "fridge_freezer",
    "refrigerator": "fridge_freezer",
    "wc": "toilet",
    "bath": "bathtub",
    "shower": "walk_in_shower",
    "armchair": "block_armchair",
    "chair": "dining_chair",
    "table": "dining_table",
}}

SWAPPABLE_PLAN_ASSETS = {{
    "dining_table",
    "coffee_table",
    "rug",
    "bench",
    "patio_table",
    "ottoman",
}}

CAMERA_AZIMUTH_DEG = {{
    "iso_se": -45.0,
    "iso_sw": -135.0,
    "iso_ne": 45.0,
    "iso_nw": 135.0,
}}


def _find_room_assets_parent() -> Path:
    candidates = []
    if os.environ.get("ROOM_BY_ROOM_ROOT"):
        candidates.append(Path(os.environ["ROOM_BY_ROOM_ROOT"]) / "skills" / "blender-interiors" / "scripts")
    if FALLBACK_SCRIPTS_DIR:
        candidates.append(Path(FALLBACK_SCRIPTS_DIR))
    here = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
    for parent in [here, *here.parents]:
        candidates.append(parent / "skills" / "blender-interiors" / "scripts")
    for path in candidates:
        if (path / "room_assets" / "__init__.py").is_file():
            return path
    raise FileNotFoundError(
        "Could not locate skills/blender-interiors/scripts/room_assets. "
        "Set ROOM_BY_ROOM_ROOT to the repository checkout path."
    )


_ASSETS_SCRIPTS = _find_room_assets_parent()
if str(_ASSETS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_ASSETS_SCRIPTS))

import room_assets  # noqa: E402
from room_assets import parts as ra_parts  # noqa: E402


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0


def _ensure_node_tree(datablock):
    if getattr(datablock, "node_tree", None) is None:
        datablock.use_nodes = True
    return datablock.node_tree


def _make_material(
    name: str,
    hex_colour: str,
    *,
    roughness: float = 0.72,
    metallic: float = 0.0,
    alpha: float = 1.0,
):
    found = bpy.data.materials.get(name)
    if found is not None:
        return found
    mat = bpy.data.materials.new(name)
    nt = _ensure_node_tree(mat)
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    rgb = ra_parts.linear(hex_colour)
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if alpha < 0.99:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
        elif hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
    mat.diffuse_color = (*rgb, alpha)
    return mat


def _make_procedural_floor_material(name: str, finish: str):
    found = bpy.data.materials.get(name)
    if found is not None:
        return found

    presets = {{
        "oak": ("#DBBF94", "#CFAF80", "#AA8B5F", 0.44, 0.19, 1.40, 0.005, 0.022, 0.5),
        "tile": ("#E3DACE", "#DAD0C3", "#B9AFA0", 0.34, 0.60, 0.60, 0.006, 0.02, 0.0),
        "terracotta": ("#CC9370", "#BE8461", "#96654A", 0.52, 0.36, 0.36, 0.009, 0.028, 0.5),
        "stone": ("#CFC9BE", "#C3BCB0", "#A69F93", 0.56, 0.55, 0.55, 0.007, 0.025, 0.5),
        "carpet": ("#DAD2C3", "#D4CBBB", "#CEC5B5", 0.94, 0.40, 0.40, 0.0, 0.0, 0.0),
        "slate": ("#7E8784", "#727B78", "#5B6360", 0.48, 0.50, 0.50, 0.008, 0.025, 0.5),
    }}
    c1_hex, c2_hex, mortar_hex, rough, brick_w, brick_h, mortar_sz, bump_str, offset = presets.get(
        finish, presets["oak"]
    )

    mat = bpy.data.materials.new(name)
    nt = _ensure_node_tree(mat)
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = rough
    c1 = ra_parts.linear(c1_hex)
    c2 = ra_parts.linear(c2_hex)
    cm = ra_parts.linear(mortar_hex)

    if mortar_sz <= 0.0:
        bsdf.inputs["Base Color"].default_value = (*c1, 1.0)
        mat.diffuse_color = (*c1, 1.0)
        return mat

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.offset = offset
    brick.offset_frequency = 2
    brick.squash = 1.0
    brick.inputs["Color1"].default_value = (*c1, 1.0)
    brick.inputs["Color2"].default_value = (*c2, 1.0)
    brick.inputs["Mortar"].default_value = (*cm, 1.0)
    brick.inputs["Scale"].default_value = 1.0
    brick.inputs["Mortar Size"].default_value = mortar_sz
    brick.inputs["Mortar Smooth"].default_value = 0.25
    brick.inputs["Bias"].default_value = 0.0
    brick.inputs["Brick Width"].default_value = brick_w
    brick.inputs["Row Height"].default_value = brick_h
    nt.links.new(tex_coord.outputs["Object"], brick.inputs["Vector"])
    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])

    if bump_str > 0.0:
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = bump_str
        bump.inputs["Distance"].default_value = 0.003
        nt.links.new(brick.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    mat.diffuse_color = (*c1, 1.0)
    return mat


def _add_extruded_poly(
    name: str,
    poly_mm: list,
    z0_mm: float,
    z1_mm: float,
    mat,
    collection_name: str,
    *,
    top_mat=None,
    bevel_m: float = 0.0,
):
    outline = [(x / 1000.0, y / 1000.0) for x, y in poly_mm]
    n = len(outline)
    z0, z1 = z0_mm / 1000.0, z1_mm / 1000.0
    verts = [(x, y, z0) for x, y in outline] + [(x, y, z1) for x, y in outline]
    faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(mat)
    if top_mat is not None:
        mesh.materials.append(top_mat)
        if len(mesh.polygons) > 1:
            mesh.polygons[1].material_index = 1
    obj = bpy.data.objects.new(name, mesh)
    ra_parts.collection(collection_name).objects.link(obj)
    if bevel_m > 0.0:
        mod = obj.modifiers.new("CrispEdge", "BEVEL")
        mod.width = bevel_m
        mod.segments = 2
        mod.limit_method = "ANGLE"
        mod.angle_limit = math.radians(50.0)
    return obj


def _custom_kitchen_run(root, size, finishes, **_options):
    """Modular fitted kitchen counter run with doors, brass handles, sink recess, and hob."""
    w, d, h = size
    hw, hd = w / 2.0, d / 2.0
    plinth_h = min(0.14, h * 0.17)
    top_t = min(0.038, h * 0.06)
    detail_h = 0.004
    overhang = min(0.024, d * 0.06)
    door_t = 0.020
    handle_d = 0.018
    carcass_y1 = hd - overhang - door_t

    cab = finishes.get("carcass", finishes.get("cabinet", "painted_sage"))
    plinth_f = finishes.get("plinth", cab)
    top_f = finishes.get("worktop", "marble")
    handle_f = finishes.get("handles", "brass")

    ra_parts.box(root, "plinth", -hw, -hd, 0.0, hw, carcass_y1 - 0.045, plinth_h, plinth_f)
    ra_parts.box(root, "carcass", -hw, -hd, plinth_h, hw, carcass_y1, h - top_t, cab)

    # Modular cabinet doors along the +Y front face
    count = max(2, min(8, int(round(w / 0.58))))
    gap = 0.004
    door_w = (w - (count + 1) * gap) / count
    dz0 = plinth_h + 0.004
    dz1 = h - top_t - 0.004
    hz0 = dz1 - 0.056
    hz1 = dz1 - 0.042
    for idx in range(count):
        x0 = -hw + gap + idx * (door_w + gap)
        x1 = x0 + door_w
        ra_parts.box(
            root,
            f"door {{idx + 1}}",
            x0,
            carcass_y1,
            dz0,
            x1,
            hd - overhang,
            dz1,
            cab,
            bevel=ra_parts.safe_bevel(0.003, door_w, door_t, dz1 - dz0),
        )
        mid_x = (x0 + x1) * 0.5
        hw_pull = min(0.075, door_w * 0.28)
        ra_parts.box(
            root,
            f"handle {{idx + 1}}",
            mid_x - hw_pull,
            hd - overhang,
            hz0,
            mid_x + hw_pull,
            hd - overhang + handle_d,
            hz1,
            handle_f,
        )

    # Worktop slab leaving 4 mm for flush architectural surface details so height stays exact
    ra_parts.box(
        root,
        "worktop",
        -hw,
        -hd,
        h - top_t,
        hw,
        hd,
        h - detail_h,
        top_f,
        bevel=ra_parts.safe_bevel(0.003, w, d, top_t - detail_h),
    )
    # Rear upstand strip reaching exact top z = h across full width
    ra_parts.box(root, "upstand", -hw, -hd, h - detail_h, hw, -hd + 0.016, h, top_f)

    if w >= 1.6 and d >= 0.45:
        # Flush stainless sink detail on the left third
        sink_cx = -w * 0.24
        sink_w = min(0.68, w * 0.24)
        sink_d = min(0.42, d * 0.68)
        ra_parts.box(
            root,
            "sink rim",
            sink_cx - sink_w / 2.0,
            -sink_d / 2.0,
            h - detail_h,
            sink_cx + sink_w / 2.0,
            sink_d / 2.0,
            h,
            "stainless",
        )
        # Flush charcoal induction hob on the right third
        hob_cx = w * 0.24
        hob_w = min(0.64, w * 0.22)
        hob_d = min(0.48, d * 0.76)
        ra_parts.box(
            root,
            "hob plate",
            hob_cx - hob_w / 2.0,
            -hob_d / 2.0,
            h - detail_h,
            hob_cx + hob_w / 2.0,
            hob_d / 2.0,
            h,
            "charcoal",
        )


def _custom_block(root, size, finishes, **_options):
    w, d, h = size
    hw, hd = w / 2.0, d / 2.0
    finish = finishes.get("primary", "oak")
    ra_parts.box(
        root,
        "body",
        -hw,
        -hd,
        0.0,
        hw,
        hd,
        h,
        finish,
        bevel=ra_parts.safe_bevel(0.008, w, d, h),
    )


def _fits_catalogue(kind: str, size_mm: list[float]) -> bool:
    entry = room_assets.ASSETS.get(kind)
    if entry is None:
        return False
    return all(lo <= val <= hi for val, lo, hi in zip(size_mm, entry["size"]["min"], entry["size"]["max"]))


def _resolve_asset_kind(raw_kind: str, size_mm: list[float]) -> str:
    if raw_kind in room_assets.ASSETS:
        return raw_kind
    if raw_kind == "sofa":
        return "sofa_two_seat" if size_mm[0] < 1700.0 else "sofa_three_seat"
    if raw_kind == "bed":
        return "single_bed" if size_mm[0] < 1350.0 else "double_bed"
    return ASSET_ALIASES.get(raw_kind, raw_kind)


def _place_furniture_item(item: dict) -> dict:
    raw_kind = str(item["asset"]).strip().lower()
    size_mm = [float(v) for v in item["size_mm"]]
    yaw_deg = float(item["yaw_deg"])
    kind = _resolve_asset_kind(raw_kind, size_mm)
    collection = f"Furniture | {{item['room_id']}}"
    tags = {{
        "furnishing_room": item["room_id"],
        "shopping_ref": item["sku"],
        "parametric_id": item["id"],
    }}
    obj_name = f"{{item['sku']}} {{item['name']}}"
    if obj_name in bpy.data.objects:
        obj_name = f"{{obj_name}} ({{item['id']}})"

    use_catalogue = False
    if kind in room_assets.ASSETS:
        if _fits_catalogue(kind, size_mm):
            use_catalogue = True
        elif kind in SWAPPABLE_PLAN_ASSETS and _fits_catalogue(kind, [size_mm[1], size_mm[0], size_mm[2]]):
            size_mm = [size_mm[1], size_mm[0], size_mm[2]]
            yaw_deg += 90.0
            use_catalogue = True

    root = None
    floor_m = 0.0
    if use_catalogue:
        entry = room_assets.ASSETS[kind]
        valid_finishes = {{
            k: v for k, v in item.get("finishes", {{}}).items()
            if k in entry["finishes"] and v in ra_parts.PALETTE
        }}
        valid_options = {{
            k: v for k, v in item.get("options", {{}}).items()
            if k in entry["options"]
        }}
        elev_mm = float(item.get("elevation_mm", 0.0))
        if kind == "pendant":
            ceil_mm = float(CUTAWAY_DATA.get("ceiling_mm", 2450.0))
            valid_options.setdefault("ceiling_mm", ceil_mm)
            default_under = min(elev_mm or 1780.0, ceil_mm - size_mm[2] - 80.0)
            valid_options.setdefault("underside_mm", max(1000.0, default_under))
        elif kind == "roller_blind":
            valid_options.setdefault("head_mm", max(elev_mm or 2060.0, size_mm[2] + 100.0))
        elif kind in {{"wall_mirror", "towel_rail", "radiator", "kitchen_wall_unit"}} and elev_mm > 0.0:
            valid_options.setdefault("base_mm", elev_mm)
        elif kind == "framed_artwork" and elev_mm > 0.0:
            valid_options.setdefault("centre_height_mm", elev_mm + size_mm[2] * 0.5)

        try:
            root = room_assets.build(
                kind,
                obj_name,
                size_mm=size_mm,
                collection=collection,
                finishes=valid_finishes or None,
                tags=tags,
                **valid_options,
            )
            floor_m = 0.0
        except ValueError:
            root = None

    if root is None:
        if raw_kind in {{"kitchen_run", "kitchen_counter", "kitchen_island"}}:
            builder = _custom_kitchen_run
            raw_fin = item.get("finishes", {{}})
            finishes = {{
                "carcass": raw_fin.get("carcass", "painted_sage") if raw_fin.get("carcass") in ra_parts.PALETTE else "painted_sage",
                "worktop": raw_fin.get("worktop", "marble") if raw_fin.get("worktop") in ra_parts.PALETTE else "marble",
                "handles": raw_fin.get("handles", "brass") if raw_fin.get("handles") in ra_parts.PALETTE else "brass",
            }}
        else:
            builder = _custom_block
            primary = "oak"
            for cand in item.get("finishes", {{}}).values():
                if cand in ra_parts.PALETTE:
                    primary = cand
                    break
            finishes = {{"primary": primary}}
        root = room_assets.build_custom(
            builder,
            obj_name,
            size_mm=[float(v) for v in item["size_mm"]],
            collection=collection,
            finishes=finishes,
            tags=tags,
        )
        floor_m = float(item.get("elevation_mm", 0.0)) / 1000.0

    centre_m = (float(item["centre_mm"][0]) / 1000.0, float(item["centre_mm"][1]) / 1000.0)
    room_assets.place(root, centre_m=centre_m, yaw_deg=yaw_deg, floor_m=floor_m)
    return room_assets.measure(root)


def _select_render_engine(scene) -> str:
    """Detect installed EEVEE engine (`BLENDER_EEVEE_NEXT` vs `BLENDER_EEVEE`) or fall back to Cycles CPU."""
    engine_prop = bpy.types.RenderSettings.bl_rna.properties["engine"]
    enum_ids = [item.identifier for item in engine_prop.enum_items]

    preferred = []
    for cand in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        if cand in enum_ids:
            preferred.append(cand)
    preferred.extend(["BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES"])

    seen = set()
    for engine_id in preferred:
        if engine_id in seen:
            continue
        seen.add(engine_id)
        try:
            scene.render.engine = engine_id
            return engine_id
        except (TypeError, ValueError):
            continue
    return scene.render.engine


def _configure_render_engine(scene, engine_id: str, samples: int) -> None:
    if engine_id in {{"BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"}}:
        eevee = scene.eevee
        if hasattr(eevee, "taa_render_samples"):
            eevee.taa_render_samples = max(1, int(samples))
        if hasattr(eevee, "use_shadows"):
            eevee.use_shadows = True
        if hasattr(eevee, "shadow_resolution_scale"):
            eevee.shadow_resolution_scale = 1.0
        if hasattr(eevee, "use_raytracing"):
            eevee.use_raytracing = True
        if hasattr(eevee, "use_gtao"):
            eevee.use_gtao = True
    elif engine_id == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = max(1, int(samples))
        if hasattr(scene.cycles, "use_denoising"):
            scene.cycles.use_denoising = True


def _configure_colour_management(scene) -> None:
    vs = scene.view_settings
    for transform in ("AgX", "Filmic", "Standard"):
        try:
            vs.view_transform = transform
            break
        except (TypeError, ValueError):
            continue
    if vs.view_transform == "AgX":
        for look in ("AgX - Medium High Contrast", "AgX - Base Contrast", "None"):
            try:
                vs.look = look
                break
            except (TypeError, ValueError):
                continue
    vs.exposure = 0.0
    vs.gamma = 1.0


def _setup_world_and_studio_lighting(bounds_m: list[float], camera_angle: str) -> None:
    """Configure warm studio paper sky `#f6f2ea` plus clean three-point architectural lighting."""
    scene = bpy.context.scene
    world = bpy.data.worlds.new("Cutaway Studio World")
    scene.world = world
    nt = _ensure_node_tree(world)
    nt.nodes.clear()

    out_node = nt.nodes.new("ShaderNodeOutputWorld")
    mix_glossy = nt.nodes.new("ShaderNodeMixShader")
    mix_cam = nt.nodes.new("ShaderNodeMixShader")
    lp_node = nt.nodes.new("ShaderNodeLightPath")

    # 1. Diffuse ambient hemisphere: subtle cool sky tint so directional sun shadows stay crisp
    bg_diffuse = nt.nodes.new("ShaderNodeBackground")
    sky_ambient = ra_parts.linear("#DDE7F4")
    bg_diffuse.inputs["Color"].default_value = (*sky_ambient, 1.0)
    bg_diffuse.inputs["Strength"].default_value = 0.24

    # 2. Glossy reflection tent: bright warm studio card so mirrors, chrome, and stainless reflect cleanly
    bg_glossy = nt.nodes.new("ShaderNodeBackground")
    glossy_rgb = ra_parts.linear("#F5F1E9")
    bg_glossy.inputs["Color"].default_value = (*glossy_rgb, 1.0)
    bg_glossy.inputs["Strength"].default_value = 1.45

    # 3. Camera backdrop: tuned under AgX Medium High Contrast to render as warm studio paper `#f6f2ea`
    bg_cam = nt.nodes.new("ShaderNodeBackground")
    paper_rgb = ra_parts.linear("#FAF1E0")
    bg_cam.inputs["Color"].default_value = (*paper_rgb, 1.0)
    bg_cam.inputs["Strength"].default_value = 4.2

    nt.links.new(lp_node.outputs["Is Glossy Ray"], mix_glossy.inputs["Fac"])
    nt.links.new(bg_diffuse.outputs["Background"], mix_glossy.inputs[1])
    nt.links.new(bg_glossy.outputs["Background"], mix_glossy.inputs[2])

    nt.links.new(lp_node.outputs["Is Camera Ray"], mix_cam.inputs["Fac"])
    nt.links.new(mix_glossy.outputs["Shader"], mix_cam.inputs[1])
    nt.links.new(bg_cam.outputs["Background"], mix_cam.inputs[2])
    nt.links.new(mix_cam.outputs["Shader"], out_node.inputs["Surface"])

    x0, y0, z0, x1, y1, z1 = bounds_m
    cx, cy, cz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
    span = max(x1 - x0, y1 - y0, 3.5)
    cam_az = CAMERA_AZIMUTH_DEG.get(camera_angle, -45.0)
    light_col = ra_parts.collection("Lighting")

    def _aim_light(obj, location, target):
        obj.location = Vector(location)
        direction = Vector(target) - Vector(location)
        obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    # 1. Key Light: warm architectural sun casting crisp soft-edged shadows and distinct wall-to-wall relief
    key_az_rad = math.radians(cam_az - 42.0)
    key_el_rad = math.radians(44.0)
    key_data = bpy.data.lights.new("Studio Key Sun", type="SUN")
    key_data.energy = 4.4
    key_data.color = (1.0, 0.94, 0.85)
    key_data.angle = math.radians(2.8)
    key_obj = bpy.data.objects.new("Studio Key Sun", key_data)
    light_col.objects.link(key_obj)
    key_dir = Vector((
        math.cos(key_el_rad) * math.cos(key_az_rad),
        math.cos(key_el_rad) * math.sin(key_az_rad),
        math.sin(key_el_rad),
    ))
    _aim_light(key_obj, Vector((cx, cy, cz)) + key_dir * (span * 2.0), (cx, cy, cz))

    # 2. Fill Light: gentle cool skylight area light on the opposite cutaway flank
    fill_az_rad = math.radians(cam_az + 58.0)
    fill_el_rad = math.radians(34.0)
    fill_dist = span * 1.9
    fill_data = bpy.data.lights.new("Studio Cool Fill", type="AREA")
    fill_data.shape = "RECTANGLE"
    fill_data.size = span * 1.4
    fill_data.size_y = span * 0.9
    fill_data.energy = 7.5 * (span ** 2)
    fill_data.color = (0.78, 0.88, 1.0)
    if hasattr(fill_data, "use_shadow"):
        fill_data.use_shadow = False
    fill_obj = bpy.data.objects.new("Studio Cool Fill", fill_data)
    light_col.objects.link(fill_obj)
    fill_pos = Vector((cx, cy, cz)) + Vector((
        math.cos(fill_el_rad) * math.cos(fill_az_rad),
        math.cos(fill_el_rad) * math.sin(fill_az_rad),
        math.sin(fill_el_rad),
    )) * fill_dist
    _aim_light(fill_obj, fill_pos, (cx, cy, cz))

    # 3. Rim / Overhead Soft Accent Light: subtle warm-neutral edge lift on bevels and worktops
    rim_az_rad = math.radians(cam_az + 160.0)
    rim_el_rad = math.radians(58.0)
    rim_dist = span * 1.8
    rim_data = bpy.data.lights.new("Studio Rim Light", type="AREA")
    rim_data.shape = "DISK"
    rim_data.size = span * 1.1
    rim_data.energy = 4.0 * (span ** 2)
    rim_data.color = (1.0, 0.97, 0.92)
    if hasattr(rim_data, "use_shadow"):
        rim_data.use_shadow = False
    rim_obj = bpy.data.objects.new("Studio Rim Light", rim_data)
    light_col.objects.link(rim_obj)
    rim_pos = Vector((cx, cy, cz)) + Vector((
        math.cos(rim_el_rad) * math.cos(rim_az_rad),
        math.cos(rim_el_rad) * math.sin(rim_az_rad),
        math.sin(rim_el_rad),
    )) * rim_dist
    _aim_light(rim_obj, rim_pos, (cx, cy, cz))


def _scene_mesh_points_and_bounds():
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    low = [math.inf, math.inf, math.inf]
    high = [-math.inf, -math.inf, -math.inf]
    corner_points = []
    mesh_count = 0

    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        mesh_count += 1
        eval_obj = obj.evaluated_get(graph)
        mw = eval_obj.matrix_world
        for corner in eval_obj.bound_box:
            pt = mw @ Vector(corner)
            corner_points.append(pt)
            for axis in range(3):
                low[axis] = min(low[axis], pt[axis])
                high[axis] = max(high[axis], pt[axis])

    if not corner_points:
        b0, b1, b2, b3 = [v / 1000.0 for v in CUTAWAY_DATA["bounds_mm"]]
        h_m = float(CUTAWAY_DATA.get("ceiling_mm", 2450.0)) / 1000.0
        low = [b0, b1, -0.12]
        high = [b2, b3, h_m]
        corner_points = [
            Vector((x, y, z))
            for x in (low[0], high[0])
            for y in (low[1], high[1])
            for z in (low[2], high[2])
        ]
    return corner_points, [round(v, 4) for v in (*low, *high)], mesh_count


def _setup_framed_camera(corner_points: list, bounds_m: list[float], camera_angle: str, width: int, height: int):
    x0, y0, z0, x1, y1, z1 = bounds_m
    aspect = float(width) / float(height)
    fill = 0.87

    cam_data = bpy.data.cameras.new("Cutaway_Camera")
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 500.0

    cam_obj = bpy.data.objects.new("Cutaway_Camera", cam_data)
    ra_parts.collection("Cameras").objects.link(cam_obj)

    if camera_angle == "top_down":
        cam_data.type = "ORTHO"
        span_x = max(x1 - x0, 0.5)
        span_y = max(y1 - y0, 0.5)
        cam_data.ortho_scale = max(span_x, span_y * aspect) / fill
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        cam_obj.location = Vector((cx, cy, z1 + max(span_x, span_y) * 2.0 + 4.0))
        cam_obj.rotation_euler = (0.0, 0.0, 0.0)
        bpy.context.scene.camera = cam_obj
        return cam_obj

    # 50 mm architectural telephoto isometric camera tightly framed around all scene corners
    cam_data.type = "PERSP"
    cam_data.lens = 50.0
    tan_hx = (cam_data.sensor_width * 0.5) / cam_data.lens
    tan_hy = tan_hx / aspect

    az_rad = math.radians(CAMERA_AZIMUTH_DEG[camera_angle])
    el_rad = math.radians(34.5)
    view_dir = Vector((
        math.cos(el_rad) * math.cos(az_rad),
        math.cos(el_rad) * math.sin(az_rad),
        math.sin(el_rad),
    )).normalized()

    forward = -view_dir
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()

    target = Vector(((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5))

    # Iteratively centre and solve exact perspective distance for pixel-balanced framing
    distance = max(x1 - x0, y1 - y0, z1 - z0, 2.0) * 2.5
    for _ in range(3):
        rel = [p - target for p in corner_points]
        rxs = [v.dot(right) for v in rel]
        rys = [v.dot(up) for v in rel]
        rzs = [v.dot(view_dir) for v in rel]
        d_req = 1.0
        for rx, ry, rz in zip(rxs, rys, rzs):
            need = rz + max(abs(rx) / (fill * tan_hx), abs(ry) / (fill * tan_hy))
            if need > d_req:
                d_req = need
        distance = d_req
        # Compute projected NDC extremes and shift target slightly to eliminate perspective asymmetry
        nxs = [rx / (max(0.2, distance - rz) * tan_hx) for rx, rz in zip(rxs, rzs)]
        nys = [ry / (max(0.2, distance - rz) * tan_hy) for ry, rz in zip(rys, rzs)]
        shift_nx = 0.5 * (min(nxs) + max(nxs))
        shift_ny = 0.5 * (min(nys) + max(nys))
        target = target + right * (shift_nx * distance * tan_hx) + up * (shift_ny * distance * tan_hy)

    # Final safety pass for distance after exact centring
    rel = [p - target for p in corner_points]
    distance = max(
        (v.dot(view_dir) + max(abs(v.dot(right)) / (fill * tan_hx), abs(v.dot(up)) / (fill * tan_hy)))
        for v in rel
    )

    cam_pos = target + view_dir * distance
    cam_obj.location = cam_pos
    cam_obj.rotation_euler = (target - cam_pos).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = cam_obj
    return cam_obj


def render_cutaway_scene() -> dict:
    _clear_scene()
    scene = bpy.context.scene

    # Architectural materials: warm plaster, oak/tile floors, pine plinth & window boards
    plinth_mat = _make_material("Cutaway | Base Plinth Pine", "#BA9C74", roughness=0.58)
    wall_ext_mat = _make_material("Cutaway | Wall Plaster Exterior", "#F2EDE3", roughness=0.86)
    wall_int_mat = _make_material("Cutaway | Wall Plaster Interior", "#F4EFE6", roughness=0.86)
    wall_cap_cut_mat = _make_material("Cutaway | Wall Section Cap", "#C2B5A2", roughness=0.76)
    wall_cap_top_mat = _make_material("Cutaway | Wall Top Cap", "#DAD0C1", roughness=0.80)
    frame_mat = _make_material("Cutaway | Joinery Frame White", "#FAF8F3", roughness=0.36)
    sill_mat = _make_material("Cutaway | Pine Window Sill", "#CEAA77", roughness=0.45)
    door_mat = _make_material("Cutaway | Door Timber Oak", "#C4975F", roughness=0.44)
    brass_mat = _make_material("Cutaway | Hardware Brass", "#B69156", roughness=0.28, metallic=1.0)
    glass_mat = _make_material("Cutaway | Glazing Clear", "#A6D4E5", roughness=0.04, alpha=0.28)

    # 1. Architectural base plinth and room floor slabs
    for blk in CUTAWAY_DATA["plinth_blocks"]:
        _add_extruded_poly(blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], plinth_mat, "Architecture | Plinth")

    for blk in CUTAWAY_DATA["floor_blocks"]:
        finish = blk.get("finish", "oak")
        fmat = _make_procedural_floor_material(f"Cutaway | Floor {{finish}}", finish)
        _add_extruded_poly(blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], fmat, "Architecture | Floors")

    # 2. Walls (full height on back walls, lowered on front cutaway walls)
    for blk in CUTAWAY_DATA["wall_blocks"]:
        wmat = wall_ext_mat if blk["kind"] == "exterior" else wall_int_mat
        top_mat = None
        if blk.get("has_top_cap"):
            top_mat = wall_cap_cut_mat if blk.get("is_cutaway") else wall_cap_top_mat
        _add_extruded_poly(
            blk["name"],
            blk["poly_mm"],
            blk["z0_mm"],
            blk["z1_mm"],
            wmat,
            "Architecture | Walls",
            top_mat=top_mat,
        )

    # 3. Window/door frames, sills, glazing, door leaves, and hardware
    for blk in CUTAWAY_DATA["frame_blocks"]:
        _add_extruded_poly(blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], frame_mat, "Architecture | Joinery")
    for blk in CUTAWAY_DATA["sill_blocks"]:
        _add_extruded_poly(
            blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], sill_mat, "Architecture | Joinery", bevel_m=0.002
        )
    for blk in CUTAWAY_DATA["glazing_blocks"]:
        _add_extruded_poly(blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], glass_mat, "Architecture | Glazing")
    for blk in CUTAWAY_DATA["door_blocks"]:
        _add_extruded_poly(
            blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], door_mat, "Architecture | Doors", bevel_m=0.003
        )
    for blk in CUTAWAY_DATA["hardware_blocks"]:
        _add_extruded_poly(
            blk["name"], blk["poly_mm"], blk["z0_mm"], blk["z1_mm"], brass_mat, "Architecture | Doors"
        )

    # 4. Real 3D furniture from room_assets (with fallbacks)
    asset_reports = [_place_furniture_item(item) for item in CUTAWAY_DATA["furniture"]]

    # 5. Scene bounds, framed camera, studio lighting, and colour management
    corner_points, bounds_m, mesh_count = _scene_mesh_points_and_bounds()
    width = int(CUTAWAY_DATA["width"])
    height = int(CUTAWAY_DATA["height"])
    samples = int(CUTAWAY_DATA["samples"])
    camera_angle = str(CUTAWAY_DATA["camera_angle"])

    _setup_world_and_studio_lighting(bounds_m, camera_angle)
    _setup_framed_camera(corner_points, bounds_m, camera_angle, width, height)
    _configure_colour_management(scene)

    engine_id = _select_render_engine(scene)
    _configure_render_engine(scene, engine_id, samples)

    output_png = Path(CUTAWAY_DATA["output_png"])
    output_png.parent.mkdir(parents=True, exist_ok=True)
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = str(output_png)

    output_blend = CUTAWAY_DATA.get("output_blend")
    if output_blend:
        blend_path = Path(output_blend)
        blend_path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

    try:
        bpy.ops.render.render(write_still=True)
    except Exception:
        if engine_id != "CYCLES":
            engine_id = "CYCLES"
            scene.render.engine = engine_id
            _configure_render_engine(scene, engine_id, samples)
            bpy.ops.render.render(write_still=True)
        else:
            raise

    summary = {{
        "house_name": CUTAWAY_DATA["house_name"],
        "output_png": str(output_png),
        "blender_version": ".".join(str(part) for part in bpy.app.version),
        "render_engine": engine_id,
        "width": width,
        "height": height,
        "samples": samples,
        "object_count": len(bpy.context.scene.objects),
        "mesh_count": mesh_count,
        "furniture_count": len(asset_reports),
        "camera_angle": camera_angle,
        "cutaway_wall_height_mm": CUTAWAY_DATA["cutaway_wall_height_mm"],
        "cutaway_walls": CUTAWAY_DATA["cutaway_walls"],
        "bounds_m": bounds_m,
    }}
    print(SUMMARY_PREFIX + json.dumps(summary, sort_keys=True))
    return summary


if __name__ == "__main__":
    render_cutaway_scene()
'''
