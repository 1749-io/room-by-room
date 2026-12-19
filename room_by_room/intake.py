"""Zero-dependency Property Listing and Floor-Plan Dimension Parser for Room by Room.

Converts pasted real-world property listing text (UK Rightmove, Zoopla,
OnTheMarket; US Zillow, Redfin, MLS; EU ImmoScout24, Idealista, SeLoger) into a
valid, ready-to-compile multi-room `house_spec` v1 dictionary while preserving
Room by Room's truth-preservation discipline. Every unmeasured assumption
(ceiling height, wall thickness, inferred footprint arrangement, door swings,
window placements, listing qualifiers such as "into bay" or "max", and any
metric-vs-imperial discrepancy over 50 mm) is explicitly recorded in
`cad_assumptions` and `warnings`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
from typing import Any
import unicodedata

from room_by_room import units as units_mod
from room_by_room.parametric import geometry as geom

INTAKE_CAVEAT = (
    "Starter parametric model inferred from listing text; verify all wall "
    "lengths, thicknesses, openings and adjacencies against a measured survey "
    "before design sign-off."
)

DISCREPANCY_THRESHOLD_MM = 50
MIN_ROOM_DIM_MM = 300
MAX_ROOM_DIM_MM = 50_000

ROOM_TYPES: tuple[str, ...] = (
    "kitchen",
    "kitchen_diner",
    "dining",
    "living",
    "bedroom",
    "bathroom",
    "wc",
    "hallway",
    "utility",
    "study",
    "conservatory",
    "garage",
    "other",
)

FLOOR_FINISH_BY_TYPE: dict[str, str] = {
    "kitchen": "tile",
    "kitchen_diner": "tile",
    "dining": "oak",
    "living": "oak",
    "bedroom": "carpet",
    "bathroom": "stone",
    "wc": "stone",
    "hallway": "oak",
    "utility": "tile",
    "study": "oak",
    "conservatory": "terracotta",
    "garage": "slate",
    "other": "oak",
}

# Embedded verified subset of skills/blender-interiors/scripts/room_assets/catalogue.json
# used as fallback when catalogue.json is not adjacent to the installed package.
_FALLBACK_CATALOGUE: dict[str, dict[str, list[int]]] = {
    "sofa_three_seat": {"default": [2200, 950, 840], "min": [1700, 780, 700], "max": [2800, 1150, 1020]},
    "sofa_two_seat": {"default": [1650, 920, 840], "min": [1250, 750, 700], "max": [2000, 1100, 1020]},
    "block_armchair": {"default": [750, 780, 850], "min": [600, 650, 700], "max": [1100, 1000, 1100]},
    "rattan_armchair": {"default": [740, 790, 820], "min": [600, 650, 720], "max": [900, 950, 1000]},
    "dining_chair": {"default": [450, 450, 900], "min": [380, 380, 750], "max": [560, 600, 1100]},
    "office_chair": {"default": [640, 620, 980], "min": [520, 520, 820], "max": [760, 740, 1200]},
    "dining_table": {"default": [900, 1600, 750], "min": [500, 500, 400], "max": [1400, 3200, 1100]},
    "coffee_table": {"default": [1200, 650, 420], "min": [600, 400, 300], "max": [1800, 1100, 550]},
    "side_table": {"default": [400, 400, 500], "min": [250, 250, 350], "max": [800, 800, 750]},
    "desk": {"default": [1400, 700, 740], "min": [900, 500, 680], "max": [2000, 900, 820]},
    "console_table": {"default": [1200, 350, 800], "min": [700, 240, 700], "max": [1800, 480, 920]},
    "tv_unit": {"default": [1600, 420, 520], "min": [1000, 340, 380], "max": [2400, 550, 700]},
    "wardrobe": {"default": [1200, 600, 2200], "min": [700, 500, 1800], "max": [2400, 700, 2600]},
    "bedside_table": {"default": [480, 400, 560], "min": [340, 300, 420], "max": [650, 520, 720]},
    "kitchen_base_unit": {"default": [600, 620, 900], "min": [300, 550, 820], "max": [1200, 750, 960]},
    "kitchen_sink_unit": {"default": [1000, 620, 1140], "min": [600, 550, 1020], "max": [1400, 750, 1260]},
    "range_cooker": {"default": [900, 620, 920], "min": [550, 550, 860], "max": [1200, 720, 980]},
    "fridge_freezer": {"default": [600, 650, 1950], "min": [500, 550, 1400], "max": [1000, 800, 2200]},
    "dishwasher": {"default": [600, 600, 850], "min": [450, 540, 800], "max": [650, 660, 900]},
    "bathtub": {"default": [1700, 750, 560], "min": [1300, 650, 480], "max": [2000, 950, 680]},
    "walk_in_shower": {"default": [1200, 900, 2050], "min": [900, 750, 1900], "max": [1800, 1200, 2300]},
    "vanity_unit": {"default": [800, 480, 980], "min": [450, 360, 920], "max": [1600, 600, 1080]},
    "toilet": {"default": [380, 660, 800], "min": [340, 560, 720], "max": [460, 780, 900]},
    "double_bed": {"default": [1600, 2100, 1100], "min": [1350, 1900, 850], "max": [2100, 2300, 1450]},
    "single_bed": {"default": [1000, 2000, 1000], "min": [800, 1750, 780], "max": [1250, 2200, 1300]},
}

_CATALOGUE_CACHE: dict[str, dict[str, list[int]]] | None = None


def _load_asset_catalogue() -> dict[str, dict[str, list[int]]]:
    """Load verified asset size bounds from room_assets/catalogue.json when available."""
    global _CATALOGUE_CACHE
    if _CATALOGUE_CACHE is not None:
        return _CATALOGUE_CACHE

    from room_by_room import _pkgdata

    loaded: dict[str, dict[str, list[int]]] = {}
    try:
        cat_path = _pkgdata.find_asset_catalogue()
    except FileNotFoundError:
        cat_path = Path(__file__).resolve().parents[1] / "skills" / "blender-interiors" / "scripts" / "room_assets" / "catalogue.json"
    if cat_path.is_file():
        try:
            raw = json.loads(cat_path.read_text(encoding="utf-8-sig"))
            for asset_id, entry in (raw.get("assets") or {}).items():
                size_info = entry.get("size") or {}
                if all(k in size_info for k in ("default", "min", "max")):
                    loaded[asset_id] = {
                        "default": [int(round(v)) for v in size_info["default"]],
                        "min": [int(round(v)) for v in size_info["min"]],
                        "max": [int(round(v)) for v in size_info["max"]],
                    }
        except (OSError, ValueError, TypeError, KeyError):
            loaded = {}

    if not loaded:
        loaded = {k: {sk: list(sv) for sk, sv in v.items()} for k, v in _FALLBACK_CATALOGUE.items()}
    _CATALOGUE_CACHE = loaded
    return loaded


def _slug(text: str, prefix: str = "room") -> str:
    folded = unicodedata.normalize("NFKD", str(text).strip()).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", folded).strip("_").lower()
    if not cleaned:
        cleaned = prefix
    if cleaned[0].isdigit():
        cleaned = f"{prefix}_{cleaned}"
    return cleaned


def _unique_slug(text: str, seen: set[str], prefix: str = "room") -> str:
    base = _slug(text, prefix=prefix)
    if base not in seen:
        seen.add(base)
        return base
    idx = 2
    while f"{base}_{idx}" in seen:
        idx += 1
    candidate = f"{base}_{idx}"
    seen.add(candidate)
    return candidate


# ---------------------------------------------------------------------------
# Dimension parsing (metric, imperial, dual, qualifiers)
# ---------------------------------------------------------------------------

_QUALIFIER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("into bay", re.compile(r"\b(?:into|inc\.?|including|to)\s+bay(?:\s+window)?\b", re.IGNORECASE)),
    ("into alcove", re.compile(r"\b(?:into|inc\.?|including)\s+alcove\b", re.IGNORECASE)),
    ("into recess", re.compile(r"\b(?:into|inc\.?|including)\s+recess\b", re.IGNORECASE)),
    ("into wardrobe", re.compile(r"\b(?:into|inc\.?|including)\s+(?:built[\s-]in\s+)?wardrobes?\b", re.IGNORECASE)),
    ("into eaves", re.compile(r"\b(?:into|under)\s+(?:the\s+)?eaves\b", re.IGNORECASE)),
    ("into dormer", re.compile(r"\binto\s+dormer\b", re.IGNORECASE)),
    ("narrowing to", re.compile(r"\bnarrowing\s+to\b", re.IGNORECASE)),
    ("widening to", re.compile(r"\bwidening\s+to\b", re.IGNORECASE)),
    ("max", re.compile(r"\b(?:max\.?|maximum)\b", re.IGNORECASE)),
    ("min", re.compile(r"\b(?:min\.?|minimum)\b", re.IGNORECASE)),
    ("irregular", re.compile(r"\birregular(?:\s+shape)?\b", re.IGNORECASE)),
    ("l-shaped", re.compile(r"\bl[\s-]shaped\b", re.IGNORECASE)),
    ("approx", re.compile(r"(?:\bapprox\.?\b|\bapproximately\b|\bcirca\b|\bca\.|(?<!\w)~(?=\s*\d))", re.IGNORECASE)),
    ("overall", re.compile(r"\boverall\b", re.IGNORECASE)),
    ("plus recess", re.compile(r"\bplus\s+(?:recess|alcove|bay|doorway|cupboard)\b", re.IGNORECASE)),
    ("sloping ceiling", re.compile(r"\b(?:sloping|sloped)\s+ceiling\b|\brestricted\s+head\s*height\b", re.IGNORECASE)),
)

# Short inline qualifier permitted between dimension 1 and the 'x' / 'by' separator
_INLINE_QUAL = (
    r"(?:\s*\(?\s*(?:"
    r"max\.?|maximum|min\.?|minimum|approx\.?|overall|"
    r"(?:into|inc\.?|including|to)\s+(?:bay(?:\s+window)?|alcove|recess|wardrobes?|eaves|dormer)|"
    r"(?:narrowing|widening)\s+to\s+\d[\d.,'′’\"″\s]{0,14}(?:mm|cm|m|ft|in)?"
    r")\s*\)?)*"
)

_SEP = r"(?:\s*(?:[xX×✕*]|\bby\b)\s*)"

_NUM_EU = r"\d+(?:[.,]\d+)?"
_METRIC_UNIT = r"(?:mm|cm|metres|meters|mtrs|m)(?![A-Za-z2²])"

# Full metric pair where at least one unit is present
_METRIC_PAIR_RE = re.compile(
    rf"(?<![\dA-Za-z.,])"
    rf"(?P<v1>{_NUM_EU})\s*(?P<u1>{_METRIC_UNIT})?"
    rf"{_INLINE_QUAL}"
    rf"{_SEP}"
    rf"(?P<v2>{_NUM_EU})\s*(?P<u2>{_METRIC_UNIT})?",
    re.IGNORECASE,
)

# Single imperial feet + optional inches value (normalised quotes: ' for feet, " for inches)
_FRAC_IN = r"(?:\s+\d+\s*/\s*\d+)?"
_IMP_FEET_UNIT = r"(?:'|ft\.?|feet|foot)"
_IMP_INCH_UNIT = r'(?:"|in\.?|inches|inch)'

_IMP_SINGLE = (
    rf"(?P<ft>\d+(?:\.\d+)?)\s*{_IMP_FEET_UNIT}"
    rf"(?:\s*(?P<inc>\d+(?:\.\d+)?{_FRAC_IN})\s*(?:{_IMP_INCH_UNIT}|(?!(?:\s*(?:mm|cm|m|ft|feet|foot|'|in)\b))))?"
)

_IMP_PAIR_BOTH_RE = re.compile(
    rf"(?<![\dA-Za-z.])"
    rf"(?P<ft1>\d+(?:\.\d+)?)\s*{_IMP_FEET_UNIT}"
    rf"(?:\s*(?P<in1>\d+(?:\.\d+)?{_FRAC_IN})\s*(?:{_IMP_INCH_UNIT}|(?!(?:\s*(?:mm|cm|m|ft|feet|foot|'|in)\b))))?"
    rf"{_INLINE_QUAL}"
    rf"{_SEP}"
    rf"(?P<ft2>\d+(?:\.\d+)?)\s*{_IMP_FEET_UNIT}"
    rf"(?:\s*(?P<in2>\d+(?:\.\d+)?{_FRAC_IN})\s*(?:{_IMP_INCH_UNIT}|(?!(?:\s*(?:mm|cm|m|ft|feet|foot|'|in)\b))))?",
    re.IGNORECASE,
)

# Trailing feet unit only, e.g. "14 x 12 ft" or "14.5 by 11.25'"
_IMP_PAIR_TRAILING_RE = re.compile(
    rf"(?<![\dA-Za-z.'\"])"
    rf"(?P<ft1>\d+(?:\.\d+)?)"
    rf"{_INLINE_QUAL}"
    rf"{_SEP}"
    rf"(?P<ft2>\d+(?:\.\d+)?)\s*(?P<u2>ft\.?|feet|foot|')(?![A-Za-z])",
    re.IGNORECASE,
)

# Interleaved dual dimensions: "15' 6\" (4.72m) x 11' 2\" (3.40m)"
_INTERLEAVED_IMP_MET_RE = re.compile(
    rf"(?<![\dA-Za-z.])"
    rf"(?P<ft1>\d+(?:\.\d+)?)\s*{_IMP_FEET_UNIT}"
    rf"(?:\s*(?P<in1>\d+(?:\.\d+)?{_FRAC_IN})\s*(?:{_IMP_INCH_UNIT})?)?"
    rf"{_INLINE_QUAL}\s*\(\s*(?P<mv1>{_NUM_EU})\s*(?P<mu1>{_METRIC_UNIT})\s*\)"
    rf"{_INLINE_QUAL}"
    rf"{_SEP}"
    rf"(?P<ft2>\d+(?:\.\d+)?)\s*{_IMP_FEET_UNIT}"
    rf"(?:\s*(?P<in2>\d+(?:\.\d+)?{_FRAC_IN})\s*(?:{_IMP_INCH_UNIT})?)?"
    rf"{_INLINE_QUAL}\s*\(\s*(?P<mv2>{_NUM_EU})\s*(?P<mu2>{_METRIC_UNIT})\s*\)",
    re.IGNORECASE,
)

# Interleaved dual dimensions: "4.72m (15' 6\") x 3.40m (11' 2\")"
_INTERLEAVED_MET_IMP_RE = re.compile(
    rf"(?<![\dA-Za-z.,])"
    rf"(?P<mv1>{_NUM_EU})\s*(?P<mu1>{_METRIC_UNIT})"
    rf"{_INLINE_QUAL}\s*\(\s*"
    rf"(?P<ft1>\d+(?:\.\d+)?)\s*{_IMP_FEET_UNIT}"
    rf"(?:\s*(?P<in1>\d+(?:\.\d+)?{_FRAC_IN})\s*(?:{_IMP_INCH_UNIT})?)?"
    rf"\s*\)"
    rf"{_INLINE_QUAL}"
    rf"{_SEP}"
    rf"(?P<mv2>{_NUM_EU})\s*(?P<mu2>{_METRIC_UNIT})"
    rf"{_INLINE_QUAL}\s*\(\s*"
    rf"(?P<ft2>\d+(?:\.\d+)?)\s*{_IMP_FEET_UNIT}"
    rf"(?:\s*(?P<in2>\d+(?:\.\d+)?{_FRAC_IN})\s*(?:{_IMP_INCH_UNIT})?)?"
    rf"\s*\)",
    re.IGNORECASE,
)


def _normalise_quotes(text: str) -> str:
    """Normalise Unicode primes and curly quotes into ASCII apostrophe/quote."""
    s = text.replace("\u2033", '"').replace("\u201d", '"').replace("\u201c", '"')
    s = s.replace("\u2032", "'").replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("''", '"')
    return s


def _parse_inch_value(raw: str | None) -> float | None:
    if raw is None:
        return 0.0
    cleaned = raw.strip()
    if not cleaned:
        return 0.0
    if "/" in cleaned:
        parts = cleaned.split()
        if len(parts) == 2:
            whole = float(parts[0])
            num_s, den_s = parts[1].split("/", 1)
            den = float(den_s)
            if den <= 0:
                return None
            val = whole + float(num_s) / den
        else:
            num_s, den_s = cleaned.split("/", 1)
            den = float(den_s)
            if den <= 0:
                return None
            val = float(num_s) / den
    else:
        val = float(cleaned)
    if val < 0.0 or val >= 12.0:
        return None
    return val


def _metric_to_mm(raw_num: str, unit: str) -> int | None:
    u = unit.strip().lower()
    if u == "mm":
        # In millimetres, comma followed by 3 digits is a thousands separator (e.g. 4,720 mm)
        if "," in raw_num and re.fullmatch(r"\d{1,3}(?:,\d{3})+", raw_num):
            val = float(raw_num.replace(",", ""))
        else:
            val = float(raw_num.replace(",", "."))
        mm = val
    elif u == "cm":
        val = float(raw_num.replace(",", "."))
        mm = val * 10.0
    else:
        # metres (m, metre, meter, mtrs)
        val = float(raw_num.replace(",", "."))
        mm = val * 1000.0
    if not math.isfinite(mm):
        return None
    rounded = int(round(mm))
    if not (MIN_ROOM_DIM_MM <= rounded <= MAX_ROOM_DIM_MM):
        return None
    return rounded


def _imperial_to_mm(ft_raw: str, in_raw: str | None) -> int | None:
    feet = float(ft_raw)
    inches = _parse_inch_value(in_raw)
    if inches is None:
        return None
    # Decimal feet with separate inches (e.g. 14.5' 6") is malformed
    if "." in ft_raw and in_raw is not None and in_raw.strip():
        return None
    mm = units_mod.feet_inches_to_mm(feet, inches)
    if not math.isfinite(mm):
        return None
    rounded = int(round(mm))
    if not (MIN_ROOM_DIM_MM <= rounded <= MAX_ROOM_DIM_MM):
        return None
    return rounded


def _extract_qualifiers(text: str) -> list[str]:
    found: list[str] = []
    for label, pattern in _QUALIFIER_PATTERNS:
        if pattern.search(text):
            if label not in found:
                found.append(label)
    return found


def _parse_dimension_pair_with_span(text: str) -> tuple[dict[str, Any], int, int] | None:
    """Internal helper returning `(parsed_dict, start_index, end_index)` in `text`."""
    if not isinstance(text, str) or not text.strip():
        return None

    norm = _normalise_quotes(text)

    metric_mm: list[int] | None = None
    imperial_mm: list[int] | None = None
    raw_metric: str | None = None
    raw_imperial: str | None = None
    spans: list[tuple[int, int]] = []

    # 1. Check interleaved dual expressions first (e.g. 15'6" (4.72m) x 11'2" (3.40m))
    for interleaved_re in (_INTERLEAVED_IMP_MET_RE, _INTERLEAVED_MET_IMP_RE):
        m = interleaved_re.search(norm)
        if m:
            mw = _metric_to_mm(m.group("mv1"), m.group("mu1"))
            md = _metric_to_mm(m.group("mv2"), m.group("mu2"))
            iw = _imperial_to_mm(m.group("ft1"), m.group("in1"))
            id_ = _imperial_to_mm(m.group("ft2"), m.group("in2"))
            if mw and md and iw and id_:
                metric_mm = [mw, md]
                imperial_mm = [iw, id_]
                raw_metric = f"{m.group('mv1')}{m.group('mu1')} x {m.group('mv2')}{m.group('mu2')}"
                in1 = f" {m.group('in1')}\"" if m.group("in1") else ""
                in2 = f" {m.group('in2')}\"" if m.group("in2") else ""
                raw_imperial = f"{m.group('ft1')}'{in1} x {m.group('ft2')}'{in2}"
                spans.append((m.start(), m.end()))
                break

    # 2. Otherwise search independently for metric pair and imperial pair
    if metric_mm is None and imperial_mm is None:
        # Imperial search (full pair first, then trailing-unit pair like "14 x 12 ft")
        for m in _IMP_PAIR_BOTH_RE.finditer(norm):
            iw = _imperial_to_mm(m.group("ft1"), m.group("in1"))
            id_ = _imperial_to_mm(m.group("ft2"), m.group("in2"))
            if iw and id_:
                imperial_mm = [iw, id_]
                raw_imperial = m.group(0).strip()
                spans.append((m.start(), m.end()))
                break

        if imperial_mm is None:
            for m in _IMP_PAIR_TRAILING_RE.finditer(norm):
                iw = _imperial_to_mm(m.group("ft1"), None)
                id_ = _imperial_to_mm(m.group("ft2"), None)
                if iw and id_:
                    imperial_mm = [iw, id_]
                    raw_imperial = m.group(0).strip()
                    spans.append((m.start(), m.end()))
                    break

        # Metric search (masking any imperial span so digits inside imperial never leak)
        metric_search_text = norm
        if spans:
            s0, s1 = spans[0]
            metric_search_text = norm[:s0] + (" " * (s1 - s0)) + norm[s1:]

        for m in _METRIC_PAIR_RE.finditer(metric_search_text):
            u1 = m.group("u1")
            u2 = m.group("u2")
            if not u1 and not u2:
                continue
            # Reject "sq m" / "sq. m" area fragments preceding the match
            prefix = metric_search_text[max(0, m.start() - 8) : m.start()].lower()
            if re.search(r"\bsq\.?\s*$", prefix):
                continue
            eff_u1 = u1 or u2
            eff_u2 = u2 or u1
            mw = _metric_to_mm(m.group("v1"), eff_u1)
            md = _metric_to_mm(m.group("v2"), eff_u2)
            if mw and md:
                metric_mm = [mw, md]
                raw_metric = norm[m.start() : m.end()].strip()
                spans.append((m.start(), m.end()))
                break

    if metric_mm is None and imperial_mm is None:
        return None

    # Prefer exact metric millimetres whenever metric is present
    if metric_mm is not None:
        width_mm, depth_mm = metric_mm[0], metric_mm[1]
        source_system = "metric"
    else:
        assert imperial_mm is not None
        width_mm, depth_mm = imperial_mm[0], imperial_mm[1]
        source_system = "imperial"

    discrepancy_mm = 0
    if metric_mm is not None and imperial_mm is not None:
        discrepancy_mm = max(
            abs(metric_mm[0] - imperial_mm[0]),
            abs(metric_mm[1] - imperial_mm[1]),
        )
    discrepancy_flagged = discrepancy_mm > DISCREPANCY_THRESHOLD_MM

    qualifiers = _extract_qualifiers(norm)
    area_m2 = round((width_mm * depth_mm) / 1_000_000.0, 2)

    span_start = min(s[0] for s in spans)
    span_end = max(s[1] for s in spans)

    payload = {
        "width_mm": width_mm,
        "depth_mm": depth_mm,
        "area_m2": area_m2,
        "source_system": source_system,
        "has_metric": metric_mm is not None,
        "has_imperial": imperial_mm is not None,
        "metric_mm": metric_mm,
        "imperial_mm": imperial_mm,
        "raw_metric": raw_metric,
        "raw_imperial": raw_imperial,
        "discrepancy_mm": discrepancy_mm,
        "discrepancy_flagged": discrepancy_flagged,
        "qualifiers": qualifiers,
        "raw_text": text.strip(),
    }
    return (payload, span_start, span_end)


def parse_dimension_pair(text: str) -> dict[str, Any] | None:
    """Parse a real-world room dimension pair in metric, imperial or dual format.

    Supports metres, centimetres, millimetres, EU comma decimals, Unicode
    multiplication signs (`x`, `×`, `by`), imperial feet and inches (ASCII and
    Unicode prime marks), dual listings (preferring exact metric millimetres
    and flagging discrepancies > 50 mm), and estate-agent qualifiers such as
    `max`, `into bay`, `into alcove`, `narrowing to`, `irregular` and `approx`.
    """
    parsed = _parse_dimension_pair_with_span(text)
    if parsed is None:
        return None
    return parsed[0]


# ---------------------------------------------------------------------------
# Room type inference and listing text extraction
# ---------------------------------------------------------------------------

_ROOM_TYPE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    # Compound kitchen-dining spaces before plain kitchen or dining
    (
        "kitchen_diner",
        re.compile(
            r"\b(?:"
            r"kitchen\s*[/&+\-]\s*(?:diner|dining|breakfast|family|living)|"
            r"kitchen\s+(?:and\s+)?(?:diner|dining|breakfast|family)\b|"
            r"(?:breakfast|family|eat[\s-]in|open[\s-]plan)\s+kitchen|"
            r"wohnk[uü]che|wohnkueche|essk[uü]che|esskueche|"
            r"cuisine\s+(?:ouverte|salle\s+[aà]\s+manger)|"
            r"cocina\s+comedor"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    # Living/Dining compound maps to living
    (
        "living",
        re.compile(
            r"\b(?:living|lounge|sitting|reception)\s*[/&+\-]\s*(?:diner|dining)\b|"
            r"\bwohn[\s\-/]+esszimmer\b",
            re.IGNORECASE,
        ),
    ),
    # Bathrooms (check before WC so "Bathroom / WC" stays bathroom)
    (
        "bathroom",
        re.compile(
            r"\b(?:"
            r"bath\s*room|family\s+bath|main\s+bath|full\s+bath|"
            r"(?:master|primary|principal)\s+bath(?:room)?|"
            r"en[\s-]?suite|shower\s+room|wet\s*room|jack\s+and\s+jill|"
            r"badezimmer|duschbad|vollbad|bad|"
            r"salle\s+de\s+bains?|salle\s+d['’]eau|"
            r"(?:cuarto\s+de\s+)?ba[nñ]o|bagno|badkamer"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    # Standalone WC / cloakroom / powder room / half bath
    (
        "wc",
        re.compile(
            r"\b(?:"
            r"w\.?\s*c\.?|cloak\s*room|powder\s+room|half\s+bath(?:room)?|"
            r"guest\s+toilet|toilet|lavatory|"
            r"g[aä]ste[\s-]?wc|gaeste[\s-]?wc|g[aä]stetoilette|toilettes|aseo"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "kitchen",
        re.compile(
            r"\b(?:"
            r"kitchen|kitchenette|scullery|"
            r"k[uü]che|kueche|kochnische|cuisine|cocina|cucina|keuken"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "dining",
        re.compile(
            r"\b(?:"
            r"dining(?:\s+(?:room|area))?|breakfast\s+(?:room|nook)|"
            r"esszimmer|salle\s+[aà]\s+manger|comedor|sala\s+da\s+pranzo|eetkamer"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "bedroom",
        re.compile(
            r"\b(?:"
            r"bed\s*room|bed\s*\d+|br\s*\d+|"
            r"(?:master|primary|principal|guest|double|single)\s+(?:bed(?:room)?|suite|room)|"
            r"nursery|schlafzimmer|kinderzimmer|g[aä]stezimmer|gaestezimmer|"
            r"chambre|dormitorio|habitaci[oó]n|camera\s+da\s+letto|slaapkamer"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "conservatory",
        re.compile(
            r"\b(?:"
            r"conservatory|sun\s*room|orangery|garden\s+room|winter\s*garden|"
            r"wintergarten|v[eé]randa|solarium|four\s+season\s+room"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "living",
        re.compile(
            r"\b(?:"
            r"living(?:\s+(?:room|area))?|lounge|reception(?:\s+room)?|"
            r"sitting\s+room|drawing\s+room|front\s+room|family\s+room|"
            r"great\s+room|parlou?r|den|snug|salon|tv\s+room|media\s+room|play\s*room|"
            r"wohnzimmer|wohnraum|s[eé]jour|sal[oó]n|soggiorno|woonkamer"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "utility",
        re.compile(
            r"\b(?:"
            r"utility(?:\s+room)?|laundry(?:\s+room)?|boot\s+room|mud\s*room|"
            r"boiler\s+room|plant\s+room|pantry|"
            r"hauswirtschaftsraum|hwr|waschk[uü]che|waschkueche|buanderie|lavadero|bijkeuken"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "study",
        re.compile(
            r"\b(?:"
            r"study|(?:home\s+)?office|work\s*room|work\s*space|library|studio|"
            r"arbeitszimmer|b[uü]ro|buero|bureau|despacho|estudio|studeerkamer"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "hallway",
        re.compile(
            r"\b(?:"
            r"hall\s*way|entrance(?:\s+hall)?|entry(?:\s*way)?|foyer|vestibule|"
            r"porch|lobby|corridor|passage|landing|reception\s+hall|inner\s+hall|hall|"
            r"flur|diele|eingang(?:sbereich)?|vorraum|entr[eé]e|couloir|"
            r"recibidor|pasillo|ingresso|hal|gang"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "garage",
        re.compile(
            r"\b(?:garage|workshop|tiefgarage)\b",
            re.IGNORECASE,
        ),
    ),
)


def infer_room_type(name: str) -> str:
    """Infer a canonical Room by Room `room_type` from a UK, US or EU room name."""
    cleaned = name.strip()
    for room_type, pattern in _ROOM_TYPE_RULES:
        if pattern.search(cleaned):
            return room_type
    return "other"


_NOISE_LINE_RE = re.compile(
    r"^\s*(?:"
    r"epc(?:\s+rating)?|council\s+tax|guide\s+price|asking\s+price|price|"
    r"offers\s+(?:over|in\s+(?:the\s+)?region|in\s+excess)|"
    r"kaufpreis|kaltmiete|warmmiete|nebenkosten|prix|precio|"
    r"tenure|freehold|leasehold|share\s+of\s+freehold|service\s+charge|"
    r"ground\s+rent|hoa(?:\s+fees?)?|property\s+tax|taxes?|"
    r"(?:approx\.?\s+)?(?:total|gross)\s+(?:internal\s+)?(?:floor\s+|living\s+)?area|"
    r"floor\s+area|living\s+area|wohnfl[aä]che|nutzfl[aä]che|surface\s+habitable|"
    r"(?:plot|lot|site|land)\s+(?:size|area|dimensions?)|"
    r"year\s+built|mls(?:\s*#|\s+number)?|ref(?:erence)?\s*:|"
    r"bedrooms\s*:?\s*\d+\s*$|bathrooms\s*:?\s*\d+\s*$|\d+\s+(?:bed|bath)rooms?\s*$|"
    r"key\s+features|property\s+description|summary|disclaimer|please\s+note|"
    r"viewing|directions|local\s+authority|heating|parking|broadband|utilities"
    r")\b",
    re.IGNORECASE,
)

_EXTERIOR_ONLY_RE = re.compile(
    r"^\s*(?:"
    r"(?:rear|front|back|side|enclosed|private|communal|south[\s-]facing|west[\s-]facing|east[\s-]facing|north[\s-]facing)?\s*"
    r"garden(?!\s+(?:room|conservatory|studio|office|annexe|annex))|"
    r"back\s*yard|front\s*yard|courtyard|patio|terrace|deck(?:ing)?|balcony|"
    r"drive\s*way|forecourt|car\s*port|outbuilding|shed|allotment|"
    r"garten|terrasse|balkon|jardin"
    r")\b",
    re.IGNORECASE,
)

_FLOOR_HEADER_RE = re.compile(
    r"^\s*(?:"
    r"(?:lower\s+|upper\s+)?ground\s+floor|"
    r"(?:first|second|third|fourth|1st|2nd|3rd|4th|top|main|upper|lower)\s+(?:floor|level|storey|story)|"
    r"basement(?:\s+level)?|cellar\s+level|attic\s+level|mezzanine|"
    r"erdgeschoss|obergeschoss|dachgeschoss|untergeschoss|kellergeschoss|"
    r"rez[\s-]de[\s-]chauss[eé]e|[eé]tage|"
    r"accommodation|room\s+(?:dimensions?|sizes?|measurements?)|measurements?|interior\s+features"
    r")\s*:?\s*$",
    re.IGNORECASE,
)

_TABLE_HEADER_TOKENS = {
    "room", "rooms", "space", "area", "floor", "level", "dimensions",
    "dimension", "size", "sizes", "metric", "imperial", "notes", "description",
    "zimmer", "raum", "maße", "masse", "pièce", "piece",
}


def _strip_formatting(line: str) -> str:
    """Remove leading bullet/numbering/heading markers and Markdown emphasis."""
    s = line.strip()
    s = re.sub(r"^#{1,6}\s+", "", s)
    s = re.sub(r"^(?:[-*•▪▸►–]|\d+[.)])\s+", "", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"__([^_]+)__", r"\1", s)
    return s.strip()


def _clean_room_name(raw_name: str) -> str:
    s = _strip_formatting(raw_name)
    # Remove trailing separators, open brackets, or measurement intro words
    s = re.sub(r"[\s:,\-–|( \[~]+$", "", s).strip()
    s = re.sub(
        r"\b(?:approx\.?|approximately|measuring|measures|dimensions?|size|circa|ca\.)$",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    s = re.sub(r"[\s:,\-–|( \[~]+$", "", s).strip()
    return s


def _is_floor_level_cell(cell: str) -> bool:
    return bool(
        re.fullmatch(
            r"(?:ground|first|second|third|1st|2nd|3rd|main|upper|lower|basement|g|1|2)(?:\s+(?:floor|level))?",
            cell.strip(),
            re.IGNORECASE,
        )
    )


def _is_plausible_room_heading(line: str) -> bool:
    """Return True if a dimension-less line looks like a standalone room title."""
    cleaned = _clean_room_name(line)
    if not cleaned or len(cleaned) > 48:
        return False
    if _NOISE_LINE_RE.match(cleaned) or _FLOOR_HEADER_RE.match(cleaned):
        return False
    if re.search(r"[£$€]", cleaned):
        return False
    # Sentence-like prose (multiple clauses / ends in full stop with > 4 words) is a description, not a heading
    words = cleaned.split()
    if len(words) > 6:
        return False
    if cleaned.endswith(".") and len(words) > 2:
        return False
    if re.search(r"[!?]", cleaned):
        return False
    # Must contain at least one alphabetic character
    if not any(ch.isalpha() for ch in cleaned):
        return False
    return True


def _extract_rooms_from_text(text: str) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Extract parsed room dictionaries, detected floor headers, and extraction warnings."""
    raw_lines = text.splitlines()
    rooms: list[dict[str, Any]] = []
    warnings: list[str] = []
    floors_seen: list[str] = []
    current_floor: str | None = None
    pending_name: str | None = None
    unnamed_counter = 0

    for raw_line in raw_lines:
        stripped = raw_line.strip()
        if not stripped:
            pending_name = None
            continue

        # Skip Markdown table divider lines (e.g. "| --- | --- |")
        if re.fullmatch(r"\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?", stripped):
            continue

        # Handle Markdown table rows containing pipe delimiters
        if "|" in stripped and stripped.count("|") >= 2:
            cells = [_strip_formatting(c) for c in stripped.strip("|").split("|")]
            non_empty = [c for c in cells if c]
            if not non_empty:
                continue
            # Skip table header rows
            if all(c.lower() in _TABLE_HEADER_TOKENS for c in non_empty):
                continue

            row_floor = current_floor
            name_cell = ""
            dim_parts: list[str] = []
            for idx, cell in enumerate(cells):
                if not cell:
                    continue
                if idx == 0 and _is_floor_level_cell(cell) and len(non_empty) >= 3:
                    row_floor = cell
                    if row_floor not in floors_seen:
                        floors_seen.append(row_floor)
                    continue
                if not name_cell and _parse_dimension_pair_with_span(cell) is None:
                    name_cell = _clean_room_name(cell)
                else:
                    dim_parts.append(cell)

            dim_blob = " ".join(dim_parts) if dim_parts else " ".join(cells)
            parsed_span = _parse_dimension_pair_with_span(dim_blob)
            if parsed_span is None:
                continue
            dim_info = parsed_span[0]
            if name_cell and _NOISE_LINE_RE.match(name_cell):
                continue
            if name_cell and _EXTERIOR_ONLY_RE.match(name_cell):
                warnings.append(
                    f"Excluded exterior space '{name_cell}' ({dim_info['width_mm']} x {dim_info['depth_mm']} mm) from indoor floor plan."
                )
                continue
            if not name_cell:
                unnamed_counter += 1
                name_cell = f"Room {unnamed_counter}"
                warnings.append(f"Listing line had dimensions without a room name; labelled as '{name_cell}'.")
            rooms.append(
                {
                    "name": name_cell,
                    "room_type": infer_room_type(name_cell),
                    "floor_level": row_floor,
                    "dimension": dim_info,
                }
            )
            pending_name = None
            continue

        cleaned_line = _strip_formatting(stripped)

        # Check floor/section headers (e.g. "Ground Floor", "First Floor")
        if _FLOOR_HEADER_RE.match(cleaned_line) and _parse_dimension_pair_with_span(cleaned_line) is None:
            header_title = cleaned_line.rstrip(":").strip()
            if not re.match(r"^(?:accommodation|room\s+|measurements?|interior)", header_title, re.IGNORECASE):
                current_floor = header_title
                if current_floor not in floors_seen:
                    floors_seen.append(current_floor)
            pending_name = None
            continue

        # Check explicit metadata/noise lines before dimension parsing
        if _NOISE_LINE_RE.match(cleaned_line):
            pending_name = None
            continue

        parsed_span = _parse_dimension_pair_with_span(cleaned_line)
        if parsed_span is None:
            # Possibly a standalone room heading preceding a dimension line on the next line
            if _is_plausible_room_heading(cleaned_line):
                pending_name = _clean_room_name(cleaned_line)
            else:
                pending_name = None
            continue

        dim_info, span_start, _span_end = parsed_span
        prefix_raw = cleaned_line[:span_start]
        prefix_name = _clean_room_name(prefix_raw)

        # If a pending heading exists and this line starts directly with the dimension
        if not prefix_name and pending_name:
            room_name = pending_name
            pending_name = None
        elif prefix_name:
            room_name = prefix_name
            pending_name = None
        else:
            unnamed_counter += 1
            room_name = f"Room {unnamed_counter}"
            pending_name = None
            warnings.append(f"Listing line had dimensions without a room name; labelled as '{room_name}'.")

        if _NOISE_LINE_RE.match(room_name):
            continue
        if _EXTERIOR_ONLY_RE.match(room_name):
            warnings.append(
                f"Excluded exterior space '{room_name}' ({dim_info['width_mm']} x {dim_info['depth_mm']} mm) from indoor floor plan."
            )
            continue

        rooms.append(
            {
                "name": room_name,
                "room_type": infer_room_type(room_name),
                "floor_level": current_floor,
                "dimension": dim_info,
            }
        )

    return rooms, floors_seen, warnings


