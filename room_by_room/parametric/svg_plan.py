"""Publication-grade dimensioned 2D Architectural SVG Floor Plan renderer.

Renders a validated `CompiledHouse` and live `route_results` into a crisp,
stand-alone SVG drawing sheet with hatched walls, door swing arcs, sliding
tracks, window glazing bars, furniture silhouettes with functional-front
markers, occupied clearance zones, continuous walking-route overlays with
pinch callouts, architectural dimension chains, north arrow, scale bar, and
a compact on-sheet drawing key.
"""

from __future__ import annotations

import math
from typing import Any
from xml.sax.saxutils import escape

from room_by_room import units as units_mod
from room_by_room.parametric import geometry as geom
from room_by_room.parametric.schema import (
    CompiledHouse,
    FurnitureModel,
    OpeningModel,
    RoomModel,
)

# Brand palette
PAPER = "#f6f3eb"
PAPER_CARD = "#fbf9f4"
FOREST = "#163c32"
INK = "#1f332c"
MUTED_INK = "#4c5f58"
AMBER = "#c88a3b"
RUST = "#a6462b"
PASS_GREEN = "#205d48"
SAGE = "#8fa396"
WALL_FILL = "#d8e0da"
GLASS_FILL = "#cfe0dc"

ROOM_TINTS = {
    "kitchen": "#efeae0",
    "dining": "#f3ede0",
    "kitchen_dining": "#f1ece0",
    "conservatory": "#e7f0ea",
    "living": "#f2ece2",
    "hallway": "#ece7dc",
    "bedroom": "#f1eee6",
    "bathroom": "#e7eff0",
    "utility": "#eae8e2",
    "study": "#eeebe3",
    "generic": "#f1ede4",
}

FURNITURE_FILLS = {
    "dining_table": "#e4d3b6",
    "dining_chair": "#ede4d3",
    "sideboard": "#dec7a3",
    "rattan_armchair": "#e6cfa8",
    "block_armchair": "#e5cabd",
    "side_table": "#e6d8be",
    "kitchen_run": "#e6e2d8",
    "kitchen_island": "#e2ddd1",
    "fridge": "#dce2df",
    "pendant": "#f6e7c6",
    "roller_blind": "#e8ece9",
}


def _pts_str(pts: list[tuple[float, float]]) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


def _status_colour(status: str) -> str:
    if status == "fits":
        return PASS_GREEN
    if status == "restricted":
        return RUST
    return AMBER


def _status_label(status: str) -> str:
    if status == "fits":
        return "FITS"
    if status == "restricted":
        return "RESTRICTED"
    return "MEASURE"


