#!/usr/bin/env python3
"""Deterministic launch-short renderer for Room by Room (16:9 teaser & 9:16 short).

Uses only the Python standard library, Pillow, and FFmpeg to render two 1080p
architectural-editorial films from the verified Ryecroft example outputs in
``examples/ryecroft-film/film/assets/``, together with a synthesised 48 kHz
stereo soundtrack at 95 BPM and 4x3 timestamped QA contact sheets.

Example:
    python examples/ryecroft-film/shorts/render_shorts.py --out C:\\work\\media\\room-by-room-launch
"""
from __future__ import annotations

import argparse
from array import array
from dataclasses import dataclass
from glob import glob
from io import BytesIO
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import wave

from PIL import Image, ImageDraw, ImageFilter, ImageFont


# ---------------------------------------------------------------------------
# Brand tokens (aligned with skills/room-by-room-film/references/brand.md)
# ---------------------------------------------------------------------------

GROUND = (243, 241, 235)       # #f3f1eb warm paper
DEEP_GROUND = (226, 222, 210)  # #e2ded2 deep ground
FOREST = (22, 60, 50)          # #163c32 deep forest green
FOREST_GRID = (34, 78, 66)     # subtle architectural grid on dark forest
INK = (31, 56, 51)             # #1f3833 primary ink
MUTED = (82, 101, 95)          # secondary slate-green ink
ACCENT = (32, 93, 72)          # #205d48 accent pine
ACCENT2 = (56, 103, 84)        # #386754 second accent
AMBER = (217, 164, 65)         # #d9a441 warm amber trial flag
AMBER_ARC = (231, 170, 104)    # #e7aa68 floor-plan logo door swing
CARD = (255, 255, 255)         # #ffffff card surface
PANEL = (230, 235, 231)        # #e6ebe7 sage panel
AI_FLAG = (201, 212, 206)      # #c9d4ce AI concept flag
CREAM = (255, 248, 232)        # #fff8e8 ink on forest green
RULE = (212, 207, 194)         # hairline drafting rule

FPS = 30
BPM = 95.0
BEAT = 60.0 / BPM              # 0.6315789... s
BAR = 4.0 * BEAT               # 2.5263157... s
SAMPLE_RATE = 48000

REPO_ROOT = Path(__file__).resolve().parents[3]
ASSETS_DIR = REPO_ROOT / "examples" / "ryecroft-film" / "film" / "assets"

REQUIRED_ASSETS = (
    "existing-plan.jpg",
    "proposed-plan.jpg",
    "fem.jpg",
    "trees.jpg",
    "comfort.jpg",
    "cons-cad.jpg",
    "cons-blender.jpg",
    "cons-photo.jpg",
    "CAM-DINING-01.jpg",
    "after.jpg",
    "pack-start.jpg",
)


# ---------------------------------------------------------------------------
# Easing helpers (deterministic, smooth motion on every frame)
# ---------------------------------------------------------------------------

def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ease_out_cubic(t: float) -> float:
    u = 1.0 - clamp01(t)
    return 1.0 - u * u * u


def ease_in_out_cubic(t: float) -> float:
    u = clamp01(t)
    return 4.0 * u * u * u if u < 0.5 else 1.0 - ((-2.0 * u + 2.0) ** 3) / 2.0