# ---------------------------------------------------------------------------
# Non-overlapping 2-row architectural footprint & opening synthesis
# ---------------------------------------------------------------------------

_DAY_TYPES = {"hallway", "living", "dining", "kitchen", "kitchen_diner", "conservatory", "study", "garage"}
_COMPACT_WET_TYPES = {"bathroom", "wc", "utility"}


def _order_row_rooms(row_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Arrange rooms within a row so hubs sit centrally and wet rooms sit on outer ends."""
    if len(row_items) <= 2:
        # Keep non-wet room at index 0 where possible so spine overlap at x=0 is generous
        return sorted(row_items, key=lambda r: (1 if r["room_type"] in _COMPACT_WET_TYPES else 0))

    hubs = [r for r in row_items if r["room_type"] in {"hallway", "living", "dining", "kitchen_diner"}]
    normal = [
        r
        for r in row_items
        if r["room_type"] not in {"hallway", "living", "dining", "kitchen_diner"}
        and r["room_type"] not in _COMPACT_WET_TYPES
    ]
    wets = [r for r in row_items if r["room_type"] in _COMPACT_WET_TYPES]

    # Place larger habitable rooms on the left/centre, hubs centrally, wet rooms at the far right
    # (or split wet rooms across right end and second-to-end) so index 0 is never a tiny WC.
    ordered: list[dict[str, Any]] = []
    if normal:
        ordered.append(normal[0])
        rest_normal = normal[1:]
    else:
        rest_normal = []

    ordered.extend(hubs)
    ordered.extend(rest_normal)
    ordered.extend(wets)
    return ordered


def _assign_two_row_layout(
    parsed_rooms: list[dict[str, Any]],
    wall_thickness_mm: int,
) -> tuple[list[dict[str, Any]], list[str], list[str], int]:
    """Place rooms into a clean non-overlapping 2-row footprint with shared spine wall.

    Returns `(layout_rooms, row0_ids, row1_ids, spine_y_mm)`.
    """
    n = len(parsed_rooms)
    if n <= 2:
        row0 = _order_row_rooms(list(parsed_rooms))
        row1: list[dict[str, Any]] = []
    else:
        # Try semantic day/private split first if both groups are non-empty and reasonably balanced
        day_group = [r for r in parsed_rooms if r["room_type"] in _DAY_TYPES]
        priv_group = [r for r in parsed_rooms if r["room_type"] not in _DAY_TYPES]
        use_semantic = False
        if day_group and priv_group:
            w_day = sum(r["width_mm"] for r in day_group)
            w_priv = sum(r["width_mm"] for r in priv_group)
            ratio = max(w_day, w_priv) / max(1, min(w_day, w_priv))
            if ratio <= 2.2:
                use_semantic = True

        if use_semantic:
            row0 = _order_row_rooms(day_group)
            row1 = _order_row_rooms(priv_group)
        else:
            # Width-balanced 2-row split while keeping hallway/living in Row 0
            row0_acc: list[dict[str, Any]] = []
            row1_acc: list[dict[str, Any]] = []
            w0, w1 = 0, 0
            # Place hallway or living first in row 0
            prioritised = sorted(
                parsed_rooms,
                key=lambda r: (
                    0 if r["room_type"] == "hallway" else (1 if r["room_type"] == "living" else 2),
                    -r["width_mm"],
                ),
            )
            for item in prioritised:
                if not row0_acc:
                    row0_acc.append(item)
                    w0 += item["width_mm"]
                elif not row1_acc:
                    row1_acc.append(item)
                    w1 += item["width_mm"]
                elif w0 <= w1:
                    row0_acc.append(item)
                    w0 += item["width_mm"]
                else:
                    row1_acc.append(item)
                    w1 += item["width_mm"]
            row0 = _order_row_rooms(row0_acc)
            row1 = _order_row_rooms(row1_acc)

    spine_y = max(r["depth_mm"] for r in row0)
    gap = int(wall_thickness_mm)

    layout_rooms: list[dict[str, Any]] = []
    cur_x = 0
    for idx, item in enumerate(row0):
        x0 = cur_x
        x1 = cur_x + item["width_mm"]
        y1 = spine_y
        y0 = spine_y - item["depth_mm"]
        enriched = dict(item)
        enriched["row"] = 0
        enriched["row_index"] = idx
        enriched["row_len"] = len(row0)
        enriched["rect_mm"] = [x0, y0, x1, y1]
        layout_rooms.append(enriched)
        cur_x = x1 + gap

    cur_x = 0
    for idx, item in enumerate(row1):
        x0 = cur_x
        x1 = cur_x + item["width_mm"]
        y0 = spine_y + gap
        y1 = y0 + item["depth_mm"]
        enriched = dict(item)
        enriched["row"] = 1
        enriched["row_index"] = idx
        enriched["row_len"] = len(row1)
        enriched["rect_mm"] = [x0, y0, x1, y1]
        layout_rooms.append(enriched)
        cur_x = x1 + gap

    return (
        layout_rooms,
        [r["id"] for r in row0],
        [r["id"] for r in row1],
        spine_y,
    )


def _edge_free_intervals(
    edge_len: float,
    occupied: list[tuple[float, float]],
    margin: float = 150.0,
) -> list[tuple[float, float]]:
    """Return sorted free sub-intervals inside `[margin, edge_len - margin]`."""
    lo = margin
    hi = edge_len - margin
    if hi <= lo:
        return []
    cuts = [(max(lo, a - 120.0), min(hi, b + 120.0)) for a, b in occupied]
    return geom.subtract_intervals((lo, hi), cuts)


def _plan_openings(
    layout_rooms: list[dict[str, Any]],
    wall_thickness_mm: int,
    ceiling_height_mm: int,
) -> tuple[list[dict[str, Any]], str]:
    """Generate entrance door, spanning-tree connecting doors, and balanced windows.

    Returns `(openings_list, entry_room_id)`.
    """
    room_map = {r["id"]: r for r in layout_rooms}
    openings: list[dict[str, Any]] = []
    used_opening_ids: set[str] = set()

    # Track occupied intervals per (room_id, wall_name) AND global spine intervals
    room_wall_occ: dict[tuple[str, str], list[tuple[float, float]]] = {}
    spine_occ: list[tuple[float, float]] = []

    def reserve(room_id: str, wall_name: str, off: float, width: float, *, spine_range: tuple[float, float] | None = None) -> None:
        room_wall_occ.setdefault((room_id, wall_name), []).append((off, off + width))
        if spine_range is not None:
            spine_occ.append(spine_range)

    door_height = min(2040, max(1750, int(ceiling_height_mm - 200)))
    if door_height >= ceiling_height_mm:
        door_height = max(1200, int(ceiling_height_mm - 80))

    # 1. Pick entrance room (prefer hallway in row 0, else living in row 0, else hallway/living, else row 0[0])
    def _entry_rank(r: dict[str, Any]) -> tuple[int, int, int]:
        rt = r["room_type"]
        if rt == "hallway" and r["row"] == 0:
            return (0, 0, -r["width_mm"])
        if rt == "living" and r["row"] == 0:
            return (1, 0, -r["width_mm"])
        if rt == "hallway":
            return (2, r["row"], -r["width_mm"])
        if rt in {"living", "kitchen_diner", "dining"}:
            return (3, r["row"], -r["width_mm"])
        return (4, r["row"], -r["width_mm"])

    entry_room = min(layout_rooms, key=_entry_rank)
    entry_wall = "south" if entry_room["row"] == 0 else "north"
    entry_edge_len = entry_room["width_mm"]
    entry_w = min(900, max(500, entry_edge_len - 200))
    entry_off = min(200, max(50, int((entry_edge_len - entry_w) // 2)))
    if entry_off + entry_w > entry_edge_len - 20:
        entry_off = max(10, int((entry_edge_len - entry_w) // 2))

    entry_door_id = _unique_slug(f"{entry_room['id']}_entrance_door", used_opening_ids, prefix="door")
    openings.append(
        {
            "id": entry_door_id,
            "name": "Front entrance door",
            "kind": "door",
            "door_type": "hinged",
            "room": entry_room["id"],
            "wall": entry_wall,
            "offset_mm": entry_off,
            "width_mm": entry_w,
            "height_mm": door_height,
            "hinge": "start",
            "swing": "inward",
            "open_angle_deg": 90,
            "state": "open",
            "include_leaf_in_routes": True,
        }
    )
    reserve(entry_room["id"], entry_wall, entry_off, entry_w)

    # 2. Build candidate adjacency edges across shared walls (horizontal & vertical)
    candidates: list[dict[str, Any]] = []
    gap = int(wall_thickness_mm)

    for i in range(len(layout_rooms)):
        a = layout_rooms[i]
        ax0, ay0, ax1, ay1 = a["rect_mm"]
        for j in range(i + 1, len(layout_rooms)):
            b = layout_rooms[j]
            bx0, by0, bx1, by1 = b["rect_mm"]

            # Horizontal adjacency within same row (A west of B)
            if a["row"] == b["row"] and abs(bx0 - (ax1 + gap)) <= 1:
                ov_lo = max(ay0, by0)
                ov_hi = min(ay1, by1)
                overlap = ov_hi - ov_lo
                if overlap >= 520:
                    candidates.append(
                        {
                            "a": a["id"],
                            "b": b["id"],
                            "axis": "V",
                            "a_wall": "east",
                            "b_wall": "west",
                            "ov_lo": ov_lo,
                            "ov_hi": ov_hi,
                            "overlap": overlap,
                        }
                    )
            elif a["row"] == b["row"] and abs(ax0 - (bx1 + gap)) <= 1:
                ov_lo = max(ay0, by0)
                ov_hi = min(ay1, by1)
                overlap = ov_hi - ov_lo
                if overlap >= 520:
                    candidates.append(
                        {
                            "a": b["id"],
                            "b": a["id"],
                            "axis": "V",
                            "a_wall": "east",
                            "b_wall": "west",
                            "ov_lo": ov_lo,
                            "ov_hi": ov_hi,
                            "overlap": overlap,
                        }
                    )
            # Spine adjacency between Row 0 (A) and Row 1 (B)
            elif a["row"] == 0 and b["row"] == 1 and abs(by0 - (ay1 + gap)) <= 1:
                ov_lo = max(ax0, bx0)
                ov_hi = min(ax1, bx1)
                overlap = ov_hi - ov_lo
                if overlap >= 520:
                    candidates.append(
                        {
                            "a": a["id"],
                            "b": b["id"],
                            "axis": "H",
                            "a_wall": "north",
                            "b_wall": "south",
                            "ov_lo": ov_lo,
                            "ov_hi": ov_hi,
                            "overlap": overlap,
                        }
                    )

    # Spanning-tree edge scoring: strongly prefer overlaps wide enough for an
    # 850 mm accessible door, then prefer hubs (hallway, living, dining,
    # kitchen_diner), and avoid routing through bathrooms/WCs.
    def _edge_cost(edge: dict[str, Any]) -> tuple[int, int, float]:
        ra = room_map[edge["a"]]
        rb = room_map[edge["b"]]
        types = {ra["room_type"], rb["room_type"]}
        wet_count = sum(1 for r in (ra, rb) if r["room_type"] in {"bathroom", "wc"})
        if wet_count == 2:
            tier = 5
        elif "hallway" in types:
            tier = 0
        elif types & {"living", "dining", "kitchen_diner"}:
            tier = 1
        elif wet_count == 1:
            tier = 3
        else:
            tier = 2
        if edge["overlap"] >= 930:
            width_tier = 0
        elif edge["overlap"] >= 820:
            width_tier = 1
        else:
            width_tier = 2
        return (width_tier, tier, -float(edge["overlap"]))

    def _door_width_for_overlap(overlap: int) -> int:
        if overlap >= 930:
            return 850
        if overlap >= 820:
            return 762
        return max(440, overlap - 60)

    # Union-Find for minimum spanning tree
    parent = {r["id"]: r["id"] for r in layout_rooms}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: str, y: str) -> bool:
        rx, ry = find(x), find(y)
        if rx == ry:
            return False
        parent[rx] = ry
        return True

    selected_edges: list[dict[str, Any]] = []
    for edge in sorted(candidates, key=_edge_cost):
        # Verify spine intervals do not collide with an already placed spine door
        ov_lo, ov_hi = edge["ov_lo"], edge["ov_hi"]
        overlap = edge["overlap"]
        desired_w = _door_width_for_overlap(overlap)

        if edge["axis"] == "H":
            # Check free interval on spine within [ov_lo, ov_hi]
            margin = min(150.0, max(30.0, (overlap - desired_w) / 2.0))
            free = geom.subtract_intervals(
                (ov_lo + margin, ov_hi - margin),
                [(s0 - 100.0, s1 + 100.0) for s0, s1 in spine_occ],
            )
            valid_seg = [seg for seg in free if seg[1] - seg[0] >= desired_w]
            if not valid_seg:
                continue

        if union(edge["a"], edge["b"]):
            selected_edges.append(edge)

    # Emit one hinged door per selected spanning-tree edge
    for edge in selected_edges:
        ra = room_map[edge["a"]]
        rb = room_map[edge["b"]]
        ov_lo = edge["ov_lo"]
        ov_hi = edge["ov_hi"]
        overlap = ov_hi - ov_lo

        door_w = _door_width_for_overlap(overlap)

        # Pick door position along shared interval [ov_lo, ov_hi] near one end (corner-hugging)
        # so the centre of both rooms remains clear for furniture and turning circles.
        margin = min(180, max(30, int((overlap - door_w) // 2)))
        if edge["axis"] == "H":
            free = geom.subtract_intervals(
                (ov_lo + margin, ov_hi - margin),
                [(s0 - 100.0, s1 + 100.0) for s0, s1 in spine_occ],
            )
            best_seg = max(free, key=lambda seg: seg[1] - seg[0])
            world_pos = int(round(best_seg[0]))
            if world_pos + door_w > best_seg[1]:
                world_pos = int(round(best_seg[0] + max(0.0, (best_seg[1] - best_seg[0] - door_w) / 2.0)))
        else:
            world_pos = int(ov_lo + margin)

        # Decide which room owns the door and swing direction:
        # - For bathroom/wc: swing OUTWARD from the bathroom/wc into the adjacent room
        #   so bathroom_clearances passes outward-door safety and preserves floor area.
        # - Otherwise: swing INWARD into the non-hallway / larger room with hinge towards nearest corner.
        a_wet = ra["room_type"] in {"bathroom", "wc"}
        b_wet = rb["room_type"] in {"bathroom", "wc"}
        if a_wet and not b_wet:
            owner, wall_name, swing = ra, edge["a_wall"], "outward"
        elif b_wet and not a_wet:
            owner, wall_name, swing = rb, edge["b_wall"], "outward"
        elif ra["room_type"] == "hallway" and rb["room_type"] != "hallway":
            owner, wall_name, swing = rb, edge["b_wall"], "inward"
        elif rb["room_type"] == "hallway" and ra["room_type"] != "hallway":
            owner, wall_name, swing = ra, edge["a_wall"], "inward"
        elif ra["area_m2"] >= rb["area_m2"]:
            owner, wall_name, swing = ra, edge["a_wall"], "inward"
        else:
            owner, wall_name, swing = rb, edge["b_wall"], "inward"

        ox0, oy0, ox1, oy1 = owner["rect_mm"]
        if edge["axis"] == "H":
            offset_room = world_pos - ox0
            edge_len = ox1 - ox0
        else:
            offset_room = world_pos - oy0
            edge_len = oy1 - oy0

        offset_room = max(10, min(int(offset_room), int(edge_len - door_w - 10)))
        hinge = "start" if offset_room <= (edge_len - (offset_room + door_w)) else "end"

        other = rb if owner["id"] == ra["id"] else ra
        door_id = _unique_slug(f"door_{owner['id']}_to_{other['id']}", used_opening_ids, prefix="door")
        openings.append(
            {
                "id": door_id,
                "name": f"{owner['name']} to {other['name']} door",
                "kind": "door",
                "door_type": "hinged",
                "room": owner["id"],
                "wall": wall_name,
                "offset_mm": offset_room,
                "width_mm": door_w,
                "height_mm": door_height,
                "hinge": hinge,
                "swing": swing,
                "open_angle_deg": 90,
                "state": "open",
                "include_leaf_in_routes": True,
            }
        )
        if edge["axis"] == "H":
            reserve(
                owner["id"],
                wall_name,
                offset_room,
                door_w,
                spine_range=(float(world_pos), float(world_pos + door_w)),
            )
            # Also mark the opposing room's face as occupied so no window ever lands there
            other_off = world_pos - other["rect_mm"][0]
            other_wall = edge["b_wall"] if owner["id"] == ra["id"] else edge["a_wall"]
            reserve(other["id"], other_wall, other_off, door_w)
        else:
            reserve(owner["id"], wall_name, offset_room, door_w)
            other_off = world_pos - other["rect_mm"][1]
            other_wall = edge["b_wall"] if owner["id"] == ra["id"] else edge["a_wall"]
            reserve(other["id"], other_wall, other_off, door_w)

    # 3. Add balanced daylight windows on exterior walls (target 12-24% glazing ratio, max <= 30% per room)
    for room in layout_rooms:
        rt = room["room_type"]
        if rt == "garage":
            continue

        # Primary exterior wall: south for Row 0, north for Row 1; fallback to outer east/west
        ext_walls: list[tuple[str, float]] = []
        if room["row"] == 0:
            ext_walls.append(("south", float(room["width_mm"])))
        else:
            ext_walls.append(("north", float(room["width_mm"])))
        if room["row_index"] == 0:
            ext_walls.append(("west", float(room["depth_mm"])))
        if room["row_index"] == room["row_len"] - 1:
            ext_walls.append(("east", float(room["depth_mm"])))

        # Window height & sill sized safely beneath ceiling height
        if rt in {"bathroom", "wc", "utility"}:
            win_sill = min(1100, max(600, int(ceiling_height_mm * 0.45)))
            win_h = min(900, max(500, int(ceiling_height_mm - win_sill - 200)))
            target_ratio = 0.14
        elif rt == "conservatory":
            win_sill = min(650, max(400, int(ceiling_height_mm * 0.25)))
            win_h = min(1450, max(700, int(ceiling_height_mm - win_sill - 200)))
            target_ratio = 0.28
        elif rt == "hallway":
            win_sill = min(1000, max(600, int(ceiling_height_mm * 0.40)))
            win_h = min(1000, max(600, int(ceiling_height_mm - win_sill - 200)))
            target_ratio = 0.12
        else:
            win_sill = min(900, max(550, int(ceiling_height_mm * 0.36)))
            win_h = min(1200, max(650, int(ceiling_height_mm - win_sill - 200)))
            target_ratio = 0.18

        if win_sill + win_h >= ceiling_height_mm:
            win_h = max(400, int(ceiling_height_mm - win_sill - 100))

        # Target glazing area (cap strictly <= 30% of room floor area so no overheating advisory)
        room_area_m2 = room["area_m2"]
        ideal_w_mm = int(round((target_ratio * room_area_m2 * 1_000_000.0) / max(1, win_h)))
        max_glazing_w_mm = int(math.floor((0.30 * room_area_m2 * 1_000_000.0) / max(1, win_h)))
        min_w_mm = 500 if rt in {"bathroom", "wc", "utility", "hallway"} else 700
        cap_w_mm = 2600 if rt != "conservatory" else 3000

        desired_w = min(cap_w_mm, max_glazing_w_mm, max(min_w_mm, ideal_w_mm))
        if desired_w < 450:
            continue

        placed = False
        for wall_name, edge_len in ext_walls:
            occ = room_wall_occ.get((room["id"], wall_name), [])
            free_segs = _edge_free_intervals(edge_len, occ, margin=200.0)
            if not free_segs:
                continue
            best_seg = max(free_segs, key=lambda seg: seg[1] - seg[0])
            avail = best_seg[1] - best_seg[0]
            if avail < 450.0:
                continue
            win_w = int(min(desired_w, math.floor(avail)))
            if win_w < 450:
                continue
            win_off = int(round(best_seg[0] + (avail - win_w) / 2.0))
            win_id = _unique_slug(f"{room['id']}_{wall_name}_window", used_opening_ids, prefix="window")
            openings.append(
                {
                    "id": win_id,
                    "name": f"{room['name']} window",
                    "kind": "window",
                    "room": room["id"],
                    "wall": wall_name,
                    "offset_mm": win_off,
                    "width_mm": win_w,
                    "sill_mm": win_sill,
                    "height_mm": win_h,
                }
            )
            reserve(room["id"], wall_name, win_off, win_w)
            placed = True
            break

        # If a large habitable room had a modest single window, that is already enough; no loop needed.
        _ = placed

    return openings, entry_room["id"]


# ---------------------------------------------------------------------------
# Starter furniture placement (verified catalogue IDs, collision & swing safe)
# ---------------------------------------------------------------------------


def _opening_door_zones(
    layout_rooms: list[dict[str, Any]],
    openings: list[dict[str, Any]],
    wall_thickness_mm: int,
) -> list[list[tuple[float, float]]]:
    """Compute conservative 2D polygons for all hinged door sweeps (and leaves)."""
    room_map = {r["id"]: r for r in layout_rooms}
    zones: list[list[tuple[float, float]]] = []
    wt = float(wall_thickness_mm)

    for op in openings:
        if op.get("kind") != "door" or op.get("door_type", "hinged") not in {"hinged", "double_hinged"}:
            continue
        room = room_map[op["room"]]
        x0, y0, x1, y1 = room["rect_mm"]
        wall_name = op["wall"]
        if wall_name == "south":
            edge_start, tangent, inward = (x0, y0), (1.0, 0.0), (0.0, 1.0)
        elif wall_name == "north":
            edge_start, tangent, inward = (x0, y1), (1.0, 0.0), (0.0, -1.0)
        elif wall_name == "west":
            edge_start, tangent, inward = (x0, y0), (0.0, 1.0), (1.0, 0.0)
        else:
            edge_start, tangent, inward = (x1, y0), (0.0, 1.0), (-1.0, 0.0)

        off = float(op["offset_mm"])
        w = float(op["width_mm"])
        jamb_start = (edge_start[0] + off * tangent[0], edge_start[1] + off * tangent[1])
        jamb_end = (jamb_start[0] + w * tangent[0], jamb_start[1] + w * tangent[1])
        far_start = (jamb_start[0] - inward[0] * wt, jamb_start[1] - inward[1] * wt)
        far_end = (jamb_end[0] - inward[0] * wt, jamb_end[1] - inward[1] * wt)

        swing = op.get("swing", "inward")
        hinge = op.get("hinge", "start")
        swing_dir = inward if swing == "inward" else (-inward[0], -inward[1])
        face_start = jamb_start if swing == "inward" else far_start
        face_end = jamb_end if swing == "inward" else far_end

        hinge_pt = face_start if hinge == "start" else face_end
        closed_dir = tangent if hinge == "start" else (-tangent[0], -tangent[1])
        _, _, zone = geom.hinged_leaf_geometry(hinge_pt, closed_dir, swing_dir, w, 44.0, 90.0)
        zones.append(zone)

        # Also protect the doorway approach strip (600 mm directly inside either side of jambs)
        zones.append(
            geom.ensure_ccw(
                [
                    jamb_start,
                    jamb_end,
                    (jamb_end[0] + inward[0] * 350.0, jamb_end[1] + inward[1] * 350.0),
                    (jamb_start[0] + inward[0] * 350.0, jamb_start[1] + inward[1] * 350.0),
                ]
            )
        )
        zones.append(
            geom.ensure_ccw(
                [
                    far_start,
                    far_end,
                    (far_end[0] - inward[0] * 350.0, far_end[1] - inward[1] * 350.0),
                    (far_start[0] - inward[0] * 350.0, far_start[1] - inward[1] * 350.0),
                ]
            )
        )
    return zones


def _poly_bbox(poly: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    return geom.polygon_bounds(poly)


def _bboxes_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    margin: float = 0.0,
) -> bool:
    return not (
        a[2] + margin <= b[0]
        or b[2] + margin <= a[0]
        or a[3] + margin <= b[1]
        or b[3] + margin <= a[1]
    )


def _clamp_asset_size(
    asset_id: str,
    target: tuple[int, int, int],
    ceiling_height_mm: int,
    catalogue: dict[str, dict[str, list[int]]],
) -> list[int] | None:
    """Clamp requested `(w, d, h)` to verified catalogue `[min, max]` and ceiling clearance."""
    spec = catalogue.get(asset_id)
    if spec is None:
        return None
    mins = spec["min"]
    maxs = spec["max"]
    max_h = min(maxs[2], int(ceiling_height_mm - 60))
    if max_h < mins[2]:
        return None
    clamped = [
        int(max(mins[0], min(maxs[0], target[0]))),
        int(max(mins[1], min(maxs[1], target[1]))),
        int(max(mins[2], min(max_h, target[2]))),
    ]
    return clamped


def _wall_anchor_centre_and_yaw(
    rect: list[int],
    wall: str,
    size_w: float,
    size_d: float,
    along_frac: float = 0.5,
    wall_gap: float = 15.0,
) -> tuple[tuple[float, float], float]:
    """Compute `(centre_mm, yaw_deg)` to place an item flush against `wall` facing room interior."""
    x0, y0, x1, y1 = rect
    if wall == "south":
        # Front faces +Y (north): yaw = 0
        cx = x0 + (x1 - x0) * along_frac
        cy = y0 + wall_gap + size_d / 2.0
        return ((round(cx, 1), round(cy, 1)), 0.0)
    if wall == "north":
        # Front faces -Y (south): yaw = 180
        cx = x0 + (x1 - x0) * along_frac
        cy = y1 - wall_gap - size_d / 2.0
        return ((round(cx, 1), round(cy, 1)), 180.0)
    if wall == "west":
        # Front faces +X (east): yaw = -90 (local +Y -> +X)
        cx = x0 + wall_gap + size_d / 2.0
        cy = y0 + (y1 - y0) * along_frac
        return ((round(cx, 1), round(cy, 1)), -90.0)
    # east: front faces -X (west): yaw = 90 (local +Y -> -X)
    cx = x1 - wall_gap - size_d / 2.0
    cy = y0 + (y1 - y0) * along_frac
    return ((round(cx, 1), round(cy, 1)), 90.0)


def _plan_starter_furniture(
    layout_rooms: list[dict[str, Any]],
    openings: list[dict[str, Any]],
    wall_thickness_mm: int,
    ceiling_height_mm: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Place minimal scaled starter furniture using verified catalogue IDs."""
    catalogue = _load_asset_catalogue()
    door_zones = _opening_door_zones(layout_rooms, openings, wall_thickness_mm)
    door_bboxes = [_poly_bbox(z) for z in door_zones]

    furniture: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    warnings: list[str] = []

    def _fits_cleanly(
        room: dict[str, Any],
        centre: tuple[float, float],
        size_mm: list[int],
        yaw_deg: float,
        existing_bboxes: list[tuple[float, float, float, float]],
        *,
        room_margin: float = 10.0,
        door_margin: float = 90.0,
        item_margin: float = 40.0,
    ) -> tuple[bool, tuple[float, float, float, float]]:
        poly = geom.oriented_rect_polygon(centre, float(size_mm[0]), float(size_mm[1]), yaw_deg)
        bb = _poly_bbox(poly)
        x0, y0, x1, y1 = room["rect_mm"]
        if (
            bb[0] < x0 + room_margin
            or bb[2] > x1 - room_margin
            or bb[1] < y0 + room_margin
            or bb[3] > y1 - room_margin
        ):
            return (False, bb)
        for dbb in door_bboxes:
            if _bboxes_overlap(bb, dbb, margin=door_margin):
                return (False, bb)
        for ebb in existing_bboxes:
            if _bboxes_overlap(bb, ebb, margin=item_margin):
                return (False, bb)
        return (True, bb)

    def _add_item(
        room: dict[str, Any],
        asset_id: str,
        name: str,
        centre: tuple[float, float],
        size_mm: list[int],
        yaw_deg: float,
        existing_bboxes: list[tuple[float, float, float, float]],
        *,
        permission: str = "reposition",
        room_margin: float = 10.0,
        door_margin: float = 90.0,
        item_margin: float = 40.0,
    ) -> bool:
        ok, bb = _fits_cleanly(
            room,
            centre,
            size_mm,
            yaw_deg,
            existing_bboxes,
            room_margin=room_margin,
            door_margin=door_margin,
            item_margin=item_margin,
        )
        if not ok:
            return False
        fid = _unique_slug(f"{room['id']}_{asset_id}", used_ids, prefix="item")
        furniture.append(
            {
                "id": fid,
                "sku": f"STR-{asset_id.upper()[:8]}",
                "name": name,
                "asset": asset_id,
                "room": room["id"],
                "centre_mm": [round(centre[0], 1), round(centre[1], 1)],
                "size_mm": list(size_mm),
                "yaw_deg": round(yaw_deg, 1),
                "price": 0,
                "permission": permission,
                "notes": "Indicative starter furniture inferred from listing room type; replace with measured household items.",
            }
        )
        existing_bboxes.append(bb)
        return True

    for room in layout_rooms:
        rt = room["room_type"]
        rect = room["rect_mm"]
        x0, y0, x1, y1 = rect
        rw = x1 - x0
        rd = y1 - y0
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        placed_bboxes: list[tuple[float, float, float, float]] = []
        before_count = len(furniture)

        # ---- BEDROOM ----
        if rt == "bedroom":
            # Try double_bed first (must leave >= 620 mm open on BOTH sides to pass bedroom_bed_access)
            bed_placed = False
            wall_order = ("north", "south", "west", "east") if room["row"] == 1 else ("south", "north", "west", "east")
            for asset_id, target_dims, min_side in (
                ("double_bed", (1500, 2000, 1050), 640),
                ("double_bed", (1350, 1900, 1000), 620),
                ("single_bed", (1000, 1950, 980), 620),
                ("single_bed", (850, 1800, 920), 620),
            ):
                if bed_placed:
                    break
                size = _clamp_asset_size(asset_id, target_dims, ceiling_height_mm, catalogue)
                if size is None:
                    continue
                bw, bd = size[0], size[1]
                for wall in wall_order:
                    along_len = rw if wall in {"north", "south"} else rd
                    perp_len = rd if wall in {"north", "south"} else rw
                    if asset_id == "double_bed":
                        if along_len < bw + 2 * min_side or perp_len < bd + 650:
                            continue
                        fracs = (0.5, 0.45, 0.55)
                    else:
                        if along_len < bw + min_side + 40 or perp_len < bd + 500:
                            continue
                        # Push single bed to one wall side so the open side has >= 620 mm
                        side_frac = (bw / 2.0 + 30.0) / along_len
                        fracs = (side_frac, 1.0 - side_frac, 0.5)
                    for frac in fracs:
                        centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, bw, bd, along_frac=frac, wall_gap=20.0)
                        if _add_item(
                            room,
                            asset_id,
                            f"{room['name']} {'double' if asset_id == 'double_bed' else 'single'} bed",
                            centre,
                            size,
                            yaw,
                            placed_bboxes,
                            room_margin=15.0,
                            door_margin=100.0,
                        ):
                            bed_placed = True
                            break
                    if bed_placed:
                        break

        # ---- LIVING ----
        elif rt == "living":
            sofa_placed = False
            wall_order = ("west", "east", "north", "south")
            for asset_id, target_dims in (
                ("sofa_three_seat", (2100, 900, 840)),
                ("sofa_two_seat", (1600, 880, 840)),
                ("sofa_two_seat", (1300, 800, 820)),
            ):
                if sofa_placed:
                    break
                size = _clamp_asset_size(asset_id, target_dims, ceiling_height_mm, catalogue)
                if size is None:
                    continue
                sw, sd = size[0], size[1]
                for wall in wall_order:
                    for frac in (0.5, 0.4, 0.6, 0.35, 0.65):
                        centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, sw, sd, along_frac=frac, wall_gap=40.0)
                        if _add_item(
                            room,
                            asset_id,
                            f"{room['name']} sofa",
                            centre,
                            size,
                            yaw,
                            placed_bboxes,
                            room_margin=20.0,
                            door_margin=100.0,
                        ):
                            sofa_placed = True
                            # Place coffee_table exactly 450 mm in front of sofa (ergonomics ideal 350-550 mm!)
                            ct_w = min(1200, max(650, int(sw * 0.58)))
                            ct_size = _clamp_asset_size("coffee_table", (ct_w, 600, 420), ceiling_height_mm, catalogue)
                            if ct_size is not None:
                                front_vec = geom.rotate_vec(0.0, 1.0, yaw)
                                offset_dist = sd / 2.0 + 450.0 + ct_size[1] / 2.0
                                ct_centre = (
                                    centre[0] + front_vec[0] * offset_dist,
                                    centre[1] + front_vec[1] * offset_dist,
                                )
                                _add_item(
                                    room,
                                    "coffee_table",
                                    f"{room['name']} coffee table",
                                    ct_centre,
                                    ct_size,
                                    yaw,
                                    placed_bboxes,
                                    room_margin=120.0,
                                    door_margin=100.0,
                                )
                            break
                    if sofa_placed:
                        break

        # ---- DINING ----
        elif rt == "dining":
            # Scale dining_table (catalogue X: 500-1400, Y: 500-3200) cleanly inside room
            if rw >= rd:
                # Orient long axis along X via yaw = 90
                t_long = min(1800, max(1000, rw - 1500))
                t_short = min(950, max(750, rd - 1500))
                yaw = 90.0
            else:
                t_long = min(1800, max(1000, rd - 1500))
                t_short = min(950, max(750, rw - 1500))
                yaw = 0.0
            dt_size = _clamp_asset_size("dining_table", (t_short, t_long, 750), ceiling_height_mm, catalogue)
            if dt_size is not None:
                for dx, dy in ((0, 0), (200, 0), (-200, 0), (0, 200), (0, -200)):
                    if _add_item(
                        room,
                        "dining_table",
                        f"{room['name']} table",
                        (cx + dx, cy + dy),
                        dt_size,
                        yaw,
                        placed_bboxes,
                        room_margin=300.0,
                        door_margin=100.0,
                    ):
                        break

        # ---- KITCHEN ----
        elif rt == "kitchen":
            # Place a clean wall run of verified catalogue units: sink + base + range cooker
            wall_candidates = ("north", "west", "east", "south") if room["row"] == 1 else ("south", "west", "east", "north")
            run_placed = False
            for wall in wall_candidates:
                along_len = rw if wall in {"north", "south"} else rd
                if along_len < 1200:
                    continue
                unit_defs = [
                    ("kitchen_sink_unit", "Kitchen sink unit", (1000, 620, 1140), "fixed"),
                    ("kitchen_base_unit", "Kitchen prep cabinet", (800, 620, 900), "fixed"),
                    ("range_cooker", "Range cooker", (800, 620, 920), "fixed"),
                ]
                # Try fitting 3 units, then 2 units, then 1 sink unit
                for subset in (unit_defs, unit_defs[:2], unit_defs[:1]):
                    sizes = [
                        _clamp_asset_size(aid, dims, ceiling_height_mm, catalogue)
                        for aid, _, dims, _ in subset
                    ]
                    if any(s is None for s in sizes):
                        continue
                    total_w = sum(s[0] for s in sizes if s is not None)
                    if total_w + 160 > along_len:
                        continue
                    start_along = (along_len - total_w) / 2.0
                    # Test candidate run positions across wall
                    for shift in (0.0, -0.15 * along_len, 0.15 * along_len):
                        s_pos = max(40.0, min(along_len - total_w - 40.0, start_along + shift))
                        trial_bboxes = list(placed_bboxes)
                        trial_items: list[tuple[str, str, tuple[float, float], list[int], float, str]] = []
                        cursor = s_pos
                        all_ok = True
                        for (aid, label, _, perm), sz in zip(subset, sizes):
                            assert sz is not None
                            frac = (cursor + sz[0] / 2.0) / along_len
                            centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, sz[0], sz[1], along_frac=frac, wall_gap=15.0)
                            ok, bb = _fits_cleanly(
                                room,
                                centre,
                                sz,
                                yaw,
                                trial_bboxes,
                                room_margin=10.0,
                                door_margin=100.0,
                                item_margin=0.0,
                            )
                            if not ok:
                                all_ok = False
                                break
                            trial_bboxes.append(bb)
                            trial_items.append((aid, label, centre, sz, yaw, perm))
                            cursor += sz[0] + 10.0
                        if all_ok:
                            for aid, label, centre, sz, yaw, perm in trial_items:
                                _add_item(
                                    room,
                                    aid,
                                    label,
                                    centre,
                                    sz,
                                    yaw,
                                    placed_bboxes,
                                    permission=perm,
                                    room_margin=10.0,
                                    door_margin=100.0,
                                    item_margin=0.0,
                                )
                            run_placed = True
                            break
                    if run_placed:
                        break
                if run_placed:
                    break

        # ---- KITCHEN_DINER ----
        elif rt == "kitchen_diner":
            # Place kitchen run along one end/wall and a dining table in the remaining zone
            wall_candidates = ("north", "west", "east", "south") if room["row"] == 1 else ("south", "west", "east", "north")
            for wall in wall_candidates:
                along_len = rw if wall in {"north", "south"} else rd
                unit_defs = [
                    ("kitchen_sink_unit", "Kitchen sink unit", (1000, 620, 1140), "fixed"),
                    ("kitchen_base_unit", "Kitchen prep cabinet", (800, 620, 900), "fixed"),
                ]
                sizes = [_clamp_asset_size(a, d, ceiling_height_mm, catalogue) for a, _, d, _ in unit_defs]
                if any(s is None for s in sizes):
                    continue
                total_w = sum(s[0] for s in sizes if s is not None)
                if total_w + 160 > along_len:
                    continue
                trial_bboxes = list(placed_bboxes)
                trial_items = []
                cursor = (along_len - total_w) / 2.0
                all_ok = True
                for (aid, label, _, perm), sz in zip(unit_defs, sizes):
                    assert sz is not None
                    frac = (cursor + sz[0] / 2.0) / along_len
                    centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, sz[0], sz[1], along_frac=frac, wall_gap=15.0)
                    ok, bb = _fits_cleanly(room, centre, sz, yaw, trial_bboxes, room_margin=10.0, door_margin=100.0, item_margin=0.0)
                    if not ok:
                        all_ok = False
                        break
                    trial_bboxes.append(bb)
                    trial_items.append((aid, label, centre, sz, yaw, perm))
                    cursor += sz[0] + 10.0
                if all_ok:
                    for aid, label, centre, sz, yaw, perm in trial_items:
                        _add_item(room, aid, label, centre, sz, yaw, placed_bboxes, permission=perm, room_margin=10.0, door_margin=100.0, item_margin=0.0)
                    break

            # Add dining table in the free half
            dt_size = _clamp_asset_size("dining_table", (850, 1400, 750), ceiling_height_mm, catalogue)
            if dt_size is not None:
                yaw = 90.0 if rw >= rd else 0.0
                for tx, ty in (
                    (cx, cy),
                    (x0 + rw * 0.65, cy),
                    (x0 + rw * 0.35, cy),
                    (cx, y0 + rd * 0.65),
                    (cx, y0 + rd * 0.35),
                ):
                    if _add_item(
                        room,
                        "dining_table",
                        f"{room['name']} dining table",
                        (tx, ty),
                        dt_size,
                        yaw,
                        placed_bboxes,
                        room_margin=250.0,
                        door_margin=100.0,
                        item_margin=650.0,
                    ):
                        break

        # ---- BATHROOM ----
        elif rt == "bathroom":
            # Place bath or walk-in shower, plus toilet (>= 600 mm front, >= 200 mm both sides!), plus vanity
            # 1. Bathtub or walk_in_shower
            bath_placed = False
            for aid, dims, lbl in (
                ("bathtub", (min(1700, max(1350, rw - 600)), 720, 560), f"{room['name']} bath"),
                ("walk_in_shower", (min(1100, max(900, rw - 500)), 800, 2020), f"{room['name']} shower"),
            ):
                if bath_placed:
                    break
                sz = _clamp_asset_size(aid, dims, ceiling_height_mm, catalogue)
                if sz is None:
                    continue
                for wall in ("north", "south", "west", "east"):
                    along_len = rw if wall in {"north", "south"} else rd
                    perp_len = rd if wall in {"north", "south"} else rw
                    if along_len < sz[0] + 40 or perp_len < sz[1] + 850:
                        continue
                    # Tuck bath/shower cleanly into a corner
                    f_start = (sz[0] / 2.0 + 20.0) / along_len
                    for frac in (f_start, 1.0 - f_start, 0.5):
                        centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, sz[0], sz[1], along_frac=frac, wall_gap=15.0)
                        if _add_item(
                            room,
                            aid,
                            lbl,
                            centre,
                            sz,
                            yaw,
                            placed_bboxes,
                            permission="fixed",
                            room_margin=10.0,
                            door_margin=90.0,
                        ):
                            bath_placed = True
                            break
                    if bath_placed:
                        break

            # 2. Toilet with guaranteed >= 240 mm side clearance and >= 650 mm front clearance
            wc_sz = _clamp_asset_size("toilet", (380, 640, 800), ceiling_height_mm, catalogue)
            wc_front_bb: tuple[float, float, float, float] | None = None
            if wc_sz is not None:
                wc_placed = False
                for wall in ("west", "east", "south", "north"):
                    if wc_placed:
                        break
                    along_len = rw if wall in {"north", "south"} else rd
                    perp_len = rd if wall in {"north", "south"} else rw
                    if along_len < wc_sz[0] + 480 or perp_len < wc_sz[1] + 660:
                        continue
                    for frac in (0.5, 0.35, 0.65, 0.28, 0.72):
                        centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, wc_sz[0], wc_sz[1], along_frac=frac, wall_gap=15.0)
                        # Check side clearance >= 230 mm and front clearance >= 640 mm against room walls & fixtures
                        ok_wc, wc_bb = _fits_cleanly(
                            room,
                            centre,
                            wc_sz,
                            yaw,
                            placed_bboxes,
                            room_margin=10.0,
                            door_margin=90.0,
                            item_margin=240.0,
                        )
                        if not ok_wc:
                            continue
                        # Verify sides are >= 230 mm from room walls
                        if wall in {"north", "south"}:
                            if wc_bb[0] - x0 < 230.0 or x1 - wc_bb[2] < 230.0:
                                continue
                        else:
                            if wc_bb[1] - y0 < 230.0 or y1 - wc_bb[3] < 230.0:
                                continue
                        # Verify front clearance zone (650 mm deep in front of WC) does not hit existing fixtures or walls
                        fv = geom.rotate_vec(0.0, 1.0, yaw)
                        front_centre = (
                            centre[0] + fv[0] * (wc_sz[1] / 2.0 + 330.0),
                            centre[1] + fv[1] * (wc_sz[1] / 2.0 + 330.0),
                        )
                        front_poly = geom.oriented_rect_polygon(front_centre, float(wc_sz[0]), 640.0, yaw)
                        fbb = _poly_bbox(front_poly)
                        if (
                            fbb[0] < x0 + 5.0
                            or fbb[2] > x1 - 5.0
                            or fbb[1] < y0 + 5.0
                            or fbb[3] > y1 - 5.0
                            or any(_bboxes_overlap(fbb, ebb, margin=5.0) for ebb in placed_bboxes)
                        ):
                            continue
                        if _add_item(
                            room,
                            "toilet",
                            f"{room['name']} WC",
                            centre,
                            wc_sz,
                            yaw,
                            placed_bboxes,
                            permission="fixed",
                            room_margin=10.0,
                            door_margin=90.0,
                            item_margin=240.0,
                        ):
                            wc_placed = True
                            wc_front_bb = fbb
                            break

            # 3. Vanity basin (keeping >= 240 mm from WC sides and clear of WC front)
            van_sz = _clamp_asset_size("vanity_unit", (650, 440, 960), ceiling_height_mm, catalogue)
            if van_sz is not None:
                van_placed = False
                for wall in ("east", "west", "south", "north"):
                    if van_placed:
                        break
                    for frac in (0.5, 0.3, 0.7, 0.22, 0.78):
                        centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, van_sz[0], van_sz[1], along_frac=frac, wall_gap=15.0)
                        cand_poly = geom.oriented_rect_polygon(centre, float(van_sz[0]), float(van_sz[1]), yaw)
                        cand_bb = _poly_bbox(cand_poly)
                        if wc_front_bb is not None and _bboxes_overlap(cand_bb, wc_front_bb, margin=20.0):
                            continue
                        if _add_item(
                            room,
                            "vanity_unit",
                            f"{room['name']} basin vanity",
                            centre,
                            van_sz,
                            yaw,
                            placed_bboxes,
                            permission="fixed",
                            room_margin=15.0,
                            door_margin=90.0,
                            item_margin=260.0,
                        ):
                            van_placed = True
                            break

        # ---- WC / CLOAKROOM ----
        elif rt == "wc":
            wc_sz = _clamp_asset_size("toilet", (360, 620, 780), ceiling_height_mm, catalogue)
            if wc_sz is not None:
                for wall in ("west", "east", "north", "south"):
                    along_len = rw if wall in {"north", "south"} else rd
                    perp_len = rd if wall in {"north", "south"} else rw
                    if along_len < wc_sz[0] + 440 or perp_len < wc_sz[1] + 640:
                        continue
                    centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, wc_sz[0], wc_sz[1], along_frac=0.5, wall_gap=15.0)
                    if _add_item(
                        room,
                        "toilet",
                        f"{room['name']} WC",
                        centre,
                        wc_sz,
                        yaw,
                        placed_bboxes,
                        permission="fixed",
                        room_margin=10.0,
                        door_margin=90.0,
                    ):
                        break

        # ---- STUDY ----
        elif rt == "study":
            desk_w = min(1400, max(950, rw - 600))
            desk_sz = _clamp_asset_size("desk", (desk_w, 680, 740), ceiling_height_mm, catalogue)
            if desk_sz is not None:
                for wall in ("north", "south", "west", "east"):
                    centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, desk_sz[0], desk_sz[1], along_frac=0.5, wall_gap=20.0)
                    if _add_item(
                        room,
                        "desk",
                        f"{room['name']} desk",
                        centre,
                        desk_sz,
                        yaw,
                        placed_bboxes,
                        room_margin=20.0,
                        door_margin=100.0,
                    ):
                        chair_sz = _clamp_asset_size("office_chair", (600, 600, 960), ceiling_height_mm, catalogue)
                        if chair_sz is not None:
                            fv = geom.rotate_vec(0.0, 1.0, yaw)
                            ch_centre = (
                                centre[0] + fv[0] * (desk_sz[1] / 2.0 + 380.0),
                                centre[1] + fv[1] * (desk_sz[1] / 2.0 + 380.0),
                            )
                            _add_item(
                                room,
                                "office_chair",
                                f"{room['name']} desk chair",
                                ch_centre,
                                chair_sz,
                                (yaw + 180.0) % 360.0,
                                placed_bboxes,
                                room_margin=100.0,
                                door_margin=100.0,
                                item_margin=30.0,
                            )
                        break

        # ---- CONSERVATORY ----
        elif rt == "conservatory":
            chair_sz = _clamp_asset_size("rattan_armchair", (740, 780, 820), ceiling_height_mm, catalogue)
            tbl_sz = _clamp_asset_size("side_table", (420, 420, 500), ceiling_height_mm, catalogue)
            if chair_sz is not None:
                _add_item(
                    room,
                    "rattan_armchair",
                    f"{room['name']} armchair 1",
                    (x0 + rw * 0.30, cy),
                    chair_sz,
                    -90.0,
                    placed_bboxes,
                    room_margin=120.0,
                    door_margin=100.0,
                )
                _add_item(
                    room,
                    "rattan_armchair",
                    f"{room['name']} armchair 2",
                    (x0 + rw * 0.70, cy),
                    chair_sz,
                    90.0,
                    placed_bboxes,
                    room_margin=120.0,
                    door_margin=100.0,
                )
            if tbl_sz is not None:
                _add_item(
                    room,
                    "side_table",
                    f"{room['name']} side table",
                    (cx, cy),
                    tbl_sz,
                    0.0,
                    placed_bboxes,
                    room_margin=120.0,
                    door_margin=100.0,
                )

        # ---- UTILITY ----
        elif rt == "utility":
            u_sz = _clamp_asset_size("kitchen_base_unit", (min(1000, max(500, rw - 300)), 600, 900), ceiling_height_mm, catalogue)
            if u_sz is not None:
                for wall in ("north", "south", "west", "east"):
                    centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, u_sz[0], u_sz[1], along_frac=0.5, wall_gap=15.0)
                    if _add_item(
                        room,
                        "kitchen_base_unit",
                        f"{room['name']} utility counter",
                        centre,
                        u_sz,
                        yaw,
                        placed_bboxes,
                        permission="fixed",
                        room_margin=10.0,
                        door_margin=90.0,
                    ):
                        break

        # ---- HALLWAY ----
        elif rt == "hallway":
            # Only place a slim console table when hallway width allows >= 1100 mm clear passage
            if min(rw, rd) >= 1650:
                con_sz = _clamp_asset_size("console_table", (1000, 320, 800), ceiling_height_mm, catalogue)
                if con_sz is not None:
                    for wall in ("north", "south", "east", "west"):
                        centre, yaw = _wall_anchor_centre_and_yaw(rect, wall, con_sz[0], con_sz[1], along_frac=0.5, wall_gap=15.0)
                        if _add_item(
                            room,
                            "console_table",
                            f"{room['name']} console table",
                            centre,
                            con_sz,
                            yaw,
                            placed_bboxes,
                            room_margin=40.0,
                            door_margin=150.0,
                        ):
                            break

        # Note if a habitable room was too tight to fit starter furniture cleanly
        if rt in {"living", "bedroom", "kitchen", "kitchen_diner", "dining", "bathroom", "study"} and len(furniture) == before_count:
            warnings.append(
                f"Skipped starter furniture in '{room['name']}' ({rw} x {rd} mm) because standard catalogue clearances did not fit safely."
            )

    return furniture, warnings


