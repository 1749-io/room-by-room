"""Collect a structured, JSON-serialisable snapshot for Room by Room Studio.

Supports two project layouts seamlessly:
  - Type A: Standard house project directory containing ``project.json``
  - Type B: Compiled parametric / demo directory containing ``manifest.json``
    directly or in variant subdirectories (for example ``before/`` and ``after/``)
"""

from __future__ import annotations

import csv
import hashlib
import json
import mimetypes
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import house as house_cli
from room_by_room import house_revisions as revisions
from room_by_room import units as units_mod

GATES: tuple[str, ...] = tuple(house_cli.GATES)
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
IGNORED_DIRS = {".git", "__pycache__", "node_modules", ".venv", ".revision-work"}

STATUS_BUCKETS: dict[str, set[str]] = {
    "buy": {
        "buy",
        "selected",
        "approved",
        "order",
        "ordered",
        "purchased",
        "shared",
        "confirmed",
        "confirm",
        "proposed",
    },
    "reuse": {
        "reuse",
        "reused",
        "keep",
        "kept",
        "existing",
        "retained",
        "retain",
    },
    "shortlist": {
        "shortlist",
        "shortlisted",
        "option",
        "candidate",
        "quote",
        "quoting",
        "tbc",
        "pending",
        "consider",
        "considering",
        "allowance",
    },
    "hold": {
        "hold",
        "held",
        "on hold",
        "on-hold",
        "blocked",
        "omit",
        "omitted",
        "paused",
        "deferred",
        "excluded",
    },
}

CURRENCY_SYMBOLS: dict[str, str] = {
    "GBP": "£",
    "USD": "$",
    "EUR": "€",
    "CAD": "CA$",
    "AUD": "A$",
}

_DEFAULT_ERGONOMICS_CAVEAT = (
    "Advisory ergonomic pre-check based on modelled dimensions; verify site "
    "measurements and local Building Regulations / IRC / ADA requirements with "
    "qualified professionals."
)

_NON_SPEC_JSON_NAMES = {
    "project.json",
    "manifest.json",
    "record.json",
    "visual-approvals.json",
    "design-states.json",
    "request.json",
    "requests.json",
    "connector-state.json",
    "ergonomics.json",
    "ergonomics-audit.json",
}
_MAX_SPEC_BYTES = 2 * 1024 * 1024


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            rows: list[dict[str, str]] = []
            for row in reader:
                if not row:
                    continue
                cleaned = {
                    (key or "").strip(): (value or "").strip()
                    for key, value in row.items()
                    if key is not None
                }
                if any(cleaned.values()):
                    rows.append(cleaned)
            return rows
    except (OSError, csv.Error, UnicodeDecodeError):
        return []


def _parse_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", text.replace(",", ""))
    if not cleaned or cleaned in {"-", ".", "-."}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_dims_mm(value: Any, row: dict[str, Any] | None = None) -> list[float] | None:
    if isinstance(value, (list, tuple)) and len(value) == 3:
        nums = [_parse_float(v) for v in value]
        if all(n is not None and n >= 0 for n in nums):
            return [float(n) for n in nums if n is not None]
    if isinstance(row, dict):
        w = _parse_float(row.get("width_mm"))
        d = _parse_float(row.get("depth_mm") or row.get("length_mm"))
        h = _parse_float(row.get("height_mm"))
        if w is not None and d is not None and h is not None:
            return [w, d, h]
    if isinstance(value, str):
        match = re.search(
            r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*mm",
            value,
            re.IGNORECASE,
        )
        if match:
            return [float(match.group(1)), float(match.group(2)), float(match.group(3))]
    return None


def _normalise_status_bucket(status: str, has_hold: bool = False) -> str:
    low = (status or "").strip().lower()
    for bucket, synonyms in STATUS_BUCKETS.items():
        if low in synonyms:
            return bucket
    if "reuse" in low or "keep" in low or "exist" in low:
        return "reuse"
    if "hold" in low or "omit" in low or "block" in low or "pause" in low:
        return "hold"
    if "short" in low or "option" in low or "quote" in low or "tbc" in low:
        return "shortlist"
    if "buy" in low or "select" in low or "order" in low or "approv" in low:
        return "buy"
    if has_hold and not low:
        return "hold"
    return "shortlist"