class _PlanProjector:
    """Projects world millimetres (+X East, +Y North) to SVG sheet pixels (+X Right, +Y Down)."""

    def __init__(
        self,
        bounds_mm: tuple[float, float, float, float],
        vx: float,
        vy: float,
        vw: float,
        vh: float,
        pad_x: float = 96.0,
        pad_y: float = 84.0,
    ) -> None:
        self.min_x, self.min_y, self.max_x, self.max_y = bounds_mm
        span_x = max(1000.0, self.max_x - self.min_x)
        span_y = max(1000.0, self.max_y - self.min_y)
        avail_w = max(200.0, vw - 2.0 * pad_x)
        avail_h = max(200.0, vh - 2.0 * pad_y)
        self.scale = min(avail_w / span_x, avail_h / span_y)
        draw_w = span_x * self.scale
        draw_h = span_y * self.scale
        self.origin_x = vx + (vw - draw_w) / 2.0
        self.origin_y = vy + (vh - draw_h) / 2.0

    def pt(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        sx = self.origin_x + (x_mm - self.min_x) * self.scale
        sy = self.origin_y + (self.max_y - y_mm) * self.scale
        return (sx, sy)

    def poly(self, pts_mm: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [self.pt(x, y) for x, y in pts_mm]


def _render_furniture_item(item: FurnitureModel, proj: _PlanProjector) -> list[str]:
    lines: list[str] = []
    fill = FURNITURE_FILLS.get(item.asset, "#e7dfd0")
    fp_px = proj.poly(item.footprint_mm)
    cx_mm, cy_mm = item.centre_mm
    w_mm, d_mm, _ = item.size_mm
    cx_px, cy_px = proj.pt(cx_mm, cy_mm)

    def world_px(lx: float, ly: float) -> tuple[float, float]:
        wx, wy = geom.local_to_world(item.centre_mm, item.yaw_deg, lx, ly)
        return proj.pt(wx, wy)

    lines.append(f'    <g class="furniture-item" data-id="{escape(item.id)}" data-sku="{escape(item.sku)}">')

    if item.asset == "side_table":
        r_px = (min(w_mm, d_mm) / 2.0) * proj.scale
        lines.append(
            f'      <circle cx="{cx_px:.1f}" cy="{cy_px:.1f}" r="{r_px:.1f}" '
            f'fill="{fill}" stroke="{INK}" stroke-width="1.3"/>'
        )
        lines.append(
            f'      <circle cx="{cx_px:.1f}" cy="{cy_px:.1f}" r="{max(2.0, r_px * 0.22):.1f}" '
            f'fill="none" stroke="{MUTED_INK}" stroke-width="0.8" stroke-dasharray="2 2"/>'
        )
    elif item.asset == "pendant":
        r_px = max(7.0, (min(w_mm, d_mm) / 2.0) * proj.scale)
        lines.append(
            f'      <circle cx="{cx_px:.1f}" cy="{cy_px:.1f}" r="{r_px:.1f}" '
            f'fill="{fill}" fill-opacity="0.45" stroke="{AMBER}" stroke-width="1.3" stroke-dasharray="4 3"/>'
        )
        lines.append(
            f'      <circle cx="{cx_px:.1f}" cy="{cy_px:.1f}" r="2.5" fill="{AMBER}"/>'
        )
    elif item.asset == "roller_blind":
        lines.append(
            f'      <polygon points="{_pts_str(fp_px)}" fill="{fill}" stroke="{SAGE}" stroke-width="1.0" stroke-dasharray="3 2"/>'
        )
    else:
        # Base footprint polygon
        lines.append(
            f'      <polygon points="{_pts_str(fp_px)}" fill="{fill}" stroke="{INK}" stroke-width="1.35" stroke-linejoin="round"/>'
        )

        hw, hd = w_mm / 2.0, d_mm / 2.0
        if item.asset == "dining_chair":
            # Solid backrest along local -Y
            back_poly = [
                world_px(-hw, -hd),
                world_px(hw, -hd),
                world_px(hw, -hd + min(75.0, d_mm * 0.2)),
                world_px(-hw, -hd + min(75.0, d_mm * 0.2)),
            ]
            lines.append(f'      <polygon points="{_pts_str(back_poly)}" fill="{FOREST}" fill-opacity="0.82"/>')
        elif item.asset in {"rattan_armchair", "block_armchair"}:
            # U-shaped back and arms wrapping a seat cushion
            arm = min(120.0, w_mm * 0.18)
            back = min(150.0, d_mm * 0.22)
            cushion = [
                world_px(-hw + arm, -hd + back),
                world_px(hw - arm, -hd + back),
                world_px(hw - arm, hd - 35.0),
                world_px(-hw + arm, hd - 35.0),
            ]
            lines.append(
                f'      <polygon points="{_pts_str(cushion)}" fill="{PAPER_CARD}" '
                f'stroke="{MUTED_INK}" stroke-width="0.9" stroke-linejoin="round"/>'
            )
        elif item.asset == "dining_table":
            # Subtle inset plank line along length
            p1 = world_px(-hw * 0.85, 0.0)
            p2 = world_px(hw * 0.85, 0.0)
            lines.append(
                f'      <line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" '
                f'stroke="{MUTED_INK}" stroke-width="0.65" stroke-opacity="0.45"/>'
            )
        elif item.asset == "sideboard":
            # Cabinet door divisions along front face (+Y)
            for frac in (-0.33, 0.33):
                p1 = world_px(w_mm * frac, hd - 55.0)
                p2 = world_px(w_mm * frac, hd)
                lines.append(
                    f'      <line x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" '
                    f'stroke="{INK}" stroke-width="0.9"/>'
                )
        elif item.asset in {"kitchen_run", "kitchen_island"}:
            # Subtle countertop workline + sink/hob hints
            inset = min(65.0, d_mm * 0.14)
            inner = [
                world_px(-hw + inset, -hd + inset),
                world_px(hw - inset, -hd + inset),
                world_px(hw - inset, hd - inset),
                world_px(-hw + inset, hd - inset),
            ]
            lines.append(
                f'      <polygon points="{_pts_str(inner)}" fill="none" stroke="{SAGE}" stroke-width="0.75"/>'
            )
            if item.asset == "kitchen_run" and w_mm >= 1600:
                # Sink basin on left third and hob rings on right third
                sink = [
                    world_px(-hw * 0.52, -hd * 0.55),
                    world_px(-hw * 0.12, -hd * 0.55),
                    world_px(-hw * 0.12, hd * 0.55),
                    world_px(-hw * 0.52, hd * 0.55),
                ]
                lines.append(
                    f'      <polygon points="{_pts_str(sink)}" fill="{PAPER_CARD}" stroke="{MUTED_INK}" stroke-width="0.85"/>'
                )
                for ox in (hw * 0.34, hw * 0.54):
                    for oy in (-hd * 0.24, hd * 0.24):
                        hp = world_px(ox, oy)
                        lines.append(
                            f'      <circle cx="{hp[0]:.1f}" cy="{hp[1]:.1f}" r="{max(3.0, 72.0 * proj.scale):.1f}" '
                            f'fill="none" stroke="{MUTED_INK}" stroke-width="0.85"/>'
                        )

        # Functional-front marker chevron pointing toward local +Y
        if item.asset not in {"dining_table", "side_table", "pendant", "roller_blind"}:
            marker_size = max(4.2, min(8.0, min(w_mm, d_mm) * proj.scale * 0.14))
            tip_px = world_px(0.0, hd - 20.0)
            left_px = world_px(-marker_size / proj.scale * 0.7, hd - 20.0 - marker_size / proj.scale * 1.1)
            right_px = world_px(marker_size / proj.scale * 0.7, hd - 20.0 - marker_size / proj.scale * 1.1)
            lines.append(
                f'      <polygon points="{_pts_str([tip_px, left_px, right_px])}" fill="{AMBER}" stroke="{FOREST}" stroke-width="0.6"/>'
            )

    # Compact readable furniture label
    span_px = max(w_mm, d_mm) * proj.scale
    min_px = min(w_mm, d_mm) * proj.scale
    if item.asset == "pendant":
        lines.append(
            f'      <text x="{cx_px:.1f}" y="{cy_px + max(14.0, (w_mm / 2.0) * proj.scale + 10.0):.1f}" '
            f'text-anchor="middle" font-size="8.5" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(item.sku)}</text>'
        )
    elif item.asset != "roller_blind":
        if min_px >= 28.0 and span_px >= 56.0:
            max_chars = max(14, int(span_px / 5.4))
            short = item.name if len(item.name) <= max_chars else item.name[: max_chars - 2] + "..."
            lines.append(
                f'      <text x="{cx_px:.1f}" y="{cy_px + 3.0:.1f}" text-anchor="middle" '
                f'font-size="9.5" font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(short)}</text>'
            )
        elif min_px >= 18.0:
            code = item.sku.split("-")[-1] if "-" in item.sku else item.id[:5]
            lines.append(
                f'      <text x="{cx_px:.1f}" y="{cy_px + 2.8:.1f}" text-anchor="middle" '
                f'font-size="7.5" font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(code)}</text>'
            )

    lines.append("    </g>")
    return lines


def _render_opening(op: OpeningModel, proj: _PlanProjector) -> list[str]:
    lines: list[str] = []
    lines.append(f'    <g class="opening" data-id="{escape(op.id)}" data-kind="{escape(op.kind)}">')

    if op.kind == "window":
        throat_px = proj.poly(op.throat_polygon_mm)
        lines.append(
            f'      <polygon points="{_pts_str(throat_px)}" fill="{PAPER_CARD}" stroke="{FOREST}" stroke-width="1.2"/>'
        )
        # Double glazing centre lines inside the wall thickness
        for frac in (0.36, 0.64):
            d = -op.wall_thickness_mm * frac
            p0 = proj.pt(
                op.jamb_start_mm[0] + op.inward_normal[0] * d,
                op.jamb_start_mm[1] + op.inward_normal[1] * d,
            )
            p1 = proj.pt(
                op.jamb_end_mm[0] + op.inward_normal[0] * d,
                op.jamb_end_mm[1] + op.inward_normal[1] * d,
            )
            lines.append(
                f'      <line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                f'stroke="{FOREST}" stroke-width="1.35"/>'
            )
        # Glass tint band
        d0, d1 = -op.wall_thickness_mm * 0.36, -op.wall_thickness_mm * 0.64
        glass_poly = [
            proj.pt(op.jamb_start_mm[0] + op.inward_normal[0] * d0, op.jamb_start_mm[1] + op.inward_normal[1] * d0),
            proj.pt(op.jamb_end_mm[0] + op.inward_normal[0] * d0, op.jamb_end_mm[1] + op.inward_normal[1] * d0),
            proj.pt(op.jamb_end_mm[0] + op.inward_normal[0] * d1, op.jamb_end_mm[1] + op.inward_normal[1] * d1),
            proj.pt(op.jamb_start_mm[0] + op.inward_normal[0] * d1, op.jamb_start_mm[1] + op.inward_normal[1] * d1),
        ]
        lines.append(f'      <polygon points="{_pts_str(glass_poly)}" fill="{GLASS_FILL}" fill-opacity="0.8"/>')

    elif op.kind == "archway" or op.door_type == "archway":
        p0 = proj.pt(*op.jamb_start_mm)
        p1 = proj.pt(*op.jamb_end_mm)
        lines.append(
            f'      <line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
            f'stroke="{SAGE}" stroke-width="1.2" stroke-dasharray="5 4"/>'
        )

    elif op.door_type == "sliding":
        # Twin track rails spanning full opening
        for frac in (0.38, 0.62):
            d = -op.wall_thickness_mm * frac
            p0 = proj.pt(
                op.jamb_start_mm[0] + op.inward_normal[0] * d,
                op.jamb_start_mm[1] + op.inward_normal[1] * d,
            )
            p1 = proj.pt(
                op.jamb_end_mm[0] + op.inward_normal[0] * d,
                op.jamb_end_mm[1] + op.inward_normal[1] * d,
            )
            lines.append(
                f'      <line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                f'stroke="{SAGE}" stroke-width="1.1"/>'
            )
        for fixed_poly in op.fixed_panel_polygons_mm:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(fixed_poly))}" '
                f'fill="{GLASS_FILL}" stroke="{FOREST}" stroke-width="1.3"/>'
            )
        for parked_poly in op.leaf_polygons_mm:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(parked_poly))}" '
                f'fill="{AMBER}" fill-opacity="0.72" stroke="{FOREST}" stroke-width="1.3"/>'
            )

    else:
        # Hinged or double hinged door: swing sectors, dashed arcs, and solid open leaves
        for zone_poly in op.swing_zone_polygons_mm:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(zone_poly))}" '
                f'fill="{AMBER}" fill-opacity="0.09" stroke="none"/>'
            )
        for arc_pts in op.swing_arcs_mm:
            lines.append(
                f'      <polyline points="{_pts_str(proj.poly(arc_pts))}" '
                f'fill="none" stroke="{AMBER}" stroke-width="1.25" stroke-dasharray="4 3"/>'
            )
        for leaf_poly in op.leaf_polygons_mm:
            lines.append(
                f'      <polygon points="{_pts_str(proj.poly(leaf_poly))}" '
                f'fill="#e6c186" stroke="{FOREST}" stroke-width="1.4"/>'
            )

    lines.append("    </g>")
    return lines