def _pick_clear_point_in_room(
    room: dict[str, Any],
    furniture: list[dict[str, Any]],
) -> list[float]:
    """Find a clear interior point in `room` away from walls and furniture footprints."""
    x0, y0, x1, y1 = room["rect_mm"]
    room_furn_polys = [
        geom.oriented_rect_polygon(
            (f["centre_mm"][0], f["centre_mm"][1]),
            float(f["size_mm"][0]),
            float(f["size_mm"][1]),
            float(f.get("yaw_deg", 0.0)),
        )
        for f in furniture
        if f["room"] == room["id"]
    ]
    best_pt = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    best_score = -1.0

    for ix in range(1, 8):
        px = x0 + (x1 - x0) * (ix / 8.0)
        for iy in range(1, 8):
            py = y0 + (y1 - y0) * (iy / 8.0)
            inside_furn = any(geom.point_in_polygon((px, py), poly) for poly in room_furn_polys)
            if inside_furn:
                continue
            wall_d = min(px - x0, x1 - px, py - y0, y1 - py)
            furn_d = min(
                (
                    min(math.hypot(px - vx, py - vy) for vx, vy in poly)
                    for poly in room_furn_polys
                ),
                default=wall_d,
            )
            score = min(wall_d, furn_d)
            if score > best_score:
                best_score = score
                best_pt = (px, py)

    return [round(best_pt[0], 1), round(best_pt[1], 1)]


