"""Unified static site generator for https://roombyroom.1749.io/.

Reuses reviewed example visuals, models and handover archives from the repository
without adding binary bloat to Git. Renders PDF drawings via PyMuPDF and creates
the 1200x630 Open Graph card via Pillow at build time.
"""

from __future__ import annotations

import argparse
import csv
from hashlib import sha256
from html import escape
import json
import math
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
import zipfile

try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from room_by_room.ergonomics import audit_ergonomics, render_ergonomics_svg
from room_by_room.parametric import compile_house
from room_by_room.parametric.ifc4 import export_ifc4
from room_by_room.pricing import estimate_renovation_budget, render_budget_svg

SITE_SRC = ROOT / "site"
BRAND_SVG = ROOT / "docs" / "brand" / "room-by-room.svg"
PARAMETRIC_DEMO_DIR = ROOT / "examples" / "parametric-demo"
PARAMETRIC_RENDERS_DIR = PARAMETRIC_DEMO_DIR / "renders"
RYECROFT_ASSETS = ROOT / "examples" / "ryecroft-film" / "film" / "assets"
RYECROFT_THUMB = ROOT / "examples" / "ryecroft-film" / "publish" / "thumbnail.jpg"
ORCHARD_DIR = ROOT / "examples" / "conservatory"
ORCHARD_REF = ORCHARD_DIR / "reference"
ALDER_DIR = ROOT / "examples" / "furnished-room"
ALDER_REF = ALDER_DIR / "reference"

GALLERY_PREFERRED_ORDER = (
    "maple-cottage",
    "maple-cottage-fixed",
    "willow-terrace",
    "brooklyn-brownstone",
    "studio-flat-loft",
    "accessible-bathroom",
)

DEFAULT_BASE_URL = "https://roombyroom.1749.io/"
CUSTOM_DOMAIN = "roombyroom.1749.io"
GITHUB_REPO = "https://github.com/1749-io/room-by-room"
YOUTUBE_ID = "-4anR28Lqd8"

RYECROFT_FILES = (
    "cons-cad.jpg",
    "cons-blender.jpg",
    "cons-photo.jpg",
    "CAM-DINING-01.jpg",
    "CAM-KITCHEN-01.jpg",
    "photo-dining.jpg",
    "photo-kitchen.jpg",
    "after.jpg",
    "fem.jpg",
    "solver.jpg",
    "comfort.jpg",
    "cons-choice.jpg",
    "trees.jpg",
    "existing-plan.jpg",
    "proposed-plan.jpg",
    "plan-cons.jpg",
    "existing-iso.jpg",
    "blender-top.jpg",
    "programme.jpg",
    "armchair.jpg",
    "door-choice.jpg",
    "pack-start.jpg",
    "pack-review.jpg",
)

ALDER_PACKS = (
    ("room-review", "Room review", "Room decisions, check evidence and open survey holds"),
    ("drawing", "Library drawing", "Occupied CAD layout, door swing and drawing key"),
    ("shopping", "Shopping schedule", "Selected products, finishes, links and quantities"),
    ("homeowner-presentation", "Homeowner presentation", "Presentation slides and printable homeowner edition"),
    ("architect-pack", "Architect pack", "Design brief, CAD drawing, assumptions and register"),
    ("buyer-brief", "Buyer brief", "Purchase requirements, allowances and outstanding checks"),
    ("decorator-finishes", "Decorator finishes", "Surface-by-surface paint and timber finish instructions"),
    ("cost-schedule", "Editable cost schedule", "Excel workbook with cost allowances and live formulas"),
    ("programme", "Programme", "Phased work sequence, lead times and dependencies"),
)

GUIDE_ORDER = (
    "start",
    "layout",
    "furnish",
    "conservatory",
    "whole-house",
    "handover",
    "freecad-blender-mcp",
    "ai-interior-design-open-source",
    "floor-plan-to-3d",
    "structural-wall-removal",
    "us-imperial-renovation-workflow",
    "kitchen-island-and-diner-clearances",
    "accessible-bathroom-wetroom-planning",
    "small-studio-apartment-layout",
    "rooftop-solar-and-garden-shade",
    "home-renovation-budget-and-contingency",
    "room-ergonomics-and-code-clearances",
    "lighting-and-electrical-layout-guide",
    "plumbing-drainage-falls-and-ventilation",
    "ifc4-bim-export-from-floor-plan",
    "rightmove-zillow-floor-plan-to-3d",
    "uk-permitted-development-and-party-wall-guide",
    "architectural-revision-diff-and-change-control",
)

CATALOGUE_JSON = ROOT / "skills" / "blender-interiors" / "scripts" / "room_assets" / "catalogue.json"


def _normalise_base(base_url: str) -> str:
    clean = base_url.strip()
    if not clean.endswith("/"):
        clean += "/"
    return clean


def _load_font(size: int, *, serif: bool = False, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates: list[str] = []
    if serif and bold:
        candidates = [
            "georgiab.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
            "C:/Windows/Fonts/georgiab.ttf",
        ]
    elif serif:
        candidates = [
            "georgia.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
            "C:/Windows/Fonts/georgia.ttf",
        ]
    elif bold:
        candidates = [
            "segoeuib.ttf",
            "arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
        ]
    else:
        candidates = [
            "segoeui.ttf",
            "arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
        ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def generate_og_card(dest: Path) -> None:
    """Create a 1200x630 Open Graph preview card combining brand banner and 3-stage Ryecroft triptych."""
    width, height = 1200, 630
    img = Image.new("RGB", (width, height), "#163c32")
    draw = ImageDraw.Draw(img)

    # Subtle architectural outer frame and warm brass accent rule
    draw.rectangle((18, 18, width - 19, height - 19), outline="#2c5d4e", width=2)
    draw.rectangle((18, 18, width - 19, 25), fill="#c88a3b")

    # Geometric floor-plan emblem (matching docs/brand/room-by-room.svg)
    bx, by, bs = 52, 54, 72
    draw.rounded_rectangle((bx, by, bx + bs, by + bs), radius=10, fill="#0f2b24", outline="#c88a3b", width=2)
    draw.line([(bx + 15, by + 56), (bx + 15, by + 15), (bx + 57, by + 15), (bx + 57, by + 56), (bx + 44, by + 56)], fill="#fffdf8", width=4)
    draw.line([(bx + 15, by + 56), (bx + 29, by + 56)], fill="#fffdf8", width=4)
    draw.line([(bx + 36, by + 15), (bx + 36, by + 33), (bx + 57, by + 33)], fill="#fffdf8", width=3)
    draw.line([(bx + 29, by + 56), (bx + 29, by + 42)], fill="#e7aa68", width=3)
    draw.arc((bx + 15, by + 42, bx + 43, by + 70), start=270, end=360, fill="#e7aa68", width=2)

    font_brand = _load_font(44, serif=True, bold=True)
    font_sub = _load_font(26, serif=False, bold=False)
    font_tag = _load_font(18, serif=False, bold=True)
    font_pill = _load_font(17, serif=False, bold=True)
    font_foot = _load_font(19, serif=False, bold=False)

    draw.text((142, 50), "Room by Room", fill="#fffdf8", font=font_brand)
    draw.text((144, 102), "OPEN-SOURCE AI RENOVATION TOOLKIT  ·  MIT LICENCE", fill="#e9b974", font=font_tag)
    draw.text(
        (52, 152),
        "The AI architect that checks the physics before it renders the room.",
        fill="#e6efe9",
        font=font_sub,
    )

    # 3-stage Ryecroft triptych panels
    panels = (
        (RYECROFT_ASSETS / "cons-cad.jpg", "1. FREECAD CAD"),
        (RYECROFT_ASSETS / "cons-blender.jpg", "2. BLENDER 3D"),
        (RYECROFT_ASSETS / "cons-photo.jpg", "3. VERIFIED AI PHOTO"),
    )
    panel_w, panel_h = 344, 290
    gap = 32
    start_x = 52
    top_y = 216

    for idx, (src_path, label) in enumerate(panels):
        px = start_x + idx * (panel_w + gap)
        # Card backdrop
        draw.rounded_rectangle((px - 4, top_y - 4, px + panel_w + 4, top_y + panel_h + 4), radius=10, fill="#c88a3b" if idx == 2 else "#2b5b4c")
        with Image.open(src_path) as raw:
            rgb = raw.convert("RGB")
            # Centre-crop to panel aspect ratio
            target_ratio = panel_w / panel_h
            src_ratio = rgb.width / rgb.height
            if src_ratio > target_ratio:
                new_w = int(rgb.height * target_ratio)
                left = (rgb.width - new_w) // 2
                rgb = rgb.crop((left, 0, left + new_w, rgb.height))
            else:
                new_h = int(rgb.width / target_ratio)
                top = (rgb.height - new_h) // 2
                rgb = rgb.crop((0, top, rgb.width, top + new_h))
            resized = rgb.resize((panel_w, panel_h), Image.Resampling.LANCZOS)
            img.paste(resized, (px, top_y))

        # Bottom label pill over panel
        draw.rectangle((px, top_y + panel_h - 38, px + panel_w, top_y + panel_h), fill="#0f2b24")
        draw.text((px + 14, top_y + panel_h - 30), label, fill="#fffdf8" if idx < 2 else "#f4c887", font=font_pill)

        # Subtle connector arrow between panels
        if idx < 2:
            ax = px + panel_w + 8
            ay = top_y + panel_h // 2
            draw.polygon([(ax, ay - 9), (ax + 16, ay), (ax, ay + 9)], fill="#e9b974")

    # Footer bar
    draw.line([(52, 540), (width - 52, 540)], fill="#2b5b4c", width=2)
    draw.text(
        (52, 558),
        "FreeCAD · Blender · Shapely · EnergyPlus · QGIS · CalculiX · PyNite · IfcOpenShell",
        fill="#bdd0c6",
        font=font_foot,
    )
    draw.text((926, 558), "roombyroom.1749.io", fill="#f4c887", font=font_pill)

    img.save(dest, "PNG", optimize=True)


def render_pdf_to_png(pdf_path: Path, png_path: Path, target_width: int = 1600) -> None:
    """Render page 1 of a PDF drawing into a crisp PNG using PyMuPDF (no Poppler required)."""
    with pymupdf.open(pdf_path) as doc:
        page = doc.load_page(0)
        scale = target_width / max(page.rect.width, 1.0)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        pix.save(str(png_path))


def build_orchard_survey_svg(survey: dict, samples: dict[str, dict[str, str]]) -> str:
    """Generate the real Orchard Fold tree-canopy and June solar ray SVG plan."""
    def xy(x: float, y: float) -> tuple[float, float]:
        return 214.0 + 24.0 * x, 140.0 - 24.0 * y

    parts = [
        '<svg class="survey-svg" viewBox="0 0 460 400" role="img" '
        'aria-label="Orchard Fold site plan showing the garden room, field maple, apple tree and June sun directions">',
        "<title>Orchard Fold solar ray and tree canopy survey plan</title>",
        '<rect x="0" y="0" width="460" height="400" fill="#fbfaf5"/>',
        '<rect x="214" y="53.6" width="129.6" height="86.4" fill="#fffdf8" stroke="#163c32" stroke-width="2"/>',
        '<text x="225" y="77" fill="#163c32" font-size="13" font-weight="600">Garden room (5.4 x 3.6 m)</text>',
        '<text x="404" y="38" fill="#163c32" font-size="13" font-weight="700">&uarr; N</text>',
    ]
    for tree in survey["trees"]:
        cx, cy = xy(tree["east"], tree["north"])
        r = tree["radius"] * 24.0
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#b7c8a6" fill-opacity="0.72" stroke="#4a6648" stroke-width="1.5"/>')
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.4" fill="#163c32"/>')

    seat = survey["seat_eye_m"][:2]
    sx, sy = xy(seat[0], seat[1])
    for hour, row in samples.items():
        az = math.radians(float(row["sun_azimuth_deg"]))
        tx, ty = xy(seat[0] + 8.0 * math.sin(az), seat[1] + 8.0 * math.cos(az))
        parts.append(f'<path d="M{sx:.1f} {sy:.1f} L{tx:.1f} {ty:.1f}" stroke="#a65a2d" stroke-width="2.5" stroke-dasharray="6 4"/>')
        parts.append(f'<text x="{tx - 16:.1f}" y="{ty + 18:.1f}" fill="#a65a2d" font-size="12" font-weight="700">{escape(hour)} BST</text>')

    parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="4.5" fill="#a65a2d"/>')
    parts.append('<text x="298" y="102" fill="#a65a2d" font-size="12" font-weight="700">Reading seat</text>')
    parts.append('<text x="24" y="282" fill="#1f332c" font-size="12" font-weight="600">West field maple · 8.5 m</text>')
    parts.append('<text x="256" y="366" fill="#1f332c" font-size="12" font-weight="600">Garden apple · 5.3 m</text>')
    parts.append("</svg>")
    return "".join(parts)


def _json_ld_script(payload: dict) -> str:
    # Escape closing script tags defensively inside JSON-LD
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/ld+json">{raw}</script>'


def _breadcrumbs_ld(base_url: str, crumbs: list[tuple[str, str]]) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": idx,
                "name": name,
                "item": base_url + rel_path if not rel_path.startswith("http") else rel_path,
            }
            for idx, (name, rel_path) in enumerate(crumbs, start=1)
        ],
    }