def _render_dimension_line(
    p0_px: tuple[float, float],
    p1_px: tuple[float, float],
    label: str,
    *,
    vertical: bool = False,
    offset_label: float = -7.0,
) -> list[str]:
    x0, y0 = p0_px
    x1, y1 = p1_px
    mid_x, mid_y = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    tick = 4.5
    lines = [
        f'      <line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{INK}" stroke-width="0.95"/>',
        f'      <line x1="{x0 - tick:.1f}" y1="{y0 + tick:.1f}" x2="{x0 + tick:.1f}" y2="{y0 - tick:.1f}" stroke="{INK}" stroke-width="1.15"/>',
        f'      <line x1="{x1 - tick:.1f}" y1="{y1 + tick:.1f}" x2="{x1 + tick:.1f}" y2="{y1 - tick:.1f}" stroke="{INK}" stroke-width="1.15"/>',
    ]
    if vertical:
        lines.append(
            f'      <text x="{mid_x + offset_label:.1f}" y="{mid_y:.1f}" text-anchor="middle" '
            f'transform="rotate(-90 {mid_x + offset_label:.1f} {mid_y:.1f})" '
            f'font-size="10.5" font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(label)}</text>'
        )
    else:
        lines.append(
            f'      <text x="{mid_x:.1f}" y="{mid_y + offset_label:.1f}" text-anchor="middle" '
            f'font-size="10.5" font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(label)}</text>'
        )
    return lines