def _sanitise_svg(raw_svg: str) -> str:
    """Remove executable script tags and inline event handlers from SVG markup."""
    cleaned = re.sub(r"<script\b[^>]*>.*?</script>", "", raw_svg, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<foreignObject\b[^>]*>.*?</foreignObject>", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"\s+on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"javascript:", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _safe_rel_posix(root: Path, path: Path) -> str | None:
    try:
        resolved = path.resolve()
        root_resolved = root.resolve()
        if not resolved.is_relative_to(root_resolved) or resolved == root_resolved:
            return None
        return resolved.relative_to(root_resolved).as_posix()
    except OSError:
        return None


def _first_present(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    return None


def _resolve_market_and_units(
    meta: dict[str, Any],
    units_override: str | None,
) -> tuple[str, str, str, str, str, str]:
    market_raw = str(meta.get("market") or "UK").strip().upper()
    try:
        profile = units_mod.market_profile(market_raw)
    except ValueError:
        profile = units_mod.market_profile("UK")

    raw_units = units_override if units_override is not None else meta.get("units") or profile.default_units
    try:
        display_units = units_mod.normalise_units(str(raw_units))
    except ValueError:
        display_units = profile.default_units

    currency = str(meta.get("currency") or profile.currency).strip().upper()
    symbol = CURRENCY_SYMBOLS.get(currency, f"{currency} ")
    return display_units, profile.code, profile.label, currency, symbol, profile.authority_note


def _title_from_slug(slug: str) -> str:
    return re.sub(r"[-_]+", " ", slug).strip().title() or slug


def _extract_markdown_excerpt(path: Path, max_chars: int = 260) -> tuple[str, str]:
    """Return (heading, concise excerpt) from a Markdown file."""
    if not path.is_file():
        return "", ""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return "", ""

    heading = ""
    paragraphs: list[str] = []
    current: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if not heading and stripped.startswith("# "):
            heading = stripped[2:].strip()
            continue
        if stripped.startswith("#") or stripped.startswith("|") or stripped.startswith("<!--"):
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        if not stripped:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        current.append(stripped)
    if current:
        paragraphs.append(" ".join(current))

    excerpt = ""
    for para in paragraphs:
        plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", para)
        plain = re.sub(r"`([^`]+)`", r"\1", plain)
        plain = re.sub(r"\*\*([^*]+)\*\*", r"\1", plain)
        plain = " ".join(plain.split())
        if len(plain) >= 18:
            excerpt = plain
            break
    if not excerpt and paragraphs:
        excerpt = " ".join(paragraphs[0].split())
    if len(excerpt) > max_chars:
        excerpt = excerpt[: max_chars - 3].rstrip() + "..."
    return heading, excerpt


def _parse_decisions_md(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return []

    rows: list[dict[str, Any]] = []
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if all(set(c) <= {"-", ":", " "} for c in cells):
            continue
        first_low = cells[0].lower()
        if first_low in {"date", "when"} and len(cells) >= 2 and "decision" in cells[1].lower():
            continue
        padded = cells + [""] * max(0, 5 - len(cells))
        date_val, topic, why, affects, owner_next = padded[:5]
        if not any((date_val, topic, why, affects, owner_next)):
            continue
        combined = f"{topic} {owner_next}".lower()
        is_closed = any(
            marker in combined
            for marker in ("decided", "approved", "resolved", "closed", "homeowner reply", "agreed", "confirmed")
        )
        is_open = (
            ("?" in topic)
            or any(
                marker in combined
                for marker in ("open", "awaiting", "pending", "confirm", "choose", "tbc", "hold", "homeowner to", "next:")
            )
        ) and not is_closed
        rows.append(
            {
                "date": date_val,
                "topic": topic,
                "why": why,
                "affects": affects,
                "owner_next": owner_next,
                "is_open": is_open,
            }
        )
    return rows


def _parse_checklist_md(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"available": False, "summary_lines": [], "raw_excerpt": ""}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return {"available": False, "summary_lines": [], "raw_excerpt": ""}

    body = text
    start_marker = "<!-- BEGIN VERIFIED ROOM STATUS -->"
    end_marker = "<!-- END VERIFIED ROOM STATUS -->"
    if start_marker in text and end_marker in text:
        body = text.split(start_marker, 1)[1].split(end_marker, 1)[0]

    summary_lines: list[str] = []
    for line in body.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#") or clean.startswith("|") or clean.startswith("<!--"):
            continue
        plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean)
        plain = re.sub(r"\*\*([^*]+)\*\*", r"\1", plain)
        if plain:
            summary_lines.append(plain)
        if len(summary_lines) >= 6:
            break

    return {
        "available": True,
        "summary_lines": summary_lines,
        "raw_excerpt": "\n".join(summary_lines[:4]),
    }


def _parse_shopping_csv(path: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for idx, row in enumerate(_read_csv_rows(path), start=1):
        item_id = _first_present(row, "item_id", "guide_ref", "id", "sku") or f"ITEM-{idx:02d}"
        product = _first_present(row, "product_and_variant", "product_name", "product", "name", "item") or ""
        if not product:
            continue
        room = _first_present(row, "room", "space", "zone") or "Whole house"
        qty = _parse_float(_first_present(row, "quantity", "qty"))
        if qty is None:
            qty = 1.0
        status = _first_present(row, "status", "decision", "selection_status") or "Shortlist"
        unit_price = _parse_float(
            _first_present(
                row,
                "unit_price_gbp",
                "unit_price_usd",
                "unit_price_eur",
                "unit_price",
                "price_gbp",
                "price",
                "cost_gbp",
                "cost",
            )
        )
        total_price = _parse_float(
            _first_present(row, "total_price", "total_gbp", "total_usd", "total_eur", "line_total")
        )
        if total_price is None and unit_price is not None:
            total_price = round(qty * unit_price, 2)

        holds = [
            row[key]
            for key in ("fit_hold", "current_fit_hold", "full_fit_hold", "purchase_hold", "hold")
            if row.get(key)
        ]
        fit_hold = " / ".join(dict.fromkeys(holds))
        has_hold = bool(fit_hold) or _normalise_status_bucket(status) == "hold"
        status_bucket = _normalise_status_bucket(status, has_hold=bool(fit_hold))

        dims_text = row.get("dimensions", "")
        dims_mm = _parse_dims_mm(dims_text or row.get("size_mm"), row)
        if not dims_text and dims_mm:
            dims_text = f"{round(dims_mm[0])} x {round(dims_mm[1])} x {round(dims_mm[2])} mm"

        items.append(
            {
                "item_id": str(item_id),
                "room": str(room),
                "product": str(product),
                "quantity": qty,
                "status": str(status),
                "status_bucket": status_bucket,
                "dimensions": str(dims_text),
                "dimensions_mm": dims_mm,
                "finish": str(_first_present(row, "finish", "material", "specification", "colour") or ""),
                "supplier_url": str(_first_present(row, "supplier_url", "url", "link") or ""),
                "unit_price": unit_price,
                "total_price": total_price,
                "price_date": str(_first_present(row, "price_date", "reference_date", "date") or ""),
                "fit_hold": fit_hold,
                "has_hold": has_hold,
                "scene_object": str(row.get("scene_object", "")),
                "reference_image": str(row.get("reference_image", "")),
            }
        )
    return items


def _parse_budget_csv(path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for row in _read_csv_rows(path):
        scope = row.get("scope", "")
        if not scope:
            continue
        low = _parse_float(_first_present(row, "low_gbp", "low_usd", "low_eur", "low"))
        high = _parse_float(_first_present(row, "high_gbp", "high_usd", "high_eur", "high"))
        if low is not None and high is None:
            high = low
        elif high is not None and low is None:
            low = high
        entries.append(
            {
                "scope": scope,
                "room": row.get("room", ""),
                "trade": row.get("trade", ""),
                "phase": row.get("phase", ""),
                "low": low,
                "high": high,
                "basis": row.get("basis", ""),
                "date": row.get("date", ""),
                "includes": row.get("includes", ""),
                "exclusions": row.get("exclusions", ""),
                "decision": row.get("decision", ""),
            }
        )
    return entries


def _normalise_route_entry(raw: dict[str, Any], *, default_name: str = "", default_room: str = "", option: str = "") -> dict[str, Any]:
    name = str(_first_present(raw, "name", "label", "journey", "id", "routine") or default_name or "Walking route")
    route_id = str(_first_present(raw, "id", "journey_id", "name") or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "route")
    room = str(_first_present(raw, "room", "space", "zone") or default_room or "")
    opt = str(_first_present(raw, "option", "variant", "phase") or option or "")
    required_mm = _parse_float(_first_present(raw, "required_mm", "target_mm", "width_mm", "min_required_mm"))
    tested_mm = _parse_float(
        _first_present(raw, "tested_mm", "path_clearance_mm", "clearance_mm", "measured_mm", "min_clearance_mm")
    )
    uncertainty_mm = _parse_float(raw.get("uncertainty_mm")) or 0.0
    status_raw = str(_first_present(raw, "status", "result", "state") or "").strip().lower()
    if not status_raw:
        if required_mm is not None and tested_mm is not None:
            status_raw = "fits" if tested_mm >= required_mm else "restricted"
        else:
            status_raw = "review"
    passes = status_raw in {"fits", "pass", "passed", "ok", "clear"}
    beside = str(_first_present(raw, "beside", "blocking_object", "pinch_object", "obstacle", "nearest_obstacle") or "")
    finding = str(_first_present(raw, "finding", "note", "message", "summary", "observed") or "")
    source = str(_first_present(raw, "source", "evidence") or "")

    return {
        "id": route_id,
        "name": name,
        "room": room,
        "option": opt,
        "required_mm": required_mm if required_mm is not None else 0.0,
        "tested_mm": tested_mm if tested_mm is not None else 0.0,
        "uncertainty_mm": uncertainty_mm,
        "status": status_raw,
        "passes": passes,
        "beside": beside,
        "finding": finding,
        "source": source,
    }


def _is_evaluated_route_item(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    return any(
        k in item
        for k in ("tested_mm", "path_clearance_mm", "clearance_mm", "measured_mm", "min_clearance_mm", "status", "result")
    )


def _collect_routes_from_payload(payload: Any, *, option: str = "", default_room: str = "") -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for idx, item in enumerate(payload, start=1):
            if _is_evaluated_route_item(item):
                results.append(
                    _normalise_route_entry(item, default_name=f"Route {idx}", default_room=default_room, option=option)
                )
    elif isinstance(payload, dict):
        if "journeys" in payload and isinstance(payload["journeys"], (dict, list)):
            inner = payload["journeys"]
            opt = str(payload.get("option") or option)
            if isinstance(inner, dict):
                for key, item in inner.items():
                    if _is_evaluated_route_item(item):
                        results.append(
                            _normalise_route_entry(
                                item,
                                default_name=_title_from_slug(str(key)),
                                default_room=default_room,
                                option=opt,
                            )
                        )
            else:
                results.extend(_collect_routes_from_payload(inner, option=opt, default_room=default_room))
        else:
            for key, item in payload.items():
                if _is_evaluated_route_item(item):
                    results.append(
                        _normalise_route_entry(item, default_name=_title_from_slug(str(key)), default_room=default_room, option=option)
                    )
    return results


def _iter_project_files(root: Path, *, max_depth: int = 6) -> list[Path]:
    found: list[Path] = []
    root_resolved = root.resolve()

    def walk(folder: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            entries = sorted(folder.iterdir(), key=lambda p: p.name.casefold())
        except OSError:
            return
        for entry in entries:
            if entry.name in IGNORED_DIRS or entry.name.startswith("."):
                continue
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    walk(entry, depth + 1)
                elif entry.is_file() and entry.resolve().is_relative_to(root_resolved):
                    found.append(entry)
            except OSError:
                continue

    walk(root_resolved, 0)
    return found


def _plan_sort_key(rel_posix: str) -> tuple[int, int, str]:
    low = rel_posix.lower()
    name = Path(low).name
    is_exact_plan = 0 if name == "plan.svg" else 1 if "plan" in name else 2
    if any(tok in low for tok in ("after/", "proposed", "after-", "after_")):
        variant_rank = 0
    elif any(tok in low for tok in ("before/", "existing", "before-", "before_")):
        variant_rank = 2
    else:
        variant_rank = 1
    return (is_exact_plan, variant_rank, rel_posix)


def _plan_label(rel_posix: str) -> tuple[str, str]:
    low = rel_posix.lower()
    parts = rel_posix.split("/")
    stem = Path(rel_posix).stem
    if "after" in parts[:-1] or stem.lower().startswith("after"):
        return "After (Proposed Plan)", "after"
    if "before" in parts[:-1] or stem.lower().startswith("before"):
        return "Before (Existing Plan)", "before"
    if "proposed" in low:
        return "Proposed Plan", "after"
    if "existing" in low:
        return "Existing Plan", "before"
    if len(parts) >= 3 and parts[0] == "revisions":
        return f"{parts[1]} / {_title_from_slug(stem)}", parts[1].lower()
    if len(parts) >= 2:
        return f"{_title_from_slug(parts[-2])} / {_title_from_slug(stem)}", parts[-2].lower()
    return _title_from_slug(stem) or "Architectural Plan", "current"


def _classify_image(rel_posix: str) -> str:
    low = rel_posix.lower()
    if any(tok in low for tok in ("camera", "cam-", "cam_", "blender")):
        return "camera"
    if any(tok in low for tok in ("concept", "final", "ai-", "ai_", "-ai.", "_ai.")):
        return "concept"
    if "plan" in low:
        return "plan"
    if any(tok in low for tok in ("render", "view", "iso")):
        return "render"
    return "photo"


def _discover_visuals(
    root: Path,
    *,
    explicit_pairs: list[tuple[str, str, str, str, str]] | None = None,
    variant_order: list[str] | None = None,
) -> dict[str, Any]:
    files = _iter_project_files(root)
    plans: list[dict[str, Any]] = []
    gallery: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []
    viewer_variants: list[dict[str, str]] = []
    seen_pair_keys: set[tuple[str, str]] = set()

    svg_files: list[tuple[str, Path]] = []
    img_files: list[tuple[str, Path]] = []

    for path in files:
        rel = _safe_rel_posix(root, path)
        if not rel:
            continue
        suffix = path.suffix.lower()
        name_low = path.name.lower()
        if suffix == ".svg":
            svg_files.append((rel, path))
        elif suffix in IMAGE_EXTENSIONS:
            img_files.append((rel, path))
        elif suffix in {".html", ".htm"} and ("viewer" in name_low and "3d" in name_low or name_low == "viewer_3d.html"):
            parts = rel.split("/")
            if "after" in parts[:-1] or "proposed" in rel.lower():
                vlabel, vkey = "After (Proposed 3D)", "after"
            elif "before" in parts[:-1] or "existing" in rel.lower():
                vlabel, vkey = "Before (Existing 3D)", "before"
            elif len(parts) >= 2:
                vlabel, vkey = f"{_title_from_slug(parts[-2])} 3D Viewer", parts[-2].lower()
            else:
                vlabel, vkey = "Interactive 3D Viewer", "current"
            viewer_variants.append({"label": vlabel, "path": rel, "variant": vkey})

    svg_files.sort(key=lambda item: _plan_sort_key(item[0]))
    for idx, (rel, path) in enumerate(svg_files, start=1):
        try:
            raw_svg = path.read_text(encoding="utf-8-sig")
        except OSError:
            continue
        if "<svg" not in raw_svg.lower():
            continue
        label, variant = _plan_label(rel)
        plans.append(
            {
                "id": f"plan-{idx}",
                "label": label,
                "variant": variant,
                "path": rel,
                "svg": _sanitise_svg(raw_svg),
            }
        )

    # Pair Before/After or Existing/Proposed SVG plans automatically
    before_plan = next((p for p in plans if p["variant"] == "before"), None)
    after_plan = next((p for p in plans if p["variant"] == "after"), None)
    if before_plan and after_plan:
        pair_key = (before_plan["path"], after_plan["path"])
        seen_pair_keys.add(pair_key)
        comparisons.append(
            {
                "id": "compare-plan-before-after",
                "title": "Before vs After Floor Plan",
                "kind": "svg",
                "before_label": before_plan["label"],
                "after_label": after_plan["label"],
                "before_path": before_plan["path"],
                "after_path": after_plan["path"],
                "before_svg": before_plan["svg"],
                "after_svg": after_plan["svg"],
            }
        )

    # Build image gallery
    img_by_rel: dict[str, Path] = {}
    for idx, (rel, path) in enumerate(img_files, start=1):
        img_by_rel[rel] = path
        mime, _ = mimetypes.guess_type(path.name)
        gallery.append(
            {
                "id": f"img-{idx}",
                "label": _title_from_slug(path.stem),
                "category": _classify_image(rel),
                "path": rel,
                "mime": mime or "image/png",
            }
        )

    # Explicit pairs from finish-checks.csv (Blender camera vs final AI photo)
    for idx, (title, before_label, after_label, before_rel, after_rel) in enumerate(explicit_pairs or [], start=1):
        if before_rel in img_by_rel and after_rel in img_by_rel:
            pair_key = (before_rel, after_rel)
            if pair_key not in seen_pair_keys:
                seen_pair_keys.add(pair_key)
                comparisons.append(
                    {
                        "id": f"compare-explicit-{idx}",
                        "title": title,
                        "kind": "image",
                        "before_label": before_label,
                        "after_label": after_label,
                        "before_path": before_rel,
                        "after_path": after_rel,
                        "before_svg": "",
                        "after_svg": "",
                    }
                )

    # Heuristic pairing for camera-vs-concept or before-vs-after images in the same folder
    by_parent: dict[str, list[tuple[str, Path]]] = {}
    for rel, path in img_files:
        by_parent.setdefault(Path(rel).parent.as_posix(), []).append((rel, path))

    pair_counter = 0
    for folder_key, entries in sorted(by_parent.items()):
        cameras = [rel for rel, p in entries if re.search(r"(?:^|[-_])(camera|blender)(?:$|[-_])", p.stem, re.I)]
        concepts = [rel for rel, p in entries if re.search(r"(?:^|[-_])(concept|final|ai)(?:$|[-_])", p.stem, re.I)]
        for cam in cameras:
            cam_stem = re.sub(r"(?:^|[-_])(camera|blender)(?:$|[-_])", "", Path(cam).stem, flags=re.I).strip("-_")
            match = next(
                (
                    con
                    for con in concepts
                    if re.sub(r"(?:^|[-_])(concept|final|ai)(?:$|[-_])", "", Path(con).stem, flags=re.I).strip("-_") == cam_stem
                ),
                concepts[0] if len(cameras) == 1 and len(concepts) == 1 else None,
            )
            if match and (cam, match) not in seen_pair_keys:
                seen_pair_keys.add((cam, match))
                pair_counter += 1
                subject = _title_from_slug(cam_stem) if cam_stem else _title_from_slug(Path(folder_key).name)
                title = f"{subject}: Blender Camera vs AI Concept" if subject and subject != "." else "Blender Camera vs AI Concept"
                comparisons.append(
                    {
                        "id": f"compare-cam-{pair_counter}",
                        "title": title,
                        "kind": "image",
                        "before_label": "Blender Camera",
                        "after_label": "AI Concept",
                        "before_path": cam,
                        "after_path": match,
                        "before_svg": "",
                        "after_svg": "",
                    }
                )

        befores = [rel for rel, p in entries if re.search(r"(?:^|[-_])(before|existing)(?:$|[-_])", p.stem, re.I)]
        afters = [rel for rel, p in entries if re.search(r"(?:^|[-_])(after|proposed)(?:$|[-_])", p.stem, re.I)]
        for bef in befores:
            bef_stem = re.sub(r"(?:^|[-_])(before|existing)(?:$|[-_])", "", Path(bef).stem, flags=re.I).strip("-_")
            match = next(
                (
                    aft
                    for aft in afters
                    if re.sub(r"(?:^|[-_])(after|proposed)(?:$|[-_])", "", Path(aft).stem, flags=re.I).strip("-_") == bef_stem
                ),
                afters[0] if len(befores) == 1 and len(afters) == 1 else None,
            )
            if match and (bef, match) not in seen_pair_keys:
                seen_pair_keys.add((bef, match))
                pair_counter += 1
                subject = _title_from_slug(bef_stem) if bef_stem else "Before vs After"
                comparisons.append(
                    {
                        "id": f"compare-ba-{pair_counter}",
                        "title": f"{subject} Comparison" if subject != "Before vs After" else "Before vs After",
                        "kind": "image",
                        "before_label": "Before",
                        "after_label": "After",
                        "before_path": bef,
                        "after_path": match,
                        "before_svg": "",
                        "after_svg": "",
                    }
                )

    # Order 3D viewers preferring "after" / "current" first
    variant_rank = {"after": 0, "current": 1, "before": 2}
    if variant_order:
        for idx, name in enumerate(variant_order):
            variant_rank.setdefault(name.lower(), idx)
    viewer_variants.sort(key=lambda v: (variant_rank.get(v["variant"], 5), v["path"]))
    primary_viewer = viewer_variants[0] if viewer_variants else None

    return {
        "plans": plans,
        "comparisons": comparisons,
        "gallery": gallery,
        "viewer_3d": {
            "available": primary_viewer is not None,
            "path": primary_viewer["path"] if primary_viewer else "",
            "label": primary_viewer["label"] if primary_viewer else "",
            "variants": viewer_variants,
        },
    }


def _build_kpis(
    rooms: list[dict[str, Any]],
    routes: list[dict[str, Any]],
    shopping: list[dict[str, Any]],
    budget: list[dict[str, Any]],
    revisions_list: list[dict[str, Any]],
    decisions_open_count: int,
    area_m2: float | None,
    primary_route_option: str | None = None,
    ergonomics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    stages_passed = sum(r["passed_count"] for r in rooms)
    stages_total = sum(r["total_stages"] for r in rooms)
    stage_holds = sum(r["hold_count"] for r in rooms)

    scoped_routes = routes
    if primary_route_option:
        primary_only = [r for r in routes if r.get("option", "").lower() == primary_route_option.lower()]
        if primary_only:
            scoped_routes = primary_only
    routes_total = len(scoped_routes)
    routes_passing = sum(1 for r in scoped_routes if r["passes"])

    shopping_total = round(
        sum(
            item["total_price"]
            for item in shopping
            if item["total_price"] is not None and item["status_bucket"] != "reuse"
        ),
        2,
    )
    budget_low = round(sum(row["low"] for row in budget if row["low"] is not None), 2)
    budget_high = round(sum(row["high"] for row in budget if row["high"] is not None), 2)

    if budget_high > 0:
        display_budget_total = budget_high
        display_budget_label = "Budget ceiling" if budget_low != budget_high else "Budgeted cost"
    else:
        display_budget_total = shopping_total
        display_budget_label = "Scheduled items"

    shopping_holds = sum(1 for item in shopping if item["has_hold"])
    open_holds_count = stage_holds + shopping_holds + decisions_open_count

    return {
        "rooms_count": len(rooms),
        "stages_passed": stages_passed,
        "stages_total": stages_total,
        "routes_passing": routes_passing,
        "routes_total": routes_total,
        "shopping_total": shopping_total,
        "budget_low": budget_low,
        "budget_high": budget_high,
        "display_budget_total": display_budget_total,
        "display_budget_label": display_budget_label,
        "open_holds_count": open_holds_count,
        "revisions_count": len(revisions_list),
        "area_m2": area_m2,
        "livability_score": ergonomics["livability_score"] if isinstance(ergonomics, dict) else None,
        "livability_grade": ergonomics["grade"] if isinstance(ergonomics, dict) else "",
    }


def _normalise_ergonomics_report(raw: Any, *, source: str = "") -> dict[str, Any] | None:
    """Normalise an ergonomics audit payload (computed or precomputed) for Studio snapshots."""
    if not isinstance(raw, dict):
        return None
    score_val = _parse_float(raw.get("livability_score"))
    raw_checks = raw.get("checks")
    if score_val is None or not isinstance(raw_checks, list) or not raw_checks:
        return None

    score = max(0, min(100, int(round(score_val))))
    counts_raw = raw.get("summary_counts") if isinstance(raw.get("summary_counts"), dict) else {}
    computed_counts = {"pass": 0, "advisory": 0, "fail": 0, "not_applicable": 0}
    normalised_checks: list[dict[str, Any]] = []

    for idx, chk in enumerate(raw_checks, start=1):
        if not isinstance(chk, dict):
            continue
        status = str(chk.get("status") or "not_applicable").strip().lower()
        if status not in computed_counts:
            status = "not_applicable"
        computed_counts[status] += 1
        measured_mm = _parse_float(chk.get("measured_mm"))
        measured_fmt = str(chk.get("measured_formatted") or chk.get("measured_value") or "n/a")
        cid = str(chk.get("id") or f"check_{idx}")
        normalised_checks.append(
            {
                "id": cid,
                "title": str(chk.get("title") or _title_from_slug(cid)),
                "status": status,
                "measured_mm": round(measured_mm, 1) if measured_mm is not None else None,
                "measured_value": chk.get("measured_value", "n/a"),
                "measured_formatted": measured_fmt,
                "target": str(chk.get("target") or ""),
                "finding": str(chk.get("finding") or ""),
                "recommendation": str(chk.get("recommendation") or ""),
            }
        )

    if not normalised_checks:
        return None

    summary_counts: dict[str, int] = {}
    for key in ("pass", "advisory", "fail", "not_applicable"):
        val = _parse_float(counts_raw.get(key))
        summary_counts[key] = int(round(val)) if val is not None else computed_counts[key]

    grade = str(raw.get("grade") or "").strip()
    if not grade:
        if score >= 90 and summary_counts["fail"] == 0:
            grade = "Excellent"
        elif score >= 75 and summary_counts["fail"] <= 1:
            grade = "Good"
        elif score >= 55:
            grade = "Needs Attention"
        else:
            grade = "Action Required"

    return {
        "livability_score": score,
        "grade": grade,
        "summary_counts": summary_counts,
        "checks": normalised_checks,
        "caveat": str(raw.get("caveat") or _DEFAULT_ERGONOMICS_CAVEAT),
        "source": source,
    }


def _looks_like_house_spec(doc: Any) -> bool:
    """Return True when a parsed JSON document looks like a declarative house_spec v1."""
    if not isinstance(doc, dict):
        return False
    rooms = doc.get("rooms")
    if not isinstance(rooms, list) or not rooms:
        return False
    has_geom_room = any(
        isinstance(r, dict) and ("rect_mm" in r or "polygon_mm" in r)
        for r in rooms
    )
    if not has_geom_room:
        return False
    return isinstance(doc.get("furniture"), list) or isinstance(doc.get("openings"), list)


def _discover_ergonomics(
    root: Path,
    *,
    primary_dir: Path | None = None,
    primary_manifest: dict[str, Any] | None = None,
    root_manifest: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Read precomputed ergonomics or lazily run audit_ergonomics on a discovered house_spec JSON."""
    root_resolved = root.resolve()
    primary_resolved = primary_dir.resolve() if primary_dir is not None else root_resolved

    # 1. Precomputed ergonomics block in primary_manifest, root_manifest, or standalone file
    manifest_sources: list[tuple[dict[str, Any] | None, str]] = [
        (
            primary_manifest,
            _safe_rel_posix(root_resolved, primary_resolved / "manifest.json") or "manifest.json",
        ),
        (root_manifest, "manifest.json"),
    ]
    if root_manifest is None and (root_resolved / "manifest.json").is_file():
        try:
            loaded_root_man = _read_json(root_resolved / "manifest.json")
            if isinstance(loaded_root_man, dict):
                manifest_sources.append((loaded_root_man, "manifest.json"))
        except (OSError, ValueError):
            pass

    for man, src_label in manifest_sources:
        if isinstance(man, dict) and isinstance(man.get("ergonomics"), dict):
            normalised = _normalise_ergonomics_report(man["ergonomics"], source=src_label)
            if normalised is not None:
                return normalised

    for folder in dict.fromkeys((primary_resolved, root_resolved)):
        for name in ("ergonomics.json", "ergonomics-audit.json"):
            cand = folder / name
            if cand.is_file():
                try:
                    raw_erg = _read_json(cand)
                    rel = _safe_rel_posix(root_resolved, cand) or name
                    normalised = _normalise_ergonomics_report(raw_erg, source=rel)
                    if normalised is not None:
                        return normalised
                except (OSError, ValueError):
                    continue

    # 2. Candidate house_spec JSON files (explicit pointers first, then scanned files)
    candidates: list[tuple[int, str, Path]] = []
    seen_paths: set[Path] = set()

    def _add_candidate(path: Path, priority: int) -> None:
        try:
            resolved = path.resolve()
        except OSError:
            return
        if resolved in seen_paths or not resolved.is_file():
            return
        rel = _safe_rel_posix(root_resolved, resolved)
        if not rel:
            return
        try:
            if resolved.stat().st_size > _MAX_SPEC_BYTES:
                return
        except OSError:
            return
        seen_paths.add(resolved)
        candidates.append((priority, rel, resolved))

    for man, base_dir in ((primary_manifest, primary_resolved), (root_manifest, root_resolved)):
        if not isinstance(man, dict):
            continue
        files_map = man.get("files") if isinstance(man.get("files"), dict) else {}
        for ref in (
            man.get("spec_file"),
            man.get("house_spec"),
            files_map.get("house_spec"),
            files_map.get("spec_json"),
            files_map.get("spec"),
        ):
            if isinstance(ref, str) and ref.strip():
                _add_candidate(base_dir / ref.strip(), 0)
                _add_candidate(root_resolved / ref.strip(), 0)

    for path in _iter_project_files(root_resolved):
        if path.suffix.lower() != ".json":
            continue
        low_name = path.name.lower()
        if low_name in _NON_SPEC_JSON_NAMES or low_name.endswith(".routes.json"):
            continue
        rel = _safe_rel_posix(root_resolved, path)
        if not rel:
            continue
        low_rel = rel.lower()
        if primary_resolved != root_resolved and path.resolve().is_relative_to(primary_resolved):
            prio = 1
        elif any(tok in low_rel for tok in ("after/", "proposed/")) or "spec" in low_name:
            prio = 2
        elif path.parent.resolve() == root_resolved:
            prio = 3
        elif any(tok in low_rel for tok in ("before/", "existing/")):
            prio = 5
        else:
            prio = 4
        _add_candidate(path, prio)

    candidates.sort(key=lambda item: (item[0], item[1]))
    for _, rel, spec_path in candidates:
        try:
            doc = _read_json(spec_path)
        except (OSError, ValueError):
            continue
        if not _looks_like_house_spec(doc):
            continue
        try:
            from room_by_room.ergonomics import audit_ergonomics

            report = audit_ergonomics(doc)
            normalised = _normalise_ergonomics_report(report, source=rel)
            if normalised is not None:
                return normalised
        except Exception:
            continue

    return None


def _compute_snapshot_hash(payload: dict[str, Any]) -> str:
    stable = {k: v for k, v in payload.items() if k not in {"generated_at", "snapshot_hash"}}
    encoded = json.dumps(stable, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def _collect_house_project(root: Path, units_override: str | None) -> dict[str, Any]:
    meta = _read_json(root / "project.json")
    display_units, market_code, market_label, currency, symbol, authority_note = _resolve_market_and_units(
        meta, units_override
    )

    brief_heading, brief_excerpt = _extract_markdown_excerpt(root / "brief.md", max_chars=240)
    if not brief_excerpt:
        _, brief_excerpt = _extract_markdown_excerpt(root / "README.md", max_chars=240)

    rooms: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []
    seen_route_keys: set[tuple[str, str, str]] = set()
    explicit_visual_pairs: list[tuple[str, str, str, str, str]] = []

    rooms_root = root / "rooms"
    if rooms_root.is_dir():
        room_dirs = sorted(
            (p for p in rooms_root.iterdir() if p.is_dir() and ((p / "review.csv").is_file() or (p / "README.md").is_file())),
            key=lambda p: p.name.casefold(),
        )
        for room_dir in room_dirs:
            slug = room_dir.name
            heading, excerpt = _extract_markdown_excerpt(room_dir / "README.md")
            room_name = heading or _title_from_slug(slug)

            review_file = room_dir / "review.csv"
            stage_rows: list[dict[str, str]] = []
            if review_file.is_file():
                try:
                    stage_rows = house_cli.review_rows(review_file)
                except (OSError, ValueError):
                    stage_rows = _read_csv_rows(review_file)
            by_stage = {row.get("stage", ""): row for row in stage_rows}
            stages_map: dict[str, dict[str, Any]] = {}
            passed_count = 0
            hold_count = 0
            first_open_desc = ""

            for gate in GATES:
                raw = by_stage.get(gate, {})
                status = (raw.get("status") or "pending").strip().lower()
                if status not in {"pass", "hold", "pending"}:
                    status = "pending"
                hold_scope = (raw.get("hold_scope") or "").strip().lower()
                purchase_only = gate == "products" and status == "hold" and hold_scope == "purchase"
                finding = (raw.get("finding") or "").strip()
                if status == "pass" or purchase_only:
                    passed_count += 1
                if status == "hold":
                    hold_count += 1
                if not first_open_desc and status != "pass":
                    label = gate.replace("-", " ")
                    first_open_desc = f"{label}: {status}" + (f" ({finding})" if finding else "")
                stages_map[gate] = {
                    "stage": gate,
                    "status": status,
                    "revision": (raw.get("revision") or "").strip(),
                    "evidence": (raw.get("evidence") or "").strip(),
                    "reviewer": (raw.get("reviewer") or "").strip(),
                    "finding": finding,
                    "hold_scope": hold_scope,
                    "purchase_only": purchase_only,
                }

            layout_checks = _read_csv_rows(room_dir / "layout-checks.csv")
            for check in layout_checks:
                ev = check.get("evidence", "")
                if check.get("kind") == "journey" and ev.endswith(".routes.json"):
                    rev = check.get("revision", "")
                    try:
                        report = house_cli.route_report(root, ev, rev)
                        for r_entry in _collect_routes_from_payload(report, default_room=room_name):
                            key = (r_entry["id"], r_entry["room"], r_entry["option"])
                            if key not in seen_route_keys:
                                seen_route_keys.add(key)
                                routes.append(r_entry)
                    except (OSError, ValueError):
                        pass
                elif check.get("kind") == "journey":
                    exp = check.get("expectation", "")
                    obs = check.get("observed", "")
                    req_match = re.search(r"(\d+(?:\.\d+)?)\s*mm", exp, re.I)
                    obs_match = re.search(r"(\d+(?:\.\d+)?)\s*mm", obs, re.I)
                    if req_match or obs_match:
                        cid = check.get("check_id") or f"{slug}-journey-{len(routes) + 1}"
                        r_entry = _normalise_route_entry(
                            {
                                "id": cid,
                                "name": cid.removeprefix("route:").replace("-", " ").title(),
                                "room": room_name,
                                "required_mm": float(req_match.group(1)) if req_match else 0.0,
                                "tested_mm": float(obs_match.group(1)) if obs_match else 0.0,
                                "status": "fits" if check.get("result", "").lower() == "pass" else "restricted",
                                "finding": obs or exp,
                                "source": ev,
                            }
                        )
                        key = (r_entry["id"], r_entry["room"], r_entry["option"])
                        if key not in seen_route_keys:
                            seen_route_keys.add(key)
                            routes.append(r_entry)

            finish_checks = _read_csv_rows(room_dir / "finish-checks.csv")
            for fc in finish_checks:
                if fc.get("kind") == "ai-colour":
                    cam_rel = fc.get("source", "").replace("\\", "/")
                    ai_rel = fc.get("evidence", "").replace("\\", "/")
                    subj = fc.get("subject") or room_name
                    if cam_rel and ai_rel:
                        explicit_visual_pairs.append(
                            (f"{subj}: Blender Camera vs Final AI", "Blender Camera", "Final AI Photo", cam_rel, ai_rel)
                        )

            rooms.append(
                {
                    "slug": slug,
                    "name": room_name,
                    "area_m2": None,
                    "dimensions_mm": None,
                    "excerpt": excerpt,
                    "stages": stages_map,
                    "passed_count": passed_count,
                    "hold_count": hold_count,
                    "total_stages": len(GATES),
                    "status_summary": first_open_desc or "All 7 stages passed",
                    "layout_checks": layout_checks,
                }
            )

    # Also check any standalone .routes.json files inside revisions/ or models/
    for candidate in _iter_project_files(root):
        if candidate.name.endswith(".routes.json"):
            try:
                study = _read_json(candidate)
                if isinstance(study, dict) and "journeys" in study:
                    from room_by_room.house_routes import analyse

                    option = study.get("review_option", "baseline")
                    analysed = analyse(study, option)
                    for r_entry in _collect_routes_from_payload({"option": option, "journeys": analysed}):
                        key = (r_entry["id"], r_entry["room"], r_entry["option"])
                        if key not in seen_route_keys:
                            seen_route_keys.add(key)
                            routes.append(r_entry)
            except (ImportError, OSError, ValueError, KeyError, TypeError):
                continue

    shopping = _parse_shopping_csv(root / "shopping.csv")
    budget = _parse_budget_csv(root / "budget.csv")
    checklist = _parse_checklist_md(root / "CHECKLIST.md")
    decision_rows = _parse_decisions_md(root / "decisions.md")

    saved_records: list[dict[str, Any]] = []
    try:
        saved_records = revisions.records(root)
    except (OSError, ValueError, KeyError):
        saved_records = []

    open_drafts_list: list[str] = []
    try:
        if (root / revisions.WORK).is_dir():
            open_drafts_list = revisions.open_drafts(root)
    except (OSError, ValueError):
        open_drafts_list = []

    revisions_summary: list[dict[str, Any]] = []
    for rec in saved_records:
        rev_id = rec.get("revision", "")
        ans_text = ""
        try:
            ans_file = revisions.answer_path(root, rev_id)
            if ans_file.is_file():
                ans_text = str(_read_json(ans_file).get("answer", ""))
        except (OSError, ValueError):
            ans_text = ""
        revisions_summary.append(
            {
                "revision": rev_id,
                "saved": str(rec.get("saved", "")),
                "author": str(rec.get("author", "")),
                "parent": rec.get("parent"),
                "change": str(rec.get("change", "")),
                "why": str(rec.get("why", "")),
                "affects": str(rec.get("affects", "")),
                "next_step": str(rec.get("next_step", "")),
                "question": str(rec.get("question") or ""),
                "answer": ans_text,
                "outputs_count": len(rec.get("outputs") or {}),
            }
        )

    try:
        next_choice_text = revisions.next_choice(root, saved_records)
    except (OSError, ValueError, KeyError):
        next_choice_text = "Which space or household routine would you like to review first?"

    active_revision: str | None = None
    can_record_revision_answer = False
    for rev in reversed(saved_records):
        rev_id = rev.get("revision")
        if not rev_id:
            continue
        try:
            if not revisions.answer_path(root, rev_id).is_file():
                active_revision = rev_id
                can_record_revision_answer = True
                break
        except (OSError, ValueError):
            continue
    if active_revision is None and saved_records:
        active_revision = saved_records[-1].get("revision")

    open_decisions = sum(1 for row in decision_rows if row["is_open"])
    if can_record_revision_answer and saved_records and any(r.get("question") for r in saved_records if r.get("revision") == active_revision):
        open_decisions += 1

    visuals = _discover_visuals(root, explicit_pairs=explicit_visual_pairs)
    ergonomics = _discover_ergonomics(root)
    area_m2 = _parse_float(meta.get("area_m2"))

    kpis = _build_kpis(
        rooms=rooms,
        routes=routes,
        shopping=shopping,
        budget=budget,
        revisions_list=revisions_summary,
        decisions_open_count=open_decisions,
        area_m2=area_m2,
        ergonomics=ergonomics,
    )

    snapshot: dict[str, Any] = {
        "version": 2,
        "kind": "house",
        "source_dir": str(root),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": {
            "name": str(meta.get("name") or _title_from_slug(root.name)),
            "id": str(meta.get("id") or root.name),
            "units": display_units,
            "market": market_code,
            "market_label": market_label,
            "currency": currency,
            "currency_symbol": symbol,
            "authority_note": authority_note,
            "area_m2": area_m2,
            "summary": brief_excerpt or brief_heading,
        },
        "kpis": kpis,
        "gates": list(GATES),
        "rooms": rooms,
        "routes": routes,
        "ergonomics": ergonomics,
        "shopping": shopping,
        "budget": budget,
        "visuals": visuals,
        "revisions": list(reversed(revisions_summary)),
        "open_drafts": open_drafts_list,
        "checklist": checklist,
        "decisions": {
            "next_choice": next_choice_text,
            "active_revision": active_revision,
            "can_record_revision_answer": can_record_revision_answer,
            "rows": decision_rows,
            "open_count": open_decisions,
        },
    }
    snapshot["snapshot_hash"] = _compute_snapshot_hash(snapshot)
    return snapshot


def _format_finish_value(entry: dict[str, Any]) -> str:
    raw = _first_present(entry, "finish", "finishes", "material", "specification", "colour", "color")
    if isinstance(raw, dict):
        parts = [f"{k}: {v}" for k, v in raw.items() if v not in (None, "")]
        return ", ".join(parts)
    if isinstance(raw, list):
        return ", ".join(str(v) for v in raw if v not in (None, ""))
    return str(raw or "")


def _extract_manifest_shopping(
    manifest: dict[str, Any],
    variant_dir: Path,
    room_names_by_id: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    raw_items = _first_present(manifest, "shopping", "shopping_items", "furniture", "items", "bom")
    if not isinstance(raw_items, list) or not raw_items:
        nested: list[dict[str, Any]] = []
        raw_rooms = _first_present(manifest, "rooms", "spaces")
        if isinstance(raw_rooms, list):
            for room_obj in raw_rooms:
                if not isinstance(room_obj, dict):
                    continue
                rname = str(_first_present(room_obj, "name", "label", "id") or "Main room")
                for sub in (_first_present(room_obj, "furniture", "items", "shopping") or []):
                    if isinstance(sub, dict):
                        nested.append({"room": rname, **sub})
        raw_items = nested
    room_lookup = room_names_by_id or {}
    items: list[dict[str, Any]] = []
    if isinstance(raw_items, list):
        for idx, entry in enumerate(raw_items, start=1):
            if not isinstance(entry, dict):
                continue
            product = _first_present(entry, "product_and_variant", "product", "name", "label", "kind", "asset") or ""
            if not product:
                continue
            item_id = str(_first_present(entry, "item_id", "sku", "id", "ref") or f"F{idx:02d}")
            raw_room = str(_first_present(entry, "room", "room_id", "space", "zone") or "")
            room = room_lookup.get(raw_room, room_lookup.get(raw_room.lower(), raw_room)) or "Main room"
            qty = _parse_float(_first_present(entry, "quantity", "qty"))
            if qty is None:
                qty = 1.0
            raw_status = _first_present(entry, "status", "decision")
            if raw_status is None:
                perm = str(entry.get("permission") or "").strip().lower()
                if perm == "fixed":
                    raw_status = "Reuse"
                elif perm == "optional":
                    raw_status = "Shortlist"
                else:
                    raw_status = "Buy"
            status = str(raw_status)
            unit_price = _parse_float(
                _first_present(
                    entry,
                    "unit_price",
                    "unit_price_gbp",
                    "unit_price_usd",
                    "price",
                    "price_gbp",
                    "cost",
                    "estimated_price",
                    "estimated_cost",
                )
            )
            total_price = _parse_float(_first_present(entry, "total_price", "total", "total_gbp", "line_total"))
            if total_price is None and unit_price is not None:
                total_price = round(qty * unit_price, 2)
            dims_mm = _parse_dims_mm(_first_present(entry, "dimensions_mm", "size_mm", "dimensions"), entry)
            dims_text = str(entry.get("dimensions") or "")
            if not dims_text and dims_mm:
                dims_text = f"{round(dims_mm[0])} x {round(dims_mm[1])} x {round(dims_mm[2])} mm"
            fit_hold = str(_first_present(entry, "fit_hold", "hold") or "")
            has_hold = bool(fit_hold) or _normalise_status_bucket(status) == "hold"
            items.append(
                {
                    "item_id": item_id,
                    "room": room,
                    "product": str(product),
                    "quantity": qty,
                    "status": status,
                    "status_bucket": _normalise_status_bucket(status, has_hold=bool(fit_hold)),
                    "dimensions": dims_text,
                    "dimensions_mm": dims_mm,
                    "finish": _format_finish_value(entry),
                    "supplier_url": str(_first_present(entry, "supplier_url", "url") or ""),
                    "unit_price": unit_price,
                    "total_price": total_price,
                    "price_date": str(_first_present(entry, "price_date", "date") or ""),
                    "fit_hold": fit_hold,
                    "has_hold": has_hold,
                    "scene_object": str(_first_present(entry, "scene_object", "asset", "kind") or ""),
                    "reference_image": str(entry.get("reference_image") or ""),
                }
            )
    if not items and (variant_dir / "shopping.csv").is_file():
        items = _parse_shopping_csv(variant_dir / "shopping.csv")
    return items


def _collect_parametric_dir(root: Path, units_override: str | None) -> dict[str, Any]:
    root_manifest_path = root / "manifest.json"
    root_manifest: dict[str, Any] = _read_json(root_manifest_path) if root_manifest_path.is_file() else {}

    # Discover variant subdirectories containing manifest.json (e.g., before/, after/)
    variant_manifests: dict[str, tuple[Path, dict[str, Any]]] = {}
    for child in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
        if child.is_dir() and child.name not in IGNORED_DIRS and (child / "manifest.json").is_file():
            try:
                variant_manifests[child.name] = (child, _read_json(child / "manifest.json"))
            except (OSError, ValueError):
                continue

    # Pick the primary manifest (prefer after / proposed > root > last variant)
    primary_variant_name = ""
    primary_dir = root
    primary_manifest = root_manifest
    if variant_manifests:
        for preferred in ("after", "proposed", "redesign", "final"):
            match = next((k for k in variant_manifests if k.lower() == preferred), None)
            if match:
                primary_variant_name = match
                primary_dir, primary_manifest = variant_manifests[match]
                break
        if not primary_variant_name:
            primary_variant_name = next(iter(variant_manifests))
            primary_dir, primary_manifest = variant_manifests[primary_variant_name]

    merged_meta: dict[str, Any] = {}
    if isinstance(primary_manifest, dict):
        merged_meta.update(primary_manifest)
    if isinstance(root_manifest, dict):
        for key in ("name", "house_name", "title", "id", "slug", "units", "market", "currency", "summary", "description"):
            if root_manifest.get(key) not in (None, ""):
                merged_meta[key] = root_manifest[key]
    if isinstance(merged_meta.get("project"), dict):
        merged_meta = {**merged_meta["project"], **merged_meta}

    display_units, market_code, market_label, currency, symbol, authority_note = _resolve_market_and_units(
        merged_meta, units_override
    )

    # Collect routes across all variants (after first, then before) or root
    routes: list[dict[str, Any]] = []
    seen_route_keys: set[tuple[str, str, str]] = set()

    def _absorb_routes(manifest_obj: dict[str, Any], folder: Path, opt_name: str) -> None:
        added_from_manifest = 0
        for key in ("routes", "route_checks", "journeys", "clearances", "route_report"):
            if key in manifest_obj and manifest_obj[key]:
                for entry in _collect_routes_from_payload(manifest_obj[key], option=opt_name):
                    rkey = (entry["id"], entry["room"], entry["option"])
                    if rkey not in seen_route_keys:
                        seen_route_keys.add(rkey)
                        routes.append(entry)
                        added_from_manifest += 1
        for routes_file in sorted(folder.glob("*routes*.json")):
            try:
                payload = _read_json(routes_file)
                if isinstance(payload, dict) and "floor" in payload and "obstacles" in payload:
                    if added_from_manifest:
                        continue
                    from room_by_room.house_routes import analyse

                    analysed = analyse(payload, payload.get("review_option", "baseline"))
                    extracted = _collect_routes_from_payload({"option": opt_name, "journeys": analysed}, option=opt_name)
                else:
                    extracted = _collect_routes_from_payload(payload, option=opt_name)
                for entry in extracted:
                    rkey = (entry["id"], entry["room"], entry["option"])
                    if rkey not in seen_route_keys:
                        seen_route_keys.add(rkey)
                        routes.append(entry)
            except (ImportError, OSError, ValueError, KeyError, TypeError):
                continue

    if variant_manifests:
        ordered_variants = sorted(
            variant_manifests.items(),
            key=lambda kv: (0 if kv[0].lower() in {"after", "proposed"} else 1 if kv[0].lower() in {"before", "existing"} else 2, kv[0].lower()),
        )
        for vname, (vdir, vman) in ordered_variants:
            _absorb_routes(vman, vdir, vname)
    if root_manifest:
        _absorb_routes(root_manifest, root, primary_variant_name or "proposed")
        if isinstance(root_manifest.get("variants"), dict):
            for vname, vobj in root_manifest["variants"].items():
                if isinstance(vobj, dict):
                    _absorb_routes(vobj, root, str(vname))

    # Build room_id -> room name lookup from manifest rooms before extracting shopping items
    raw_rooms = _first_present(primary_manifest, "rooms", "spaces") or _first_present(root_manifest, "rooms", "spaces")
    room_names_by_id: dict[str, str] = {}
    if isinstance(raw_rooms, list):
        for r_obj in raw_rooms:
            if isinstance(r_obj, dict):
                rid = str(r_obj.get("id") or r_obj.get("slug") or "")
                rlabel = str(_first_present(r_obj, "name", "label", "title") or rid)
                if rid and rlabel:
                    room_names_by_id[rid] = rlabel
                    room_names_by_id[rid.lower()] = rlabel

    # Collect shopping items (prefer primary variant, then root)
    shopping = _extract_manifest_shopping(primary_manifest, primary_dir, room_names_by_id)
    if not shopping and root_manifest:
        shopping = _extract_manifest_shopping(root_manifest, root, room_names_by_id)
    if not shopping and (root / "shopping.csv").is_file():
        shopping = _parse_shopping_csv(root / "shopping.csv")

    budget = _parse_budget_csv(root / "budget.csv")
    if not budget and (primary_dir / "budget.csv").is_file():
        budget = _parse_budget_csv(primary_dir / "budget.csv")

    totals_obj = merged_meta.get("totals") if isinstance(merged_meta.get("totals"), dict) else {}
    if not budget:
        b_low = _parse_float(_first_present(totals_obj, "budget_low", "low", "estimated_low"))
        b_high = _parse_float(
            _first_present(totals_obj, "budget_high", "high", "estimated_high", "estimated_cost", "total_cost", "total_gbp", "total")
        )
        if b_high is None and not shopping:
            b_high = _parse_float(_first_present(merged_meta, "total_cost", "total_gbp", "estimated_total"))
        if b_low is not None or b_high is not None:
            budget.append(
                {
                    "scope": "Compiled parametric estimate",
                    "room": "Whole project",
                    "trade": "Combined",
                    "phase": "Concept",
                    "low": b_low if b_low is not None else b_high,
                    "high": b_high if b_high is not None else b_low,
                    "basis": "Compiled manifest totals",
                    "date": str(merged_meta.get("generated_at") or ""),
                    "includes": "Parametric layout and scheduled furniture",
                    "exclusions": "Site survey and contractor quote confirmation",
                    "decision": "Confirm after measured survey",
                }
            )

    # Extract rooms from primary manifest (or root manifest)
    rooms: list[dict[str, Any]] = []
    has_before = any(k.lower() in {"before", "existing"} for k in variant_manifests)
    primary_routes = [r for r in routes if not primary_variant_name or r["option"].lower() == primary_variant_name.lower()]
    all_primary_routes_pass = bool(primary_routes) and all(r["passes"] for r in primary_routes)
    any_primary_route_fail = any(not r["passes"] for r in primary_routes)

    room_entries: list[dict[str, Any]] = []
    if isinstance(raw_rooms, list):
        room_entries = [r for r in raw_rooms if isinstance(r, dict)]
    elif isinstance(raw_rooms, dict):
        for rname, rval in raw_rooms.items():
            if isinstance(rval, dict):
                room_entries.append({"name": rname, **rval})

    if not room_entries:
        # Infer a room entry from manifest metadata or shopping rooms
        inferred_names = list(dict.fromkeys(item["room"] for item in shopping if item["room"])) or [
            str(_first_present(merged_meta, "room_name", "room") or "Main Space")
        ]
        for rname in inferred_names:
            room_entries.append({"name": rname})

    total_room_area = 0.0
    has_room_area = False
    for idx, rentry in enumerate(room_entries, start=1):
        rname = str(_first_present(rentry, "name", "label", "title", "id") or f"Room {idx}")
        slug = str(rentry.get("slug") or rentry.get("id") or re.sub(r"[^a-z0-9]+", "-", rname.lower()).strip("-") or f"room-{idx}")
        r_dims = _parse_dims_mm(_first_present(rentry, "dimensions_mm", "size_mm"), rentry)
        r_area = _parse_float(_first_present(rentry, "area_m2", "floor_area_m2"))
        if r_area is None and r_dims and len(r_dims) >= 2:
            r_area = round((r_dims[0] * r_dims[1]) / 1_000_000.0, 2)
        if r_area is not None:
            total_room_area += r_area
            has_room_area = True

        # Build 7-stage status from explicit stages if provided, or compiled status
        explicit_stages = rentry.get("stages") if isinstance(rentry.get("stages"), dict) else {}
        stages_map: dict[str, dict[str, Any]] = {}
        passed_count = 0
        hold_count = 0

        room_routes = [r for r in primary_routes if not r["room"] or r["room"].lower() == rname.lower()]
        room_route_failed = any(not r["passes"] for r in room_routes) if room_routes else any_primary_route_fail

        for gate in GATES:
            if gate in explicit_stages and isinstance(explicit_stages[gate], dict):
                st = explicit_stages[gate]
                status = str(st.get("status") or "pending").lower()
                finding = str(st.get("finding") or "")
                rev = str(st.get("revision") or "PARAM")
                ev = str(st.get("evidence") or "")
            else:
                rev = "PARAM"
                ev = ""
                if gate == "brief":
                    status, finding = "pass", "Parametric room specification compiled."
                elif gate == "existing-cad":
                    if has_before:
                        status, finding = "pass", "Existing baseline compiled for comparison."
                    else:
                        status, finding = "pending", "Record existing measured survey when ready."
                elif gate == "proposed-cad":
                    if room_route_failed:
                        status, finding = "hold", "One or more walking route clearances fall below target."
                    elif all_primary_routes_pass or primary_dir:
                        status, finding = "pass", "Compiled 2D plan and clearance check complete."
                    else:
                        status, finding = "pending", "Awaiting proposed layout check."
                else:
                    status, finding = "pending", "Ready for next design stage."

            if status == "pass":
                passed_count += 1
            elif status == "hold":
                hold_count += 1
            stages_map[gate] = {
                "stage": gate,
                "status": status,
                "revision": rev,
                "evidence": ev,
                "reviewer": "parametric-compiler" if status != "pending" else "",
                "finding": finding,
                "hold_scope": "",
                "purchase_only": False,
            }

        rooms.append(
            {
                "slug": slug,
                "name": rname,
                "area_m2": r_area,
                "dimensions_mm": r_dims,
                "excerpt": str(_first_present(rentry, "description", "summary", "notes") or ""),
                "stages": stages_map,
                "passed_count": passed_count,
                "hold_count": hold_count,
                "total_stages": len(GATES),
                "status_summary": (
                    "Clearance hold in proposed layout"
                    if hold_count
                    else f"{passed_count} of {len(GATES)} stages complete"
                ),
                "layout_checks": [],
            }
        )

    area_m2 = _parse_float(
        _first_present(merged_meta, "area_m2", "total_area_m2", "floor_area_m2")
        or _first_present(totals_obj, "area_m2", "total_area_m2", "floor_area_m2")
    )
    if area_m2 is None and has_room_area:
        area_m2 = round(total_room_area, 2)

    decision_rows = _parse_decisions_md(root / "decisions.md")
    manifest_questions = _first_present(merged_meta, "open_questions", "decisions")
    if isinstance(manifest_questions, list):
        for q in manifest_questions:
            if isinstance(q, str) and q.strip():
                decision_rows.append(
                    {
                        "date": "",
                        "topic": q.strip(),
                        "why": "Compiled study question",
                        "affects": "Proposed layout",
                        "owner_next": "Homeowner decision",
                        "is_open": True,
                    }
                )
            elif isinstance(q, dict):
                topic = str(_first_present(q, "question", "topic", "decision", "title") or "")
                if topic:
                    decision_rows.append(
                        {
                            "date": str(q.get("date") or ""),
                            "topic": topic,
                            "why": str(_first_present(q, "why", "reason") or ""),
                            "affects": str(_first_present(q, "affects", "room") or ""),
                            "owner_next": str(_first_present(q, "owner_next", "next_action", "owner") or "Homeowner"),
                            "is_open": bool(q.get("is_open", True)),
                        }
                    )

    next_choice_text = str(
        _first_present(merged_meta, "next_action", "next_choice", "homeowner_question")
        or (
            "Compare the Before and After floor plans, check the route clearances, and confirm whether to advance to FreeCAD and Blender."
            if has_before
            else "Review the compiled floor plan, 3D viewer and route clearances, then record your preferences below."
        )
    )
    open_decisions = sum(1 for row in decision_rows if row["is_open"])

    visuals = _discover_visuals(
        root,
        variant_order=[primary_variant_name] if primary_variant_name else None,
    )
    ergonomics = _discover_ergonomics(
        root,
        primary_dir=primary_dir,
        primary_manifest=primary_manifest if isinstance(primary_manifest, dict) else None,
        root_manifest=root_manifest if isinstance(root_manifest, dict) else None,
    )

    kpis = _build_kpis(
        rooms=rooms,
        routes=routes,
        shopping=shopping,
        budget=budget,
        revisions_list=[],
        decisions_open_count=open_decisions,
        area_m2=area_m2,
        primary_route_option=primary_variant_name or None,
        ergonomics=ergonomics,
    )

    project_name = str(
        _first_present(merged_meta, "name", "house_name", "title") or _title_from_slug(root.name)
    )
    project_id = str(
        _first_present(merged_meta, "id", "slug", "house_id")
        or re.sub(r"[^a-z0-9]+", "-", project_name.lower()).strip("-")
        or "parametric-study"
    )

    snapshot: dict[str, Any] = {
        "version": 2,
        "kind": "parametric",
        "source_dir": str(root),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": {
            "name": project_name,
            "id": project_id,
            "units": display_units,
            "market": market_code,
            "market_label": market_label,
            "currency": currency,
            "currency_symbol": symbol,
            "authority_note": authority_note,
            "area_m2": area_m2,
            "summary": str(_first_present(merged_meta, "summary", "description", "subtitle") or ""),
        },
        "kpis": kpis,
        "gates": list(GATES),
        "rooms": rooms,
        "routes": routes,
        "ergonomics": ergonomics,
        "shopping": shopping,
        "budget": budget,
        "visuals": visuals,
        "revisions": [],
        "open_drafts": [],
        "checklist": _parse_checklist_md(root / "CHECKLIST.md"),
        "decisions": {
            "next_choice": next_choice_text,
            "active_revision": None,
            "can_record_revision_answer": False,
            "rows": decision_rows,
            "open_count": open_decisions,
        },
    }
    snapshot["snapshot_hash"] = _compute_snapshot_hash(snapshot)
    return snapshot


def collect_house_snapshot(target_dir: Path, *, units: str | None = None) -> dict[str, Any]:
    """Collect a structured Studio snapshot from a house project or compiled demo directory."""
    root = Path(target_dir).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Target directory does not exist: {root}")

    if (root / "project.json").is_file():
        return _collect_house_project(root, units)

    has_root_manifest = (root / "manifest.json").is_file()
    has_child_manifest = any(
        child.is_dir() and child.name not in IGNORED_DIRS and (child / "manifest.json").is_file()
        for child in root.iterdir()
    )
    if has_root_manifest or has_child_manifest:
        return _collect_parametric_dir(root, units)

    raise ValueError(
        f"Directory {root} is neither a Room by Room house project (missing project.json) "
        "nor a compiled parametric output (missing manifest.json)."
    )