def _minify_css(css_text: str) -> str:
    """Safely strip CSS comments and redundant whitespace while preserving strings and calc()."""
    out: list[str] = []
    i = 0
    n = len(css_text)
    in_str: str | None = None
    while i < n:
        ch = css_text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(css_text[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and css_text[i + 1] == "*":
            end = css_text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        out.append(ch)
        i += 1
    no_comments = "".join(out)
    # Collapse runs of whitespace to single spaces while preserving quoted strings
    tokens: list[str] = []
    for part in re.split(r'("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')', no_comments):
        if part.startswith(('"', "'")):
            tokens.append(part)
        else:
            collapsed = re.sub(r"\s+", " ", part)
            collapsed = re.sub(r"\s*([{};,])\s*", r"\1", collapsed)
            collapsed = re.sub(r";}", "}", collapsed)
            tokens.append(collapsed)
    return "".join(tokens).strip() + "\n"


def _optimise_site_images(stage: Path) -> tuple[set[str], set[str]]:
    """Generate compressed WebP display images (<=1280px) and card thumbnails (<=740px).

    Keeps original PNG/JPG files intact for direct links, Open Graph and archives.
    Returns sets of stage-relative POSIX paths for available full WebP and thumb WebP files.
    """
    webp_rel_set: set[str] = set()
    thumb_rel_set: set[str] = set()
    dirs = (stage / "assets" / "ryecroft", stage / "orchard", stage / "alder")
    for folder in dirs:
        if not folder.is_dir():
            continue
        for src in sorted(folder.iterdir()):
            if not src.is_file() or src.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
                continue
            full_dest = src.with_suffix(".webp")
            thumb_dest = src.with_name(f"{src.stem}-thumb.webp")
            with Image.open(src) as im:
                im.load()
                if im.mode not in ("RGB", "RGBA"):
                    im = im.convert("RGBA" if "transparency" in im.info else "RGB")
                # Full display WebP (capped at 1280px wide)
                full_im = im
                if im.width > 1280:
                    ratio = 1280 / im.width
                    full_im = im.resize((1280, max(1, round(im.height * ratio))), Image.Resampling.LANCZOS)
                full_im.save(full_dest, format="WEBP", quality=76, method=6)
                # Card thumbnail WebP (capped at 740px wide)
                thumb_im = im
                if im.width > 740:
                    ratio = 740 / im.width
                    thumb_im = im.resize((740, max(1, round(im.height * ratio))), Image.Resampling.LANCZOS)
                thumb_im.save(thumb_dest, format="WEBP", quality=74, method=6)
            webp_rel_set.add(full_dest.relative_to(stage).as_posix())
            thumb_rel_set.add(thumb_dest.relative_to(stage).as_posix())
    return webp_rel_set, thumb_rel_set


def _resolve_stage_rel(page_file: Path, stage: Path, url: str) -> str | None:
    if not url or url.startswith(("http://", "https://", "data:", "mailto:", "#", "/")):
        return None
    clean = url.split("#", 1)[0].split("?", 1)[0]
    try:
        resolved = (page_file.parent / clean).resolve()
        return resolved.relative_to(stage.resolve()).as_posix()
    except (OSError, ValueError):
        return None


def _swap_to_webp(url: str, *, use_thumb: bool, page_file: Path, stage: Path, webp_rel_set: set[str], thumb_rel_set: set[str]) -> str:
    rel = _resolve_stage_rel(page_file, stage, url)
    if not rel or not re.search(r"\.(png|jpe?g)$", rel, re.IGNORECASE):
        return url
    stem_rel = re.sub(r"\.(png|jpe?g)$", "", rel, flags=re.IGNORECASE)
    if use_thumb and f"{stem_rel}-thumb.webp" in thumb_rel_set:
        return re.sub(r"\.(png|jpe?g)(?=[?#]|$)", "-thumb.webp", url, flags=re.IGNORECASE)
    if f"{stem_rel}.webp" in webp_rel_set:
        return re.sub(r"\.(png|jpe?g)(?=[?#]|$)", ".webp", url, flags=re.IGNORECASE)
    return url


def _optimise_html_tree(stage: Path, webp_rel_set: set[str], thumb_rel_set: set[str]) -> None:
    """Upgrade rendered HTML display images and video posters to WebP with async decoding."""
    img_re = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
    video_poster_re = re.compile(r'(<video\b[^>]*\bposter=")([^"]+)(")', re.IGNORECASE)
    data_src_re = re.compile(r'(\bdata-(?:cad|blender|photo)-src=")([^"]+)(")', re.IGNORECASE)
    src_attr_re = re.compile(r'(\bsrc=")([^"]+)(")', re.IGNORECASE)
    card_media_re = re.compile(r'(<div\b[^>]*class="[^"]*\bcard-media\b[^"]*"[^>]*>\s*)(<img\b[^>]*>)', re.IGNORECASE)

    for html_file in sorted(stage.rglob("*.html")):
        rel = html_file.relative_to(stage).as_posix()
        if rel.startswith("3d-gallery/") and rel.endswith("/viewer_3d.html"):
            continue
        html = html_file.read_text(encoding="utf-8")

        # Mark images directly inside .card-media as thumbnail candidates
        html = card_media_re.sub(
            lambda m: m.group(1) + (m.group(2) if "data-thumb=" in m.group(2) else m.group(2)[:-1] + ' data-thumb="1">'),
            html,
        )

        def _rewrite_img(match: re.Match[str]) -> str:
            tag = match.group(0)
            use_thumb = 'data-thumb="1"' in tag
            if use_thumb:
                tag = tag.replace(' data-thumb="1"', "").replace('data-thumb="1"', "")
            m_src = src_attr_re.search(tag)
            if m_src:
                old_url = m_src.group(2)
                new_url = _swap_to_webp(
                    old_url,
                    use_thumb=use_thumb,
                    page_file=html_file,
                    stage=stage,
                    webp_rel_set=webp_rel_set,
                    thumb_rel_set=thumb_rel_set,
                )
                if new_url != old_url:
                    tag = tag[: m_src.start(2)] + new_url + tag[m_src.end(2) :]
            if "decoding=" not in tag.lower():
                tag = tag[:-1] + ' decoding="async">'
            is_eager = (
                "fetchpriority=" in tag.lower()
                or "data-stage-before" in tag
                or "data-stage-after" in tag
                or "brand-logo" in tag
                or "guide-hero-img" in tag
            )
            if not is_eager and "loading=" not in tag.lower():
                tag = tag[:-1] + ' loading="lazy">'
            return tag

        html = img_re.sub(_rewrite_img, html)
        html = video_poster_re.sub(
            lambda m: m.group(1)
            + _swap_to_webp(
                m.group(2),
                use_thumb=False,
                page_file=html_file,
                stage=stage,
                webp_rel_set=webp_rel_set,
                thumb_rel_set=thumb_rel_set,
            )
            + m.group(3),
            html,
        )
        html = data_src_re.sub(
            lambda m: m.group(1)
            + _swap_to_webp(
                m.group(2),
                use_thumb=False,
                page_file=html_file,
                stage=stage,
                webp_rel_set=webp_rel_set,
                thumb_rel_set=thumb_rel_set,
            )
            + m.group(3),
            html,
        )
        html_file.write_text(html, encoding="utf-8", newline="\n")


def _render_base(
    template: str,
    *,
    title: str,
    description: str,
    canonical_url: str,
    og_image: str,
    root_prefix: str,
    content: str,
    json_ld_obj: dict,
    og_type: str = "website",
    active_nav: str = "",
    robots_meta: str = "",
    extra_head: str = "",
    extra_scripts: str = "",
) -> str:
    nav_flags = {
        "nav_cases": ' aria-current="page"' if active_nav == "cases" else "",
        "nav_gallery": ' aria-current="page"' if active_nav == "gallery" else "",
        "nav_playground": ' aria-current="page"' if active_nav == "playground" else "",
        "nav_guides": ' aria-current="page"' if active_nav == "guides" else "",
        "nav_downloads": ' aria-current="page"' if active_nav == "downloads" else "",
    }
    html = template
    replacements = {
        "{{title}}": escape(title),
        "{{description}}": escape(description),
        "{{canonical_url}}": escape(canonical_url),
        "{{og_type}}": escape(og_type),
        "{{og_image}}": escape(og_image),
        "{{robots_meta}}": robots_meta,
        "{{extra_head}}": extra_head,
        "{{json_ld}}": _json_ld_script(json_ld_obj),
        "{{content}}": content,
        "{{extra_scripts}}": extra_scripts,
        **nav_flags,
    }
    for key, val in replacements.items():
        html = html.replace(key, val)
    # Expand {{root}} across both base shell and injected content
    html = html.replace("{{root}}", root_prefix)
    return html


def _load_guides() -> list[dict]:
    guides: list[dict] = []
    for slug in GUIDE_ORDER:
        path = SITE_SRC / "guides" / f"{slug}.json"
        guides.append(json.loads(path.read_text(encoding="utf-8-sig")))
    return guides


def _build_guide_card(guide: dict, *, href_prefix: str) -> str:
    return (
        f'<article class="card" data-guide-card data-category="{escape(guide["category"])}">'
        f'<div class="card-media">'
        f'<img src="{{{{root}}}}{escape(guide["hero_image"])}" width="740" height="440" loading="lazy" decoding="async" data-thumb="1" alt="{escape(guide["hero_alt"])}">'
        f'<span class="card-tag">{escape(guide["category"])} · {escape(guide["reading_time"])}</span>'
        f"</div>"
        f'<div class="card-body">'
        f'<h3><a href="{escape(href_prefix + guide["slug"] + ".html")}" style="text-decoration:none;color:inherit;">{escape(guide["title"])}</a></h3>'
        f'<p>{escape(guide["summary"])}</p>'
        f'<div class="card-footer">'
        f'<a href="{escape(href_prefix + guide["slug"] + ".html")}">Read guide</a>'
        f"<span>&rarr;</span>"
        f"</div></div></article>"
    )


def _render_guide_page(guide: dict, guides_by_slug: dict[str, dict]) -> str:
    toc_items = "".join(
        f'<li><a href="#{escape(sec["id"])}">{escape(sec["heading"])}</a></li>'
        for sec in guide["sections"]
    )
    toc_items += '<li><a href="#checklist">Verification checklist</a></li>'
    toc_items += '<li><a href="#faq">Frequently asked questions</a></li>'

    sections_html = "\n".join(
        f'<section id="{escape(sec["id"])}"><h2>{escape(sec["heading"])}</h2>{sec["body_html"]}</section>'
        for sec in guide["sections"]
    )

    checklist_html = "".join(f"<li>{escape(item)}</li>" for item in guide["checklist"])
    faq_html = "".join(
        f'<details class="faq-item"><summary>{escape(f["q"])}</summary><p>{escape(f["a"])}</p></details>'
        for f in guide["faqs"]
    )

    related_cards = "".join(
        _build_guide_card(guides_by_slug[rel], href_prefix="")
        for rel in guide.get("related", [])
        if rel in guides_by_slug
    )

    return f"""
<section class="page-hero">
  <div class="container">
    <nav class="breadcrumbs" aria-label="Breadcrumb">
      <a href="{{{{root}}}}index.html">Home</a>
      <span aria-hidden="true">/</span>
      <a href="index.html">Guides</a>
      <span aria-hidden="true">/</span>
      <span aria-current="page">{escape(guide["title"])}</span>
    </nav>
    <div class="eyebrow">{escape(guide["category"])} Guide · {escape(guide["reading_time"])}</div>
    <h1>{escape(guide["title"])}</h1>
    <p class="lead">{escape(guide["summary"])}</p>
  </div>
</section>

<section class="section section-alt">
  <div class="container guide-layout">
    <article class="guide-article">
      <figure style="margin-top:0;">
        <img class="guide-hero-img" src="{{{{root}}}}{escape(guide["hero_image"])}" fetchpriority="high" decoding="async" alt="{escape(guide["hero_alt"])}">
        <figcaption>{escape(guide["hero_caption"])}</figcaption>
      </figure>

      {sections_html}

      <section id="checklist">
        <h2>Verification checklist</h2>
        <p>Confirm every gate below before moving on to the next stage or sharing drawings with tradespeople:</p>
        <ul class="checklist">{checklist_html}</ul>
      </section>

      <section id="faq">
        <h2>Frequently asked questions</h2>
        <div class="faq-list">{faq_html}</div>
      </section>
    </article>

    <aside class="guide-sidebar" aria-label="Guide navigation">
      <div class="toc-card">
        <h3>On this page</h3>
        <ul class="toc-list">{toc_items}</ul>
      </div>
      <div class="toc-card" style="background:var(--sage);">
        <h3>Try it live</h3>
        <p style="font-size:0.88rem;color:var(--muted);margin-bottom:0.85rem;">Test room clearances in your browser or build a tailored brief prompt for your AI agent.</p>
        <a class="btn btn-primary btn-sm" href="{{{{root}}}}playground/index.html" style="width:100%;">Open Playground</a>
      </div>
    </aside>
  </div>
</section>

<section class="section">
  <div class="container">
    <div class="section-head">
      <div>
        <div class="eyebrow">Keep Reading</div>
        <h2>Related renovation guides</h2>
      </div>
      <a class="btn btn-secondary btn-sm" href="index.html">All {len(guides_by_slug)} Guides &rarr;</a>
    </div>
    <div class="grid-3">{related_cards}</div>
  </div>
</section>
"""


def _build_legacy_redirect(
    template: str,
    *,
    title: str,
    description: str,
    canonical_url: str,
    og_image: str,
    target_rel: str,
    target_label: str,
) -> str:
    extra_head = (
        f'<meta http-equiv="refresh" content="0; url={escape(target_rel)}">'
        f"<script>(function(){{var h=window.location.hash||'';"
        f"window.location.replace({json.dumps(target_rel)}+h);}})();</script>"
    )
    content = f"""
<section class="page-hero">
  <div class="container narrow" style="padding-block:3rem;">
    <div class="eyebrow">Moved Permanently</div>
    <h1>{escape(target_label)} has a new home</h1>
    <p class="lead">Redirecting you automatically to the updated interactive study. If your browser does not jump right away, use the button below.</p>
    <div class="btn-row" style="margin-top:1.4rem;">
      <a class="btn btn-primary" href="{escape(target_rel)}">Open {escape(target_label)} &rarr;</a>
      <a class="btn btn-secondary" href="index.html">Room by Room Homepage</a>
    </div>
  </div>
</section>
"""
    ld = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": title,
        "description": description,
        "url": canonical_url,
    }
    return _render_base(
        template,
        title=title,
        description=description,
        canonical_url=canonical_url,
        og_image=og_image,
        root_prefix="",
        content=content,
        json_ld_obj=ld,
        robots_meta='<meta name="robots" content="noindex,follow">',
        extra_head=extra_head,
    )


def _discover_parametric_specs() -> list[Path]:
    """Discover all *.json specs in examples/parametric-demo in deterministic showcase order."""
    all_specs = {p.stem: p for p in sorted(PARAMETRIC_DEMO_DIR.glob("*.json"))}
    ordered: list[Path] = []
    for slug in GALLERY_PREFERRED_ORDER:
        if slug in all_specs:
            ordered.append(all_specs.pop(slug))
    for slug in sorted(all_specs):
        ordered.append(all_specs[slug])
    return ordered


def _compile_gallery_models(gallery_dir: Path) -> list[dict]:
    """Compile every parametric demo JSON into _site/3d-gallery/<slug>/ and return metadata."""
    items: list[dict] = []
    for spec_path in _discover_parametric_specs():
        slug = spec_path.stem
        spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
        model_out = gallery_dir / slug
        manifest = compile_house(spec, model_out)
        shutil.copyfile(spec_path, model_out / "house_spec.json")

        # Copy pre-rendered Blender 5.3.0 EEVEE studio isometric cutaway WebP when present
        cutaway_src = PARAMETRIC_RENDERS_DIR / f"{slug}-cutaway.webp"
        has_cutaway = cutaway_src.is_file()
        cutaway_rel = ""
        if has_cutaway:
            shutil.copyfile(cutaway_src, model_out / "cutaway.webp")
            cutaway_rel = f"{slug}/cutaway.webp"

        # Export ISO-10303-21 IFC4 BIM (.ifc) directly into _site/3d-gallery/<slug>.ifc
        ifc_path = gallery_dir / f"{slug}.ifc"
        ifc_summary = export_ifc4(spec, ifc_path, timestamp="2026-12-19T00:00:00")
        ifc_counts = dict(ifc_summary.get("counts", {}))
        ifc_walls = int(ifc_counts.get("walls", 0))
        ifc_doors = int(ifc_counts.get("doors", 0))
        ifc_windows = int(ifc_counts.get("windows", 0))
        ifc_entities = int(ifc_counts.get("entities", 0))
        ifc_badge = (
            f"IFC4 BIM · {ifc_walls} {'wall' if ifc_walls == 1 else 'walls'} · "
            f"{ifc_doors} {'door' if ifc_doors == 1 else 'doors'}"
        )
        if ifc_windows > 0:
            ifc_badge += f" · {ifc_windows} {'window' if ifc_windows == 1 else 'windows'}"
        ifc_badge += f" ({ifc_entities} entities)"

        # Run deterministic ergonomic and building-code pre-check and write ergonomics.svg beside plan.svg
        erg_audit = audit_ergonomics(spec)
        (model_out / "ergonomics.svg").write_text(
            render_ergonomics_svg(erg_audit),
            encoding="utf-8",
            newline="\n",
        )
        erg_counts = dict(erg_audit.get("summary_counts", {}))
        erg_score = int(erg_audit.get("livability_score", 0))
        erg_grade = str(erg_audit.get("grade", ""))
        status_order = {"fail": 0, "advisory": 1, "pass": 2}
        active_erg_checks = sorted(
            [c for c in erg_audit.get("checks", []) if c.get("status") != "not_applicable"],
            key=lambda c: status_order.get(str(c.get("status", "")), 9),
        )
        erg_checks_payload = [
            {
                "id": str(c.get("id", "")),
                "title": str(c.get("title", "")),
                "status": str(c.get("status", "")),
                "measured_mm": c.get("measured_mm"),
                "measured_value": str(c.get("measured_value", "")),
                "measured_formatted": str(c.get("measured_formatted", "")),
                "target": str(c.get("target", "")),
                "finding": str(c.get("finding", "")),
                "recommendation": str(c.get("recommendation", "")),
            }
            for c in active_erg_checks
        ]

        # Mark embedded iframe viewer_3d.html as noindex so search engines index /3d-gallery/ itself
        viewer_file = model_out / "viewer_3d.html"
        viewer_html = viewer_file.read_text(encoding="utf-8")
        if 'name="robots"' not in viewer_html:
            viewer_html = viewer_html.replace(
                "<title>",
                '<meta name="robots" content="noindex,follow"/>\n<title>',
                1,
            )
            viewer_file.write_text(viewer_html, encoding="utf-8", newline="\n")

        route_entries = list(manifest.get("route_results", {}).values())
        strictest = None
        if route_entries:
            # Prioritise restricted routes, then smallest tested_mm, then first entry
            def _route_sort_key(r: dict) -> tuple[int, float]:
                status_rank = 0 if r.get("status") == "restricted" else (1 if r.get("status") == "fits" else 2)
                tested = r.get("tested_mm")
                return (status_rank, float(tested) if tested is not None else 1e9)

            strictest = sorted(route_entries, key=_route_sort_key)[0]

        if strictest is None:
            strictest_status = "measure"
            route_kpi = "No routes"
        else:
            strictest_status = str(strictest.get("status") or "measure")
            tag = "FITS" if strictest_status == "fits" else ("RESTRICTED" if strictest_status == "restricted" else "CHECK")
            tested_fmt = strictest.get("tested_formatted")
            if tested_fmt and tested_fmt not in {"not evaluated", "n/a"}:
                route_kpi = f"{tested_fmt} {tag}"
            else:
                route_kpi = f"{strictest.get('required_formatted', '')} target".strip()

        room_count = len(manifest.get("rooms", []))
        item_count = int(manifest.get("item_count", 0))
        house_name = str(manifest["house_name"])
        option_name = str(manifest["option_name"])
        if slug == "maple-cottage":
            pill_label = "Maple Cottage (Before)"
        elif slug == "maple-cottage-fixed":
            pill_label = "Maple Cottage (Fixed)"
        else:
            pill_label = house_name

        items.append(
            {
                "slug": slug,
                "house_name": house_name,
                "option_name": option_name,
                "display_title": f"{house_name}: {option_name}",
                "pill_label": pill_label,
                "basis": str(manifest.get("basis", "")),
                "market": str(manifest.get("market", "UK")),
                "units": str(manifest.get("units", "metric")),
                "currency": str(manifest.get("currency", "GBP")),
                "market_badge": f"{manifest.get('market', 'UK')} · {str(manifest.get('units', 'metric')).capitalize()} ({manifest.get('currency', 'GBP')})",
                "total_area_formatted": str(manifest.get("total_area_formatted", "")),
                "total_cost_formatted": str(manifest.get("total_cost_formatted", "")),
                "rooms_summary": f"{room_count} {'room' if room_count == 1 else 'rooms'} · {item_count} items",
                "ifc_file": f"{slug}.ifc",
                "ifc_counts": ifc_counts,
                "ifc_badge": ifc_badge,
                "has_cutaway": has_cutaway,
                "cutaway_rel": cutaway_rel,
                "strictest_status": strictest_status,
                "route_kpi": route_kpi,
                "livability_score": erg_score,
                "livability_grade": erg_grade,
                "livability_kpi": f"{erg_score} / 100",
                "ergonomics_summary_counts": erg_counts,
                "ergonomics_caveat": str(erg_audit.get("caveat", "")),
                "ergonomics_checks": erg_checks_payload,
                "routes": [
                    {
                        "id": r.get("id", ""),
                        "name": r.get("name", ""),
                        "status": r.get("status", "measure"),
                        "required_formatted": r.get("required_formatted", ""),
                        "tested_formatted": r.get("tested_formatted", ""),
                        "beside": r.get("beside") or "",
                    }
                    for r in route_entries
                ],
            }
        )
    return items


def _livability_pill_class(score: int, fail_count: int) -> str:
    if score >= 90 and fail_count == 0:
        return "pill-pass"
    if score >= 75:
        return "pill-warn"
    return "pill-fail"


def _render_gallery_ergonomics_counts(counts: dict[str, int]) -> str:
    return (
        f'<span class="pill pill-pass">{int(counts.get("pass", 0))} Pass</span>'
        f'<span class="pill pill-warn">{int(counts.get("advisory", 0))} Advisory</span>'
        f'<span class="pill pill-fail">{int(counts.get("fail", 0))} Fail</span>'
        f'<span class="pill">{int(counts.get("not_applicable", 0))} N/A</span>'
    )


def _render_gallery_ergonomics_findings(checks: list[dict]) -> str:
    if not checks:
        return '<div class="verdict-row"><span>No active ergonomic checks triggered</span><span class="pill">INFO</span></div>'
    blocks: list[str] = []
    for chk in checks:
        status = str(chk.get("status", "pass"))
        cls = "pill-pass" if status == "pass" else ("pill-fail" if status == "fail" else "pill-warn")
        tag = "PASS" if status == "pass" else ("FAIL" if status == "fail" else "ADVISORY")
        meas_fmt = str(chk.get("measured_formatted") or chk.get("measured_value") or "n/a")
        meas_mm = chk.get("measured_mm")
        mm_suffix = ""
        if isinstance(meas_mm, (int, float)) and meas_mm > 0 and "mm" not in meas_fmt.lower():
            mm_suffix = f" ({round(meas_mm):,} mm)"
        blocks.append(
            f'<article class="ergo-finding-card is-{escape(status)}">'
            '<div class="ergo-finding-head">'
            f'<div><strong>{escape(str(chk.get("title", "")))}</strong>'
            f'<div class="ergo-finding-target">Target: {escape(str(chk.get("target", "")))}</div></div>'
            f'<span class="pill {cls}">{tag}</span>'
            "</div>"
            f'<div class="ergo-finding-measure">Measured: <code>{escape(meas_fmt)}{escape(mm_suffix)}</code></div>'
            f'<p class="ergo-finding-text">{escape(str(chk.get("finding", "")))}</p>'
            f'<p class="ergo-finding-rec"><strong>Recommendation:</strong> {escape(str(chk.get("recommendation", "")))}</p>'
            "</article>"
        )
    return "".join(blocks)


def _render_gallery_route_cards(routes: list[dict]) -> str:
    if not routes:
        return '<div class="verdict-row"><span>No walking journeys defined</span><span class="pill">INFO</span></div>'
    blocks: list[str] = []
    for r in routes:
        status = r.get("status", "measure")
        cls = "pill-pass" if status == "fits" else ("pill-fail" if status == "restricted" else "pill-warn")
        tag = "FITS" if status == "fits" else ("RESTRICTED" if status == "restricted" else "CHECK")
        tested = r.get("tested_formatted") or ""
        req = r.get("required_formatted") or ""
        beside = r.get("beside") or ""
        if tested and tested not in {"not evaluated", "n/a"}:
            meta = f"Tested <strong>{escape(tested)}</strong> vs {escape(req)} target"
            if beside:
                meta += f" · pinch beside {escape(beside)}"
        else:
            meta = f"Target {escape(req)} clear (install Shapely for live evaluation)"
        blocks.append(
            '<div class="gallery-route-card">'
            f'<div class="gallery-route-head"><strong>{escape(r.get("name", ""))}</strong><span class="pill {cls}">{tag}</span></div>'
            f'<div class="gallery-route-meta">{meta}</div>'
            "</div>"
        )
    return "".join(blocks)


def _build_gallery_card(item: dict, *, on_home: bool = False) -> str:
    slug = item["slug"]
    status = item["strictest_status"]
    pill_cls = "pill-pass" if status == "fits" else ("pill-fail" if status == "restricted" else "pill-warn")
    has_cutaway = bool(item.get("has_cutaway"))
    if has_cutaway:
        img_src = f"{{{{root}}}}3d-gallery/{slug}/cutaway.webp" if on_home else f"{slug}/cutaway.webp"
        media_cls = "card-media"
        img_tag = (
            f'<img src="{img_src}" width="1280" height="800" loading="lazy" decoding="async" '
            f'alt="Blender 5.3 studio isometric cutaway render for {escape(item["display_title"])}">'
        )
        card_tag = "Blender 5.3 Cutaway · 3D + IFC4"
    else:
        img_src = f"{{{{root}}}}3d-gallery/{slug}/plan.svg" if on_home else f"{slug}/plan.svg"
        media_cls = "card-media contain"
        img_tag = (
            f'<img src="{img_src}" loading="lazy" decoding="async" '
            f'alt="Dimensioned 2D architectural plan for {escape(item["display_title"])}">'
        )
        card_tag = item["market_badge"]
    if on_home:
        action = f'<a href="{{{{root}}}}3d-gallery/index.html#{escape(slug)}">Orbit in 3D Viewer</a><span>&rarr;</span>'
    else:
        action = (
            f'<button type="button" class="btn btn-secondary btn-sm" data-gallery-pick="{escape(slug)}" data-gallery-scroll>'
            "Load in 3D Viewer &uarr;</button>"
            f'<a href="{escape(slug)}/viewer_3d.html" target="_blank" rel="noopener">Fullscreen &nearr;</a>'
        )
    card_id = "" if on_home else f' id="{escape(slug)}"'
    erg_score = int(item.get("livability_score", 0))
    erg_fails = int(item.get("ergonomics_summary_counts", {}).get("fail", 0))
    erg_cls = _livability_pill_class(erg_score, erg_fails)
    ifc_block = ""
    if not on_home:
        ifc_block = (
            '<div class="card-ifc-block">'
            f'<div class="card-ifc-meta">{escape(item["ifc_badge"])}</div>'
            f'<a class="btn btn-pine btn-sm card-ifc-btn" href="{escape(slug)}.ifc" download="{escape(slug)}.ifc">'
            "Download IFC4 BIM (.ifc) &darr;</a>"
            '<p class="card-ifc-caption">Opens in FreeCAD BIM, Revit, ArchiCAD &amp; Bonsai (validated with IfcOpenShell).</p>'
            "</div>"
        )
    return (
        f'<article class="card"{card_id}>'
        f'<div class="{media_cls}">'
        f"{img_tag}"
        f'<span class="card-tag">{escape(card_tag)}</span>'
        "</div>"
        '<div class="card-body">'
        f'<div class="card-stat">{escape(item["total_area_formatted"])} · {escape(item["total_cost_formatted"])} · {escape(item["market"])}</div>'
        f'<h3>{escape(item["pill_label"])}</h3>'
        f'<p>{escape(item["option_name"])}. '
        f'<span class="pill {erg_cls}" style="margin-top:0.35rem;">Livability {escape(item["livability_kpi"])}</span> '
        f'<span class="pill {pill_cls}" style="margin-top:0.35rem;">{escape(item["route_kpi"])}</span></p>'
        f"{ifc_block}"
        f'<div class="card-footer">{action}</div>'
        "</div></article>"
    )


def _recover_alder_zips(downloads_dir: Path) -> None:
    sys.path.insert(0, str(ALDER_DIR))
    try:
        from select_component import recover  # type: ignore[import-not-found]
    finally:
        sys.path.pop(0)

    catalogue = json.loads((ALDER_REF / "components.json").read_text(encoding="utf-8"))
    expected_keys = {key for key, _, _ in ALDER_PACKS}
    if expected_keys != set(catalogue["components"]):
        raise ValueError("Alder Cottage pack definitions do not match components.json")

    archive = ALDER_REF / "Alder-Cottage-furnished-handover.zip"
    for key, _, _ in ALDER_PACKS:
        (downloads_dir / f"Alder-Cottage-{key}.zip").write_bytes(recover(archive, catalogue, key))
    shutil.copyfile(archive, downloads_dir / archive.name)


def _clean_llms_text(text: str) -> str:
    """Guarantee plain Markdown prose with zero em dashes."""
    return str(text).replace("\u2014", ", ")


def _build_llms_files(
    *,
    base: str,
    guides: list[dict],
    gallery_items: list[dict],
    orchard_results: dict,
) -> tuple[str, str]:
    """Generate llmstxt.org compliant /llms.txt and comprehensive /llms-full.txt."""
    from room_by_room import mcp_server

    mcp_tools = list(mcp_server.TOOLS)
    mcp_prompts = list(getattr(mcp_server, "PROMPTS", []))
    catalogue = json.loads(CATALOGUE_JSON.read_text(encoding="utf-8-sig"))
    assets: dict[str, dict] = dict(catalogue.get("assets", {}))

    tool_names_csv = ", ".join(f"`{t['name']}`" for t in mcp_tools)

    # --- 1. Concise /llms.txt (llmstxt.org specification) ---
    llms_lines: list[str] = [
        "# Room by Room",
        "",
        "> Open-source AI home renovation toolkit (MIT licence) connecting coding agents (Claude Code, Codex, Cursor, Antigravity) to FreeCAD, Blender, Shapely, NetworkX, QGIS, pvlib, EnergyPlus, PyNite, CalculiX and IfcOpenShell so every floor plan, door swing, steel beam, lighting grid, drainage run and thermal comfort metric is verified before rendering.",
        "",
        "Room by Room keeps private house models local, supports Metric (mm / m) and Imperial (ft-in) across UK, US, EU, Canadian and Australian markets, ships 54 deterministic Blender parametric assets tested to 1.0 mm, and offers seven zero-upload client-side browser calculators.",
        "",
        "## Core Links",
        f"- [Homepage]({base}): Overview, 3-stage FreeCAD / Blender / Verified AI comparison slider, 2m42s Ryecroft Road film and 60-second quickstart.",
        f"- [Interactive 3D Architectural Gallery]({base}3d-gallery/): Orbit 6 compiled parametric spaces with headless Blender 5.3 studio isometric cutaway renders (`cutaway.webp`), automated ergonomic livability scorecards (0 to 100), Shapely walking routes, 2D SVG plans, downloadable ISO-10303-21 IFC4 BIM (.ifc) files (FreeCAD BIM, Revit, ArchiCAD & Bonsai), glTF 2.0, FreeCAD and Blender builders.",
        f"- [Interactive Browser Playground]({base}playground/): Zero-upload browser toolkit covering Room & Door Clearance Sandbox (with Auto-Optimise Layout, Shareable Room Links, Plan SVG export, Paste Listing Dimensions importer and 1,500 mm turning circle), Floor Plan Image Tracer, Prompt Studio, Trial Steel Beam Calculator, Multi-Market Budget Calculator, Lighting/IP/Extract MEP Calculator and UK Permitted Development, Party Wall & US Permit Pre-Screener.",
        f"- [Renovation Planning Guides ({len(guides)})]({base}guides/): Searchable hub of {len(guides)} illustrated renovation playbooks with checklists, FAQs and copyable CLI/MCP commands.",
        f"- [Full AI Ingestion Reference (llms-full.txt)]({base}llms-full.txt): Single-file technical reference containing architecture, all MCP tools, all {len(assets)} Blender parametric assets with dimensions, all {len(gallery_items)} compiled example houses, verified case-study figures and summaries of all {len(guides)} guides.",
        f"- [GitHub Repository]({GITHUB_REPO}): Source code, Python package, CLI, zero-dependency MCP server, Blender asset catalogue and agent eval suite (MIT licence).",
        "",
        "## Publisher & Sibling Ecosystem",
        "- [1749 Ltd.](https://1749.io/): Parent quantitative studio and open-source hub ([llms.txt](https://1749.io/llms.txt), [MCP index](https://1749.io/.well-known/mcp.json)).",
        "- [Simba](https://getsimba.ai/): Bayesian marketing mix modelling platform and MIT-licensed MCP server ([llms.txt](https://getsimba.ai/llms.txt), [Docs](https://docs.simba-mmm.com/)).",
        "",
        "## Interactive Browser Tools",
        f"- [Tool 1A: Room & Door Clearance Sandbox + Auto-Optimise Layout]({base}playground/#clearance-sandbox): Drag furniture, toggle inward hinged vs sliding doors, test a draggable 1,500 mm (60 in) wheelchair turning circle, paste property listing room dimensions, download a standalone plan SVG, share zero-server room links and run one-click deterministic layout auto-optimisation.",
        f"- [Tool 1B: Floor Plan Image Tracer & Calibrator]({base}playground/#floor-plan-tracer): Drop any property listing floor plan or hand-sketched PNG/JPG privately in your browser (zero upload), calibrate mm/px and export valid house_spec.json.",
        f"- [Tool 2: Renovation Prompt Studio]({base}playground/#prompt-studio): Generate tailored intake briefs and MCP setup commands for Claude Code, Codex, Cursor and Antigravity.",
        f"- [Tool 3: Trial Steel Beam Deflection Estimator]({base}playground/#beam-estimator): Evaluate Euler-Bernoulli bending deflection (5wL^4 / 384EI), stress, pier reactions and downstand across UK Universal Beams (UB) and US AISC W-shapes.",
        f"- [Tool 4: Multi-Market Renovation Budget Calculator]({base}playground/#budget-estimator): Dated 2026-12 Low, Mid and High planning allowances across UK GBP, US USD, EU EUR, CA CAD and AU AUD including professional fees, contingency and VAT/sales tax.",
        f"- [Tool 5: Lighting (Lux/Lumens), Bathroom IP Wet-Zone & Extract Fan Calculator]({base}playground/#mep-calculator): CIBSE/IES lux and lumen sizing, 600 lm LED downlight grids, Kelvin targets, UK Part F / ASHRAE 62.2 extract fan rates (l/s and CFM) and BS 7671 Section 701 bathroom Zone 0/1/2 rules.",
        f"- [Tool 6: UK Permitted Development, Party Wall & US Permit Pre-Screener]({base}playground/#consents-screener): Screen England GPDO Class A/B limits, 42-day Prior Approval, Full Planning, Listed Building Consent, Scottish Building Warrants, US IRC/NEC/IPC/IECC municipal permits, Party Wall etc. Act 1996 Section 1/2/6 notices and statutory lead times.",
        "",
        "## Flagship Case Studies",
        f"- [Ryecroft Road (Full-House Run, R7)]({base}case-studies/ryecroft-road/): 2m42s walkthrough film, dual-solver trial 203 x 133 UB beam (2.30 mm PyNite / 2.51 mm CalculiX), kitchen doorway widened 756 mm -> 895 mm, EnergyPlus conservatory waking comfort 39% -> 90%, 0.005 mm CAD-to-Blender error and 42-day programme.",
        f"- [Orchard Fold Conservatory (8,760-Hour Study, OF-02)]({base}case-studies/orchard-fold/): Interactive 8,760-hour Gatwick weather explorer across 6 designs and 2 sensitivities; summer peak reduced from 67.2 °C to 25.0 °C with 99.3% Winter and 100.0% Spring/Summer/Autumn comfort; downloadable .FCStd, .blend and hourly CSV.",
        f"- [Alder Cottage Library (9 Trade Handover Packs, LIB-FURN-01)]({base}case-studies/alder-cottage/): Occupied CAD drawing (PDF/PNG), Blender camera vs verified AI concept slider, explicit installer holds and 9 SHA-256 verified standalone trade ZIPs.",
        "",
        f"## Renovation Guides ({len(guides)})",
    ]
    for g in guides:
        llms_lines.append(
            f"- [{_clean_llms_text(g['title'])}]({base}guides/{g['slug']}.html): {_clean_llms_text(g['description'])}"
        )

    llms_lines.extend([
        "",
        "## Capabilities & MCP Server",
        f"- Built-in zero-dependency stdio MCP server (`python -m room_by_room.mcp_server`) exposing {len(mcp_tools)} structured tools: {tool_names_csv}.",
        f"- {len(assets)} deterministic parametric Blender room assets (`skills/blender-interiors/scripts/room_assets/catalogue.json`), CI-verified in Blender 5.3.0 at min, default and max sizes to <= 1.0 mm.",
        f"- {len(gallery_items)} compiled parametric example houses across UK Metric and US Imperial markets (`maple-cottage`, `maple-cottage-fixed`, `willow-terrace`, `brooklyn-brownstone`, `studio-flat-loft`, `accessible-bathroom`), each with a 1280x800 headless Blender 5.3 studio isometric cutaway (`{base}3d-gallery/<slug>/cutaway.webp`) and downloadable ISO-10303-21 IFC4 BIM `.ifc` file at `{base}3d-gallery/<slug>.ifc` (validated with IfcOpenShell for FreeCAD BIM, Revit, ArchiCAD and Bonsai).",
        "- Optional live desktop MCP bridges for FreeCAD (`127.0.0.1:9875`, `neka-nat/freecad-mcp`) and Blender (`127.0.0.1:9876`, `ahujasid/mcp-for-blender`), plus QGIS LiDAR, pvlib, EnergyPlus, PyNite, CalculiX and IfcOpenShell.",
        "",
        "## Verified Benchmark Figures",
        "- CAD-to-Blender transfer error (Ryecroft Road, 45 FreeCAD objects): 0.005 mm worst difference.",
        "- Trial steel beam check (Ryecroft Road, 203 x 133 UB, 2.83 m span): 2.30 mm (PyNite) / 2.51 mm (CalculiX) deflection, 58.8 / 59.2 MPa mid-span bending stress.",
        "- Kitchen carrying-shopping route (Ryecroft Road): 756 mm existing -> 895 mm widened (against 825 mm target).",
        "- Maple Cottage single sideboard move: 617 mm restricted -> 1,064 mm clear (+447 mm) with zero building work.",
        "- Ryecroft conservatory comfort (EnergyPlus, 5,110 waking hours/yr): 35.3 °C -> 29.3 °C peak, hours > 28 °C cut from 85 to 8, comfort band up from 39% to 90%.",
        "- Orchard Fold conservatory (8,760 h Gatwick IWEC): 67.2 °C -> 25.0 °C peak, 0 hot hours > 26 °C, 99.3% Winter and 100.0% Spring/Summer/Autumn comfort.",
        "- Accessible Bathroom ergonomic audit: 100 / 100 livability score, 920 mm outward door, 1,961 mm unobstructed turning circle.",
        "- Alder Cottage library occupied clearances: 546.1 mm walking margin past seated reader, 1,769.6 mm hall door swing clearance to reading chair.",
        "",
    ])

    # --- 2. Comprehensive /llms-full.txt ---
    full_lines: list[str] = [
        "# Room by Room: Full AI Ingestion & Technical Reference",
        "",
        "> Open-source AI home renovation toolkit (MIT licence) built by 1749. Canonical site: "
        f"{base} | Repository: {GITHUB_REPO}",
        "",
        "## 1. Project Architecture & Seven-Stage Verification Workflow",
        "",
        "Room by Room grounds AI coding agents (Claude Code, OpenAI Codex, Cursor, Google Antigravity) in deterministic millimetre geometry, engineering physics and transparent handover registers before rendering any photorealistic concept image.",
        "",
        "### Ordered Seven-Stage Room Register (`review.csv`)",
        "1. `brief`: Household routines, retained pieces, change permissions, market/units (UK, US, EU, CA, AU; Metric or Imperial) and open questions.",
        "2. `existing-cad`: Editable existing model, dimensioned plan and baseline routes reconciled against listing photos; unmeasured items logged in `cad-assumptions.csv`.",
        "3. `proposed-cad`: Separate proposed layout verified for intent, daily use, occupied Shapely/NetworkX routes, 3D door swings and seasonal thermal comfort.",
        "4. `blender`: Reviewed CAD transferred at exact scale (target <= 1.0 mm), furnished from the 54-asset parametric library and inspected from main and reverse cameras.",
        "5. `products`: Scene objects reconciled to shopping SKUs, variants, finishes, quantities and budget allowances.",
        "6. `final-ai`: Photorealistic concepts generated strictly from the reopened Blender camera as sole image input and checked side by side for drift.",
        "7. `handover`: Reopened native `.FCStd` / `.blend` / IFC4 files, PDF drawings, editable Excel schedules, PPTX decks and standalone SHA-256 verified recipient ZIP packs.",
        "",
        "### Core Python Package Modules (`room_by_room/`)",
        "- `room_by_room.cli`: Unified CLI (`doctor`, `demo`, `compile`, `studio`, `assets`, `audit`, `budget`, `physics beam/solar/pv/thermal/phasing`).",
        "- `room_by_room.mcp_server`: Zero-dependency JSON-RPC 2.0 stdio MCP server exposing typed tools, resources and starter prompts.",
        "- `room_by_room.parametric`: Compiles declarative `house_spec.json` into 2D SVG plans, glTF 2.0 3D meshes, zero-CDN offline 3D HTML viewers, Shapely route checks and runnable FreeCAD/Blender Python scripts.",
        "- `room_by_room.parametric.ifc4`: Zero-dependency pure-Python ISO-10303-21 IFC4 STEP BIM exporter (`export_ifc4`, `validate_ifc_step`) generating `IfcSpace`, `IfcWall`, `IfcOpeningElement`, `IfcDoor`, `IfcWindow` and `IfcFurnishingElement` in exact millimetres for FreeCAD BIM, Revit, ArchiCAD and Bonsai.",
        "- `room_by_room.ergonomics`: Deterministic 10-check architectural ergonomic and building-code pre-checker scoring floor plans 0 to 100 with SVG scorecard export.",
        "- `room_by_room.pricing`: Dated 2026-12 multi-market (UK GBP, US USD, EU EUR, CA CAD, AU AUD) Low/Mid/High renovation budget engine with fees, contingency, VAT/sales tax and explicit exclusions.",
        "- `room_by_room.physics`: Pure-Python engineering pre-check engines (`beam.py`, `solar.py`, `thermal.py`, `phasing.py`) running in < 100 ms with SVG diagrams.",
        "- `room_by_room.studio`: Local editorial House Studio web app and self-contained offline HTML exporter.",
        "- `room_by_room.units`: Exact millimetre core with UK/US/EU/CA/AU market profiles and live Metric/Imperial conversions.",
        "- Safety principle: All structural, electrical, plumbing, ventilation, thermal and budget outputs are planning and design pre-checks only; always commission chartered structural engineers, qualified electricians, plumbers, architects and Building Control inspectors before construction.",
        "",
        f"## 2. Built-in MCP Server Tools ({len(mcp_tools)} Registered)",
        "",
        "Run via `python -m room_by_room.mcp_server` or print client configuration using `python -m room_by_room.cli doctor --mcp-config claude|codex|cursor|antigravity`.",
        "",
    ]

    for idx, tool in enumerate(mcp_tools, start=1):
        schema = tool.get("inputSchema", {})
        props = schema.get("properties", {})
        req = set(schema.get("required", []))
        param_bits = []
        for pname, pinfo in props.items():
            ptype = pinfo.get("type", "any")
            star = " (required)" if pname in req else ""
            param_bits.append(f"`{pname}`: {ptype}{star}")
        params_str = ", ".join(param_bits) if param_bits else "none"
        full_lines.append(
            f"{idx}. **`{tool['name']}`**: {_clean_llms_text(tool['description'])} Parameters: {params_str}."
        )

    if mcp_prompts:
        full_lines.append("")
        full_lines.append("### Built-in MCP Starter Prompts")
        for pr in mcp_prompts:
            full_lines.append(f"- `{pr['name']}`: {_clean_llms_text(pr['description'])}")

    full_lines.extend([
        "",
        f"## 3. Complete Blender Parametric Room Asset Catalogue ({len(assets)} Assets)",
        "",
        f"Source: `skills/blender-interiors/scripts/room_assets/catalogue.json` (units: {catalogue.get('units', 'mm')}, CI dimensional tolerance: <= {catalogue.get('tolerance_mm', 1.0)} mm in Blender 5.3.0).",
        "",
    ])

    by_module: dict[str, list[tuple[str, dict]]] = {}
    for asset_key, entry in assets.items():
        mod = str(entry.get("module", "other"))
        by_module.setdefault(mod, []).append((asset_key, entry))

    for mod_name, entries in by_module.items():
        full_lines.append(f"### Module: `{mod_name}` ({len(entries)} assets)")
        for asset_key, entry in entries:
            sz = entry.get("size", {})
            d = sz.get("default", [])
            mn = sz.get("min", [])
            mx = sz.get("max", [])
            def_str = f"{d[0]} x {d[1]} x {d[2]} mm" if len(d) == 3 else str(d)
            min_str = f"{mn[0]} x {mn[1]} x {mn[2]}" if len(mn) == 3 else str(mn)
            max_str = f"{mx[0]} x {mx[1]} x {mx[2]}" if len(mx) == 3 else str(mx)
            full_lines.append(
                f"- **`{asset_key}`**: default {def_str} (min {min_str} mm, max {max_str} mm). {_clean_llms_text(entry.get('summary', ''))}"
            )
        full_lines.append("")

    full_lines.extend([
        f"## 4. All {len(gallery_items)} Compiled Parametric Example Houses",
        "",
        f"Interactive viewer & downloads: {base}3d-gallery/",
        "",
    ])

    for item in gallery_items:
        counts = item.get("ergonomics_summary_counts", {})
        cutaway_str = f" | Studio Cutaway (Blender 5.3): {base}3d-gallery/{item['cutaway_rel']}" if item.get("has_cutaway") else ""
        full_lines.append(
            f"- **{item['display_title']}** (`{item['slug']}`) | {item['market_badge']} | Area: {item['total_area_formatted']} | Furnishing cost: {item['total_cost_formatted']} | {item['rooms_summary']} | {item['ifc_badge']} | IFC4 BIM: {base}3d-gallery/{item['slug']}.ifc{cutaway_str} | Livability: {item['livability_kpi']} ({item['livability_grade']}: {counts.get('pass', 0)} pass, {counts.get('advisory', 0)} advisory, {counts.get('fail', 0)} fail) | Strictest route: {item['route_kpi']} | URL: {base}3d-gallery/#{item['slug']}"
        )

    full_lines.extend([
        "",
        "## 5. Flagship Case Studies & Verified Benchmark Numbers",
        "",
        f"### Ryecroft Road (Full-House Run R7) | {base}case-studies/ryecroft-road/",
        "- Fictional 3-room UK ground floor (Dining 3.65 x 4.10 m, Kitchen 2.55 x 3.00 m, Conservatory 3.65 x 2.50 m) evaluated with real open-source runs on 27 November 2026.",
        "- Structural wall removal trial beam: 203 x 133 UB over 2.68 m clear opening (2.83 m effective span) checks at 2.30 mm mid-span deflection and 58.8 MPa stress in PyNite, and 2.51 mm / 59.2 MPa in FreeCAD FEM + Gmsh + CalculiX.",
        "- Occupied kitchen doorway carrying-shopping route (Shapely + NetworkX): 756 mm existing (below 825 mm target) widened to 895 mm clear in R7.",
        "- Surroundings & glare (QGIS 1 m Environment Agency LiDAR + pvlib): 18 m tree group T2 mapped; identifies low autumn sun glare on kitchen-side seat 15:40 to 16:30 on 21 September.",
        "- Whole-year conservatory comfort (EnergyPlus, London Biggin Hill TMYx, 5,110 waking hours 09:00 to 22:00): summer peak reduced from 35.3 °C to 29.3 °C, hours > 28 °C cut from 85 to 8, winter mean raised from 7.1 °C to 16.2 °C heated (1,631 kWh/yr), comfortable waking hours (16 to 28 °C) up from 1,971 (39%) to 4,592 (90%) with 150 mm PIR roof insulation and U=1.2 glazing.",
        "- CAD-to-Blender & IFC4 transfer: 0.005 mm worst error across 45 FreeCAD objects; 20 furnished Blender items including two 740 x 790 x 820 mm rattan armchairs clearing the 1,540 mm sliding doors by 129.7 mm.",
        "- Site programme: 42 working days (8.4 weeks) including 33 working days (6.6 weeks) without a working kitchen.",
        "",
        f"### Orchard Fold Conservatory (8,760-Hour Study OF-02) | {base}case-studies/orchard-fold/",
        "- Fictional 5.4 x 3.6 m south-facing Sussex garden room beside an 8.5 m west field maple and 5.3 m garden apple tree; target >= 95% of occupied hours (08:00 to 18:00) within 18 to 26 °C in every season using Gatwick IWEC weather.",
    ])

    for case_name, metrics in orchard_results.items():
        in_band = metrics.get("in_band_pct", {})
        full_lines.append(
            f"- Case `{case_name}`: peak {metrics.get('peak_C', 0):.1f} °C, {metrics.get('hot_hours', 0)} hot h (>26 °C), {metrics.get('cold_hours', 0)} cold h (<18 °C), heating {metrics.get('heating_kWh', 0)} kWh/yr, seasonal comfort Winter {in_band.get('Winter', 0):.1f}% / Spring {in_band.get('Spring', 0):.1f}% / Summer {in_band.get('Summer', 0):.1f}% / Autumn {in_band.get('Autumn', 0):.1f}%."
        )

    full_lines.extend([
        "",
        f"### Alder Cottage Library (9 Trade Handover Packs LIB-FURN-01) | {base}case-studies/alder-cottage/",
        "- Fictional 3.8 x 3.0 m library: reference 550 mm walking route passes occupied sage linen reading chair with 546.1 mm margin; full hall door swing clears reading chair by 1,769.6 mm, bookcase by 1,594.9 mm and floor lamp by 2,564.9 mm; explicit site holds logged for wall fixings and socket check on two 875 mm oiled oak shelves.",
        "- Standalone SHA-256 verified ZIP packs: " + ", ".join(f"{title} (`Alder-Cottage-{key}.zip`)" for key, title, _ in ALDER_PACKS) + ".",
        "",
        "## 6. Interactive Browser Playground Tools (Zero Server Upload)",
        f"- URL: {base}playground/",
        "- Tool 1A (Room & Door Clearance Sandbox + Auto-Optimise Layout): Drag dining table, sideboard and accent chair, switch inward hinged (838 mm) vs sliding (1,540 mm) doors, toggle 1,500 mm (60 in) wheelchair turning circle, paste UK/US/EU property listing dimensions to resize live and copy `house_spec.json`, download standalone architectural Plan SVG (`room-by-room-plan.svg`), copy zero-server `#sandbox=...` shareable links, and click Auto-Optimise Layout for deterministic geometric search into a verified ALL PASS position.",
        "- Tool 1B (Floor Plan Image Tracer & Calibrator): Drop any PNG/JPG listing plan privately in the browser, calibrate mm/px from one known wall, trace rooms, doors, windows and furniture, and export valid `house_spec.json` + agent prompt.",
        "- Tool 2 (Renovation Prompt Studio): Configures project name, room, market (UK/US/EU/CA/AU), units, constraints and agent harness (Claude Code, Codex, Cursor, Antigravity).",
        "- Tool 3 (Trial Steel Beam Deflection Estimator): Euler-Bernoulli mid-span deflection (`5wL^4 / 384EI`), bending stress, pier reactions and downstand across UK UB and US AISC W-shapes (trial feasibility only; commission chartered structural engineer).",
        "- Tool 4 (Multi-Market Renovation Budget Calculator): Mirrors `room_by_room.pricing` (dated 2026-12) across 7 packages, 5 markets, Economy/Mid-Range/Bespoke tiers, fees, contingency and VAT/sales tax.",
        "- Tool 5 (Lighting, Bathroom IP Wet-Zone & Extract Fan MEP Calculator): CIBSE/IES ambient and task lux, required installed lumens, 600 lm LED downlight grids, Kelvin targets, UK Part F / ASHRAE 62.2 extract fan rates (l/s and CFM), BS 7671 Section 701 Zone 0/1/2 rules and 3.0 m socket exclusion, plus copyable agent brief (design pre-check only; commission a qualified electrician and plumber).",
        "- Tool 6 (UK Permitted Development, Party Wall & US Permit Pre-Screener): Pre-screens England GPDO Class A/B limits, 42-day Prior Approval, Full Planning, Listed Building Consent, Scotland Building Warrants, Wales/NI PD limits, US IRC/NEC/IPC/IECC municipal permits, Party Wall etc. Act 1996 Section 1/2/6 notices, Building Regulations parts and statutory lead times with a copyable Architect / LPA Pre-Brief (pre-screening guide only, not legal or statutory planning advice).",
        "",
        f"## 7. Summaries of All {len(guides)} Renovation Planning Guides",
        "",
    ])

    for idx, g in enumerate(guides, start=1):
        steps_summary = "; ".join(_clean_llms_text(s["name"]) for s in g.get("howto_steps", []))
        full_lines.extend([
            f"### {idx}. {_clean_llms_text(g['title'])}",
            f"- Canonical URL: {base}guides/{g['slug']}.html",
            f"- Category: {g['category']} | Reading time: {g['reading_time']}",
            f"- Summary: {_clean_llms_text(g['summary'])}",
            f"- Workflow steps: {steps_summary}",
            "",
        ])

    return _clean_llms_text("\n".join(llms_lines)), _clean_llms_text("\n".join(full_lines))


def build(output: Path, *, base_url: str = DEFAULT_BASE_URL, force: bool = False) -> dict[str, int]:
    """Build the complete static Room by Room website into `output`."""
    base = _normalise_base(base_url)
    og_image = base + "og-card.png"
    output = output.resolve()

    if output.exists():
        if not force:
            raise FileExistsError(f"Output directory already exists: {output} (pass --force to overwrite)")
        shutil.rmtree(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    template = (SITE_SRC / "templates" / "base.html").read_text(encoding="utf-8-sig")
    guides = _load_guides()
    guides_by_slug = {g["slug"]: g for g in guides}

    with TemporaryDirectory(dir=output.parent) as tmp_dir:
        stage = Path(tmp_dir) / "site"
        stage.mkdir(parents=True)

        # 1. Copy static CSS (minified), JS and SVG brand assets
        assets_dir = stage / "assets"
        (assets_dir / "brand").mkdir(parents=True)
        raw_css = (SITE_SRC / "assets" / "style.css").read_text(encoding="utf-8-sig")
        (assets_dir / "style.css").write_text(_minify_css(raw_css), encoding="utf-8", newline="\n")
        for name in ("app.js", "playground.js"):
            shutil.copyfile(SITE_SRC / "assets" / name, assets_dir / name)
        shutil.copyfile(BRAND_SVG, assets_dir / "brand" / "room-by-room.svg")
        shutil.copyfile(BRAND_SVG, stage / "favicon.svg")

        # 2. Copy Ryecroft Road real run images
        ryecroft_out = assets_dir / "ryecroft"
        ryecroft_out.mkdir(parents=True)
        for name in RYECROFT_FILES:
            shutil.copyfile(RYECROFT_ASSETS / name, ryecroft_out / name)
        shutil.copyfile(RYECROFT_THUMB, ryecroft_out / "thumbnail.jpg")

        # 3. Copy Orchard Fold real study files & native models (preserving legacy paths)
        orchard_out = stage / "orchard"
        orchard_out.mkdir(parents=True)
        for name in ("camera.png", "concept.png", "results.json", "hourly.csv", "walkthrough-v3.mp4", "walkthrough-v3.vtt"):
            shutil.copyfile(ORCHARD_REF / name, orchard_out / name)
        shutil.copyfile(ORCHARD_DIR / "survey.json", orchard_out / "survey.json")
        shutil.copyfile(ORCHARD_DIR / "README.md", orchard_out / "method.txt")
        orchard_models = stage / "examples" / "conservatory" / "reference"
        orchard_models.mkdir(parents=True)
        for name in ("Orchard-Fold.FCStd", "Orchard-Fold.blend"):
            shutil.copyfile(ORCHARD_REF / name, orchard_models / name)

        # Cloudflare MP4 byte-range Worker + routes
        for name in ("_worker.js", "_routes.json"):
            shutil.copyfile(ORCHARD_DIR / name, stage / name)

        # 4. Copy & verify Alder Cottage visuals, render plan.pdf -> plan.png via PyMuPDF, recover all 9 ZIPs
        review = json.loads((ALDER_REF / "review.json").read_text(encoding="utf-8"))
        concept_path = ALDER_REF / "library-concept.png"
        if sha256(concept_path.read_bytes()).hexdigest() != review["photo_sha256"]:
            raise ValueError("Alder Cottage concept hash differs from reviewed reference")

        alder_out = stage / "alder"
        alder_out.mkdir(parents=True)
        shutil.copyfile(ALDER_REF / "library-camera.png", alder_out / "library-camera.png")
        shutil.copyfile(concept_path, alder_out / "library-concept.png")
        alder_archive = ALDER_REF / "Alder-Cottage-furnished-handover.zip"
        with zipfile.ZipFile(alder_archive) as zf:
            (alder_out / "plan.pdf").write_bytes(zf.read("Drawings/alder-cottage-library-DRAWING-drawing.pdf"))
        render_pdf_to_png(alder_out / "plan.pdf", alder_out / "plan.png", target_width=1600)

        downloads_dir = stage / "downloads"
        downloads_dir.mkdir(parents=True)
        _recover_alder_zips(downloads_dir)

        # 4b. Generate compressed WebP display images and 740px card thumbnails
        webp_rel_set, thumb_rel_set = _optimise_site_images(stage)

        # 5. Compile all parametric demo specs into /3d-gallery/<slug>/
        gallery_dir = stage / "3d-gallery"
        gallery_dir.mkdir(parents=True)
        gallery_items = _compile_gallery_models(gallery_dir)
        if not gallery_items:
            raise ValueError(f"No parametric demo specs found in {PARAMETRIC_DEMO_DIR}")

        # 6. Generate 1200x630 Open Graph card & illustrated budget breakdown SVG for guides
        generate_og_card(stage / "og-card.png")
        sample_budget_report = estimate_renovation_budget(
            {
                "project_name": "Willow Terrace Ground-Floor Refit",
                "market": "UK",
                "tier": "mid_range",
                "contingency_pct": 15.0,
                "include_professional_fees": True,
                "packages": {
                    "kitchen_refit": {"area_m2": 18.0, "include_island": True, "include_appliances": True},
                    "structural_opening": {"span_m": 2.8, "load_bearing": True},
                    "conservatory_upgrade": {"area_m2": 14.0, "insulated_roof": True, "low_g_glazing": True},
                    "rewire_and_lighting": {"area_m2": 45.0},
                    "plaster_and_decorate": {"area_m2": 45.0},
                    "flooring": {"area_m2": 32.0, "material": "engineered_oak"},
                },
            }
        )
        (assets_dir / "budget-example.svg").write_text(
            render_budget_svg(sample_budget_report),
            encoding="utf-8",
            newline="\n",
        )

        # 7. Prepare dynamic HTML fragments
        home_guides_html = "\n".join(_build_guide_card(g, href_prefix="guides/") for g in guides)
        guides_index_html = "\n".join(_build_guide_card(g, href_prefix="") for g in guides)

        gallery_by_slug = {item["slug"]: item for item in gallery_items}
        home_gallery_picks = [
            gallery_by_slug[s]
            for s in ("maple-cottage-fixed", "brooklyn-brownstone", "accessible-bathroom")
            if s in gallery_by_slug
        ]
        if len(home_gallery_picks) < 3:
            for item in gallery_items:
                if item not in home_gallery_picks:
                    home_gallery_picks.append(item)
                if len(home_gallery_picks) == 3:
                    break
        home_gallery_html = "\n".join(_build_gallery_card(item, on_home=True) for item in home_gallery_picks)

        orchard_results_raw = (ORCHARD_REF / "results.json").read_text(encoding="utf-8-sig")
        orchard_survey = json.loads((ORCHARD_DIR / "survey.json").read_text(encoding="utf-8-sig"))
        with (ORCHARD_REF / "hourly.csv").open(encoding="utf-8") as stream:
            samples = {
                row["local_time"][11:16]: row
                for row in csv.DictReader(stream)
                if row["local_time"].startswith(("2019-06-21 12:30", "2019-06-21 16:30"))
            }
        if len(samples) != 2:
            raise ValueError("Expected 12:30 and 16:30 June samples in Orchard Fold hourly.csv")
        orchard_svg = build_orchard_survey_svg(orchard_survey, samples)

        alder_packs_html = "\n".join(
            f'<a class="pack-card" href="{{{{root}}}}downloads/Alder-Cottage-{key}.zip" download>'
            f"<strong>{escape(title)}</strong><span>{escape(desc)}</span>"
            f"<small>Download ZIP &darr;</small></a>"
            for key, title, desc in ALDER_PACKS
        )

        # Track canonical URLs for sitemap.xml
        sitemap_urls: list[tuple[str, str]] = []

        # --- Page 1: Homepage ---
        from room_by_room import mcp_server

        home_raw = (SITE_SRC / "pages" / "home.html").read_text(encoding="utf-8-sig")
        home_content = (
            home_raw
            .replace("{{home_guides_grid}}", home_guides_html)
            .replace("{{home_gallery_grid}}", home_gallery_html)
            .replace("{{mcp_tool_count}}", str(len(mcp_server.TOOLS)))
        )
        home_ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "Organization",
                    "@id": base + "#organization",
                    "name": "1749 Ltd.",
                    "url": "https://1749.io/",
                    "sameAs": ["https://1749.io/", "https://getsimba.ai/", GITHUB_REPO, "https://github.com/1749-io"],
                },
                {
                    "@type": "WebSite",
                    "@id": base + "#website",
                    "url": base,
                    "name": "Room by Room",
                    "publisher": {"@id": base + "#organization"},
                },
                {
                    "@type": "SoftwareApplication",
                    "name": "Room by Room",
                    "applicationCategory": "DesignApplication",
                    "operatingSystem": "Windows, macOS, Linux",
                    "license": "https://opensource.org/licenses/MIT",
                    "url": base,
                    "codeRepository": GITHUB_REPO,
                    "softwareVersion": "2.3.0",
                    "offers": {"@type": "Offer", "price": "0", "priceCurrency": "GBP"},
                    "description": "Open-source AI home renovation toolkit connecting coding agents to FreeCAD, Blender, IFC4 BIM, Shapely, NetworkX, QGIS, pvlib, EnergyPlus, PyNite and CalculiX.",
                },
                {
                    "@type": "VideoObject",
                    "name": "AI agent plans a house renovation in FreeCAD and Blender (Ryecroft Road)",
                    "description": "Watch an AI coding agent model a house in FreeCAD, check a structural beam in PyNite and CalculiX, fix conservatory overheating in EnergyPlus, furnish in Blender and produce verified AI concept photos.",
                    "thumbnailUrl": [base + "assets/ryecroft/thumbnail.jpg"],
                    "uploadDate": "2026-11-27T00:00:00Z",
                    "duration": "PT2M42S",
                    "embedUrl": f"https://www.youtube-nocookie.com/embed/{YOUTUBE_ID}",
                    "contentUrl": f"https://youtu.be/{YOUTUBE_ID}",
                },
            ],
        }
        (stage / "index.html").write_text(
            _render_base(
                template,
                title="Room by Room | Open-Source AI Home Renovation Toolkit for FreeCAD & Blender",
                description="The AI architect that checks the physics before it renders the room. Plan home renovations in FreeCAD, Blender, EnergyPlus, QGIS and CalculiX with Claude Code, Codex, Cursor or Antigravity.",
                canonical_url=base,
                og_image=og_image,
                root_prefix="",
                content=home_content,
                json_ld_obj=home_ld,
                extra_head='<link rel="preload" as="image" href="assets/ryecroft/cons-cad.webp" fetchpriority="high">',
            ),
            encoding="utf-8",
        )
        sitemap_urls.append((base, "1.0"))

        # --- Page 2: Interactive 3D Gallery ---
        gallery_initial = gallery_items[0]
        gallery_pills_html = "\n".join(
            f'<button type="button" class="gallery-pill{" is-active" if idx == 0 else ""}" '
            f'data-gallery-pick="{escape(item["slug"])}" aria-pressed="{"true" if idx == 0 else "false"}">'
            f'<span class="pill-dot{" is-fail" if item["strictest_status"] == "restricted" else (" is-warn" if item["strictest_status"] == "measure" else "")}" aria-hidden="true"></span>'
            f'<span>{escape(item["pill_label"])}</span>'
            "</button>"
            for idx, item in enumerate(gallery_items)
        )
        gallery_cards_html = "\n".join(_build_gallery_card(item, on_home=False) for item in gallery_items)
        before_after_html = ""
        if "maple-cottage" in gallery_by_slug and "maple-cottage-fixed" in gallery_by_slug:
            mc_before = gallery_by_slug["maple-cottage"]
            mc_after = gallery_by_slug["maple-cottage-fixed"]
            before_after_html = (
                '<div class="gallery-before-after" aria-label="Maple Cottage before and after route clearance improvement">'
                "<div><strong>Maple Cottage Before &rarr; After:</strong> Moving one sideboard clears the carrying-shopping pinch with zero building work.</div>"
                '<div class="gallery-ba-metrics">'
                f'<span class="pill pill-fail">{escape(mc_before["route_kpi"])}</span>'
                "<span>&rarr;</span>"
                f'<span class="pill pill-pass">{escape(mc_after["route_kpi"])}</span>'
                "</div></div>"
            )

        gallery_initial_counts = gallery_initial["ergonomics_summary_counts"]
        gallery_initial_score_cls = _livability_pill_class(
            int(gallery_initial["livability_score"]),
            int(gallery_initial_counts.get("fail", 0)),
        )
        gallery_initial_livability_meta = (
            f'Livability score · {gallery_initial["livability_grade"]} '
            f'({int(gallery_initial_counts.get("pass", 0))} pass, '
            f'{int(gallery_initial_counts.get("advisory", 0))} advisory, '
            f'{int(gallery_initial_counts.get("fail", 0))} fail)'
        )

        gallery_raw = (SITE_SRC / "pages" / "gallery_3d.html").read_text(encoding="utf-8-sig")
        gallery_content = (
            gallery_raw
            .replace("{{gallery_count}}", str(len(gallery_items)))
            .replace("{{gallery_before_after_banner}}", before_after_html)
            .replace("{{gallery_pills}}", gallery_pills_html)
            .replace("{{gallery_initial_slug}}", escape(gallery_initial["slug"]))
            .replace("{{gallery_initial_title}}", escape(gallery_initial["display_title"]))
            .replace("{{gallery_initial_basis}}", escape(gallery_initial["basis"]))
            .replace("{{gallery_initial_area}}", escape(gallery_initial["total_area_formatted"]))
            .replace("{{gallery_initial_cost}}", escape(gallery_initial["total_cost_formatted"]))
            .replace("{{gallery_initial_rooms}}", escape(gallery_initial["rooms_summary"]))
            .replace("{{gallery_initial_ifc_badge}}", escape(gallery_initial["ifc_badge"]))
            .replace("{{gallery_initial_route_kpi}}", escape(gallery_initial["route_kpi"]))
            .replace("{{gallery_initial_livability_kpi}}", escape(gallery_initial["livability_kpi"]))
            .replace("{{gallery_initial_livability_grade}}", escape(gallery_initial["livability_grade"]))
            .replace("{{gallery_initial_livability_meta}}", escape(gallery_initial_livability_meta))
            .replace("{{gallery_initial_score_cls}}", gallery_initial_score_cls)
            .replace("{{gallery_initial_market}}", escape(gallery_initial["market_badge"]))
            .replace("{{gallery_initial_routes_html}}", _render_gallery_route_cards(gallery_initial["routes"]))
            .replace("{{gallery_initial_ergo_counts_html}}", _render_gallery_ergonomics_counts(gallery_initial_counts))
            .replace("{{gallery_initial_ergo_findings_html}}", _render_gallery_ergonomics_findings(gallery_initial["ergonomics_checks"]))
            .replace("{{gallery_initial_ergo_caveat}}", escape(gallery_initial["ergonomics_caveat"]))
            .replace("{{gallery_cards_html}}", gallery_cards_html)
            .replace("{{gallery_manifest_json}}", json.dumps(gallery_items, ensure_ascii=False).replace("</", "<\\/"))
        )
        gallery_url = base + "3d-gallery/"
        gallery_ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "WebApplication",
                    "name": "Room by Room Interactive 3D Architectural Gallery",
                    "url": gallery_url,
                    "applicationCategory": "DesignApplication",
                    "operatingSystem": "Any web browser",
                    "offers": {"@type": "Offer", "price": "0", "priceCurrency": "GBP"},
                    "description": "Orbit compiled parametric 3D house and room models, inspect headless Blender 5.3 studio isometric cutaway renders, live ergonomic livability scorecards and Shapely route clearance KPIs, view dimensioned 2D SVG plans and download ISO-10303-21 IFC4 BIM (.ifc), cutaway.webp, ergonomics.svg, glTF 2.0, FreeCAD and Blender builders.",
                },
                {
                    "@type": "ItemList",
                    "itemListElement": [
                        {
                            "@type": "ListItem",
                            "position": idx,
                            "name": item["display_title"],
                            "url": f"{gallery_url}#{item['slug']}",
                        }
                        for idx, item in enumerate(gallery_items, start=1)
                    ],
                },
                _breadcrumbs_ld(base, [("Home", ""), ("3D Gallery", "3d-gallery/")]),
            ],
        }
        (gallery_dir / "index.html").write_text(
            _render_base(
                template,
                title="Interactive 3D Architectural Gallery, Blender 5.3 Cutaways & Scorecards | Room by Room",
                description="Orbit live compiled 3D house and room models in Metric or Imperial, inspect headless Blender 5.3 studio isometric cutaways, ergonomic livability scorecards (78 to 100 / 100) and Shapely routes, and download IFC4 BIM (.ifc), ergonomics.svg, glTF, FreeCAD and Blender scripts.",
                canonical_url=gallery_url,
                og_image=og_image,
                root_prefix="../",
                content=gallery_content,
                json_ld_obj=gallery_ld,
                active_nav="gallery",
            ),
            encoding="utf-8",
        )
        sitemap_urls.append((gallery_url, "0.95"))

        # --- Page 3: Interactive Playground ---
        pg_dir = stage / "playground"
        pg_dir.mkdir(parents=True)
        pg_content = (SITE_SRC / "pages" / "playground.html").read_text(encoding="utf-8-sig")
        pg_url = base + "playground/"
        pg_ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "WebApplication",
                    "name": "Room by Room Clearance Sandbox, Auto-Optimiser, Floor Plan Tracer, Beam, Budget, MEP & Consents Tools",
                    "url": pg_url,
                    "applicationCategory": "DesignApplication",
                    "operatingSystem": "Any web browser",
                    "offers": {"@type": "Offer", "price": "0", "priceCurrency": "GBP"},
                    "description": "Interactive zero-upload browser toolkit: drag furniture with one-click layout auto-optimisation and a 1,500 mm turning circle, calibrate and trace property listing floor plans into house_spec.json, generate AI prompts, estimate trial steel beam deflection, calculate multi-market renovation budgets, size room lighting, BS 7671 bathroom IP wet zones and extract fans, and pre-screen UK Permitted Development, Party Wall and US permit routes.",
                },
                _breadcrumbs_ld(base, [("Home", ""), ("Playground", "playground/")]),
            ],
        }
        (pg_dir / "index.html").write_text(
            _render_base(
                template,
                title="Interactive Floor Plan Tracer, Clearance, Beam, Budget, MEP & Planning Tools | Room by Room",
                description="Trace any PNG/JPG floor plan privately in your browser, auto-optimise room clearances and 1,500 mm turning circles, estimate UK UB and US W-shape trial beam deflection, model multi-market renovation budgets, calculate lighting/IP/extract MEP, and pre-screen UK Permitted Development, Party Wall and US permits.",
                canonical_url=pg_url,
                og_image=og_image,
                root_prefix="../",
                content=pg_content,
                json_ld_obj=pg_ld,
                active_nav="playground",
                extra_scripts='<script src="../assets/playground.js" defer></script>',
            ),
            encoding="utf-8",
        )
        sitemap_urls.append((pg_url, "0.9"))

        # --- Page 3: Ryecroft Road Case Study ---
        rye_dir = stage / "case-studies" / "ryecroft-road"
        rye_dir.mkdir(parents=True)
        rye_content = (SITE_SRC / "pages" / "ryecroft.html").read_text(encoding="utf-8-sig")
        rye_url = base + "case-studies/ryecroft-road/"
        rye_ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "Article",
                    "headline": "Ryecroft Road: AI Home Renovation from Floor Plan to Structural Beam, EnergyPlus Rebuild and Handover Pack",
                    "description": "Every verified figure from the 2m42s Ryecroft Road run: 203 x 133 UB dual-solver beam check, 756 to 895 mm route fix, EnergyPlus comfort from 39% to 90% and IFC4 export.",
                    "url": rye_url,
                    "image": base + "assets/ryecroft/cons-photo.jpg",
                    "datePublished": "2026-11-27",
                    "author": {"@type": "Organization", "name": "1749 Ltd.", "url": "https://1749.io/"},
                },
                _breadcrumbs_ld(base, [("Home", ""), ("Case Studies", "#case-studies"), ("Ryecroft Road", "case-studies/ryecroft-road/")]),
            ],
        }
        (rye_dir / "index.html").write_text(
            _render_base(
                template,
                title="Ryecroft Road Case Study: Beam FEA, EnergyPlus & Verified AI Concepts | Room by Room",
                description="Inspect every verified solver output from the 2m42s Ryecroft Road renovation run: PyNite and CalculiX beam checks, Shapely doorway widths, EnergyPlus comfort and Blender-to-AI comparisons.",
                canonical_url=rye_url,
                og_image=og_image,
                root_prefix="../../",
                content=rye_content,
                json_ld_obj=rye_ld,
                og_type="article",
                active_nav="cases",
            ),
            encoding="utf-8",
        )
        sitemap_urls.append((rye_url, "0.9"))

        # --- Page 4: Orchard Fold Case Study ---
        orch_dir = stage / "case-studies" / "orchard-fold"
        orch_dir.mkdir(parents=True)
        orch_raw = (SITE_SRC / "pages" / "orchard.html").read_text(encoding="utf-8-sig")
        orch_content = (
            orch_raw
            .replace("{{survey_svg}}", orchard_svg)
            .replace("{{results_json}}", orchard_results_raw.replace("</", "<\\/"))
        )
        orch_url = base + "case-studies/orchard-fold/"
        orch_ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "Article",
                    "headline": "Orchard Fold Conservatory: 8,760-Hour Overheating & All-Season Redesign Study",
                    "description": "Interactive 8,760-hour Gatwick weather explorer across 6 conservatory designs, 45-second walkthrough, solar ray tree survey and downloadable FreeCAD and Blender files.",
                    "url": orch_url,
                    "image": base + "orchard/concept.png",
                    "datePublished": "2026-11-26",
                    "author": {"@type": "Organization", "name": "1749 Ltd.", "url": "https://1749.io/"},
                },
                _breadcrumbs_ld(base, [("Home", ""), ("Case Studies", "#case-studies"), ("Orchard Fold", "case-studies/orchard-fold/")]),
            ],
        }
        (orch_dir / "index.html").write_text(
            _render_base(
                template,
                title="Orchard Fold Conservatory Study: 8,760-Hour Thermal Explorer | Room by Room",
                description="Explore 8,760 hours of Gatwick weather across 6 conservatory designs, watch the 45-second walkthrough, compare Blender vs AI concept and download the FreeCAD and Blender models.",
                canonical_url=orch_url,
                og_image=og_image,
                root_prefix="../../",
                content=orch_content,
                json_ld_obj=orch_ld,
                og_type="article",
                active_nav="cases",
            ),
            encoding="utf-8",
        )
        sitemap_urls.append((orch_url, "0.9"))

        # --- Page 5: Alder Cottage Case Study ---
        alder_dir = stage / "case-studies" / "alder-cottage"
        alder_dir.mkdir(parents=True)
        alder_raw = (SITE_SRC / "pages" / "alder.html").read_text(encoding="utf-8-sig")
        alder_content = alder_raw.replace("{{packs_html}}", alder_packs_html)
        alder_url = base + "case-studies/alder-cottage/"
        alder_ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "Article",
                    "headline": "Alder Cottage Library: Occupied CAD Plan, Verified AI Concept & Nine Trade Handover Packs",
                    "description": "Inspect the occupied Alder Cottage library floor plan, compare the Blender camera against the verified AI concept, and download nine standalone recipient handover ZIPs.",
                    "url": alder_url,
                    "image": base + "alder/library-concept.png",
                    "datePublished": "2026-11-26",
                    "author": {"@type": "Organization", "name": "1749 Ltd.", "url": "https://1749.io/"},
                },
                _breadcrumbs_ld(base, [("Home", ""), ("Case Studies", "#case-studies"), ("Alder Cottage", "case-studies/alder-cottage/")]),
            ],
        }
        (alder_dir / "index.html").write_text(
            _render_base(
                template,
                title="Alder Cottage Library: Occupied Plan & 9 Trade Handover Packs | Room by Room",
                description="Explore the fictional Alder Cottage library renovation, compare the native Blender camera with the AI concept, and download nine SHA-256 verified standalone trade ZIP packs.",
                canonical_url=alder_url,
                og_image=og_image,
                root_prefix="../../",
                content=alder_content,
                json_ld_obj=alder_ld,
                og_type="article",
                active_nav="downloads",
            ),
            encoding="utf-8",
        )
        sitemap_urls.append((alder_url, "0.9"))

        # --- Page 6: Guides Index ---
        guides_dir = stage / "guides"
        guides_dir.mkdir(parents=True)
        guides_index_raw = (SITE_SRC / "pages" / "guides_index.html").read_text(encoding="utf-8-sig")
        guides_index_content = guides_index_raw.replace("{{guides_cards}}", guides_index_html)
        guides_index_url = base + "guides/"
        guides_index_ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "CollectionPage",
                    "name": "Room by Room Renovation Planning Guides",
                    "url": guides_index_url,
                    "description": "Twenty-three deep illustrated guides covering floor-plan intake, property listing floor-plan conversion, IFC4 BIM export for FreeCAD/Revit/ArchiCAD/Bonsai, UK Permitted Development, Party Wall etc. Act 1996 and Building Regulations, architectural revision diffing and change control, renovation budgets and contingencies, ergonomic clearance audits, lighting lux/lumens and bathroom IP zones, plumbing drainage falls and extract ventilation, US feet-and-inches workflows, kitchen island clearances, accessible wetrooms, studio layouts, solar LiDAR shading, wall removal and MCP setup.",
                },
                {
                    "@type": "ItemList",
                    "itemListElement": [
                        {
                            "@type": "ListItem",
                            "position": idx,
                            "name": g["title"],
                            "url": f"{base}guides/{g['slug']}.html",
                        }
                        for idx, g in enumerate(guides, start=1)
                    ],
                },
                _breadcrumbs_ld(base, [("Home", ""), ("Guides", "guides/")]),
            ],
        }
        (guides_dir / "index.html").write_text(
            _render_base(
                template,
                title="23 Home Renovation & AI CAD Planning Guides | Room by Room",
                description="Browse twenty-three illustrated, step-by-step guides to planning a home renovation with AI coding agents, UK Permitted Development and Party Wall pre-checks, architectural revision diffing, IFC4 BIM exports, property listing floor-plan conversion, ergonomic clearance audits, lighting and bathroom IP zones, drainage falls and extract ventilation, multi-market budgets, FreeCAD, Blender, EnergyPlus, QGIS LiDAR, PyNite and trade handover packs.",
                canonical_url=guides_index_url,
                og_image=og_image,
                root_prefix="../",
                content=guides_index_content,
                json_ld_obj=guides_index_ld,
                active_nav="guides",
            ),
            encoding="utf-8",
        )
        sitemap_urls.append((guides_index_url, "0.85"))

        # --- Pages 7-16: Individual Illustrated Guides ---
        for guide in guides:
            slug = guide["slug"]
            g_url = f"{base}guides/{slug}.html"
            g_html = _render_guide_page(guide, guides_by_slug)
            g_ld = {
                "@context": "https://schema.org",
                "@graph": [
                    {
                        "@type": "HowTo",
                        "name": guide["title"],
                        "description": guide["description"],
                        "totalTime": guide["howto_total_time"],
                        "image": base + guide["hero_image"],
                        "step": [
                            {
                                "@type": "HowToStep",
                                "position": idx,
                                "name": step["name"],
                                "text": step["text"],
                            }
                            for idx, step in enumerate(guide["howto_steps"], start=1)
                        ],
                    },
                    {
                        "@type": "FAQPage",
                        "mainEntity": [
                            {
                                "@type": "Question",
                                "name": f["q"],
                                "acceptedAnswer": {"@type": "Answer", "text": f["a"]},
                            }
                            for f in guide["faqs"]
                        ],
                    },
                    _breadcrumbs_ld(base, [("Home", ""), ("Guides", "guides/"), (guide["title"], f"guides/{slug}.html")]),
                ],
            }
            (guides_dir / f"{slug}.html").write_text(
                _render_base(
                    template,
                    title=guide["meta_title"],
                    description=guide["description"],
                    canonical_url=g_url,
                    og_image=og_image,
                    root_prefix="../",
                    content=g_html,
                    json_ld_obj=g_ld,
                    og_type="article",
                    active_nav="guides",
                ),
                encoding="utf-8",
            )
            sitemap_urls.append((g_url, "0.8"))

        # --- 404 Page (not in sitemap) ---
        not_found_content = (SITE_SRC / "pages" / "404.html").read_text(encoding="utf-8-sig")
        not_found_ld = {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "name": "Page Not Found | Room by Room",
            "url": base + "404.html",
        }
        (stage / "404.html").write_text(
            _render_base(
                template,
                title="Page Not Found | Room by Room",
                description="The requested Room by Room page could not be found. Return to the homepage, interactive 3D gallery, live clearance playground, worked case studies or twenty-three renovation guides.",
                canonical_url=base + "404.html",
                og_image=og_image,
                root_prefix="",
                content=not_found_content,
                json_ld_obj=not_found_ld,
                robots_meta='<meta name="robots" content="noindex,follow">',
            ),
            encoding="utf-8",
        )

        # --- Legacy root aliases (orchard-fold.html & library.html) so zero old links break ---
        (stage / "orchard-fold.html").write_text(
            _build_legacy_redirect(
                template,
                title="Redirecting to Orchard Fold Conservatory Study | Room by Room",
                description="Orchard Fold conservatory study has moved to /case-studies/orchard-fold/ with an interactive 8,760-hour thermal explorer and downloadable CAD models.",
                canonical_url=orch_url,
                og_image=og_image,
                target_rel="case-studies/orchard-fold/",
                target_label="Orchard Fold Conservatory Study",
            ),
            encoding="utf-8",
        )
        (stage / "library.html").write_text(
            _build_legacy_redirect(
                template,
                title="Redirecting to Alder Cottage Library Handover Packs | Room by Room",
                description="Alder Cottage library and all nine standalone trade handover ZIP packs have moved to /case-studies/alder-cottage/.",
                canonical_url=alder_url,
                og_image=og_image,
                target_rel="case-studies/alder-cottage/",
                target_label="Alder Cottage Library & Downloads",
            ),
            encoding="utf-8",
        )

        # 7. Root metadata: CNAME, .nojekyll, robots.txt, llms.txt, llms-full.txt, sitemap.xml
        (stage / "CNAME").write_text(f"{CUSTOM_DOMAIN}\n", encoding="utf-8")
        (stage / ".nojekyll").write_text("", encoding="utf-8")
        (stage / "robots.txt").write_text(
            f"User-agent: *\nAllow: /\n\n"
            f"# AI & LLM site index (llmstxt.org)\n"
            f"# LLMs: {base}llms.txt\n"
            f"# LLMs-Full: {base}llms-full.txt\n\n"
            f"Sitemap: {base}sitemap.xml\n",
            encoding="utf-8",
        )
        orchard_results_obj = json.loads(orchard_results_raw)
        llms_txt, llms_full_txt = _build_llms_files(
            base=base,
            guides=guides,
            gallery_items=gallery_items,
            orchard_results=orchard_results_obj,
        )
        (stage / "llms.txt").write_text(llms_txt, encoding="utf-8", newline="\n")
        (stage / "llms-full.txt").write_text(llms_full_txt, encoding="utf-8", newline="\n")

        sitemap_entries = "\n".join(
            f"  <url>\n    <loc>{escape(url)}</loc>\n    <priority>{prio}</priority>\n  </url>"
            for url, prio in sitemap_urls
        )
        (stage / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{sitemap_entries}\n"
            "</urlset>\n",
            encoding="utf-8",
        )

        # 8. Rewrite HTML display images & posters to compressed WebP / thumbnails with async decoding
        _optimise_html_tree(stage, webp_rel_set, thumb_rel_set)

        stage.rename(output)

    return {
        "canonical_pages": len(sitemap_urls),
        "gallery_models": len(gallery_items),
        "guides": len(guides),
        "alder_zips": len(ALDER_PACKS) + 1,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Destination directory for the built static site")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Canonical public site URL")
    parser.add_argument("--force", action="store_true", help="Overwrite destination directory if it already exists")
    args = parser.parse_args(argv)
    summary = build(args.output, base_url=args.base_url, force=args.force)
    print(f"Built Room by Room site into {args.output.resolve()} ({json.dumps(summary)})")


if __name__ == "__main__":
    main()