def _render_dimensions(house: CompiledHouse, proj: _PlanProjector) -> list[str]:
    lines = ['  <g class="dimensions">']
    min_x, min_y, max_x, max_y = house.bounds_mm
    top_y = proj.pt(min_x, max_y)[1]
    bot_y = proj.pt(min_x, min_y)[1]
    left_x = proj.pt(min_x, min_y)[0]
    right_x = proj.pt(max_x, min_y)[0]

    # Overall exterior horizontal dimension along the top
    dim_top_y = top_y - 38.0
    lines.append(
        f'      <line x1="{left_x:.1f}" y1="{top_y - 6:.1f}" x2="{left_x:.1f}" y2="{dim_top_y - 6:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.75"/>'
    )
    lines.append(
        f'      <line x1="{right_x:.1f}" y1="{top_y - 6:.1f}" x2="{right_x:.1f}" y2="{dim_top_y - 6:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.75"/>'
    )
    overall_w = units_mod.format_length(max_x - min_x, house.units)
    lines.extend(_render_dimension_line((left_x, dim_top_y), (right_x, dim_top_y), f"Overall {overall_w}", offset_label=-8.0))

    # Overall exterior vertical dimension along the left
    dim_left_x = left_x - 38.0
    lines.append(
        f'      <line x1="{left_x - 6:.1f}" y1="{top_y:.1f}" x2="{dim_left_x - 6:.1f}" y2="{top_y:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.75"/>'
    )
    lines.append(
        f'      <line x1="{left_x - 6:.1f}" y1="{bot_y:.1f}" x2="{dim_left_x - 6:.1f}" y2="{bot_y:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.75"/>'
    )
    overall_d = units_mod.format_length(max_y - min_y, house.units)
    lines.extend(
        _render_dimension_line((dim_left_x, top_y), (dim_left_x, bot_y), f"Overall {overall_d}", vertical=True, offset_label=-9.0)
    )

    # Interior room width chain along bottom
    unique_xs = sorted({round(r.bounds_mm[0], 1) for r in house.rooms} | {round(r.bounds_mm[2], 1) for r in house.rooms})
    dim_bot_y = bot_y + 26.0
    for x0, x1 in zip(unique_xs, unique_xs[1:]):
        if x1 - x0 < 350.0:
            continue
        p0 = (proj.pt(x0, min_y)[0], dim_bot_y)
        p1 = (proj.pt(x1, min_y)[0], dim_bot_y)
        lines.append(f'      <line x1="{p0[0]:.1f}" y1="{bot_y + 4:.1f}" x2="{p0[0]:.1f}" y2="{dim_bot_y + 6:.1f}" stroke="{SAGE}" stroke-width="0.7"/>')
        lines.append(f'      <line x1="{p1[0]:.1f}" y1="{bot_y + 4:.1f}" x2="{p1[0]:.1f}" y2="{dim_bot_y + 6:.1f}" stroke="{SAGE}" stroke-width="0.7"/>')
        lines.extend(_render_dimension_line(p0, p1, units_mod.format_length(x1 - x0, house.units), offset_label=14.0))

    # Interior room depth chain along right
    unique_ys = sorted({round(r.bounds_mm[1], 1) for r in house.rooms} | {round(r.bounds_mm[3], 1) for r in house.rooms})
    dim_right_x = right_x + 28.0
    for y0, y1 in zip(unique_ys, unique_ys[1:]):
        if y1 - y0 < 350.0:
            continue
        p0 = (dim_right_x, proj.pt(max_x, y1)[1])
        p1 = (dim_right_x, proj.pt(max_x, y0)[1])
        lines.append(f'      <line x1="{right_x + 4:.1f}" y1="{p0[1]:.1f}" x2="{dim_right_x + 6:.1f}" y2="{p0[1]:.1f}" stroke="{SAGE}" stroke-width="0.7"/>')
        lines.append(f'      <line x1="{right_x + 4:.1f}" y1="{p1[1]:.1f}" x2="{dim_right_x + 6:.1f}" y2="{p1[1]:.1f}" stroke="{SAGE}" stroke-width="0.7"/>')
        lines.extend(_render_dimension_line(p0, p1, units_mod.format_length(y1 - y0, house.units), vertical=True, offset_label=14.0))

    lines.append("  </g>")
    return lines


def _render_north_arrow(cx: float, cy: float, north_deg: float) -> list[str]:
    return [
        f'  <g class="north-arrow" transform="translate({cx:.1f} {cy:.1f}) rotate({north_deg:.1f})">',
        f'    <circle cx="0" cy="0" r="22" fill="{PAPER_CARD}" stroke="{FOREST}" stroke-width="1.2"/>',
        f'    <polygon points="0,-16 6,6 0,2 -6,6" fill="{FOREST}"/>',
        f'    <polygon points="0,16 4,4 0,2 -4,4" fill="{SAGE}"/>',
        f'    <text x="0" y="-25" text-anchor="middle" font-size="10.5" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">N</text>',
        "  </g>",
    ]