def ease_out_quart(t: float) -> float:
    u = 1.0 - clamp01(t)
    return 1.0 - u * u * u * u


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp01((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


# ---------------------------------------------------------------------------
# Font discovery (Windows system faces from brand.md + portable fallbacks)
# ---------------------------------------------------------------------------

FONT_CANDIDATES = {
    "serif_bold": [
        "C:/Windows/Fonts/georgiab.ttf",
        "georgiab.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
    ],
    "sans_semi": [
        "C:/Windows/Fonts/seguisb.ttf",
        "seguisb.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ],
    "sans_reg": [
        "C:/Windows/Fonts/segoeui.ttf",
        "segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ],
    "mono_bold": [
        "C:/Windows/Fonts/consolab.ttf",
        "consolab.ttf",
        "C:/Windows/Fonts/courbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
    ],
    "mono_reg": [
        "C:/Windows/Fonts/consola.ttf",
        "consola.ttf",
        "C:/Windows/Fonts/cour.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/System/Library/Fonts/Supplemental/Courier New.ttf",
    ],
}


class FontBank:
    """Resolve and cache TrueType fonts across sizes."""

    def __init__(self) -> None:
        self._paths: dict[str, str | None] = {}
        self._cache: dict[tuple[str, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}
        for role, candidates in FONT_CANDIDATES.items():
            chosen = None
            for cand in candidates:
                try:
                    ImageFont.truetype(cand, 24)
                    chosen = cand
                    break
                except OSError:
                    continue
            self._paths[role] = chosen

    def get(self, role: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        key = (role, size)
        if key not in self._cache:
            path = self._paths.get(role)
            if path:
                self._cache[key] = ImageFont.truetype(path, size)
            else:
                self._cache[key] = ImageFont.load_default()
        return self._cache[key]

    def fit(self, role: str, text: str, max_width: int, start_size: int, min_size: int = 16):
        size = start_size
        while size > min_size:
            f = self.get(role, size)
            if f.getlength(text) <= max_width:
                return f
            size -= 1
        return self.get(role, min_size)


FONTS = FontBank()


def wrap_text(text: str, font, max_width: int) -> list[str]:
    """Word-wrap text deterministically so no line exceeds max_width."""
    words = text.split()
    lines: list[str] = []
    cur: list[str] = []
    for word in words:
        trial = " ".join(cur + [word])
        if cur and font.getlength(trial) > max_width:
            lines.append(" ".join(cur))
            cur = [word]
        else:
            cur.append(word)
    if cur:
        lines.append(" ".join(cur))
    return lines


def draw_text_centered(draw: ImageDraw.ImageDraw, cx: float, y: float, text: str, font, fill) -> None:
    w = font.getlength(text)
    draw.text((round(cx - w / 2.0), round(y)), text, font=font, fill=fill)


def draw_pill(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font,
    bg: tuple[int, int, int],
    fg: tuple[int, int, int],
    pad_x: int = 20,
    pad_y: int = 10,
    radius: int | None = None,
    outline: tuple[int, int, int] | None = None,
    outline_w: int = 0,
    dot_color: tuple[int, int, int] | None = None,
) -> tuple[int, int, int, int]:
    """Draw a crisp rounded badge pill and return its bounding box."""
    bbox = font.getbbox(text)
    tw = font.getlength(text)
    th = bbox[3] - bbox[1]
    dot_gap = 20 if dot_color else 0
    w = int(round(tw)) + pad_x * 2 + dot_gap
    h = th + pad_y * 2
    r = h // 2 if radius is None else radius
    box = (x, y, x + w, y + h)
    draw.rounded_rectangle(box, radius=r, fill=bg, outline=outline, width=outline_w)
    tx = x + pad_x
    if dot_color:
        dr = max(5, th // 4)
        cy = y + h // 2
        draw.ellipse((tx, cy - dr, tx + dr * 2, cy + dr), fill=dot_color)
        tx += dot_gap
    ty = y + (h - th) // 2 - bbox[1]
    draw.text((tx, ty), text, font=font, fill=fg)
    return box


# ---------------------------------------------------------------------------
# Vector floor-plan mark (matches docs/brand/room-by-room.svg)
# ---------------------------------------------------------------------------

def render_logo_mark(size: int, swing_progress: float = 1.0, dark_tile: bool = True) -> Image.Image:
    """Render the Room by Room floor-plan icon with an animated door swing."""
    ss = 2
    w = size * ss
    im = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    scale = w / 640.0
    rx = round(40 * scale)
    if dark_tile:
        d.rounded_rectangle(
            (0, 0, w - 1, w - 1),
            radius=rx,
            fill=(*FOREST, 255),
            outline=(*ACCENT2, 255),
            width=max(2, round(6 * scale)),
        )

    def pt(x: float, y: float) -> tuple[float, float]:
        return ((80.0 + x * 3.0) * scale, (80.0 + y * 3.0) * scale)

    wall_w = max(3, round(27 * scale))
    door_w = max(2, round(15 * scale))
    arc_w = max(2, round(9 * scale))

    # Exterior + interior walls from docs/brand/room-by-room.svg
    # M24 134 V28 H134 V134 H98  |  M24 134 H62  |  M78 29 V72 H133  |  M25 93 H54
    d.line([pt(24, 134), pt(24, 28), pt(134, 28), pt(134, 134), pt(98, 134)],
           fill=(*CREAM, 255), width=wall_w, joint="curve")
    d.line([pt(24, 134), pt(62, 134)], fill=(*CREAM, 255), width=wall_w)
    d.line([pt(78, 29), pt(78, 72), pt(133, 72)], fill=(*CREAM, 255), width=wall_w, joint="curve")
    d.line([pt(25, 93), pt(54, 93)], fill=(*CREAM, 255), width=wall_w)

    # Animated amber door swing (hinged at (61, 134), radius 36 SVG units)
    p = ease_out_cubic(swing_progress)
    angle_deg = lerp(0.0, 90.0, p)  # 0 = closed along bottom wall, 90 = open vertical
    rad = math.radians(angle_deg)
    hx, hy = 61.0, 134.0
    r_svg = 36.0
    dx = hx + r_svg * math.cos(rad)
    dy = hy - r_svg * math.sin(rad)

    if angle_deg > 1.5:
        arc_box = [
            pt(hx - r_svg, hy - r_svg)[0],
            pt(hx - r_svg, hy - r_svg)[1],
            pt(hx + r_svg, hy + r_svg)[0],
            pt(hx + r_svg, hy + r_svg)[1],
        ]
        # Pillow angles: 0 deg = 3 o'clock (closed), -90 deg = 12 o'clock (open)
        d.arc(arc_box, start=-angle_deg, end=0.0, fill=(*AMBER_ARC, 220), width=arc_w)

    d.line([pt(hx, hy), pt(dx, dy)], fill=(*AMBER_ARC, 255), width=door_w)

    return im.resize((size, size), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------------------
# Camera cropping & editorial card helpers
# ---------------------------------------------------------------------------

def crop_ken_burns(
    img: Image.Image,
    target_w: int,
    target_h: int,
    zoom: float,
    fx: float = 0.5,
    fy: float = 0.5,
    mode: str = "cover",
    pad_color: tuple[int, int, int] = GROUND,
) -> Image.Image:
    """Smoothly zoom and pan an image into (target_w, target_h).

    mode='cover' fills the full viewport cleanly; mode='contain' preserves the
    entire drawing/chart without clipping any label, applying gentle zoom around
    (fx, fy) when zoom > 1.0.
    """
    iw, ih = img.size
    target_ar = target_w / target_h
    img_ar = iw / ih

    if mode == "cover":
        if img_ar > target_ar:
            base_h = float(ih)
            base_w = base_h * target_ar
        else:
            base_w = float(iw)
            base_h = base_w / target_ar
        cw = base_w / zoom
        cx = clamp01(fx) * (iw - cw)
        ch = base_h / zoom
        cy = clamp01(fy) * (ih - ch)
        crop = img.crop((cx, cy, cx + cw, cy + ch))
        return crop.resize((target_w, target_h), Image.Resampling.BICUBIC)

    # mode == 'contain': preserve full asset at zoom=1.0, smoothly zoom in when zoom > 1.0
    if img_ar > target_ar:
        fit_w = target_w
        fit_h = max(1, int(round(target_w / img_ar)))
    else:
        fit_h = target_h
        fit_w = max(1, int(round(target_h * img_ar)))

    if zoom <= 1.001:
        resized = img.resize((fit_w, fit_h), Image.Resampling.BICUBIC)
        canvas = Image.new("RGB", (target_w, target_h), pad_color)
        canvas.paste(resized, ((target_w - fit_w) // 2, (target_h - fit_h) // 2))
        return canvas

    # Zoom cleanly into the full asset while keeping canvas filled cleanly
    eff_w = min(iw, iw / zoom)
    eff_h = min(ih, ih / zoom)
    # Expand crop to target_ar if image permits, otherwise letterbox seamlessly
    if eff_w / eff_h < target_ar:
        desired_w = eff_h * target_ar
        if desired_w <= iw:
            eff_w = desired_w
    else:
        desired_h = eff_w / target_ar
        if desired_h <= ih:
            eff_h = desired_h

    cx = clamp01(fx) * max(0.0, iw - eff_w)
    cy = clamp01(fy) * max(0.0, ih - eff_h)
    sub = img.crop((cx, cy, cx + eff_w, cy + eff_h))
    sub_ar = sub.width / sub.height
    if sub_ar > target_ar:
        rw = target_w
        rh = max(1, int(round(target_w / sub_ar)))
    else:
        rh = target_h
        rw = max(1, int(round(target_h * sub_ar)))
    resized = sub.resize((rw, rh), Image.Resampling.BICUBIC)
    canvas = Image.new("RGB", (target_w, target_h), pad_color)
    canvas.paste(resized, ((target_w - rw) // 2, (target_h - rh) // 2))
    return canvas


def make_rounded_mask(w: int, h: int, radius: int) -> Image.Image:
    """Create a crisp supersampled rounded-rectangle alpha mask."""
    ss = 2
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle(
        (0, 0, w * ss - 1, h * ss - 1),
        radius=radius * ss,
        fill=255,
    )
    return m.resize((w, h), Image.Resampling.LANCZOS)


def make_card_shadow(w: int, h: int, radius: int, pad: int = 24, alpha: int = 34) -> Image.Image:
    """Pre-render a soft architectural elevation shadow layer."""
    layer = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(
        (pad, pad + 6, pad + w, pad + h + 6),
        radius=radius,
        fill=(22, 42, 36, alpha),
    )
    return layer.filter(ImageFilter.GaussianBlur(radius=10))


def paste_stage_card(
    canvas: Image.Image,
    viewport: Image.Image,
    x: int,
    y: int,
    radius: int,
    mask: Image.Image,
    shadow: Image.Image,
    shadow_pad: int = 24,
    border_color: tuple[int, int, int] = RULE,
    frame_pad: int = 10,
    frame_bg: tuple[int, int, int] = CARD,
) -> None:
    """Mount an animated viewport inside a crisp editorial card frame."""
    cw = viewport.width + frame_pad * 2
    ch = viewport.height + frame_pad * 2
    canvas.paste(shadow, (x - shadow_pad, y - shadow_pad), shadow)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(
        (x, y, x + cw, y + ch),
        radius=radius + 4,
        fill=frame_bg,
        outline=border_color,
        width=2,
    )
    canvas.paste(viewport, (x + frame_pad, y + frame_pad), mask)


def draw_paper_backdrop(w: int, h: int, margin_x: int, margin_y: int) -> Image.Image:
    """Pre-render the warm-paper architectural drafting sheet backdrop."""
    im = Image.new("RGB", (w, h), GROUND)
    d = ImageDraw.Draw(im)
    # Subtle corner registration ticks
    tick = 14
    col = RULE
    for cx, cy in (
        (margin_x - 24, margin_y - 16),
        (w - margin_x + 24, margin_y - 16),
        (margin_x - 24, h - margin_y + 14),
        (w - margin_x + 24, h - margin_y + 14),
    ):
        d.line([(cx - tick, cy), (cx + tick, cy)], fill=col, width=2)
        d.line([(cx, cy - tick), (cx, cy + tick)], fill=col, width=2)
    return im


def draw_forest_backdrop(w: int, h: int, inset: int) -> Image.Image:
    """Pre-render the deep forest architectural title/closing canvas."""
    im = Image.new("RGB", (w, h), FOREST)
    d = ImageDraw.Draw(im)
    # Subtle drafting grid
    step = 96
    for gx in range(inset, w - inset + 1, step):
        d.line([(gx, inset), (gx, h - inset)], fill=FOREST_GRID, width=1)
    for gy in range(inset, h - inset + 1, step):
        d.line([(inset, gy), (w - inset, gy)], fill=FOREST_GRID, width=1)
    # Double editorial hairline frame
    d.rounded_rectangle(
        (inset, inset, w - inset, h - inset),
        radius=20,
        outline=ACCENT2,
        width=2,
    )
    # Corner amber accents
    c_len = 26
    for (x0, y0, dx, dy) in (
        (inset + 18, inset + 18, 1, 1),
        (w - inset - 18, inset + 18, -1, 1),
        (inset + 18, h - inset - 18, 1, -1),
        (w - inset - 18, h - inset - 18, -1, -1),
    ):
        d.line([(x0, y0), (x0 + dx * c_len, y0)], fill=AMBER_ARC, width=3)
        d.line([(x0, y0), (x0, y0 + dy * c_len)], fill=AMBER_ARC, width=3)
    return im


# ---------------------------------------------------------------------------
# Asset loader (strictly real verified Ryecroft assets)
# ---------------------------------------------------------------------------

def load_assets(assets_dir: Path) -> dict[str, Image.Image]:
    loaded: dict[str, Image.Image] = {}
    for name in REQUIRED_ASSETS:
        path = assets_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"Missing verified Ryecroft asset: {path}")
        loaded[name] = Image.open(path).convert("RGB")

    # Pixel-aligned house footprint crop for existing-plan -> proposed-plan wipe:
    # existing-plan.jpg is 900x1319 (walls bottom y=1309); proposed-plan.jpg is 900x919 (walls bottom y=909).
    loaded["existing-aligned"] = loaded["existing-plan.jpg"].crop((0, 400, 900, 1319))

    # Tight margin trims for legibility (keeping every pixel of content intact)
    loaded["pack-tight"] = loaded["pack-start.jpg"].crop((96, 0, 1056, 695))
    loaded["fem-tight"] = loaded["fem.jpg"].crop((50, 50, 1070, 780))
    return loaded


# ---------------------------------------------------------------------------
# Shared animated stage renderers (wipes & pans)
# ---------------------------------------------------------------------------

def render_plan_wipe(
    assets: dict[str, Image.Image],
    vw: int,
    vh: int,
    u: float,
    label_font,
) -> Image.Image:
    """Pixel-aligned wipe from existing plan to proposed open plan."""
    zoom = lerp(1.00, 1.12, ease_in_out_cubic(u))
    fx = lerp(0.50, 0.56, ease_in_out_cubic(u))
    fy = lerp(0.45, 0.24, ease_in_out_cubic(u))

    im_ex = crop_ken_burns(assets["existing-aligned"], vw, vh, zoom, fx, fy, mode="contain", pad_color=(242, 241, 236))
    im_pr = crop_ken_burns(assets["proposed-plan.jpg"], vw, vh, zoom, fx, fy, mode="contain", pad_color=(242, 241, 236))

    # Single smooth architectural wipe left -> right between u=0.08 and u=0.68
    wipe_t = smoothstep(0.08, 0.68, u)
    split_x = int(round(lerp(0.0, float(vw), wipe_t)))

    frame = im_ex.copy()
    if split_x > 0:
        frame.paste(im_pr.crop((0, 0, split_x, vh)), (0, 0))

    d = ImageDraw.Draw(frame)
    if 4 < split_x < vw - 4:
        d.line([(split_x, 0), (split_x, vh)], fill=GROUND, width=8)
        d.line([(split_x, 0), (split_x, vh)], fill=ACCENT, width=4)
        cy = vh // 2
        d.rounded_rectangle((split_x - 16, cy - 30, split_x + 16, cy + 30), radius=14, fill=ACCENT, outline=GROUND, width=3)
        d.line([(split_x - 6, cy - 10), (split_x - 6, cy + 10)], fill=CREAM, width=2)
        d.line([(split_x + 6, cy - 10), (split_x + 6, cy + 10)], fill=CREAM, width=2)

    # Clear dynamic stage labels
    if split_x < int(vw * 0.72):
        lbl = "Existing plan"
        tw = int(round(label_font.getlength(lbl)))
        draw_pill(d, vw - tw - 54, 18, lbl, label_font, INK, CREAM, pad_x=16, pad_y=8)
    if split_x > int(vw * 0.24):
        draw_pill(d, 18, 18, "Proposed plan", label_font, ACCENT, CREAM, pad_x=16, pad_y=8)

    return frame


def render_three_stage_wipe(
    assets: dict[str, Image.Image],
    vw: int,
    vh: int,
    u: float,
    label_font,
    lean: int,
    mode: str = "cover",
) -> tuple[Image.Image, float]:
    """Slanted diagonal 3-stage wipe: FreeCAD -> Blender -> AI concept photo -> 3-way split.

    Returns (viewport_image, ai_visibility_0_to_1).
    """
    # Subtle unified zoom across all three pixel-aligned cameras
    zoom = lerp(1.00, 1.07, ease_in_out_cubic(u))
    fx = 0.50
    fy = lerp(0.56, 0.48, ease_in_out_cubic(u))

    im_cad = crop_ken_burns(assets["cons-cad.jpg"], vw, vh, zoom, fx, fy, mode=mode)
    im_ble = crop_ken_burns(assets["cons-blender.jpg"], vw, vh, zoom, fx, fy, mode=mode)
    im_ai = crop_ken_burns(assets["cons-photo.jpg"], vw, vh, zoom, fx, fy, mode=mode)

    # Timeline inside Scene 6 (u in 0..1):
    #   0.00 - 0.16 : Full FreeCAD model
    #   0.16 - 0.38 : Blade 1 sweeps right -> left revealing Blender
    #   0.38 - 0.50 : Hold Blender camera
    #   0.50 - 0.72 : Blade 2 sweeps right -> left revealing AI concept photo
    #   0.72 - 0.84 : Hold AI concept photo (full view)
    #   0.84 - 0.94 : Pull back into iconic 3-way split (FreeCAD | Blender | AI concept)
    #   0.94 - 1.00 : Hold 3-way split
    far_right = vw + lean + 20
    far_left = -lean - 20

    if u < 0.16:
        b1 = far_right
        b2 = far_right
    elif u < 0.38:
        t = ease_in_out_cubic((u - 0.16) / 0.22)
        b1 = lerp(far_right, far_left, t)
        b2 = far_right
    elif u < 0.50:
        b1 = far_left
        b2 = far_right
    elif u < 0.72:
        t = ease_in_out_cubic((u - 0.50) / 0.22)
        b1 = far_left
        b2 = lerp(far_right, far_left, t)
    elif u < 0.84:
        b1 = far_left
        b2 = far_left
    else:
        t = ease_out_cubic(clamp01((u - 0.84) / 0.11))
        b1 = lerp(far_left, vw * 0.34, t)
        b2 = lerp(far_left, vw * 0.67, t)

    def diag_paste(base: Image.Image, overlay: Image.Image, b_mid: float) -> None:
        if b_mid >= vw + lean:
            return
        if b_mid <= -lean:
            base.paste(overlay, (0, 0))
            return
        xt = round(b_mid + lean)
        xb = round(b_mid - lean)
        mask = Image.new("L", (vw, vh), 0)
        ImageDraw.Draw(mask).polygon([(xt, 0), (vw, 0), (vw, vh), (xb, vh)], fill=255)
        base.paste(overlay, (0, 0), mask)

    frame = im_cad.copy()
    diag_paste(frame, im_ble, b1)
    diag_paste(frame, im_ai, b2)

    d = ImageDraw.Draw(frame)
    for b_mid in (b1, b2):
        if -lean < b_mid < vw + lean:
            xt = round(b_mid + lean)
            xb = round(b_mid - lean)
            d.line([(xt, 0), (xb, vh)], fill=GROUND, width=10)
            d.line([(xt, 0), (xb, vh)], fill=ACCENT, width=3)

    # Smart non-overlapping top stage pills
    pill_y = 20
    if u >= 0.88:
        # Three-panel split labels (matching make_thumbnail.py visual signature)
        labels = [
            (22, "FreeCAD", FOREST, CREAM),
            (int(b1) + lean + 14, "Blender", ACCENT, CREAM),
            (int(b2) + lean + 14, "AI concept photo", AI_FLAG, FOREST),
        ]
        for lx, txt, bg, fg in labels:
            pad_x = 14 if vw < 1100 else 18
            f_use = FONTS.fit("sans_semi", txt, max(120, vw // 3 - 36), 23 if vw >= 1100 else 21, 16)
            tw = int(round(f_use.getlength(txt))) + pad_x * 2
            clamped_x = min(lx, vw - tw - 16)
            if clamped_x >= 12:
                draw_pill(d, clamped_x, pill_y, txt, f_use, bg, fg, pad_x=pad_x, pad_y=9)
    elif u < 0.27:
        draw_pill(d, 22, pill_y, "FreeCAD  ·  occupied model", label_font, FOREST, CREAM, pad_x=20, pad_y=10)
    elif u < 0.60:
        draw_pill(d, 22, pill_y, "Blender  ·  sunlit camera", label_font, ACCENT, CREAM, pad_x=20, pad_y=10)
    else:
        draw_pill(
            d, 22, pill_y, "AI concept photo  ·  from Blender camera",
            label_font, AI_FLAG, FOREST, pad_x=20, pad_y=10,
            outline=FOREST, outline_w=2,
        )

    ai_vis = smoothstep(0.52, 0.72, u)
    return frame, ai_vis


def render_comfort_to_after(
    assets: dict[str, Image.Image],
    vw: int,
    vh: int,
    u: float,
    is_vertical: bool = False,
) -> tuple[Image.Image, float]:
    """Smooth wipe from EnergyPlus hottest/January chart to all-year after chart.

    Preserves all native chart titles and axis labels with seamless warm-paper
    matting (242, 241, 236). Returns (viewport, wipe_progress).
    """
    chart_bg = (242, 241, 236)
    t1 = ease_in_out_cubic(clamp01(u / 0.55))
    t2 = ease_in_out_cubic(clamp01((u - 0.35) / 0.65))
    if is_vertical:
        im_c = crop_ken_burns(assets["comfort.jpg"], vw, vh, zoom=lerp(1.00, 1.04, t1), fx=0.50, fy=0.50, mode="contain", pad_color=chart_bg)
        im_a = crop_ken_burns(assets["after.jpg"], vw, vh, zoom=lerp(1.00, 1.05, t2), fx=0.50, fy=0.50, mode="contain", pad_color=chart_bg)
    else:
        im_c = crop_ken_burns(assets["comfort.jpg"], vw, vh, zoom=lerp(1.00, 1.05, t1), fx=lerp(0.42, 0.58, t1), fy=0.48, mode="contain", pad_color=chart_bg)
        im_a = crop_ken_burns(assets["after.jpg"], vw, vh, zoom=lerp(1.00, 1.05, t2), fx=0.50, fy=0.50, mode="contain", pad_color=chart_bg)

    wipe = smoothstep(0.36, 0.54, u)
    split_x = int(round(lerp(0.0, float(vw), wipe)))

    frame = im_c.copy()
    if split_x > 0:
        frame.paste(im_a.crop((0, 0, split_x, vh)), (0, 0))

    d = ImageDraw.Draw(frame)
    if 4 < split_x < vw - 4:
        d.line([(split_x, 0), (split_x, vh)], fill=GROUND, width=8)
        d.line([(split_x, 0), (split_x, vh)], fill=ACCENT, width=4)

    return frame, wipe


# ---------------------------------------------------------------------------
# Scene schedules (locked to 95 BPM musical beat grid)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SceneSpec:
    key: str
    start_beat: float
    end_beat: float
    step_label: str
    tool_tag: str

    @property
    def start_s(self) -> float:
        return self.start_beat * BEAT

    @property
    def end_s(self) -> float:
        return self.end_beat * BEAT

    @property
    def dur_s(self) -> float:
        return (self.end_beat - self.start_beat) * BEAT


SCENES_16X9 = [
    SceneSpec("hook",      0.0,  5.0,  "",        "Open-source toolkit"),
    SceneSpec("plans",     5.0, 11.0,  "01 / 07", "FreeCAD MCP + Shapely"),
    SceneSpec("fem",      11.0, 17.0,  "02 / 07", "PyNite + CalculiX FEM"),
    SceneSpec("trees",    17.0, 22.0,  "03 / 07", "QGIS + pvlib"),
    SceneSpec("comfort",  22.0, 29.0,  "04 / 07", "EnergyPlus"),
    SceneSpec("wipe3",    29.0, 39.0,  "05 / 07", "FreeCAD · Blender · AI concept"),
    SceneSpec("dining",   39.0, 44.0,  "06 / 07", "Blender MCP + IFC4"),
    SceneSpec("pack",     44.0, 49.0,  "07 / 07", "house.py handover pack"),
    SceneSpec("closing",  49.0, 54.5,  "",        "1749.io"),
]

SCENES_9X16 = [
    SceneSpec("hook",      0.0,  4.5,  "",        "Open-source toolkit"),
    SceneSpec("plans",     4.5, 10.0,  "01 / 07", "FreeCAD + Shapely"),
    SceneSpec("fem",      10.0, 15.5,  "02 / 07", "PyNite + CalculiX"),
    SceneSpec("trees",    15.5, 20.5,  "03 / 07", "QGIS + pvlib"),
    SceneSpec("comfort",  20.5, 26.5,  "04 / 07", "EnergyPlus"),
    SceneSpec("wipe3",    26.5, 36.5,  "05 / 07", "CAD · Blender · AI"),
    SceneSpec("dining",   36.5, 41.5,  "06 / 07", "Blender MCP + IFC4"),
    SceneSpec("pack",     41.5, 46.0,  "07 / 07", "Handover pack"),
    SceneSpec("closing",  46.0, 51.0,  "",        "1749.io"),
]


# ---------------------------------------------------------------------------
# 16:9 Landscape Renderer (1920 x 1080)
# ---------------------------------------------------------------------------

class LandscapeRenderer:
    W, H = 1920, 1080

    def __init__(self, assets: dict[str, Image.Image]) -> None:
        self.assets = assets
        self.scenes = SCENES_16X9
        self.total_s = self.scenes[-1].end_s
        self.paper_bg = draw_paper_backdrop(self.W, self.H, 72, 42)
        self.forest_bg = draw_forest_backdrop(self.W, self.H, 44)

        # Pre-rendered rounded masks & card shadows for split and cinema stages
        self.split_vw, self.split_vh = 1088, 860
        self.split_mask = make_rounded_mask(self.split_vw, self.split_vh, 16)
        self.split_shadow = make_card_shadow(self.split_vw + 20, self.split_vh + 20, 20)

        self.wide_vw, self.wide_vh = 1756, 670
        self.wide_mask = make_rounded_mask(self.wide_vw, self.wide_vh, 16)
        self.wide_shadow = make_card_shadow(self.wide_vw + 20, self.wide_vh + 20, 20)

    def _draw_top_bar(self, im: Image.Image, spec: SceneSpec, progress: float) -> None:
        d = ImageDraw.Draw(im)
        # Wordmark left
        d.ellipse((72, 54, 88, 70), fill=ACCENT)
        f_wm = FONTS.get("serif_bold", 28)
        d.text((100, 44), "room-by-room", font=f_wm, fill=ACCENT)
        wm_w = int(round(f_wm.getlength("room-by-room")))
        d.line([(100 + wm_w + 20, 48), (100 + wm_w + 20, 76)], fill=RULE, width=2)
        f_note = FONTS.get("sans_reg", 21)
        d.text((100 + wm_w + 38, 49), "Ryecroft example · fictional house", font=f_note, fill=MUTED)

        # Step + tool pill right
        f_tag = FONTS.get("mono_bold", 21)
        tag_text = f"{spec.step_label}  ·  {spec.tool_tag}"
        tw = int(round(f_tag.getlength(tag_text))) + 38
        draw_pill(d, self.W - 72 - tw, 40, tag_text, f_tag, PANEL, INK, pad_x=19, pad_y=9, outline=RULE, outline_w=1)

        # Signature architectural progress rail (brand.md: accent line through every card)
        d.line([(72, 98), (self.W - 72, 98)], fill=DEEP_GROUND, width=3)
        bar_x = 72 + int(round((self.W - 144) * clamp01(progress)))
        if bar_x > 72:
            d.line([(72, 98), (bar_x, 98)], fill=ACCENT, width=4)
            d.ellipse((bar_x - 5, 93, bar_x + 5, 103), fill=ACCENT)

    def _draw_split_left(
        self,
        im: Image.Image,
        u: float,
        headline: str,
        body: str,
        metric_main: str,
        metric_sub: str,
        metric_bg: tuple[int, int, int],
        flag_text: str,
        flag_bg: tuple[int, int, int],
        flag_fg: tuple[int, int, int],
        call_text: str,
    ) -> None:
        d = ImageDraw.Draw(im)
        lx = 72
        col_w = 616
        rise = round((1.0 - ease_out_cubic(u / 0.22)) * 22)

        f_head = FONTS.get("serif_bold", 54)
        h_lines = wrap_text(headline, f_head, col_w)
        y = 148 + rise
        for line in h_lines:
            d.text((lx, y), line, font=f_head, fill=FOREST)
            y += 64

        y += 14
        d.line([(lx, y), (lx + 92, y)], fill=ACCENT, width=5)
        y += 28

        f_body = FONTS.get("sans_reg", 27)
        for line in wrap_text(body, f_body, col_w):
            d.text((lx, y), line, font=f_body, fill=INK)
            y += 38

        # Verified figure card (eased entrance)
        pill_rise = round((1.0 - ease_out_cubic((u - 0.08) / 0.22)) * 26)
        card_y = max(y + 34, 520) + pill_rise
        card_h = 136
        d.rounded_rectangle((lx, card_y, lx + col_w, card_y + card_h), radius=18, fill=metric_bg)
        f_m1 = FONTS.fit("mono_bold", metric_main, col_w - 48, 32, 22)
        d.text((lx + 26, card_y + 24), metric_main, font=f_m1, fill=CREAM)
        f_m2 = FONTS.fit("sans_semi", metric_sub, col_w - 48, 23, 18)
        d.text((lx + 26, card_y + 78), metric_sub, font=f_m2, fill=AI_FLAG)

        # Caveat / context flag pill
        flag_y = card_y + card_h + 22
        f_flag = FONTS.fit("mono_bold", flag_text, col_w - 44, 22, 17)
        draw_pill(d, lx, flag_y, flag_text, f_flag, flag_bg, flag_fg, pad_x=22, pad_y=13, radius=14)

        # Bottom tool call strip
        f_call = FONTS.fit("mono_reg", call_text, col_w - 50, 21, 17)
        draw_pill(
            d, lx, 958, call_text, f_call, PANEL, INK,
            pad_x=18, pad_y=11, radius=12, outline=RULE, outline_w=1, dot_color=ACCENT,
        )

    def _draw_wide_chrome(
        self,
        im: Image.Image,
        u: float,
        headline: str,
        right_badge: tuple[str, tuple[int, int, int], tuple[int, int, int]] | None,
        pill_1: tuple[str, tuple[int, int, int], tuple[int, int, int]],
        pill_2: tuple[str, tuple[int, int, int], tuple[int, int, int]] | None,
        right_note: str,
    ) -> None:
        d = ImageDraw.Draw(im)
        rise = round((1.0 - ease_out_cubic(u / 0.20)) * 16)
        f_head = FONTS.fit("serif_bold", headline, 1280, 48, 34)
        d.text((72, 120 + rise), headline, font=f_head, fill=FOREST)

        if right_badge is not None:
            b_txt, b_bg, b_fg = right_badge
            f_rb = FONTS.get("mono_bold", 22)
            bw = int(round(f_rb.getlength(b_txt))) + 40
            draw_pill(d, self.W - 72 - bw, 126 + rise, b_txt, f_rb, b_bg, b_fg, pad_x=20, pad_y=10, radius=14)

        # Bottom metric bar (all pills aligned on one horizontal centreline)
        bar_y = 930 + round((1.0 - ease_out_cubic((u - 0.06) / 0.22)) * 20)
        p1_txt, p1_bg, p1_fg = pill_1
        f_p1 = FONTS.get("mono_bold", 28)
        b1 = draw_pill(d, 72, bar_y, p1_txt, f_p1, p1_bg, p1_fg, pad_x=24, pad_y=15, radius=16)
        b1_cy = (b1[1] + b1[3]) // 2

        next_x = b1[2] + 18
        if pill_2 is not None:
            p2_txt, p2_bg, p2_fg = pill_2
            f_p2 = FONTS.get("mono_bold", 26)
            p2_h = (f_p2.getbbox(p2_txt)[3] - f_p2.getbbox(p2_txt)[1]) + 28
            b2 = draw_pill(d, next_x, b1_cy - p2_h // 2, p2_txt, f_p2, p2_bg, p2_fg, pad_x=22, pad_y=14, radius=16)
            next_x = b2[2] + 18

        avail = self.W - 72 - next_x
        if avail > 220:
            f_rn = FONTS.fit("mono_reg", right_note, avail - 44, 22, 17)
            rw = int(round(f_rn.getlength(right_note))) + 40
            rn_h = (f_rn.getbbox(right_note)[3] - f_rn.getbbox(right_note)[1]) + 26
            draw_pill(
                d, self.W - 72 - rw, b1_cy - rn_h // 2, right_note, f_rn,
                PANEL, INK, pad_x=20, pad_y=13, radius=14, outline=RULE, outline_w=1,
            )

    def render_scene(self, spec: SceneSpec, local_t: float, global_progress: float) -> Image.Image:
        u = clamp01(local_t / spec.dur_s)

        if spec.key == "hook":
            im = self.forest_bg.copy()
            d = ImageDraw.Draw(im)
            logo = render_logo_mark(168, swing_progress=smoothstep(0.05, 0.55, u), dark_tile=True)
            im.paste(logo, (self.W // 2 - 84, 174), logo)

            rise = round((1.0 - ease_out_cubic(u / 0.35)) * 28)
            f_h1 = FONTS.get("serif_bold", 78)
            draw_text_centered(d, self.W / 2, 386 + rise, "See the renovation before the offer.", f_h1, CREAM)

            f_sub = FONTS.get("sans_reg", 34)
            draw_text_centered(
                d, self.W / 2, 506 + rise,
                "An AI agent runs real CAD, FEM, LiDAR, EnergyPlus and Blender.",
                f_sub, AI_FLAG,
            )

            # Animated accent rule
            rule_w = int(round(lerp(40, 340, ease_out_cubic(smoothstep(0.15, 0.60, u)))))
            d.line([(self.W // 2 - rule_w // 2, 594), (self.W // 2 + rule_w // 2, 594)], fill=AMBER, width=4)

            # Bottom crisp capability pills
            f_pill = FONTS.get("mono_bold", 25)
            pills = [
                ("room-by-room", ACCENT, CREAM),
                ("54 parametric assets", FOREST_GRID, CREAM),
                ("MIT open source", AMBER, FOREST),
            ]
            total_w = sum(int(round(f_pill.getlength(t))) + 48 for t, _, _ in pills) + 22 * (len(pills) - 1)
            px = (self.W - total_w) // 2
            py = 652 + round((1.0 - ease_out_cubic(smoothstep(0.20, 0.55, u))) * 20)
            for txt, bg, fg in pills:
                box = draw_pill(d, px, py, txt, f_pill, bg, fg, pad_x=24, pad_y=14, radius=16)
                px = box[2] + 22

            f_foot = FONTS.get("sans_reg", 22)
            draw_text_centered(
                d, self.W / 2, 916,
                "Example house: Ryecroft (fictional)  ·  Every figure traced to a real tool run",
                f_foot, AI_FLAG,
            )
            return im

        if spec.key == "closing":
            im = self.forest_bg.copy()
            d = ImageDraw.Draw(im)
            logo = render_logo_mark(152, swing_progress=smoothstep(0.0, 0.45, u), dark_tile=True)
            im.paste(logo, (self.W // 2 - 76, 128), logo)

            rise = round((1.0 - ease_out_cubic(u / 0.30)) * 22)
            f_wm = FONTS.get("serif_bold", 74)
            draw_text_centered(d, self.W / 2, 308 + rise, "room-by-room", f_wm, CREAM)

            # Hero URL CTA pill
            f_url = FONTS.get("mono_bold", 42)
            url_txt = "roombyroom.1749.io"
            uw = int(round(f_url.getlength(url_txt))) + 64
            draw_pill(d, (self.W - uw) // 2, 424 + rise, url_txt, f_url, AMBER, FOREST, pad_x=32, pad_y=16, radius=22)

            f_meta = FONTS.get("mono_bold", 26)
            draw_text_centered(
                d, self.W / 2, 538 + rise,
                "Open source  ·  MIT  ·  github.com/1749-io/room-by-room",
                f_meta, AI_FLAG,
            )

            f_tag = FONTS.get("serif_bold", 38)
            draw_text_centered(
                d, self.W / 2, 626 + rise,
                "Concepts to brief your professional team",
                f_tag, CREAM,
            )

            d.line([(self.W // 2 - 140, 710), (self.W // 2 + 140, 710)], fill=ACCENT2, width=3)

            f_ag = FONTS.get("sans_semi", 32)
            draw_text_centered(d, self.W / 2, 742 + rise, "Agents by 1749.io", f_ag, AMBER_ARC)

            f_cred = FONTS.get("sans_reg", 20)
            draw_text_centered(
                d, self.W / 2, 924,
                "Ryecroft is a fictional example house  ·  Music synthesised in Python  ·  FreeCAD, Blender, QGIS & EnergyPlus belong to their owners",
                f_cred, AI_FLAG,
            )
            return im

        # Paper editorial scenes (Scenes 2..8)
        im = self.paper_bg.copy()
        self._draw_top_bar(im, spec, global_progress)
        f_lbl = FONTS.get("sans_semi", 23)

        if spec.key == "plans":
            self._draw_split_left(
                im, u,
                headline="Plans tested for daily life",
                body="Open the kitchen-dining wall to 2.68 m and verify every walking and shopping route in CAD.",
                metric_main="756 mm -> 895 mm doorway",
                metric_sub="825 mm needed to be sure · carried through R7",
                metric_bg=ACCENT,
                flag_text="Route check passed · dining 3.65 x 4.10 m",
                flag_bg=PANEL,
                flag_fg=INK,
                call_text="FreeCAD MCP + Shapely route clearance",
            )
            vp = render_plan_wipe(self.assets, self.split_vw, self.split_vh, u, f_lbl)
            paste_stage_card(im, vp, 740, 128, 16, self.split_mask, self.split_shadow, frame_bg=GROUND)
            return im

        if spec.key == "fem":
            self._draw_split_left(
                im, u,
                headline="Two solvers on the steel beam",
                body="A 203 x 133 UB steel beam is checked across the 2.68 m opening by both PyNite and CalculiX FEM.",
                metric_main="2.30 / 2.51 mm trial beam",
                metric_sub="PyNite & CalculiX deflection · 59 MPa mid-span",
                metric_bg=FOREST,
                flag_text="TRIAL CASE · For a structural engineer",
                flag_bg=AMBER,
                flag_fg=FOREST,
                call_text="FreeCAD FEM (Gmsh + CalculiX) + PyNite",
            )
            t = ease_in_out_cubic(u)
            vp = crop_ken_burns(
                self.assets["fem-tight"], self.split_vw, self.split_vh,
                zoom=lerp(1.00, 1.14, t), fx=lerp(0.32, 0.68, t), fy=lerp(0.46, 0.56, t),
                mode="contain", pad_color=(247, 247, 247),
            )
            draw_pill(ImageDraw.Draw(vp), 18, 18, "CalculiX FEM · deformed mesh", f_lbl, FOREST, CREAM, pad_x=16, pad_y=8)
            paste_stage_card(im, vp, 740, 128, 16, self.split_mask, self.split_shadow, frame_bg=(247, 247, 247))
            return im

        if spec.key == "trees":
            self._draw_split_left(
                im, u,
                headline="Real trees, terrain and sun",
                body="Public Environment Agency LiDAR heights map neighbouring trees and September afternoon glare.",
                metric_main="18 m trees · 15:40 to 16:30",
                metric_sub="Low sun on the conservatory · Dec: no direct sun",
                metric_bg=ACCENT,
                flag_text="EA LiDAR OGL v3.0 · OSM building outlines",
                flag_bg=PANEL,
                flag_fg=INK,
                call_text="QGIS canopy profile + pvlib sun angles",
            )
            t = ease_in_out_cubic(u)
            vp = crop_ken_burns(
                self.assets["trees.jpg"], self.split_vw, self.split_vh,
                zoom=lerp(1.00, 1.18, t), fx=lerp(0.48, 0.34, t), fy=lerp(0.50, 0.54, t),
                mode="contain", pad_color=GROUND,
            )
            draw_pill(ImageDraw.Draw(vp), 18, 18, "QGIS LiDAR · group T2 up to 18.0 m", f_lbl, FOREST, CREAM, pad_x=16, pad_y=8)
            paste_stage_card(im, vp, 740, 128, 16, self.split_mask, self.split_shadow, frame_bg=GROUND)
            return im

        if spec.key == "comfort":
            vp, wipe_p = render_comfort_to_after(self.assets, self.wide_vw, self.wide_vh, u, is_vertical=False)
            stage_badge = (
                ("All-year room temperature · Biggin Hill TMYx", ACCENT, CREAM)
                if wipe_p > 0.45
                else ("Hottest & January weeks · Biggin Hill TMYx", PANEL, INK)
            )
            self._draw_wide_chrome(
                im, u,
                headline="Simulated across a full weather year",
                right_badge=stage_badge,
                pill_1=("35 °C -> 29 °C  ·  39% -> 90% comfort", ACCENT, CREAM),
                pill_2=None,
                right_note="85 h -> 8 h above 28 °C  ·  16 °C winter  ·  ~1,630 kWh/yr",
            )
            paste_stage_card(im, vp, 72, 204, 16, self.wide_mask, self.wide_shadow, frame_bg=(242, 241, 236))
            return im

        if spec.key == "wipe3":
            vp, ai_vis = render_three_stage_wipe(
                self.assets, self.wide_vw, self.wide_vh, u, f_lbl, lean=52, mode="cover",
            )
            badge = ("AI concept · checked against camera", AI_FLAG, FOREST) if ai_vis > 0.3 else ("Same camera · 3 verified stages", PANEL, INK)
            self._draw_wide_chrome(
                im, u,
                headline="From parametric CAD to sunlit concept",
                right_badge=badge,
                pill_1=("0.005 mm CAD-to-Blender transfer", FOREST, CREAM),
                pill_2=("54 parametric assets", ACCENT, CREAM),
                right_note="45 objects transferred  ·  3.65 m reads back",
            )
            paste_stage_card(im, vp, 72, 204, 16, self.wide_mask, self.wide_shadow, frame_bg=CARD)
            return im

        if spec.key == "dining":
            self._draw_wide_chrome(
                im, u,
                headline="Every piece modelled at true scale",
                right_badge=("Blender MCP · furnished camera", PANEL, INK),
                pill_1=("20 items placed  ·  3.65 m verified", FOREST, CREAM),
                pill_2=("IFC4 export", ACCENT, CREAM),
                right_note="6 chairs · 2 pendants · fireplace kept · every seat checked",
            )
            t = ease_in_out_cubic(u)
            vp = crop_ken_burns(
                self.assets["CAM-DINING-01.jpg"], self.wide_vw, self.wide_vh,
                zoom=lerp(1.00, 1.09, t), fx=lerp(0.42, 0.58, t), fy=lerp(0.52, 0.46, t),
                mode="cover",
            )
            draw_pill(ImageDraw.Draw(vp), 22, 20, "CAM-DINING-01 · Blender camera", f_lbl, FOREST, CREAM, pad_x=18, pad_y=9)
            paste_stage_card(im, vp, 72, 204, 16, self.wide_mask, self.wide_shadow, frame_bg=CARD)
            return im

        if spec.key == "pack":
            self._draw_split_left(
                im, u,
                headline="One structured handover pack",
                body="Room reviews, dimensioned PDF drawings, filterable shopping CSV and explicit design limits.",
                metric_main="Review · PDF plan · CSV",
                metric_sub="PACK-DINING-R7 · 42 working days allowance",
                metric_bg=FOREST,
                flag_text="Not a survey, structural design or compliance check",
                flag_bg=AMBER,
                flag_fg=FOREST,
                call_text="house.py · verified whole-house backup",
            )
            t = ease_in_out_cubic(u)
            vp = crop_ken_burns(
                self.assets["pack-tight"], self.split_vw, self.split_vh,
                zoom=lerp(1.00, 1.08, t), fx=0.50, fy=lerp(0.35, 0.58, t),
                mode="contain", pad_color=CARD,
            )
            paste_stage_card(im, vp, 740, 128, 16, self.split_mask, self.split_shadow, frame_bg=CARD)
            return im

        raise ValueError(f"Unknown scene key: {spec.key}")


# ---------------------------------------------------------------------------
# 9:16 Vertical Short Renderer (1080 x 1920)
# ---------------------------------------------------------------------------

class VerticalRenderer:
    W, H = 1080, 1920

    def __init__(self, assets: dict[str, Image.Image]) -> None:
        self.assets = assets
        self.scenes = SCENES_9X16
        self.total_s = self.scenes[-1].end_s
        self.paper_bg = draw_paper_backdrop(self.W, self.H, 60, 56)
        self.forest_bg = draw_forest_backdrop(self.W, self.H, 40)

        self.vw, self.vh = 936, 880
        self.mask = make_rounded_mask(self.vw, self.vh, 20)
        self.shadow = make_card_shadow(self.vw + 20, self.vh + 20, 24)

    def _draw_top_bar(self, im: Image.Image, spec: SceneSpec, progress: float) -> None:
        d = ImageDraw.Draw(im)
        d.ellipse((62, 102, 78, 118), fill=ACCENT)
        f_wm = FONTS.get("serif_bold", 30)
        d.text((92, 92), "room-by-room", font=f_wm, fill=ACCENT)

        f_tag = FONTS.get("mono_bold", 22)
        tag = f"{spec.step_label} · {spec.tool_tag}"
        tw = int(round(f_tag.getlength(tag))) + 34
        draw_pill(d, self.W - 62 - tw, 88, tag, f_tag, PANEL, INK, pad_x=17, pad_y=9, outline=RULE, outline_w=1)

        d.line([(62, 152), (self.W - 62, 152)], fill=DEEP_GROUND, width=4)
        bar_x = 62 + int(round((self.W - 124) * clamp01(progress)))
        if bar_x > 62:
            d.line([(62, 152), (bar_x, 152)], fill=ACCENT, width=5)
            d.ellipse((bar_x - 6, 146, bar_x + 6, 158), fill=ACCENT)

    def _draw_vertical_frame(
        self,
        im: Image.Image,
        u: float,
        headline: str,
        subtitle: str,
        viewport: Image.Image,
        frame_bg: tuple[int, int, int],
        metric_main: str,
        metric_sub: str,
        metric_bg: tuple[int, int, int],
        flag_text: str,
        flag_bg: tuple[int, int, int],
        flag_fg: tuple[int, int, int],
    ) -> None:
        d = ImageDraw.Draw(im)
        rise = round((1.0 - ease_out_cubic(u / 0.22)) * 20)
        x = 62
        col_w = self.W - 124

        f_head = FONTS.fit("serif_bold", headline, col_w, 58, 42)
        h_lines = wrap_text(headline, f_head, col_w)
        y = 186 + rise
        for line in h_lines[:2]:
            d.text((x, y), line, font=f_head, fill=FOREST)
            y += 68

        f_sub = FONTS.fit("sans_reg", subtitle, col_w, 30, 24)
        d.text((x, y + 6), subtitle, font=f_sub, fill=MUTED)

        # Big vertical visual stage (y = 386 .. 1286)
        paste_stage_card(im, viewport, 62, 386, 20, self.mask, self.shadow, frame_bg=frame_bg)

        # Live verified figure pill card (y = 1320 .. 1462, safely above Shorts bottom UI)
        p_rise = round((1.0 - ease_out_cubic((u - 0.06) / 0.22)) * 22)
        py = 1320 + p_rise
        ph = 138
        d.rounded_rectangle((x, py, x + col_w, py + ph), radius=20, fill=metric_bg)
        f_m1 = FONTS.fit("mono_bold", metric_main, col_w - 56, 36, 24)
        draw_text_centered(d, self.W / 2, py + 24, metric_main, f_m1, CREAM)
        f_m2 = FONTS.fit("sans_semi", metric_sub, col_w - 56, 26, 20)
        draw_text_centered(d, self.W / 2, py + 82, metric_sub, f_m2, AI_FLAG)

        # Caveat / context flag strip (y = 1480 .. 1554)
        fy = py + ph + 22
        f_fl = FONTS.fit("mono_bold", flag_text, col_w - 52, 24, 18)
        fw = int(round(f_fl.getlength(flag_text))) + 52
        draw_pill(d, (self.W - fw) // 2, fy, flag_text, f_fl, flag_bg, flag_fg, pad_x=26, pad_y=14, radius=16)

        # Subtle honesty footnote well inside mobile safe zone (leaves y=1660..1920 clear)
        f_fn = FONTS.get("sans_reg", 22)
        draw_text_centered(
            d, self.W / 2, 1618,
            "Ryecroft fictional example  ·  Concepts to brief your team",
            f_fn, MUTED,
        )

    def render_scene(self, spec: SceneSpec, local_t: float, global_progress: float) -> Image.Image:
        u = clamp01(local_t / spec.dur_s)

        if spec.key == "hook":
            im = self.forest_bg.copy()
            d = ImageDraw.Draw(im)
            logo = render_logo_mark(188, swing_progress=smoothstep(0.05, 0.55, u), dark_tile=True)
            im.paste(logo, (self.W // 2 - 94, 300), logo)

            rise = round((1.0 - ease_out_cubic(u / 0.35)) * 28)
            f_h1 = FONTS.get("serif_bold", 78)
            y = 556 + rise
            for line in ("See the renovation", "before the offer."):
                draw_text_centered(d, self.W / 2, y, line, f_h1, CREAM)
                y += 94

            rule_w = int(round(lerp(40, 260, ease_out_cubic(smoothstep(0.15, 0.58, u)))))
            d.line([(self.W // 2 - rule_w // 2, y + 26), (self.W // 2 + rule_w // 2, y + 26)], fill=AMBER, width=5)

            f_sub = FONTS.get("sans_reg", 36)
            sub_y = y + 66
            for line in ("One AI agent runs real CAD, FEM,", "LiDAR, EnergyPlus and Blender."):
                draw_text_centered(d, self.W / 2, sub_y, line, f_sub, AI_FLAG)
                sub_y += 50

            f_p = FONTS.get("mono_bold", 28)
            p_txt = "room-by-room  ·  54 parametric assets"
            pw = int(round(f_p.getlength(p_txt))) + 56
            draw_pill(d, (self.W - pw) // 2, sub_y + 56, p_txt, f_p, ACCENT, CREAM, pad_x=28, pad_y=16, radius=20)

            f_m = FONTS.get("mono_bold", 24)
            m_txt = "Open source  ·  MIT"
            mw = int(round(f_m.getlength(m_txt))) + 48
            draw_pill(d, (self.W - mw) // 2, sub_y + 144, m_txt, f_m, AMBER, FOREST, pad_x=24, pad_y=13, radius=16)

            f_fn = FONTS.get("sans_reg", 24)
            draw_text_centered(d, self.W / 2, 1560, "Ryecroft fictional example  ·  Verified tool outputs", f_fn, AI_FLAG)
            return im

        if spec.key == "closing":
            im = self.forest_bg.copy()
            d = ImageDraw.Draw(im)
            logo = render_logo_mark(180, swing_progress=smoothstep(0.0, 0.45, u), dark_tile=True)
            im.paste(logo, (self.W // 2 - 90, 286), logo)

            rise = round((1.0 - ease_out_cubic(u / 0.30)) * 22)
            f_wm = FONTS.get("serif_bold", 82)
            draw_text_centered(d, self.W / 2, 514 + rise, "room-by-room", f_wm, CREAM)

            # Giant vertical CTA pill
            f_url = FONTS.get("mono_bold", 46)
            url_txt = "roombyroom.1749.io"
            uw = int(round(f_url.getlength(url_txt))) + 72
            draw_pill(d, (self.W - uw) // 2, 654 + rise, url_txt, f_url, AMBER, FOREST, pad_x=36, pad_y=22, radius=26)

            f_meta = FONTS.get("mono_bold", 28)
            draw_text_centered(d, self.W / 2, 792 + rise, "Open source  ·  MIT", f_meta, AI_FLAG)
            draw_text_centered(d, self.W / 2, 840 + rise, "github.com/1749-io/room-by-room", FONTS.get("mono_reg", 25), AI_FLAG)

            f_tag = FONTS.get("serif_bold", 42)
            draw_text_centered(d, self.W / 2, 954 + rise, "Concepts to brief your", f_tag, CREAM)
            draw_text_centered(d, self.W / 2, 1008 + rise, "professional team", f_tag, CREAM)

            d.line([(self.W // 2 - 140, 1104), (self.W // 2 + 140, 1104)], fill=ACCENT2, width=4)

            f_ag = FONTS.get("sans_semi", 36)
            draw_text_centered(d, self.W / 2, 1146 + rise, "Agents by 1749.io", f_ag, AMBER_ARC)

            f_cr = FONTS.get("sans_reg", 22)
            draw_text_centered(d, self.W / 2, 1490, "Ryecroft is a fictional example house · Music synthesised in Python", f_cr, AI_FLAG)
            draw_text_centered(d, self.W / 2, 1524, "FreeCAD, Blender, QGIS & EnergyPlus belong to their owners", f_cr, AI_FLAG)
            return im

        # Paper editorial scenes
        im = self.paper_bg.copy()
        self._draw_top_bar(im, spec, global_progress)
        f_lbl = FONTS.get("sans_semi", 24)

        if spec.key == "plans":
            vp = render_plan_wipe(self.assets, self.vw, self.vh, u, f_lbl)
            self._draw_vertical_frame(
                im, u,
                headline="Plans tested for daily life",
                subtitle="2.68 m kitchen-dining opening & checked routes",
                viewport=vp, frame_bg=GROUND,
                metric_main="756 mm -> 895 mm doorway",
                metric_sub="825 mm needed to carry shopping safely",
                metric_bg=ACCENT,
                flag_text="FreeCAD MCP + Shapely routes",
                flag_bg=PANEL, flag_fg=INK,
            )
            return im

        if spec.key == "fem":
            t = ease_in_out_cubic(u)
            vp = crop_ken_burns(
                self.assets["fem-tight"], self.vw, self.vh,
                zoom=lerp(1.00, 1.15, t), fx=lerp(0.30, 0.70, t), fy=0.50,
                mode="contain", pad_color=(247, 247, 247),
            )
            draw_pill(ImageDraw.Draw(vp), 18, 18, "CalculiX FEM · 203 x 133 UB", f_lbl, FOREST, CREAM, pad_x=16, pad_y=9)
            self._draw_vertical_frame(
                im, u,
                headline="Two solvers on the beam",
                subtitle="PyNite and CalculiX check the 2.68 m opening",
                viewport=vp, frame_bg=(247, 247, 247),
                metric_main="2.30 / 2.51 mm trial beam",
                metric_sub="59 MPa mid-span · PyNite & CalculiX FEM",
                metric_bg=FOREST,
                flag_text="TRIAL CASE · For a structural engineer",
                flag_bg=AMBER, flag_fg=FOREST,
            )
            return im

        if spec.key == "trees":
            t = ease_in_out_cubic(u)
            vp = crop_ken_burns(
                self.assets["trees.jpg"], self.vw, self.vh,
                zoom=lerp(1.00, 1.22, t), fx=lerp(0.48, 0.32, t), fy=0.52,
                mode="contain", pad_color=GROUND,
            )
            draw_pill(ImageDraw.Draw(vp), 18, 18, "EA LiDAR · T2 up to 18.0 m", f_lbl, FOREST, CREAM, pad_x=16, pad_y=9)
            self._draw_vertical_frame(
                im, u,
                headline="Real trees and low sun",
                subtitle="Public LiDAR heights and September glare angles",
                viewport=vp, frame_bg=GROUND,
                metric_main="18 m trees · 15:40 to 16:30",
                metric_sub="21 Sept sun check · Dec: no direct sun",
                metric_bg=ACCENT,
                flag_text="QGIS + pvlib · EA LiDAR OGL v3.0",
                flag_bg=PANEL, flag_fg=INK,
            )
            return im

        if spec.key == "comfort":
            vp, wipe_p = render_comfort_to_after(self.assets, self.vw, self.vh, u, is_vertical=True)
            sub = "All-year room temperatures (Jan to Dec)" if wipe_p > 0.45 else "EnergyPlus before & after conservatory rebuild"
            self._draw_vertical_frame(
                im, u,
                headline="Full-year thermal comfort",
                subtitle=sub,
                viewport=vp, frame_bg=(242, 241, 236),
                metric_main="35 °C -> 29 °C · 39% -> 90% comfort",
                metric_sub="85 h -> 8 h above 28 °C · ~1,630 kWh/yr",
                metric_bg=ACCENT,
                flag_text="EnergyPlus · 16 °C winter average heated",
                flag_bg=PANEL, flag_fg=INK,
            )
            return im

        if spec.key == "wipe3":
            vp, ai_vis = render_three_stage_wipe(
                self.assets, self.vw, self.vh, u, f_lbl, lean=36, mode="cover",
            )
            flag_txt = "AI concept photo · checked against camera" if ai_vis > 0.3 else "Same camera · FreeCAD -> Blender -> AI"
            flag_bg = AI_FLAG if ai_vis > 0.3 else PANEL
            self._draw_vertical_frame(
                im, u,
                headline="CAD to Blender to concept",
                subtitle="One camera carried cleanly through three stages",
                viewport=vp, frame_bg=CARD,
                metric_main="0.005 mm CAD-to-Blender transfer",
                metric_sub="54 parametric assets · 45 IFC4 objects",
                metric_bg=FOREST,
                flag_text=flag_txt,
                flag_bg=flag_bg, flag_fg=FOREST,
            )
            return im

        if spec.key == "dining":
            t = ease_in_out_cubic(u)
            vp = crop_ken_burns(
                self.assets["CAM-DINING-01.jpg"], self.vw, self.vh,
                zoom=lerp(1.00, 1.10, t), fx=lerp(0.38, 0.56, t), fy=0.50,
                mode="cover",
            )
            draw_pill(ImageDraw.Draw(vp), 18, 18, "CAM-DINING-01 · Blender camera", f_lbl, FOREST, CREAM, pad_x=16, pad_y=9)
            self._draw_vertical_frame(
                im, u,
                headline="Modelled at true scale",
                subtitle="Every chair, pendant and opening verified",
                viewport=vp, frame_bg=CARD,
                metric_main="20 items · 3.65 m verified",
                metric_sub="6 chairs · 2 pendants · fireplace kept",
                metric_bg=FOREST,
                flag_text="Blender MCP · IFC4 model export",
                flag_bg=PANEL, flag_fg=INK,
            )
            return im

        if spec.key == "pack":
            t = ease_in_out_cubic(u)
            vp = crop_ken_burns(
                self.assets["pack-tight"], self.vw, self.vh,
                zoom=lerp(1.00, 1.09, t), fx=0.50, fy=lerp(0.32, 0.56, t),
                mode="contain", pad_color=CARD,
            )
            self._draw_vertical_frame(
                im, u,
                headline="Ready to brief your team",
                subtitle="Structured review, PDF drawing and schedule",
                viewport=vp, frame_bg=CARD,
                metric_main="Review · PDF plan · CSV",
                metric_sub="PACK-DINING-R7 · 42 working days allowance",
                metric_bg=FOREST,
                flag_text="Not a survey or structural design",
                flag_bg=AMBER, flag_fg=FOREST,
            )
            return im

        raise ValueError(f"Unknown scene key: {spec.key}")


# ---------------------------------------------------------------------------
# Frame timeline compositor (smooth beat-locked editorial transitions)
# ---------------------------------------------------------------------------

def render_frame_at(renderer: LandscapeRenderer | VerticalRenderer, t: float) -> Image.Image:
    scenes = renderer.scenes
    total = renderer.total_s
    t_clamped = max(0.0, min(total - 1e-6, t))
    progress = t_clamped / total

    idx = 0
    for i, sc in enumerate(scenes):
        if sc.start_s <= t_clamped < sc.end_s:
            idx = i
            break
    else:
        idx = len(scenes) - 1

    sc = scenes[idx]
    local_t = t_clamped - sc.start_s
    cur = renderer.render_scene(sc, local_t, progress)

    # Smooth 0.34 s cross-dissolve across scene boundaries (zero harsh flash cuts)
    xfade = 0.34
    if idx > 0 and local_t < xfade:
        prev_sc = scenes[idx - 1]
        prev = renderer.render_scene(prev_sc, prev_sc.dur_s, progress)
        alpha = ease_in_out_cubic(local_t / xfade)
        return Image.blend(prev, cur, alpha)

    # Gentle fade-in on very first 0.25 s and soft settle on final 0.25 s
    if t_clamped < 0.25:
        alpha = ease_out_cubic(t_clamped / 0.25)
        base = Image.new("RGB", (renderer.W, renderer.H), FOREST)
        return Image.blend(base, cur, alpha)

    return cur


# ---------------------------------------------------------------------------
# Pure-Python 48 kHz Stereo Architectural Soundtrack (wave + math)
# ---------------------------------------------------------------------------

def midi_hz(m: int) -> float:
    return 440.0 * (2.0 ** ((m - 69) / 12.0))


def synth_soundtrack(wav_path: Path, scenes: list[SceneSpec], duration_s: float) -> None:
    """Synthesise a clean, warm D-major minimalist marimba & electric-piano score at 95 BPM."""
    n_samples = int(round(duration_s * SAMPLE_RATE))
    left = array("f", [0.0]) * n_samples
    right = array("f", [0.0]) * n_samples

    cache: dict[tuple, array] = {}
    two_pi = 2.0 * math.pi

    def get_marimba(midi: int, dur_s: float) -> array:
        key = ("marimba", midi, round(dur_s * 1000))
        if key in cache:
            return cache[key]
        f = midi_hz(midi)
        w1 = two_pi * f / SAMPLE_RATE
        w4 = two_pi * (f * 4.0) / SAMPLE_RATE
        n = int(dur_s * SAMPLE_RATE)
        atk = max(1, int(0.003 * SAMPLE_RATE))
        d1 = 1.0 / (0.24 * SAMPLE_RATE)
        d4 = 1.0 / (0.032 * SAMPLE_RATE)
        buf = array("f", [0.0]) * n
        for i in range(n):
            env = (i / atk) if i < atk else 1.0
            s = math.sin(w1 * i) * math.exp(-i * d1) + 0.24 * math.sin(w4 * i) * math.exp(-i * d4)
            buf[i] = env * s
        cache[key] = buf
        return buf

    def get_epiano(midi: int, dur_s: float) -> array:
        key = ("epiano", midi, round(dur_s * 1000))
        if key in cache:
            return cache[key]
        f = midi_hz(midi)
        w = two_pi * f / SAMPLE_RATE
        n = int(dur_s * SAMPLE_RATE)
        atk = max(1, int(0.006 * SAMPLE_RATE))
        rel = max(1, int(0.08 * SAMPLE_RATE))
        dm = 1.0 / (0.16 * SAMPLE_RATE)
        dd = 1.0 / (0.62 * SAMPLE_RATE)
        buf = array("f", [0.0]) * n
        for i in range(n):
            env = (i / atk) if i < atk else 1.0
            if i > n - rel:
                env *= (n - i) / rel
            mod = 0.65 * math.exp(-i * dm) * math.sin(2.0 * w * i)
            buf[i] = env * math.sin(w * i + mod) * math.exp(-i * dd)
        cache[key] = buf
        return buf

    def get_bass(midi: int, dur_s: float) -> array:
        key = ("bass", midi, round(dur_s * 1000))
        if key in cache:
            return cache[key]
        f = midi_hz(midi)
        w = two_pi * f / SAMPLE_RATE
        n = int(dur_s * SAMPLE_RATE)
        atk = max(1, int(0.012 * SAMPLE_RATE))
        rel = max(1, int(0.09 * SAMPLE_RATE))
        dd = 1.0 / (0.85 * SAMPLE_RATE)
        buf = array("f", [0.0]) * n
        for i in range(n):
            env = (i / atk) if i < atk else 1.0
            if i > n - rel:
                env *= (n - i) / rel
            s = math.sin(w * i) + 0.22 * math.sin(2.0 * w * i)
            buf[i] = env * math.tanh(1.15 * s) * math.exp(-i * dd)
        cache[key] = buf
        return buf

    def get_pad_chord(midis: tuple[int, ...], dur_s: float) -> array:
        key = ("pad", midis, round(dur_s * 1000))
        if key in cache:
            return cache[key]
        n = int(dur_s * SAMPLE_RATE)
        atk = max(1, int(0.42 * SAMPLE_RATE))
        rel = max(1, int(0.65 * SAMPLE_RATE))
        freqs = []
        for idx_m, m in enumerate(midis):
            f0 = midi_hz(m)
            det = 3.5 + idx_m * 0.6
            freqs.append(two_pi * f0 * (2.0 ** (-det / 1200.0)) / SAMPLE_RATE)
            freqs.append(two_pi * f0 * (2.0 ** (det / 1200.0)) / SAMPLE_RATE)
        scale = 1.0 / max(1, len(freqs))
        buf = array("f", [0.0]) * n
        for i in range(n):
            env = (i / atk) if i < atk else 1.0
            if i > n - rel:
                env *= (n - i) / rel
            acc = 0.0
            for w in freqs:
                acc += math.sin(w * i) + 0.18 * math.sin(2.0 * w * i)
            buf[i] = env * acc * scale
        cache[key] = buf
        return buf

    def get_bell(midi: int, dur_s: float) -> array:
        key = ("bell", midi, round(dur_s * 1000))
        if key in cache:
            return cache[key]
        f = midi_hz(midi)
        w1 = two_pi * f / SAMPLE_RATE
        w2 = two_pi * (f * 2.756) / SAMPLE_RATE
        n = int(dur_s * SAMPLE_RATE)
        atk = max(1, int(0.003 * SAMPLE_RATE))
        rel = max(1, int(0.35 * SAMPLE_RATE))
        d1 = 1.0 / (1.35 * SAMPLE_RATE)
        d2 = 1.0 / (0.55 * SAMPLE_RATE)
        buf = array("f", [0.0]) * n
        for i in range(n):
            env = (i / atk) if i < atk else 1.0
            if i > n - rel:
                env *= (n - i) / rel
            buf[i] = env * (math.sin(w1 * i) * math.exp(-i * d1) + 0.24 * math.sin(w2 * i) * math.exp(-i * d2))
        cache[key] = buf
        return buf

    def get_tick() -> array:
        key = ("tick",)
        if key in cache:
            return cache[key]
        n = int(0.028 * SAMPLE_RATE)
        atk = max(1, int(0.0015 * SAMPLE_RATE))
        d1 = 1.0 / (0.0055 * SAMPLE_RATE)
        buf = array("f", [0.0]) * n
        phase = 0.0
        for i in range(n):
            env = (i / atk) if i < atk else 1.0
            freq = 1480.0 * math.exp(-i / (0.007 * SAMPLE_RATE)) + 520.0
            phase += two_pi * freq / SAMPLE_RATE
            buf[i] = env * math.sin(phase) * math.exp(-i * d1)
        cache[key] = buf
        return buf

    def mix_in(buf: array, t_s: float, gain: float, pan: float = 0.0) -> None:
        start = int(round(t_s * SAMPLE_RATE))
        if start >= n_samples:
            return
        m = min(len(buf), n_samples - start)
        if m <= 0:
            return
        gl = gain * math.sqrt((1.0 - pan) * 0.5)
        gr = gain * math.sqrt((1.0 + pan) * 0.5)
        for j in range(m):
            s = buf[j]
            k = start + j
            left[k] += s * gl
            right[k] += s * gr

    # D major progression matching compose.py: Dmaj9, Bm7, Gmaj7, Aadd9
    chords = [
        ((62, 66, 69, 76), 38),
        ((59, 62, 66, 69), 35),
        ((55, 59, 62, 66), 43),
        ((57, 61, 64, 71), 45),
    ]
    closing_start_s = scenes[-1].start_s
    total_bars = int(math.ceil(closing_start_s / BAR))

    for b in range(total_bars):
        t0 = b * BAR
        notes, root = chords[b % len(chords)]

        # Warm sustaining pad across each bar
        pad_dur = min(BAR + 0.45, max(0.5, closing_start_s + 0.4 - t0))
        mix_in(get_pad_chord(notes, pad_dur), t0, 0.22, pan=0.0)

        # Gentle electric-piano chord pulse on beats 0 and 2.5
        for beat_off, g_ep in ((0.0, 0.14), (2.5, 0.10)):
            et = t0 + beat_off * BEAT
            if et < closing_start_s - 0.15:
                for i_n, midi in enumerate(notes):
                    pan = (-0.38, -0.12, 0.14, 0.40)[i_n]
                    mix_in(get_epiano(midi, 0.85), et + i_n * 0.012, g_ep, pan=pan)

        # Architectural marimba eighth-note pulse (subtle syncopated cadence)
        arp = (notes[0], notes[2], notes[1], notes[3], notes[2], notes[3], notes[1], notes[2])
        for step, midi in enumerate(arp):
            mt = t0 + step * (BEAT * 0.5)
            if mt >= closing_start_s - 0.08:
                break
            vel = 0.145 if step in (0, 3, 6) else 0.095
            pan = -0.28 if step % 2 == 0 else 0.28
            mix_in(get_marimba(midi + 12, 0.42), mt, vel, pan=pan)

        # Soft sub-bass foundation after bar 0
        if b >= 1:
            for b_off, b_dur, b_note in ((0.0, 0.95, root), (2.5, 0.72, root + 7)):
                bt = t0 + b_off * BEAT
                if bt < closing_start_s - 0.15:
                    mix_in(get_bass(b_note, b_dur), bt, 0.24, pan=0.0)

    # Soft architectural transition ticks right on every scene cut and wipe onset
    tick_buf = get_tick()
    for sc in scenes[1:]:
        mix_in(tick_buf, sc.start_s, 0.14, pan=0.08)
        if sc.key == "plans":
            mix_in(tick_buf, sc.start_s + sc.dur_s * 0.08, 0.10, pan=-0.15)
        elif sc.key == "comfort":
            mix_in(tick_buf, sc.start_s + sc.dur_s * 0.36, 0.10, pan=-0.12)
        elif sc.key == "wipe3":
            mix_in(tick_buf, sc.start_s + sc.dur_s * 0.16, 0.11, pan=-0.20)
            mix_in(tick_buf, sc.start_s + sc.dur_s * 0.50, 0.11, pan=0.20)
            mix_in(tick_buf, sc.start_s + sc.dur_s * 0.84, 0.12, pan=0.0)

    # Warm closing D add9 chord + gentle chime on closing card (echoing closing.py)
    rem = max(0.8, duration_s - closing_start_s - 0.05)
    mix_in(get_pad_chord((50, 57, 62, 66, 69, 76), rem), closing_start_s, 0.30, pan=0.0)
    mix_in(get_bass(38, min(1.8, rem)), closing_start_s, 0.22, pan=0.0)
    mix_in(get_bell(74, min(2.6, rem)), closing_start_s + 0.04, 0.17, pan=-0.10)
    mix_in(get_bell(81, min(2.4, rem)), closing_start_s + 0.24, 0.11, pan=0.14)

    # Soft fade-in (80 ms), clean fade-out (450 ms), warm headroom glue & peak norm to -3 dBFS
    fade_in = int(0.08 * SAMPLE_RATE)
    fade_out = int(0.45 * SAMPLE_RATE)
    peak = 1e-6
    for i in range(n_samples):
        g = 1.0
        if i < fade_in:
            g = i / fade_in
        elif i > n_samples - fade_out:
            g = (n_samples - i) / fade_out
        lv = math.tanh(left[i] * 1.15) * g
        rv = math.tanh(right[i] * 1.15) * g
        left[i] = lv
        right[i] = rv
        a = abs(lv) if abs(lv) >= abs(rv) else abs(rv)
        if a > peak:
            peak = a

    norm = 0.707 / peak  # -3.0 dBFS clean headroom before FFmpeg loudness mastering
    pcm = array("h", [0]) * (n_samples * 2)
    for i in range(n_samples):
        pcm[i * 2] = max(-32767, min(32767, int(round(left[i] * norm * 32767.0))))
        pcm[i * 2 + 1] = max(-32767, min(32767, int(round(right[i] * norm * 32767.0))))

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# FFmpeg discovery, loudness mastering & MP4 encoding
# ---------------------------------------------------------------------------

def _ffmpeg_supports_mp4_h264(exe: str) -> bool:
    try:
        out = subprocess.check_output(
            [exe, "-hide_banner", "-encoders"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
        )
        return ("libx264" in out) and (" aac " in out)
    except Exception:
        return False


def find_ffmpeg(explicit: str | None = None) -> tuple[str, bool]:
    """Locate FFmpeg: explicit -> PATH -> imageio-ffmpeg -> Playwright bundle.

    Returns (executable_path, supports_h264_aac).
    """
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    env_ff = os.environ.get("FFMPEG_BINARY")
    if env_ff:
        candidates.append(env_ff)
    which_ff = shutil.which("ffmpeg")
    if which_ff:
        candidates.append(which_ff)

    # Try imageio-ffmpeg if installed in this Python environment
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]
        candidates.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass

    # Playwright bundled FFmpeg locations (Windows + macOS/Linux)
    pw_globs = [
        os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright\ffmpeg-*\ffmpeg*.exe"),
        str(Path.home() / ".cache" / "ms-playwright" / "ffmpeg-*" / "ffmpeg*"),
        str(Path.home() / "Library" / "Caches" / "ms-playwright" / "ffmpeg-*" / "ffmpeg*"),
    ]
    for pattern in pw_globs:
        for match in sorted(glob(pattern), reverse=True):
            if os.path.isfile(match):
                candidates.append(match)

    seen: set[str] = set()
    fallback: str | None = None
    for cand in candidates:
        norm = os.path.normpath(cand)
        if norm in seen or not os.path.isfile(norm):
            continue
        seen.add(norm)
        if _ffmpeg_supports_mp4_h264(norm):
            return norm, True
        if fallback is None:
            fallback = norm

    if fallback is not None:
        return fallback, False
    raise FileNotFoundError(
        "FFmpeg not found. Install FFmpeg on PATH or run with `uv run --with pillow --with imageio-ffmpeg`."
    )


def measure_lufs(ffmpeg: str, media_path: Path) -> tuple[float | None, float | None]:
    """Measure integrated LUFS and true peak (dBTP) using FFmpeg ebur128."""
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(media_path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    i_vals = re.findall(r"^\s+I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", proc.stderr, flags=re.MULTILINE)
    tp_vals = re.findall(r"^\s+Peak:\s+(-?\d+(?:\.\d+)?)\s+dBFS", proc.stderr, flags=re.MULTILINE)
    lufs = float(i_vals[-1]) if i_vals else None
    peak = float(tp_vals[-1]) if tp_vals else None
    return lufs, peak


def master_audio_m4a(ffmpeg: str, wav_path: Path, m4a_path: Path, duration_s: float) -> tuple[float | None, float | None]:
    """Master WAV to AAC 192k targeting -14 LUFS and true peak well below -1 dBTP."""
    measured, _ = measure_lufs(ffmpeg, wav_path)
    gain_db = (-14.0 - measured) if measured is not None else 0.0
    gain_db = max(-12.0, min(12.0, gain_db))

    af = (
        f"volume={gain_db:.2f}dB,"
        f"alimiter=limit=0.78:attack=2:release=60:level=false,"
        f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad=whole_dur={duration_s:.4f}"
    )
    subprocess.run(
        [
            ffmpeg, "-v", "error", "-y",
            "-i", str(wav_path),
            "-af", af,
            "-t", f"{duration_s:.4f}",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE),
            str(m4a_path),
        ],
        check=True,
    )
    return measure_lufs(ffmpeg, m4a_path)


def render_mp4(
    ffmpeg: str,
    renderer: LandscapeRenderer | VerticalRenderer,
    out_mp4: Path,
    label: str,
) -> dict[str, object]:
    """Render frames directly into FFmpeg, synthesise & master audio, and mux MP4."""
    total_frames = int(round(renderer.total_s * FPS))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="rbr_short_") as tmp:
        tmp_dir = Path(tmp)
        pic_mp4 = tmp_dir / "video.mp4"
        wav_path = tmp_dir / "score.wav"
        m4a_path = tmp_dir / "score.m4a"

        print(f"[{label}] Synthesising 48 kHz stereo score ({renderer.total_s:.2f} s at {BPM:.0f} BPM)...")
        synth_soundtrack(wav_path, renderer.scenes, renderer.total_s)
        lufs, true_peak = master_audio_m4a(ffmpeg, wav_path, m4a_path, renderer.total_s)
        print(f"[{label}] Audio mastered: {lufs} LUFS, peak {true_peak} dBFS")

        print(f"[{label}] Rendering {total_frames} frames ({renderer.W}x{renderer.H} @ {FPS} fps)...")
        cmd = [
            ffmpeg, "-v", "error", "-y",
            "-f", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{renderer.W}x{renderer.H}",
            "-r", str(FPS),
            "-i", "pipe:0",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "18",
            "-profile:v", "high",
            "-level", "4.1",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(pic_mp4),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None
        try:
            for f_idx in range(total_frames):
                t = f_idx / FPS
                frame = render_frame_at(renderer, t)
                proc.stdin.write(frame.tobytes())
                if (f_idx + 1) % 180 == 0 or f_idx + 1 == total_frames:
                    print(f"[{label}]   frame {f_idx + 1}/{total_frames} ({100.0 * (f_idx + 1) / total_frames:.0f}%)")
        finally:
            proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg video encode failed with exit code {ret}")

        # Mux final MP4 with faststart for instant browser/X/YouTube playback
        subprocess.run(
            [
                ffmpeg, "-v", "error", "-y",
                "-i", str(pic_mp4),
                "-i", str(m4a_path),
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-c", "copy",
                "-shortest",
                "-movflags", "+faststart",
                str(out_mp4),
            ],
            check=True,
        )

    final_lufs, final_peak = measure_lufs(ffmpeg, out_mp4)
    size_bytes = out_mp4.stat().st_size
    return {
        "path": out_mp4,
        "width": renderer.W,
        "height": renderer.H,
        "fps": FPS,
        "frames": total_frames,
        "duration_s": total_frames / FPS,
        "size_bytes": size_bytes,
        "lufs": final_lufs,
        "peak_dbfs": final_peak,
    }


# ---------------------------------------------------------------------------
# 4x3 Timestamped Contact Sheet Generator (decoded from the final MP4!)
# ---------------------------------------------------------------------------

def build_contact_sheet(
    ffmpeg: str,
    mp4_path: Path,
    sheet_path: Path,
    scenes: list[SceneSpec],
    duration_s: float,
    tile_w: int,
    tile_h: int,
) -> Path:
    """Decode 12 evenly spaced frames from the encoded MP4 into a 4x3 QA sheet."""
    cols, rows = 4, 3
    n_tiles = cols * rows
    pad = 22
    header_h = 84
    label_h = 34
    sheet_w = pad + cols * (tile_w + pad)
    sheet_h = header_h + pad + rows * (tile_h + label_h + pad)

    sheet = Image.new("RGB", (sheet_w, sheet_h), GROUND)
    d = ImageDraw.Draw(sheet)

    size_mb = mp4_path.stat().st_size / (1024.0 * 1024.0)
    f_title = FONTS.get("serif_bold", 28)
    f_meta = FONTS.get("mono_reg", 18)
    f_lbl = FONTS.get("mono_bold", 16)

    d.rectangle((0, 0, sheet_w, header_h), fill=FOREST)
    d.text((pad, 16), f"QA Contact Sheet  ·  {mp4_path.name}", font=f_title, fill=CREAM)
    d.text(
        (pad, 52),
        f"Duration {duration_s:.2f} s  ·  {size_mb:.2f} MB  ·  Decoded directly from encoded MP4 ({cols}x{rows})",
        font=f_meta,
        fill=AI_FLAG,
    )

    for idx in range(n_tiles):
        ts = ((idx + 0.5) / n_tiles) * duration_s
        raw_png = subprocess.check_output(
            [
                ffmpeg, "-v", "error",
                "-ss", f"{ts:.3f}",
                "-i", str(mp4_path),
                "-frames:v", "1",
                "-f", "image2pipe",
                "-vcodec", "png",
                "pipe:1",
            ]
        )
        tile = Image.open(BytesIO(raw_png)).convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)

        col = idx % cols
        row = idx // cols
        x = pad + col * (tile_w + pad)
        y = header_h + pad + row * (tile_h + label_h + pad)

        sc_name = scenes[-1].key
        for sc in scenes:
            if sc.start_s <= ts < sc.end_s:
                sc_name = sc.key
                break

        d.rectangle((x - 1, y - 1, x + tile_w + 1, y + tile_h + label_h + 1), fill=CARD, outline=RULE, width=1)
        d.rectangle((x, y, x + tile_w, y + label_h), fill=PANEL)
        d.text((x + 10, y + 7), f"#{idx + 1:02d}  {ts:05.2f} s  ·  {sc_name}", font=f_lbl, fill=INK)
        sheet.paste(tile, (x, y + label_h))

    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(sheet_path, "PNG", optimize=True)
    return sheet_path


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render 16:9 and 9:16 Room by Room launch shorts from verified Ryecroft assets."
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(r"C:\work\media\room-by-room-launch"),
        help="Output directory for rendered MP4s and QA contact sheets (never inside Git).",
    )
    parser.add_argument(
        "--assets",
        type=Path,
        default=ASSETS_DIR,
        help="Directory holding the verified Ryecroft film assets.",
    )
    parser.add_argument(
        "--format",
        choices=("both", "16x9", "9x16"),
        default="both",
        help="Which aspect ratio(s) to render.",
    )
    parser.add_argument(
        "--ffmpeg",
        type=str,
        default=None,
        help="Optional explicit path to an FFmpeg binary with libx264 and aac.",
    )
    parser.add_argument(
        "--no-contact-sheets",
        action="store_true",
        help="Skip generating 4x3 QA contact sheets from the encoded MP4s.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    ffmpeg, has_h264 = find_ffmpeg(args.ffmpeg)
    print(f"Using FFmpeg: {ffmpeg} (libx264+aac={has_h264})")
    if not has_h264:
        print(
            "ERROR: Found FFmpeg binary lacks libx264/aac MP4 encoders (Playwright's bundled "
            "ffmpeg only supports VP9/WebM). Install full FFmpeg on PATH or run via:\n"
            "  uv run --with pillow --with imageio-ffmpeg python examples/ryecroft-film/shorts/render_shorts.py",
            file=sys.stderr,
        )
        return 2

    assets = load_assets(args.assets)
    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, object]] = []

    if args.format in ("both", "16x9"):
        r16 = LandscapeRenderer(assets)
        mp4_16 = out_dir / "room-by-room-teaser-16x9.mp4"
        info = render_mp4(ffmpeg, r16, mp4_16, "16x9")
        if not args.no_contact_sheets:
            sheet_16 = build_contact_sheet(
                ffmpeg, mp4_16, out_dir / "teaser-16x9-contact.png",
                r16.scenes, float(info["duration_s"]), tile_w=448, tile_h=252,
            )
            info["contact_sheet"] = sheet_16
        results.append(info)

    if args.format in ("both", "9x16"):
        r9 = VerticalRenderer(assets)
        mp4_9 = out_dir / "room-by-room-short-9x16.mp4"
        info = render_mp4(ffmpeg, r9, mp4_9, "9x16")
        if not args.no_contact_sheets:
            sheet_9 = build_contact_sheet(
                ffmpeg, mp4_9, out_dir / "short-9x16-contact.png",
                r9.scenes, float(info["duration_s"]), tile_w=324, tile_h=576,
            )
            info["contact_sheet"] = sheet_9
        results.append(info)

    print("\nRender summary:")
    for info in results:
        size_mb = int(info["size_bytes"]) / (1024.0 * 1024.0)
        print(
            f"  {info['path']}  ({info['width']}x{info['height']} @ {info['fps']} fps, "
            f"{info['duration_s']:.2f} s, {size_mb:.2f} MB, "
            f"{info['lufs']} LUFS, peak {info['peak_dbfs']} dBFS)"
        )
        if "contact_sheet" in info:
            print(f"    contact sheet: {info['contact_sheet']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