def _plan_starter_journeys(
    layout_rooms: list[dict[str, Any]],
    entry_room_id: str,
    furniture: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build one starter circulation journey when two or more rooms are modelled."""
    if len(layout_rooms) < 2:
        return []

    room_map = {r["id"]: r for r in layout_rooms}
    start_room = room_map[entry_room_id]

    # Prefer a kitchen, kitchen_diner, living or dining destination different from entry room
    others = [r for r in layout_rooms if r["id"] != entry_room_id]
    dest_priority = {"kitchen": 0, "kitchen_diner": 0, "living": 1, "dining": 2, "bedroom": 3}
    dest_room = min(
        others,
        key=lambda r: (dest_priority.get(r["room_type"], 4), -r["area_m2"]),
    )

    start_pt = _pick_clear_point_in_room(start_room, furniture)
    end_pt = _pick_clear_point_in_room(dest_room, furniture)
    if math.hypot(start_pt[0] - end_pt[0], start_pt[1] - end_pt[1]) < 100.0:
        return []

    return [
        {
            "id": f"{start_room['id']}_to_{dest_room['id']}",
            "name": f"Walk from {start_room['name']} to {dest_room['name']}",
            "start_mm": start_pt,
            "end_mm": end_pt,
            "width_mm": 750,
            "uncertainty_mm": 20,
            "notes": "Starter circulation check across inferred layout; re-verify after measured survey.",
        }
    ]


# ---------------------------------------------------------------------------
# Truth-preservation assumptions & main public entry point
# ---------------------------------------------------------------------------


def _build_cad_assumptions(
    *,
    ceiling_height_mm: int,
    wall_thickness_mm: int,
    layout_rooms: list[dict[str, Any]],
    row0_ids: list[str],
    row1_ids: list[str],
    openings: list[dict[str, Any]],
    furniture: list[dict[str, Any]],
    floors_seen: list[str],
) -> list[dict[str, str]]:
    """Build explicit Room by Room `cad_assumptions` documenting every unmeasured value."""
    doors = [o for o in openings if o.get("kind") == "door"]
    windows = [o for o in openings if o.get("kind") == "window"]

    assumptions: list[dict[str, str]] = [
        {
            "field": "ceiling_height_mm",
            "assumed_value": f"{ceiling_height_mm} mm",
            "reason": "Property listing text gives room lengths and widths without floor-to-ceiling heights.",
            "survey_action": "Measure floor-to-ceiling height in every room (including beams, bay recesses and sloped eaves) with a laser measurer.",
        },
        {
            "field": "wall_thickness_mm",
            "assumed_value": f"{wall_thickness_mm} mm (internal and external walls)",
            "reason": "Listing dimensions are internal room measurements and omit external masonry depth and internal partition thicknesses.",
            "survey_action": "Measure wall thicknesses at door jambs and window reveals, and confirm load-bearing vs stud partitions before alterations.",
        },
        {
            "field": "room_adjacency_and_footprint",
            "assumed_value": (
                f"Inferred 2-row rectangular footprint ({len(row0_ids)} room(s) south row, "
                f"{len(row1_ids)} room(s) north row) aligned along a shared partition spine"
            ),
            "reason": "Estate agent listings quote individual room sizes without exact shared-wall offsets, hallway shapes, stairwells or alcoves.",
            "survey_action": "Cross-check room adjacencies, shared wall offsets, staircases and storey boundaries against the estate agent floor plan and measured survey.",
        },
        {
            "field": "door_positions_and_swings",
            "assumed_value": f"{len(doors)} inferred hinged door(s) with assumed jamb offsets, clear widths and 90 deg swings",
            "reason": "Listing text does not specify exact door jamb positions, clear opening widths, hinge handing or swing directions.",
            "survey_action": "Measure door jamb offsets from adjacent corners, clear opening width, head height and swing handing on site.",
        },
        {
            "field": "window_locations_and_glazing",
            "assumed_value": f"{len(windows)} inferred exterior window(s) with assumed widths, sill heights and head heights",
            "reason": "Listing text omits exact window reveal positions, sill heights, lintel heights and bay projections.",
            "survey_action": "Measure window reveal positions from corners, opening widths, sill heights, head heights and under-sill radiators on site.",
        },
    ]

    if len(floors_seen) > 1:
        assumptions.append(
            {
                "field": "storey_levels",
                "assumed_value": f"Combined {len(floors_seen)} listed floor sections ({', '.join(floors_seen)}) onto one starter plan",
                "reason": "house_spec v1 models a single planar floor level per compilation; multi-storey listings must be split per storey for accurate vertical circulation.",
                "survey_action": "Split the measured survey into separate ground-floor and upper-floor house_spec files and survey the staircase footprint.",
            }
        )

    if furniture:
        assumptions.append(
            {
                "field": "starter_furniture",
                "assumed_value": f"{len(furniture)} indicative starter catalogue item(s) scaled to room dimensions",
                "reason": "Placeholder furniture was placed to aid scale readability and initial ergonomic screening; actual household item sizes were not supplied.",
                "survey_action": "Replace starter furniture with measured existing or shortlisted product dimensions and confirmed keep/replace permissions.",
            }
        )

    for room in layout_rooms:
        dim = room["dimension"]
        quals: list[str] = dim["qualifiers"]
        if quals:
            assumptions.append(
                {
                    "field": f"room.{room['id']}.dimensions",
                    "assumed_value": (
                        f"{room['width_mm']} mm x {room['depth_mm']} mm modelled as a full rectangle "
                        f"(listing qualifiers: {', '.join(quals)})"
                    ),
                    "reason": (
                        "Estate agent wording such as 'max', 'into bay', 'into alcove' or 'narrowing to' "
                        "indicates a bay window, chimney breast, recess or tapered wall; using the maximum "
                        "span as a plain rectangle overstates usable floor area."
                    ),
                    "survey_action": (
                        f"Survey every wall segment, bay depth, chimney breast and narrowest clear width in "
                        f"{room['name']}, and replace rect_mm with an exact polygon_mm."
                    ),
                }
            )
        if dim["discrepancy_flagged"] and dim["metric_mm"] and dim["imperial_mm"]:
            mw, md = dim["metric_mm"]
            iw, id_ = dim["imperial_mm"]
            assumptions.append(
                {
                    "field": f"room.{room['id']}.unit_discrepancy",
                    "assumed_value": (
                        f"Adopted metric {mw} x {md} mm over imperial {iw} x {id_} mm "
                        f"(discrepancy {dim['discrepancy_mm']} mm)"
                    ),
                    "reason": (
                        "Listed metric and imperial room dimensions disagree by more than 50 mm, "
                        "indicating rounding error, transcription error or mixed measurement points."
                    ),
                    "survey_action": (
                        f"Re-measure {room['name']} wall-to-wall with a laser measurer before ordering "
                        "joinery, flooring or fitted cabinetry."
                    ),
                }
            )

    return assumptions


def parse_listing_text(
    text: str,
    *,
    house_name: str = "Parsed Property",
    market: str = "UK",
    unit_system: str | None = None,
    ceiling_height_mm: int = 2400,
    wall_thickness_mm: int = 150,
    add_starter_furniture: bool = True,
) -> dict[str, Any]:
    """Parse pasted property listing text into a valid multi-room `house_spec` v1 dict.

    Parameters
    ----------
    text:
        Raw property listing description, bullet list, Markdown table or
        key-value room schedule pasted from a UK, US or EU listing portal.
    house_name:
        Title for the generated `house_spec` document.
    market:
        Market code (`UK`, `US`, `EU`, `CA`, `AU`). Sets currency and default
        display units when `unit_system` is omitted.
    unit_system:
        Optional override (`metric` or `imperial`).
    ceiling_height_mm:
        Assumed floor-to-ceiling height in millimetres (recorded in
        `cad_assumptions`).
    wall_thickness_mm:
        Assumed internal and external wall thickness in millimetres (recorded in
        `cad_assumptions`).
    add_starter_furniture:
        When True, places minimal scaled starter furniture using verified IDs
        from `skills/blender-interiors/scripts/room_assets/catalogue.json`.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Listing text is empty; paste property room dimensions to parse.")
    if not isinstance(house_name, str) or not house_name.strip():
        raise ValueError("house_name must be a non-empty string.")
    if isinstance(ceiling_height_mm, bool) or not isinstance(ceiling_height_mm, (int, float)) or ceiling_height_mm < 1500:
        raise ValueError("ceiling_height_mm must be a number >= 1500 mm.")
    if isinstance(wall_thickness_mm, bool) or not isinstance(wall_thickness_mm, (int, float)) or not (50 <= wall_thickness_mm <= 600):
        raise ValueError("wall_thickness_mm must be between 50 and 600 mm.")

    profile = units_mod.market_profile(market)
    resolved_units = (
        units_mod.normalise_units(unit_system)
        if unit_system is not None
        else profile.default_units
    )
    ceil_mm = int(round(ceiling_height_mm))
    wall_t = int(round(wall_thickness_mm))

    extracted, floors_seen, warnings = _extract_rooms_from_text(text)
    if not extracted:
        raise ValueError(
            "No room dimensions were found in the supplied listing text. "
            "Include room lines such as \"Living Room: 4.72m x 3.40m\" or \"Primary Bedroom: 15' 6\\\" x 11' 2\\\"\"."
        )

    # Assign unique room IDs and flatten key dimension fields
    seen_room_ids: set[str] = set()
    prepared_rooms: list[dict[str, Any]] = []
    for entry in extracted:
        dim = entry["dimension"]
        rid = _unique_slug(entry["name"], seen_room_ids, prefix="room")
        prepared_rooms.append(
            {
                "id": rid,
                "name": entry["name"],
                "room_type": entry["room_type"],
                "floor_level": entry["floor_level"],
                "width_mm": dim["width_mm"],
                "depth_mm": dim["depth_mm"],
                "area_m2": dim["area_m2"],
                "dimension": dim,
            }
        )

        if dim["qualifiers"]:
            warnings.append(
                f"{entry['name']} includes dimension qualifier(s) ({', '.join(dim['qualifiers'])}); "
                "verify true room polygon on site."
            )
        if dim["discrepancy_flagged"] and dim["metric_mm"] and dim["imperial_mm"]:
            warnings.append(
                f"{entry['name']} metric ({dim['metric_mm'][0]} x {dim['metric_mm'][1]} mm) and "
                f"imperial ({dim['imperial_mm'][0]} x {dim['imperial_mm'][1]} mm) disagree by "
                f"{dim['discrepancy_mm']} mm (> {DISCREPANCY_THRESHOLD_MM} mm); used exact metric."
            )

    if len(floors_seen) > 1:
        warnings.append(
            f"Multiple floor sections detected ({', '.join(floors_seen)}); rooms were arranged on a "
            "single starter plan and should be split by storey during survey refinement."
        )

    # Synthesise non-overlapping 2-row architectural footprint
    layout_rooms, row0_ids, row1_ids, _spine_y = _assign_two_row_layout(prepared_rooms, wall_t)

    # Synthesise entrance door, connecting internal doors, and daylight windows
    openings, entry_room_id = _plan_openings(layout_rooms, wall_t, ceil_mm)

    # Optionally add verified scaled starter furniture
    furniture: list[dict[str, Any]] = []
    if add_starter_furniture:
        furniture, furn_warnings = _plan_starter_furniture(layout_rooms, openings, wall_t, ceil_mm)
        warnings.extend(furn_warnings)

    # Add a starter circulation journey across rooms when >= 2 rooms exist
    journeys = _plan_starter_journeys(layout_rooms, entry_room_id, furniture)

    # Build valid house_spec v1 dictionary
    spec_rooms = [
        {
            "id": r["id"],
            "name": r["name"],
            "category": r["room_type"],
            "floor_finish": FLOOR_FINISH_BY_TYPE.get(r["room_type"], "oak"),
            "ceiling_mm": ceil_mm,
            "rect_mm": list(r["rect_mm"]),
        }
        for r in layout_rooms
    ]

    spec: dict[str, Any] = {
        "schema_version": 1,
        "house_name": house_name.strip(),
        "option_name": "Starter layout from property listing",
        "revision": "R0",
        "basis": INTAKE_CAVEAT,
        "market": profile.code,
        "units": resolved_units,
        "currency": profile.currency,
        "north_deg": 0,
        "wall_thickness_mm": wall_t,
        "internal_wall_thickness_mm": wall_t,
        "ceiling_mm": ceil_mm,
        "rooms": spec_rooms,
        "openings": openings,
        "furniture": furniture,
        "journeys": journeys,
    }

    cad_assumptions = _build_cad_assumptions(
        ceiling_height_mm=ceil_mm,
        wall_thickness_mm=wall_t,
        layout_rooms=layout_rooms,
        row0_ids=row0_ids,
        row1_ids=row1_ids,
        openings=openings,
        furniture=furniture,
        floors_seen=floors_seen,
    )

    parsed_rooms_summary = [
        {
            "id": r["id"],
            "name": r["name"],
            "room_type": r["room_type"],
            "floor_level": r["floor_level"],
            "width_mm": r["width_mm"],
            "depth_mm": r["depth_mm"],
            "area_m2": r["area_m2"],
            "rect_mm": list(r["rect_mm"]),
            "source_system": r["dimension"]["source_system"],
            "metric_mm": r["dimension"]["metric_mm"],
            "imperial_mm": r["dimension"]["imperial_mm"],
            "discrepancy_mm": r["dimension"]["discrepancy_mm"],
            "discrepancy_flagged": r["dimension"]["discrepancy_flagged"],
            "qualifiers": list(r["dimension"]["qualifiers"]),
        }
        for r in layout_rooms
    ]

    total_area_m2 = round(sum(r["area_m2"] for r in layout_rooms), 2)

    return {
        "house_name": house_name.strip(),
        "market": profile.code,
        "unit_system": resolved_units,
        "rooms_parsed": len(layout_rooms),
        "parsed_rooms": parsed_rooms_summary,
        "total_floor_area_m2": total_area_m2,
        "spec": spec,
        "cad_assumptions": cad_assumptions,
        "warnings": warnings,
        "caveat": INTAKE_CAVEAT,
    }