def _render_scale_bar(x: float, y: float, scale_px_per_mm: float, units: str) -> list[str]:
    if units == "imperial":
        # 5 ft and 10 ft scale bar (or 4 ft / 8 ft if tight)
        step_mm = 5.0 * units_mod.MM_PER_FOOT
        labels = ("0", "5 ft", "10 ft")
    else:
        step_mm = 1000.0
        labels = ("0", "1 m", "2 m")
    seg_px = step_mm * scale_px_per_mm
    if seg_px * 2 > 220.0:
        if units == "imperial":
            step_mm = 2.0 * units_mod.MM_PER_FOOT
            labels = ("0", "2 ft", "4 ft")
        else:
            step_mm = 500.0
            labels = ("0", "0.5 m", "1 m")
        seg_px = step_mm * scale_px_per_mm

    h = 6.0
    return [
        f'  <g class="scale-bar" transform="translate({x:.1f} {y:.1f})">',
        f'    <rect x="0" y="0" width="{seg_px:.1f}" height="{h:.1f}" fill="{FOREST}" stroke="{FOREST}" stroke-width="1"/>',
        f'    <rect x="{seg_px:.1f}" y="0" width="{seg_px:.1f}" height="{h:.1f}" fill="{PAPER_CARD}" stroke="{FOREST}" stroke-width="1"/>',
        f'    <text x="0" y="-5" text-anchor="start" font-size="9.5" fill="{INK}" font-family="system-ui, sans-serif">{labels[0]}</text>',
        f'    <text x="{seg_px:.1f}" y="-5" text-anchor="middle" font-size="9.5" fill="{INK}" font-family="system-ui, sans-serif">{labels[1]}</text>',
        f'    <text x="{seg_px * 2:.1f}" y="-5" text-anchor="end" font-size="9.5" fill="{INK}" font-family="system-ui, sans-serif">{labels[2]}</text>',
        "  </g>",
    ]


def _render_routes(
    house: CompiledHouse,
    route_results: dict[str, dict[str, Any]],
    proj: _PlanProjector,
    vx: float,
    vy: float,
    vw: float,
    vh: float,
) -> list[str]:
    if not route_results:
        return []
    lines = ['  <g class="walking-routes">']
    callout_idx = 0
    for jid, res in route_results.items():
        colour = _status_colour(res["status"])
        path_mm = res.get("path_mm") or []
        if len(path_mm) >= 2:
            pts_px = [proj.pt(p[0], p[1]) for p in path_mm]
            ribbon_mm = res.get("tested_mm") or res.get("required_mm") or 600.0
            ribbon_px = max(8.0, min(res.get("required_mm", 750.0), max(ribbon_mm, 250.0)) * proj.scale)
            lines.append(
                f'    <polyline points="{_pts_str(pts_px)}" fill="none" stroke="{colour}" '
                f'stroke-width="{ribbon_px:.1f}" stroke-opacity="0.14" stroke-linecap="round" stroke-linejoin="round"/>'
            )
            lines.append(
                f'    <polyline points="{_pts_str(pts_px)}" fill="none" stroke="{colour}" '
                f'stroke-width="2.6" stroke-dasharray="8 5" stroke-linecap="round" stroke-linejoin="round"/>'
            )

        # Start and end markers
        start_px = proj.pt(*res["start_mm"])
        end_px = proj.pt(*res["end_mm"])
        lines.append(
            f'    <circle cx="{start_px[0]:.1f}" cy="{start_px[1]:.1f}" r="7.5" fill="{PAPER_CARD}" stroke="{colour}" stroke-width="2.2"/>'
        )
        lines.append(
            f'    <text x="{start_px[0]:.1f}" y="{start_px[1] + 3.0:.1f}" text-anchor="middle" '
            f'font-size="8.5" font-weight="700" fill="{colour}" font-family="system-ui, sans-serif">S</text>'
        )
        lines.append(
            f'    <rect x="{end_px[0] - 6.5:.1f}" y="{end_px[1] - 6.5:.1f}" width="13" height="13" rx="2.5" '
            f'fill="{colour}" stroke="{PAPER_CARD}" stroke-width="1.6"/>'
        )
        lines.append(
            f'    <text x="{end_px[0]:.1f}" y="{end_px[1] + 3.0:.1f}" text-anchor="middle" '
            f'font-size="8.5" font-weight="700" fill="{PAPER_CARD}" font-family="system-ui, sans-serif">E</text>'
        )

        # Pinch callout badge
        pinch = res.get("pinch_mm")
        if pinch is not None:
            px, py = proj.pt(pinch[0], pinch[1])
            lines.append(
                f'    <circle cx="{px:.1f}" cy="{py:.1f}" r="9.5" fill="{colour}" fill-opacity="0.22" stroke="{colour}" stroke-width="2.0"/>'
            )
            lines.append(f'    <circle cx="{px:.1f}" cy="{py:.1f}" r="3.2" fill="{colour}"/>')

            tested_str = units_mod.format_length(res["tested_mm"], house.units, compact=True)
            req_str = units_mod.format_length(res["required_mm"], house.units, compact=True)
            cmp_sym = ">=" if res["status"] == "fits" else "<"
            beside = res.get("beside") or "obstacle"
            if len(beside) > 26:
                beside = beside[:24] + "..."

            # Stack pinch badges neatly in the upper-left margin of the drawing canvas
            # with a crisp leader line so badges never overlap walls or furniture.
            box_w = 198.0
            box_h = 38.0
            bx = vx + 18.0
            by = vy + 18.0 + callout_idx * 46.0
            callout_idx += 1
            anchor_x = bx + box_w
            anchor_y = by + box_h / 2.0
            lines.append(
                f'    <polyline points="{px:.1f},{py:.1f} {anchor_x + 14.0:.1f},{anchor_y:.1f} {anchor_x:.1f},{anchor_y:.1f}" '
                f'fill="none" stroke="{colour}" stroke-width="1.25" stroke-dasharray="3 2"/>'
            )
            lines.append(
                f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{box_w:.1f}" height="{box_h:.1f}" rx="5" '
                f'fill="{PAPER_CARD}" stroke="{colour}" stroke-width="1.6"/>'
            )
            lines.append(
                f'    <text x="{bx + 9:.1f}" y="{by + 15:.1f}" font-size="10" font-weight="700" '
                f'fill="{colour}" font-family="system-ui, sans-serif">'
                f'{escape(_status_label(res["status"]))}: {escape(tested_str)} {escape(cmp_sym)} {escape(req_str)}</text>'
            )
            lines.append(
                f'    <text x="{bx + 9:.1f}" y="{by + 29:.1f}" font-size="8.8" fill="{MUTED_INK}" '
                f'font-family="system-ui, sans-serif">Pinch beside {escape(beside)}</text>'
            )
    lines.append("  </g>")
    return lines


def _render_room_labels(house: CompiledHouse, proj: _PlanProjector) -> list[str]:
    lines = ['  <g class="room-labels">']
    for room in house.rooms:
        x0, y0, x1, y1 = room.bounds_mm
        rw, rd = x1 - x0, y1 - y0
        # Evaluate candidate interior label positions and pick the least cluttered spot
        candidates = [
            (x0 + rw * 0.50, y0 + rd * 0.80),
            (x0 + rw * 0.50, y0 + rd * 0.16),
            (x0 + rw * 0.24, y0 + rd * 0.62),
            (x0 + rw * 0.76, y0 + rd * 0.62),
            (x0 + rw * 0.50, y0 + rd * 0.50),
        ]
        room_items = [f for f in house.furniture if f.room_id == room.id and f.route_obstacle]

        def score(pt: tuple[float, float]) -> float:
            if not geom.point_in_polygon(pt, room.polygon_mm):
                return -1e9
            if not room_items:
                return 1e6
            min_clear = 1e9
            for f in room_items:
                if geom.point_in_polygon(pt, f.footprint_mm):
                    return -500.0
                fx0, fy0, fx1, fy1 = geom.polygon_bounds(f.footprint_mm)
                dx = max(fx0 - pt[0], 0.0, pt[0] - fx1)
                dy = max(fy0 - pt[1], 0.0, pt[1] - fy1)
                min_clear = min(min_clear, math.hypot(dx, dy))
            return min_clear

        lx_mm, ly_mm = max(candidates, key=score)
        lx, ly = proj.pt(lx_mm, ly_mm)
        area_str = units_mod.format_area(room.area_m2, house.units)
        dim_str = (
            f"{units_mod.format_length(room.width_mm, house.units)} x "
            f"{units_mod.format_length(room.depth_mm, house.units)}"
        )
        badge_w = max(132.0, len(room.name) * 7.8 + 26.0)
        lines.append(
            f'    <rect x="{lx - badge_w / 2:.1f}" y="{ly - 14:.1f}" width="{badge_w:.1f}" height="32" rx="4" '
            f'fill="{PAPER_CARD}" fill-opacity="0.90" stroke="{SAGE}" stroke-width="0.9"/>'
        )
        lines.append(
            f'    <text x="{lx:.1f}" y="{ly - 1:.1f}" text-anchor="middle" font-size="11" font-weight="700" '
            f'fill="{FOREST}" font-family="Georgia, serif">{escape(room.name)}</text>'
        )
        lines.append(
            f'    <text x="{lx:.1f}" y="{ly + 12:.1f}" text-anchor="middle" font-size="8.8" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(area_str)} ({escape(dim_str)})</text>'
        )
    lines.append("  </g>")
    return lines


def _render_footer_key(
    house: CompiledHouse,
    route_results: dict[str, dict[str, Any]],
    fx: float,
    fy: float,
    fw: float,
    fh: float,
) -> list[str]:
    lines = ['  <g class="drawing-key">']
    lines.append(
        f'    <rect x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" height="{fh:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1.1"/>'
    )
    split_x = fx + fw * 0.56
    lines.append(
        f'    <line x1="{split_x:.1f}" y1="{fy + 10:.1f}" x2="{split_x:.1f}" y2="{fy + fh - 10:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.9"/>'
    )

    # Left: Compact Drawing Key
    lines.append(
        f'    <text x="{fx + 16:.1f}" y="{fy + 22:.1f}" font-size="10.5" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.8" font-family="system-ui, sans-serif">DRAWING KEY</text>'
    )
    col_w = (split_x - fx - 32.0) / 3.0
    row1_y = fy + 44.0
    row2_y = fy + 76.0
    row3_y = fy + 108.0

    def swatch(col: int, row_y: float, shape_svg: str, label: str) -> None:
        sx = fx + 16.0 + col * col_w
        lines.append(f'    <g transform="translate({sx:.1f} {row_y:.1f})">')
        lines.append(f"      {shape_svg}")
        lines.append(
            f'      <text x="34" y="4" font-size="9.5" fill="{INK}" font-family="system-ui, sans-serif">{escape(label)}</text>'
        )
        lines.append("    </g>")

    swatch(0, row1_y, f'<rect x="0" y="-7" width="24" height="14" fill="url(#wall-hatch)" stroke="{FOREST}" stroke-width="1.4"/>', "Hatched wall")
    swatch(1, row1_y, f'<path d="M2,7 L2,-7 M2,-7 A14,14 0 0 1 16,7" fill="none" stroke="{AMBER}" stroke-width="1.5" stroke-dasharray="3 2"/><rect x="0" y="-7" width="4" height="14" fill="#e6c186" stroke="{FOREST}" stroke-width="1"/>', "Door leaf & swing")
    swatch(2, row1_y, f'<rect x="0" y="-6" width="24" height="12" fill="{PAPER_CARD}" stroke="{FOREST}" stroke-width="1.1"/><rect x="0" y="-2" width="24" height="4" fill="{GLASS_FILL}" stroke="{FOREST}" stroke-width="0.8"/>', "Window glazing")

    swatch(0, row2_y, f'<rect x="0" y="-7" width="24" height="14" fill="#e4d3b6" stroke="{INK}" stroke-width="1.1"/><polygon points="12,-5 8,0 16,0" fill="{AMBER}" stroke="{FOREST}" stroke-width="0.6"/>', "Furniture + front")
    swatch(1, row2_y, f'<rect x="0" y="-7" width="24" height="14" fill="{AMBER}" fill-opacity="0.16" stroke="{AMBER}" stroke-width="1.1" stroke-dasharray="3 2"/>', "In-use clearance")
    swatch(2, row2_y, f'<line x1="0" y1="0" x2="24" y2="0" stroke="{PASS_GREEN}" stroke-width="2.5" stroke-dasharray="5 3"/>', "Walking route (fits)")

    swatch(0, row3_y, f'<line x1="0" y1="0" x2="24" y2="0" stroke="{RUST}" stroke-width="2.5" stroke-dasharray="5 3"/>', "Route (restricted)")
    swatch(1, row3_y, f'<circle cx="12" cy="0" r="6" fill="{RUST}" fill-opacity="0.22" stroke="{RUST}" stroke-width="1.6"/><circle cx="12" cy="0" r="2.2" fill="{RUST}"/>', "Narrowest pinch")
    swatch(2, row3_y, f'<line x1="0" y1="-2" x2="24" y2="-2" stroke="{SAGE}" stroke-width="1.2"/><rect x="12" y="-5" width="12" height="6" fill="{AMBER}" fill-opacity="0.7" stroke="{FOREST}" stroke-width="1"/>', "Sliding door track")

    # Right: Journey Clearance Summary
    rx = split_x + 16.0
    lines.append(
        f'    <text x="{rx:.1f}" y="{fy + 22:.1f}" font-size="10.5" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.8" font-family="system-ui, sans-serif">CONTINUOUS ROUTE CHECKS</text>'
    )
    if not route_results:
        lines.append(
            f'    <text x="{rx:.1f}" y="{fy + 46:.1f}" font-size="10" fill="{MUTED_INK}" '
            f'font-family="system-ui, sans-serif">No household journeys declared in this specification.</text>'
        )
    else:
        for idx, (_, res) in enumerate(list(route_results.items())[:3]):
            ry = fy + 44.0 + idx * 30.0
            colour = _status_colour(res["status"])
            jname = res["name"] if len(res["name"]) <= 34 else res["name"][:32] + "..."
            tested = res.get("tested_formatted") or "n/a"
            req = res.get("required_formatted") or "n/a"
            beside = res.get("beside") or "none"
            if len(beside) > 22:
                beside = beside[:20] + "..."
            lines.append(
                f'    <rect x="{rx:.1f}" y="{ry - 11:.1f}" width="66" height="17" rx="3" fill="{colour}"/>'
            )
            lines.append(
                f'    <text x="{rx + 33:.1f}" y="{ry + 1:.1f}" text-anchor="middle" font-size="8.5" font-weight="700" '
                f'fill="{PAPER_CARD}" font-family="system-ui, sans-serif">{escape(_status_label(res["status"]))}</text>'
            )
            lines.append(
                f'    <text x="{rx + 74:.1f}" y="{ry - 1:.1f}" font-size="9.5" font-weight="600" '
                f'fill="{INK}" font-family="system-ui, sans-serif">{escape(jname)}</text>'
            )
            lines.append(
                f'    <text x="{rx + 74:.1f}" y="{ry + 11:.1f}" font-size="8.6" fill="{MUTED_INK}" '
                f'font-family="system-ui, sans-serif">Tested {escape(tested)} vs {escape(req)} target (beside {escape(beside)})</text>'
            )
    lines.append("  </g>")
    return lines


def render_plan_svg(house: CompiledHouse, route_results: dict[str, dict[str, Any]]) -> str:
    """Render the complete dimensioned architectural 2D SVG floor plan."""
    width = 1280
    height = 940
    vx, vy, vw, vh = 32.0, 96.0, 1216.0, 672.0
    proj = _PlanProjector(house.bounds_mm, vx, vy, vw, vh)

    statuses = [r["status"] for r in route_results.values()]
    if "restricted" in statuses:
        overall_text = "ROUTE RESTRICTED"
        overall_col = RUST
    elif "measure" in statuses:
        overall_text = "SITE CHECK NEEDED"
        overall_col = AMBER
    elif statuses:
        overall_text = "ALL ROUTES FIT"
        overall_col = PASS_GREEN
    else:
        overall_text = "LAYOUT PLAN"
        overall_col = FOREST

    area_str = units_mod.format_area(house.total_area_m2, house.units)
    budget_str = units_mod.format_currency(house.total_cost, house.currency)
    unit_badge = "METRIC (mm / m)" if house.units == "metric" else "IMPERIAL (ft-in)"
    subtitle = f"{house.option_name} | Rev {house.revision} | {house.market} | {unit_badge}"

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="plan-title">',
        f'  <title id="plan-title">{escape(house.house_name)} ({escape(house.option_name)}) Architectural Floor Plan</title>',
        "  <defs>",
        f'    <pattern id="wall-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">',
        f'      <rect width="8" height="8" fill="{WALL_FILL}"/>',
        f'      <line x1="0" y1="0" x2="0" y2="8" stroke="{FOREST}" stroke-width="1.2" stroke-opacity="0.52"/>',
        "    </pattern>",
        f'    <pattern id="clearance-hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">',
        f'      <line x1="0" y1="0" x2="0" y2="7" stroke="{AMBER}" stroke-width="1.0" stroke-opacity="0.34"/>',
        "    </pattern>",
        f'    <pattern id="tile-grid" width="20" height="20" patternUnits="userSpaceOnUse">',
        f'      <path d="M 20 0 L 0 0 0 20" fill="none" stroke="{SAGE}" stroke-width="0.45" stroke-opacity="0.35"/>',
        "    </pattern>",
        "  </defs>",
        # Warm paper sheet background
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{PAPER}"/>',
        f'  <rect x="14" y="14" width="{width - 28}" height="{height - 28}" rx="8" fill="none" stroke="{FOREST}" stroke-width="1.5"/>',
        # Header title band
        f'  <g class="title-block">',
        f'    <text x="34" y="48" font-size="25" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{escape(house.house_name)}</text>',
        f'    <text x="34" y="70" font-size="11.5" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(subtitle)}</text>',
        # Metadata summary chips on the top right
        f'    <rect x="742" y="28" width="152" height="46" rx="5" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>',
        f'    <text x="754" y="45" font-size="8.5" font-weight="700" fill="{MUTED_INK}" letter-spacing="0.6" font-family="system-ui, sans-serif">FLOOR AREA</text>',
        f'    <text x="754" y="64" font-size="13.5" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{escape(area_str)}</text>',
        f'    <rect x="904" y="28" width="174" height="46" rx="5" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>',
        f'    <text x="916" y="45" font-size="8.5" font-weight="700" fill="{MUTED_INK}" letter-spacing="0.6" font-family="system-ui, sans-serif">FURNISHING ({len(house.furniture)} ITEMS)</text>',
        f'    <text x="916" y="64" font-size="13.5" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{escape(budget_str)}</text>',
        f'    <rect x="1088" y="28" width="160" height="46" rx="5" fill="{overall_col}"/>',
        f'    <text x="1168" y="47" text-anchor="middle" font-size="8.2" font-weight="700" fill="{PAPER_CARD}" fill-opacity="0.85" letter-spacing="0.7" font-family="system-ui, sans-serif">ROUTE STATUS</text>',
        f'    <text x="1168" y="64" text-anchor="middle" font-size="11.5" font-weight="700" fill="{PAPER_CARD}" font-family="system-ui, sans-serif">{escape(overall_text)}</text>',
        f'    <line x1="32" y1="84" x2="{width - 32}" y2="84" stroke="{FOREST}" stroke-width="1.2"/>',
        "  </g>",
        # Main drawing canvas panel
        f'  <rect x="{vx:.1f}" y="{vy:.1f}" width="{vw:.1f}" height="{vh:.1f}" rx="6" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>',
    ]

    # 1. Room floors
    lines.append('  <g class="rooms">')
    for room in house.rooms:
        tint = ROOM_TINTS.get(room.category, ROOM_TINTS["generic"])
        poly_px = proj.poly(room.polygon_mm)
        lines.append(
            f'    <polygon points="{_pts_str(poly_px)}" fill="{tint}" stroke="{SAGE}" stroke-width="0.9" data-room="{escape(room.id)}"/>'
        )
        if room.floor_finish in {"tile", "terracotta", "stone", "slate"}:
            lines.append(f'    <polygon points="{_pts_str(poly_px)}" fill="url(#tile-grid)"/>')
    lines.append("  </g>")

    # 2. Activity clearance envelopes
    lines.append('  <g class="clearances">')
    for item in house.furniture:
        if item.clearance_polygon_mm is None:
            continue
        c_px = proj.poly(item.clearance_polygon_mm)
        lines.append(
            f'    <polygon points="{_pts_str(c_px)}" fill="url(#clearance-hatch)" '
            f'stroke="{AMBER}" stroke-width="1.05" stroke-dasharray="4 3"/>'
        )
    lines.append("  </g>")

    # 3. Furniture silhouettes
    lines.append('  <g class="furniture">')
    for item in house.furniture:
        lines.extend(_render_furniture_item(item, proj))
    lines.append("  </g>")

    # 4. Hatched structural & internal walls
    lines.append('  <g class="walls">')
    for wall in house.walls:
        for seg_poly in wall.plan_segments_mm:
            lines.append(
                f'    <polygon points="{_pts_str(proj.poly(seg_poly))}" fill="url(#wall-hatch)" '
                f'stroke="{FOREST}" stroke-width="1.85" stroke-linejoin="miter"/>'
            )
    lines.append("  </g>")

    # 5. Openings (windows, hinged doors, sliding doors, archways)
    lines.append('  <g class="openings">')
    for op in house.openings:
        lines.extend(_render_opening(op, proj))
    lines.append("  </g>")

    # 6. Room labels
    lines.extend(_render_room_labels(house, proj))

    # 7. Walking-route overlays and pinch callouts
    lines.extend(_render_routes(house, route_results, proj, vx, vy, vw, vh))

    # 8. Architectural dimension chains
    lines.extend(_render_dimensions(house, proj))

    # 9. North arrow and scale bar inside drawing viewport
    lines.extend(_render_north_arrow(vx + vw - 44.0, vy + 52.0, house.north_deg))
    lines.extend(_render_scale_bar(vx + 22.0, vy + vh - 22.0, proj.scale, house.units))

    # 10. Compact on-sheet drawing key and route table in dedicated footer band
    lines.extend(_render_footer_key(house, route_results, 32.0, 780.0, 1216.0, 134.0))

    lines.append("</svg>")
    return "\n".join(lines) + "\n"
