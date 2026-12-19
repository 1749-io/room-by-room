"""Transparent multi-market renovation budget and planning allowance estimator.

Zero external dependencies beyond the Python 3.11+ standard library.
Provides dated (2026-12) planning-stage renovation allowances across UK (GBP),
US (USD), EU (EUR), CA (CAD) and AU (AUD) markets and three specification tiers
(`economy`, `mid_range`, `bespoke`), covering eight core domestic work packages,
professional and statutory fees, explicit contingency, market tax/VAT, clear
exclusions, and an architectural horizontal ranged/stacked budget SVG chart.

All figures are planning-stage allowances only, never builder quotes.
"""

from __future__ import annotations

import math
from typing import Any
from xml.sax.saxutils import escape

from room_by_room import units as units_mod

# Room by Room brand palette
PAPER = "#f6f3eb"
PAPER_CARD = "#fbf9f4"
FOREST = "#163c32"
INK = "#1f332c"
MUTED_INK = "#4c5f58"
PASS_GREEN = "#205d48"
AMBER = "#c88a3b"
RUST = "#a6462b"
SAGE = "#8fa396"

PRICING_DATE = "2026-12"

PRICING_CAVEAT = (
    "Planning-stage renovation cost allowance only (benchmark date 2026-12), "
    "never a builder quote or fixed-price tender. Local labour rates, site "
    "access, hidden fabric defects and finish selections can materially alter "
    "tender prices; obtain itemised written quotes from qualified contractors "
    "before committing."
)

STANDARD_EXCLUSIONS: tuple[str, ...] = (
    "Asbestos survey, encapsulation or licensed asbestos removal",
    "Underpinning, subsidence remediation or unforeseen foundation works",
    "Major roof structure failure, rotten rafters or full roof replacement",
    "Party Wall Act awards, adjoining-owner surveyor fees or boundary legal costs",
    "Temporary accommodation, storage or household decant costs during works",
    "Incoming utility mains upgrades (water main, three-phase power or gas meter relocation)",
    "Planning appeals, listed-building heritage reports or specialist ecology surveys",
)

MARKET_PRICING: dict[str, dict[str, Any]] = {
    "UK": {
        "currency": "GBP",
        "cost_index": 1.00,
        "default_tax_pct": 20.0,
        "tax_name": "VAT",
        "tax_basis": "all",
        "default_materials_share": 1.0,
        "notes": "UK regional baseline (South East / national blended domestic renovation index, 20% standard VAT).",
    },
    "US": {
        "currency": "USD",
        "cost_index": 1.45,
        "default_tax_pct": 8.0,
        "tax_name": "Sales tax (materials)",
        "tax_basis": "materials",
        "default_materials_share": 0.45,
        "notes": "US metro blended renovation allowance (default 8% sales tax applied to estimated materials and furnishings share).",
    },
    "EU": {
        "currency": "EUR",
        "cost_index": 1.18,
        "default_tax_pct": 20.0,
        "tax_name": "VAT",
        "tax_basis": "all",
        "default_materials_share": 1.0,
        "notes": "Eurozone urban residential allowance (default 20% standard VAT; adjust for local reduced renovation VAT rates).",
    },
    "CA": {
        "currency": "CAD",
        "cost_index": 1.85,
        "default_tax_pct": 13.0,
        "tax_name": "HST / GST+PST",
        "tax_basis": "all",
        "default_materials_share": 1.0,
        "notes": "Canadian metropolitan domestic renovation allowance (default 13% HST; adjust by province).",
    },
    "AU": {
        "currency": "AUD",
        "cost_index": 2.05,
        "default_tax_pct": 10.0,
        "tax_name": "GST",
        "tax_basis": "all",
        "default_materials_share": 1.0,
        "notes": "Australian capital-city domestic renovation allowance (10% GST).",
    },
}

TIER_PROFILES: dict[str, dict[str, Any]] = {
    "economy": {
        "label": "Economy",
        "multiplier": 0.72,
        "description": "Trade-counter cabinetry, standard ceramics, practical off-the-shelf fittings.",
    },
    "mid_range": {
        "label": "Mid-range",
        "multiplier": 1.00,
        "description": "Architect-specified cabinetry, branded appliances, durable stone/timber finishes.",
    },
    "bespoke": {
        "label": "Bespoke",
        "multiplier": 1.55,
        "description": "Custom joinery, natural stone, premium architectural lighting and ironmongery.",
    },
}

FLOORING_RATES_GBP: dict[str, tuple[str, float, float]] = {
    # material_key: (display_label, base_prep_gbp, per_m2_gbp)
    "engineered_oak": ("Engineered oak", 450.0, 145.0),
    "porcelain_tile": ("Porcelain tile", 500.0, 135.0),
    "lvt": ("Luxury vinyl tile (LVT)", 400.0, 92.0),
    "carpet": ("Wool-blend carpet", 250.0, 65.0),
}

SUPPORTED_PACKAGES: set[str] = {
    "kitchen_refit",
    "bathroom_refit",
    "structural_opening",
    "conservatory_upgrade",
    "rewire_and_lighting",
    "plaster_and_decorate",
    "flooring",
    "furnishing_allowance",
}


def _finite_non_neg(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    val = float(value)
    if val < 0.0:
        raise ValueError(f"{label} must be non-negative (got {val})")
    return val


def _finite_pos(value: Any, label: str) -> float:
    val = _finite_non_neg(value, label)
    if val <= 0.0:
        raise ValueError(f"{label} must be positive (got {val})")
    return val


def _money_band(low: float, mid: float, high: float, currency: str) -> dict[str, Any]:
    lo = round(float(low), 2)
    md = round(float(mid), 2)
    hi = round(float(high), 2)
    return {
        "low": lo,
        "mid": md,
        "high": hi,
        "formatted_low": units_mod.format_currency(lo, currency),
        "formatted_mid": units_mod.format_currency(md, currency),
        "formatted_high": units_mod.format_currency(hi, currency),
        "formatted_range": (
            f"{units_mod.format_currency(lo, currency)} - "
            f"{units_mod.format_currency(hi, currency)}"
        ),
    }


def _add_bands(bands: list[dict[str, Any]], currency: str) -> dict[str, Any]:
    lo = sum(float(b["low"]) for b in bands)
    md = sum(float(b["mid"]) for b in bands)
    hi = sum(float(b["high"]) for b in bands)
    return _money_band(lo, md, hi, currency)


def _scale_band(band: dict[str, Any], factor: float, currency: str) -> dict[str, Any]:
    return _money_band(
        float(band["low"]) * factor,
        float(band["mid"]) * factor,
        float(band["high"]) * factor,
        currency,
    )


def _infer_packages_from_rooms_or_spec(scope: dict[str, Any]) -> list[dict[str, Any]]:
    """Derive sensible planning packages when `rooms` or `house_spec` is provided without explicit `packages`."""
    raw_spec = scope.get("house_spec")
    rooms_raw: list[dict[str, Any]] = []
    if isinstance(raw_spec, dict) and isinstance(raw_spec.get("rooms"), list):
        from room_by_room.parametric.schema import parse_house_spec

        compiled = parse_house_spec(raw_spec)
        for rm in compiled.rooms:
            rooms_raw.append(
                {
                    "id": rm.id,
                    "name": rm.name,
                    "category": rm.category,
                    "area_m2": rm.area_m2,
                    "floor_finish": rm.floor_finish,
                }
            )
    elif isinstance(scope.get("rooms"), list):
        rooms_raw = [r for r in scope["rooms"] if isinstance(r, dict)]

    if not rooms_raw:
        return []

    packages: list[dict[str, Any]] = []
    total_area = 0.0
    flooring_by_mat: dict[str, float] = {}

    for rm in rooms_raw:
        cat = str(rm.get("category") or "generic").strip().lower()
        area = _finite_pos(rm.get("area_m2", 14.0), f"room {rm.get('name', cat)} area_m2")
        total_area += area
        finish = str(rm.get("floor_finish") or "oak").strip().lower()
        mat = "porcelain_tile" if finish in {"tile", "terracotta", "stone", "porcelain_tile"} else (
            "carpet" if finish == "carpet" else ("lvt" if finish == "lvt" else "engineered_oak")
        )
        flooring_by_mat[mat] = flooring_by_mat.get(mat, 0.0) + area

        if cat in {"kitchen", "kitchen_dining"}:
            has_island = False
            if isinstance(raw_spec, dict):
                has_island = any(
                    str(f.get("asset", "")).lower() == "kitchen_island"
                    for f in (raw_spec.get("furniture") or [])
                    if isinstance(f, dict)
                )
            packages.append(
                {
                    "type": "kitchen_refit",
                    "area_m2": round(area, 2),
                    "include_island": has_island,
                    "include_appliances": True,
                }
            )
        elif cat in {"bathroom", "wetroom", "ensuite", "wc"}:
            is_acc = "accessible" in str(rm.get("name", "")).lower() or "wetroom" in str(rm.get("name", "")).lower()
            packages.append(
                {
                    "type": "bathroom_refit",
                    "area_m2": round(area, 2),
                    "accessible_wetroom": is_acc,
                }
            )
        elif cat == "conservatory":
            packages.append(
                {
                    "type": "conservatory_upgrade",
                    "area_m2": round(area, 2),
                    "insulated_roof": True,
                    "low_g_glazing": True,
                    "external_screens": True,
                    "heating_cooling": False,
                }
            )

    if total_area > 0.0:
        packages.append({"type": "rewire_and_lighting", "area_m2": round(total_area, 2)})
        packages.append({"type": "plaster_and_decorate", "area_m2": round(total_area, 2)})
        for mat, m_area in sorted(flooring_by_mat.items()):
            packages.append({"type": "flooring", "area_m2": round(m_area, 2), "material": mat})

    if isinstance(raw_spec, dict) and raw_spec.get("furniture"):
        packages.append({"type": "furnishing_allowance", "house_spec": raw_spec})

    return packages


def _normalise_packages(scope: dict[str, Any]) -> list[dict[str, Any]]:
    raw = scope.get("packages")
    if raw is None:
        inferred = _infer_packages_from_rooms_or_spec(scope)
        if not inferred:
            raise ValueError(
                "scope must include a non-empty 'packages' list/dict, 'rooms', or 'house_spec'"
            )
        return inferred

    items: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        for pkg_type, cfg in raw.items():
            if cfg is None or cfg is False:
                continue
            entry = dict(cfg) if isinstance(cfg, dict) else {}
            entry["type"] = str(pkg_type).strip().lower()
            items.append(entry)
    elif isinstance(raw, list):
        for idx, entry in enumerate(raw):
            if not isinstance(entry, dict):
                raise ValueError(f"packages[{idx}] must be an object")
            pkg_type = str(
                entry.get("type") or entry.get("package") or entry.get("kind") or ""
            ).strip().lower()
            if not pkg_type:
                raise ValueError(f"packages[{idx}] is missing a 'type' field")
            copied = dict(entry)
            copied["type"] = pkg_type
            items.append(copied)
    else:
        raise ValueError("'packages' must be a list of package dicts or a dict keyed by package type")

    if not items:
        raise ValueError("'packages' must contain at least one work package")
    return items


def _price_single_package(
    pkg: dict[str, Any],
    *,
    market_code: str,
    currency: str,
    cost_index: float,
    tier_mult: float,
    default_house_spec: dict[str, Any] | None,
) -> dict[str, Any]:
    ptype = pkg["type"]
    if ptype not in SUPPORTED_PACKAGES:
        raise ValueError(
            f"Unsupported work package {ptype!r}. Supported: {', '.join(sorted(SUPPORTED_PACKAGES))}"
        )

    scale = cost_index * tier_mult
    spread_low = 0.85
    spread_high = 1.20
    is_furnishing = False
    needs_structural_eng = False
    label = str(pkg.get("label") or "")

    if ptype == "kitchen_refit":
        area = _finite_pos(pkg.get("area_m2", 14.0), "kitchen_refit.area_m2")
        include_island = bool(pkg.get("include_island", False))
        include_appliances = bool(pkg.get("include_appliances", True))
        mid_gbp = 11500.0 + 650.0 * area
        if include_island:
            mid_gbp += 4200.0
        if include_appliances:
            mid_gbp += 4500.0
        mid = mid_gbp * scale
        parts = [f"{area:.1f} m2"]
        if include_island:
            parts.append("island")
        if include_appliances:
            parts.append("appliances")
        summary = ", ".join(parts)
        label = label or "Kitchen refit"
        assumptions = (
            "Strip-out, first-fix plumbing and electrics, fitted cabinetry, worktops"
            + (", island joinery" if include_island else "")
            + (", integrated appliance pack" if include_appliances else " (appliances excluded)")
            + "."
        )

    elif ptype == "bathroom_refit":
        area = _finite_pos(pkg.get("area_m2", 6.0), "bathroom_refit.area_m2")
        accessible = bool(pkg.get("accessible_wetroom", False))
        mid_gbp = 6500.0 + 750.0 * area
        if accessible:
            mid_gbp += 3800.0
        mid = mid_gbp * scale
        summary = f"{area:.1f} m2" + (", accessible wetroom" if accessible else ", standard bathroom")
        label = label or ("Accessible wetroom refit" if accessible else "Bathroom refit")
        assumptions = (
            "Strip-out, plumbing alteration, waterproofing/tanking, tiling, sanitaryware and brassware"
            + ("; includes level-access former, slip-resistant tiling and grab-rail patressing" if accessible else "")
            + "."
        )

    elif ptype == "structural_opening":
        span_m = _finite_pos(pkg.get("span_m", 2.4), "structural_opening.span_m")
        load_bearing = bool(pkg.get("load_bearing", True))
        if load_bearing:
            needs_structural_eng = True
            heavy_span_extra = 220.0 * (max(0.0, span_m - 2.5) ** 2)
            mid_gbp = 2800.0 + 1350.0 * span_m + heavy_span_extra
            spread_low = 0.80
            spread_high = 1.30
        else:
            mid_gbp = 950.0 + 350.0 * span_m
        mid = mid_gbp * scale
        summary = f"{span_m:.2f} m span, {'load-bearing' if load_bearing else 'non-load-bearing'}"
        label = label or "Structural wall opening"
        assumptions = (
            "Temporary propping, breakout, steel beam and padstones, fire boarding and making good."
            if load_bearing
            else "Non-load-bearing partition removal, trim framing and local plaster making good."
        )

    elif ptype == "conservatory_upgrade":
        area = _finite_pos(pkg.get("area_m2", 14.0), "conservatory_upgrade.area_m2")
        insulated_roof = bool(pkg.get("insulated_roof", True))
        low_g_glazing = bool(pkg.get("low_g_glazing", True))
        external_screens = bool(pkg.get("external_screens", False))
        heating_cooling = bool(pkg.get("heating_cooling", False))
        mid_gbp = 1200.0
        opts: list[str] = []
        if insulated_roof:
            needs_structural_eng = True
            mid_gbp += 2400.0 + 520.0 * area
            opts.append("insulated roof")
        if low_g_glazing:
            mid_gbp += 1500.0 + 340.0 * area
            opts.append("low-g glazing")
        if external_screens:
            mid_gbp += 1400.0 + 160.0 * area
            opts.append("external screens")
        if heating_cooling:
            mid_gbp += 2800.0 + 65.0 * area
            opts.append("heating/cooling")
        mid = mid_gbp * scale
        summary = f"{area:.1f} m2" + (f" ({', '.join(opts)})" if opts else " (base seal & make good)")
        label = label or "Conservatory thermal upgrade"
        assumptions = "Envelope thermal upgrade allowance aligned with Room by Room seasonal comfort screening."

    elif ptype == "rewire_and_lighting":
        area = _finite_pos(pkg.get("area_m2", 40.0), "rewire_and_lighting.area_m2")
        mid_gbp = 1200.0 + 95.0 * area
        mid = mid_gbp * scale
        summary = f"{area:.1f} m2"
        label = label or "Rewire and architectural lighting"
        assumptions = "First/second fix circuits, sockets, architectural luminaire fittings, testing and certification."

    elif ptype == "plaster_and_decorate":
        area = _finite_pos(pkg.get("area_m2", 40.0), "plaster_and_decorate.area_m2")
        mid_gbp = 650.0 + 62.0 * area
        mid = mid_gbp * scale
        summary = f"{area:.1f} m2"
        label = label or "Plastering and decoration"
        assumptions = "Skim plastering to walls/ceilings, mist coat, woodwork prep and two finish coats."

    elif ptype == "flooring":
        area = _finite_pos(pkg.get("area_m2", 25.0), "flooring.area_m2")
        mat = str(pkg.get("material") or "engineered_oak").strip().lower()
        if mat not in FLOORING_RATES_GBP:
            raise ValueError(
                f"Unsupported flooring material {mat!r}. Choose from: {', '.join(sorted(FLOORING_RATES_GBP))}"
            )
        mat_label, base_gbp, rate_gbp = FLOORING_RATES_GBP[mat]
        mid_gbp = base_gbp + rate_gbp * area
        mid = mid_gbp * scale
        summary = f"{area:.1f} m2, {mat_label}"
        label = label or f"Flooring ({mat_label})"
        assumptions = f"Subfloor preparation, underlay/adhesive, supply and installation of {mat_label.lower()}."

    else:  # furnishing_allowance
        is_furnishing = True
        label = label or "Furnishing allowance"
        spec_source = pkg.get("house_spec") if isinstance(pkg.get("house_spec"), dict) else default_house_spec
        furn_list = pkg.get("furniture") if isinstance(pkg.get("furniture"), list) else None

        if "low" in pkg and "mid" in pkg and "high" in pkg:
            lo_val = _finite_non_neg(pkg["low"], "furnishing_allowance.low")
            md_val = _finite_non_neg(pkg["mid"], "furnishing_allowance.mid")
            hi_val = _finite_non_neg(pkg["high"], "furnishing_allowance.high")
            band = _money_band(lo_val, md_val, hi_val, currency)
            return {
                "type": ptype,
                "label": label,
                "category": "furnishing",
                "summary": "Explicit range override",
                "assumptions": "User-supplied furnishing allowance range.",
                "needs_structural_engineer": False,
                **band,
            }
        if "amount" in pkg and pkg["amount"] is not None:
            mid = _finite_non_neg(pkg["amount"], "furnishing_allowance.amount")
            spread_low = 0.90
            spread_high = 1.15
            summary = "Explicit allowance override"
            assumptions = "User-supplied furnishing budget allowance (+/- delivery and finish variance)."
        elif furn_list is not None:
            raw_sum = sum(_finite_non_neg(f.get("price", 0.0), "furniture.price") for f in furn_list if isinstance(f, dict))
            mid = raw_sum
            spread_low = 0.90
            spread_high = 1.15
            summary = f"{len(furn_list)} scheduled furniture item(s)"
            assumptions = "Summed directly from supplied furniture schedule prices."
        elif spec_source is not None:
            from room_by_room.parametric.schema import parse_house_spec

            compiled = parse_house_spec(spec_source)
            src_cost = compiled.total_cost
            # Convert between currencies using relative market indices if house_spec differs
            src_mkt = MARKET_PRICING.get(compiled.market, MARKET_PRICING["UK"])
            if compiled.currency != currency:
                src_cost = src_cost * (cost_index / float(src_mkt["cost_index"]))
            mid = src_cost
            spread_low = 0.90
            spread_high = 1.15
            summary = f"{len(compiled.furniture)} item(s) from {compiled.house_name}"
            assumptions = f"Summed from parametric house_spec furniture schedule ({compiled.house_name}, {compiled.revision})."
        else:
            area = _finite_pos(pkg.get("area_m2", 30.0), "furnishing_allowance.area_m2")
            mid = (180.0 * area) * scale
            summary = f"{area:.1f} m2 guideline allowance"
            assumptions = "Area-based loose furniture, rugs and lighting planning allowance."

    band = _money_band(mid * spread_low, mid, mid * spread_high, currency)
    return {
        "type": ptype,
        "label": label,
        "category": "furnishing" if is_furnishing else "construction",
        "summary": summary,
        "assumptions": assumptions,
        "needs_structural_engineer": needs_structural_eng,
        **band,
    }


def _compute_professional_fees(
    scope: dict[str, Any],
    construction_band: dict[str, Any],
    *,
    needs_structural_eng: bool,
    cost_index: float,
    currency: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    include_fees = bool(scope.get("include_professional_fees", True))
    has_construction = float(construction_band["mid"]) > 0.0
    if not include_fees or not has_construction:
        return ([], _money_band(0.0, 0.0, 0.0, currency))

    inc_se = bool(scope.get("include_structural_engineer", needs_structural_eng))
    inc_arch = bool(scope.get("include_architect", True))
    inc_bc = bool(scope.get("include_building_control", True))

    fee_items: list[dict[str, Any]] = []

    if inc_se:
        se_mid = 1450.0 * cost_index
        se_band = _money_band(se_mid * 0.78, se_mid, se_mid * 1.30, currency)
        fee_items.append(
            {
                "id": "structural_engineer",
                "label": "Structural engineer",
                "basis": "Calculations, padstone/beam sizing and Building Control pack",
                **se_band,
            }
        )

    if inc_arch:
        # 8% low, 10% mid, 12% high of construction works with sensible minimum fee floor
        min_floor = 1200.0 * cost_index
        arch_lo = max(min_floor * 0.80, float(construction_band["low"]) * 0.08)
        arch_md = max(min_floor, float(construction_band["mid"]) * 0.10)
        arch_hi = max(min_floor * 1.25, float(construction_band["high"]) * 0.12)
        arch_band = _money_band(arch_lo, arch_md, arch_hi, currency)
        fee_items.append(
            {
                "id": "architect_technician",
                "label": "Architect / architectural technician",
                "basis": "Measured drawings, technical design and tender package (~8-12% of works)",
                **arch_band,
            }
        )

    if inc_bc:
        bc_base = 650.0 * cost_index
        bc_lo = bc_base * 0.85 + float(construction_band["low"]) * 0.010
        bc_md = bc_base + float(construction_band["mid"]) * 0.012
        bc_hi = bc_base * 1.25 + float(construction_band["high"]) * 0.015
        bc_band = _money_band(bc_lo, bc_md, bc_hi, currency)
        fee_items.append(
            {
                "id": "building_control_permits",
                "label": "Building Control / statutory permits",
                "basis": "Statutory plan check, site inspection and completion certificate fees",
                **bc_band,
            }
        )

    total_band = _add_bands(fee_items, currency) if fee_items else _money_band(0.0, 0.0, 0.0, currency)
    return (fee_items, total_band)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def estimate_renovation_budget(scope: dict[str, Any]) -> dict[str, Any]:
    """Compute a transparent multi-market renovation planning budget allowance.

    Parameters
    ----------
    scope:
        Dictionary containing:
        - `market`: `"UK"` | `"US"` | `"EU"` | `"CA"` | `"AU"` (default `"UK"`)
        - `tier`: `"economy"` | `"mid_range"` | `"bespoke"` (default `"mid_range"`)
        - `packages`: list of package dicts or dict keyed by package type
          (or supply `rooms` / `house_spec` to infer default packages)
        - `project_name` / `house_name`: optional title
        - `include_professional_fees`: bool (default `True`)
        - `contingency_pct`: float percentage (default `15.0`)
        - `tax_pct`: optional float override for market VAT/sales tax
        - `materials_tax_share`: optional float in `[0, 1]` for US sales tax basis (default `0.45`)
    """
    if not isinstance(scope, dict):
        raise ValueError("scope must be a dictionary")

    market_code = str(scope.get("market") or "UK").strip().upper()
    if market_code not in MARKET_PRICING:
        raise ValueError(
            f"Unsupported market {market_code!r}. Choose from: {', '.join(sorted(MARKET_PRICING))}"
        )
    mkt_cfg = MARKET_PRICING[market_code]
    mkt_profile = units_mod.market_profile(market_code)
    currency = str(scope.get("currency") or mkt_cfg["currency"]).strip().upper()
    cost_index = float(mkt_cfg["cost_index"])

    tier_key = str(scope.get("tier") or "mid_range").strip().lower()
    if tier_key not in TIER_PROFILES:
        raise ValueError(
            f"Unsupported tier {tier_key!r}. Choose from: {', '.join(sorted(TIER_PROFILES))}"
        )
    tier_cfg = TIER_PROFILES[tier_key]
    tier_mult = float(tier_cfg["multiplier"])

    contingency_pct = _finite_non_neg(scope.get("contingency_pct", 15.0), "contingency_pct")
    if contingency_pct > 100.0:
        raise ValueError("contingency_pct cannot exceed 100%")

    tax_pct = _finite_non_neg(
        scope.get("tax_pct", mkt_cfg["default_tax_pct"]), "tax_pct"
    )
    if tax_pct > 100.0:
        raise ValueError("tax_pct cannot exceed 100%")

    tax_basis = str(scope.get("tax_basis") or mkt_cfg["tax_basis"]).strip().lower()
    if tax_basis not in {"all", "materials"}:
        raise ValueError("tax_basis must be 'all' or 'materials'")

    materials_share = _finite_non_neg(
        scope.get("materials_tax_share", mkt_cfg["default_materials_share"]),
        "materials_tax_share",
    )
    if materials_share > 1.0:
        raise ValueError("materials_tax_share must be between 0.0 and 1.0")

    raw_packages = _normalise_packages(scope)
    default_spec = scope.get("house_spec") if isinstance(scope.get("house_spec"), dict) else None
    priced_packages = [
        _price_single_package(
            pkg,
            market_code=market_code,
            currency=currency,
            cost_index=cost_index,
            tier_mult=tier_mult,
            default_house_spec=default_spec,
        )
        for pkg in raw_packages
    ]

    construction_pkgs = [p for p in priced_packages if p["category"] == "construction"]
    furnishing_pkgs = [p for p in priced_packages if p["category"] == "furnishing"]
    needs_se = any(bool(p.get("needs_structural_engineer")) for p in priced_packages)

    construction_subtotal = _add_bands(construction_pkgs, currency)
    furnishing_subtotal = _add_bands(furnishing_pkgs, currency)
    works_subtotal = _add_bands(priced_packages, currency)

    fee_items, fees_total = _compute_professional_fees(
        scope,
        construction_subtotal,
        needs_structural_eng=needs_se,
        cost_index=cost_index,
        currency=currency,
    )

    pre_contingency = _add_bands([works_subtotal, fees_total], currency)
    contingency_band = _scale_band(pre_contingency, contingency_pct / 100.0, currency)
    net_total = _add_bands([pre_contingency, contingency_band], currency)

    if tax_basis == "materials":
        taxable_base = _money_band(
            construction_subtotal["low"] * materials_share + furnishing_subtotal["low"],
            construction_subtotal["mid"] * materials_share + furnishing_subtotal["mid"],
            construction_subtotal["high"] * materials_share + furnishing_subtotal["high"],
            currency,
        )
        tax_label = f"{mkt_cfg['tax_name']} ({tax_pct:g}% on {int(round(materials_share * 100))}% materials + furnishings)"
    else:
        taxable_base = dict(net_total)
        tax_label = f"{mkt_cfg['tax_name']} ({tax_pct:g}%)"

    tax_band = _scale_band(taxable_base, tax_pct / 100.0, currency)
    grand_total = _add_bands([net_total, tax_band], currency)

    project_name = str(
        scope.get("project_name")
        or scope.get("house_name")
        or (default_spec.get("house_name") if isinstance(default_spec, dict) else None)
        or "Renovation Project"
    ).strip()

    return {
        "project_name": project_name,
        "pricing_date": PRICING_DATE,
        "basis": "Planning allowances only (never builder quotes)",
        "market": market_code,
        "market_label": mkt_profile.label,
        "currency": currency,
        "currency_symbol": mkt_profile.currency_symbol,
        "tier": tier_key,
        "tier_label": tier_cfg["label"],
        "tier_description": tier_cfg["description"],
        "cost_index": cost_index,
        "market_notes": mkt_cfg["notes"],
        "authority_note": mkt_profile.authority_note,
        "packages": priced_packages,
        "construction_subtotal": construction_subtotal,
        "furnishing_subtotal": furnishing_subtotal,
        "works_subtotal": works_subtotal,
        "professional_fees": {
            "included": bool(fee_items),
            "items": fee_items,
            **fees_total,
        },
        "pre_contingency_subtotal": pre_contingency,
        "contingency_pct": contingency_pct,
        "contingency": contingency_band,
        "net_total": net_total,
        "tax": {
            "label": tax_label,
            "tax_name": mkt_cfg["tax_name"],
            "tax_pct": tax_pct,
            "tax_basis": tax_basis,
            "materials_tax_share": materials_share,
            "taxable_base": taxable_base,
            **tax_band,
        },
        "grand_total": grand_total,
        "exclusions": list(STANDARD_EXCLUSIONS),
        "caveat": PRICING_CAVEAT,
    }


def _truncate(text: str, max_len: int) -> str:
    cleaned = " ".join(str(text).split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def _wrap_text(text: str, max_chars: int) -> list[str]:
    words = str(text).split()
    if not words:
        return [""]
    out: list[str] = []
    cur = words[0]
    for word in words[1:]:
        if len(cur) + 1 + len(word) <= max_chars:
            cur = f"{cur} {word}"
        else:
            out.append(cur)
            cur = word
    out.append(cur)
    return out


def render_budget_svg(report: dict[str, Any]) -> str:
    """Render an architectural horizontal stacked/ranged renovation budget SVG chart."""
    if not isinstance(report, dict) or "grand_total" not in report or "packages" not in report:
        raise ValueError("report must be a dictionary returned by estimate_renovation_budget()")

    project_name = str(report.get("project_name") or "Renovation Project")
    market = str(report.get("market") or "UK")
    currency = str(report.get("currency") or "GBP")
    tier_label = str(report.get("tier_label") or report.get("tier") or "Mid-range")
    pricing_date = str(report.get("pricing_date") or PRICING_DATE)
    packages = list(report.get("packages") or [])
    prof = report.get("professional_fees") or {}
    cont = report.get("contingency") or {}
    cont_pct = float(report.get("contingency_pct", 15.0))
    tax = report.get("tax") or {}
    grand = report.get("grand_total") or {}
    construction = report.get("construction_subtotal") or {}
    furnishing = report.get("furnishing_subtotal") or {}
    exclusions = list(report.get("exclusions") or STANDARD_EXCLUSIONS)
    caveat = str(report.get("caveat") or PRICING_CAVEAT)

    # Assemble chart rows: each package + professional fees + contingency + tax
    rows: list[dict[str, Any]] = []
    for p in packages:
        rows.append(
            {
                "label": str(p.get("label") or p.get("type")),
                "sublabel": str(p.get("summary") or ""),
                "low": float(p.get("low", 0.0)),
                "mid": float(p.get("mid", 0.0)),
                "high": float(p.get("high", 0.0)),
                "formatted_mid": str(p.get("formatted_mid") or units_mod.format_currency(float(p.get("mid", 0.0)), currency)),
                "formatted_range": str(p.get("formatted_range") or ""),
                "colour": PASS_GREEN if p.get("category") == "furnishing" else FOREST,
                "kind": "package",
            }
        )
    if float(prof.get("mid", 0.0)) > 0.0:
        fee_names = ", ".join(item["label"] for item in (prof.get("items") or []))
        rows.append(
            {
                "label": "Professional & statutory fees",
                "sublabel": fee_names or "Engineer, architect & Building Control",
                "low": float(prof.get("low", 0.0)),
                "mid": float(prof.get("mid", 0.0)),
                "high": float(prof.get("high", 0.0)),
                "formatted_mid": str(prof.get("formatted_mid") or ""),
                "formatted_range": str(prof.get("formatted_range") or ""),
                "colour": SAGE,
                "kind": "fees",
            }
        )
    if float(cont.get("mid", 0.0)) > 0.0:
        rows.append(
            {
                "label": f"Contingency reserve ({cont_pct:g}%)",
                "sublabel": "Unforeseen fabric and site-variation allowance",
                "low": float(cont.get("low", 0.0)),
                "mid": float(cont.get("mid", 0.0)),
                "high": float(cont.get("high", 0.0)),
                "formatted_mid": str(cont.get("formatted_mid") or ""),
                "formatted_range": str(cont.get("formatted_range") or ""),
                "colour": AMBER,
                "kind": "contingency",
            }
        )
    if float(tax.get("mid", 0.0)) > 0.0:
        rows.append(
            {
                "label": str(tax.get("label") or "Tax / VAT"),
                "sublabel": "Estimated statutory tax on eligible allowance",
                "low": float(tax.get("low", 0.0)),
                "mid": float(tax.get("mid", 0.0)),
                "high": float(tax.get("high", 0.0)),
                "formatted_mid": str(tax.get("formatted_mid") or ""),
                "formatted_range": str(tax.get("formatted_range") or ""),
                "colour": RUST,
                "kind": "tax",
            }
        )

    max_row_high = max((r["high"] for r in rows), default=1.0)
    axis_max = max(1000.0, max_row_high * 1.10)

    # Layout geometry
    width = 1280.0
    header_h = 114.0
    kpi_y = header_h + 18.0
    kpi_h = 76.0
    stack_y = kpi_y + kpi_h + 16.0
    stack_h = 84.0
    chart_y = stack_y + stack_h + 16.0
    row_h = 46.0
    chart_header_h = 42.0
    chart_h = chart_header_h + len(rows) * row_h + 36.0
    footer_y = chart_y + chart_h + 16.0
    footer_h = 132.0
    height = footer_y + footer_h + 26.0

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" '
        f'aria-label="Room by Room renovation budget allowance chart for {escape(project_name)}">',
        "  <title>" + escape(f"Room by Room Renovation Budget Allowance: {project_name}") + "</title>",
        f'  <rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="{PAPER}"/>',
    ]

    # === HEADER BANNER ===
    lines.append('  <g class="header-banner">')
    lines.append(f'    <rect x="0" y="0" width="{width:.0f}" height="{header_h:.0f}" fill="{FOREST}"/>')
    lines.append(
        f'    <text x="40" y="34" font-size="11" font-weight="700" letter-spacing="1.6" '
        f'fill="{AMBER}" font-family="system-ui, -apple-system, sans-serif">'
        f'ROOM BY ROOM | PLANNING ALLOWANCE BENCHMARK ({escape(pricing_date)})</text>'
    )
    lines.append(
        f'    <text x="40" y="68" font-size="25" font-weight="700" fill="{PAPER}" '
        f'font-family="Georgia, serif">{escape(_truncate(project_name, 46))}</text>'
    )
    sub = f"Market: {market} ({currency}) | Specification tier: {tier_label} | Contingency: {cont_pct:g}% | Allowances only, never builder quotes"
    lines.append(
        f'    <text x="40" y="93" font-size="11.2" fill="#d3ddd7" '
        f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(sub, 102))}</text>'
    )
    lines.append(
        f'    <text x="1240" y="42" text-anchor="end" font-size="10" font-weight="700" letter-spacing="1.0" '
        f'fill="#c8d6ce" font-family="system-ui, -apple-system, sans-serif">GRAND TOTAL MID ALLOWANCE</text>'
    )
    lines.append(
        f'    <text x="1240" y="74" text-anchor="end" font-size="27" font-weight="700" fill="{PAPER}" '
        f'font-family="Georgia, serif">{escape(str(grand.get("formatted_mid", "")))}</text>'
    )
    lines.append(
        f'    <text x="1240" y="95" text-anchor="end" font-size="11" fill="{AMBER}" font-weight="600" '
        f'font-family="system-ui, -apple-system, sans-serif">Range: {escape(str(grand.get("formatted_range", "")))}</text>'
    )
    lines.append("  </g>")

    # === KPI SUMMARY CARDS ===
    lines.append('  <g class="kpi-strip">')
    kpi_cards = [
        ("LOW PLANNING ALLOWANCE", str(grand.get("formatted_low", "")), PASS_GREEN, "Tight spec / uncomplicated site"),
        ("MID PLANNING ALLOWANCE", str(grand.get("formatted_mid", "")), FOREST, f"Primary {tier_label.lower()} budget target"),
        ("HIGH PLANNING ALLOWANCE", str(grand.get("formatted_high", "")), AMBER, "Complex site / elevated specification"),
    ]
    cw = 386.67
    gap = 20.0
    for idx, (lbl, val, col, note) in enumerate(kpi_cards):
        cx = 40.0 + idx * (cw + gap)
        lines.append(
            f'    <rect x="{cx:.1f}" y="{kpi_y:.1f}" width="{cw:.1f}" height="{kpi_h:.1f}" '
            f'rx="6" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
        )
        lines.append(
            f'    <rect x="{cx:.1f}" y="{kpi_y:.1f}" width="6" height="{kpi_h:.1f}" rx="3" fill="{col}"/>'
        )
        lines.append(
            f'    <text x="{cx + 20:.1f}" y="{kpi_y + 24:.1f}" font-size="9.5" font-weight="700" '
            f'letter-spacing="0.8" fill="{MUTED_INK}" font-family="system-ui, -apple-system, sans-serif">{lbl}</text>'
        )
        lines.append(
            f'    <text x="{cx + 20:.1f}" y="{kpi_y + 54:.1f}" font-size="22" font-weight="700" '
            f'fill="{col}" font-family="Georgia, serif">{escape(val)}</text>'
        )
        lines.append(
            f'    <text x="{cx + cw - 16:.1f}" y="{kpi_y + 52:.1f}" text-anchor="end" font-size="9.5" '
            f'fill="{MUTED_INK}" font-family="system-ui, -apple-system, sans-serif">{escape(note)}</text>'
        )
    lines.append("  </g>")

    # === STACKED COMPOSITION BAR ===
    lines.append('  <g class="stacked-composition">')
    lines.append(
        f'    <rect x="40" y="{stack_y:.1f}" width="1200" height="{stack_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="58" y="{stack_y + 23:.1f}" font-size="10.2" font-weight="700" letter-spacing="0.7" '
        f'fill="{FOREST}" font-family="system-ui, -apple-system, sans-serif">MID-ALLOWANCE BUDGET COMPOSITION</text>'
    )
    bar_x0 = 58.0
    bar_w = 1164.0
    bar_y = stack_y + 34.0
    bar_h = 24.0
    grand_mid = max(1.0, float(grand.get("mid", 1.0)))
    segments = [
        ("Construction works", float(construction.get("mid", 0.0)), FOREST),
        ("Furnishings", float(furnishing.get("mid", 0.0)), PASS_GREEN),
        ("Professional fees", float(prof.get("mid", 0.0)), SAGE),
        ("Contingency", float(cont.get("mid", 0.0)), AMBER),
        ("Tax / VAT", float(tax.get("mid", 0.0)), RUST),
    ]
    cursor_x = bar_x0
    for seg_label, seg_val, seg_col in segments:
        if seg_val <= 0.0:
            continue
        seg_w = (seg_val / grand_mid) * bar_w
        lines.append(
            f'    <rect x="{cursor_x:.1f}" y="{bar_y:.1f}" width="{max(2.0, seg_w):.1f}" height="{bar_h:.1f}" '
            f'fill="{seg_col}"/>'
        )
        pct = 100.0 * seg_val / grand_mid
        if seg_w >= 88.0:
            lines.append(
                f'    <text x="{cursor_x + seg_w / 2.0:.1f}" y="{bar_y + 15.5:.1f}" text-anchor="middle" '
                f'font-size="9.0" font-weight="700" fill="{PAPER_CARD}" '
                f'font-family="system-ui, -apple-system, sans-serif">{pct:.0f}%</text>'
            )
        cursor_x += seg_w

    # Compact composition legend underneath stacked bar
    active_segments = [(lbl, val, col) for lbl, val, col in segments if val > 0.0]
    leg_y = stack_y + 73.0
    if active_segments:
        slot_w = bar_w / len(active_segments)
        for idx, (seg_label, seg_val, seg_col) in enumerate(active_segments):
            leg_x = bar_x0 + idx * slot_w
            pct = 100.0 * seg_val / grand_mid
            txt = f"{seg_label}: {units_mod.format_currency(seg_val, currency)} ({pct:.0f}%)"
            lines.append(f'    <rect x="{leg_x:.1f}" y="{leg_y - 8:.1f}" width="10" height="10" rx="2" fill="{seg_col}"/>')
            lines.append(
                f'    <text x="{leg_x + 15:.1f}" y="{leg_y + 1:.1f}" font-size="8.8" fill="{INK}" '
                f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(txt, 36))}</text>'
            )
    lines.append("  </g>")

    # === HORIZONTAL RANGED BAR CHART ===
    lines.append('  <g class="ranged-bar-chart">')
    lines.append(
        f'    <rect x="40" y="{chart_y:.1f}" width="1200" height="{chart_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="58" y="{chart_y + 24:.1f}" font-size="10.2" font-weight="700" letter-spacing="0.7" '
        f'fill="{FOREST}" font-family="system-ui, -apple-system, sans-serif">PACKAGE &amp; ALLOWANCE BREAKDOWN (LOW - MID - HIGH)</text>'
    )
    lines.append(
        f'    <text x="1222" y="{chart_y + 24:.1f}" text-anchor="end" font-size="9.5" font-weight="700" '
        f'fill="{MUTED_INK}" font-family="system-ui, -apple-system, sans-serif">MID (LOW - HIGH RANGE)</text>'
    )
    lines.append(
        f'    <line x1="40" y1="{chart_y + chart_header_h - 6:.1f}" x2="1240" y2="{chart_y + chart_header_h - 6:.1f}" '
        f'stroke="{FOREST}" stroke-width="1.0"/>'
    )

    plot_x0 = 374.0
    plot_x1 = 970.0
    plot_w = plot_x1 - plot_x0

    def x_for(val: float) -> float:
        return plot_x0 + max(0.0, min(1.0, val / axis_max)) * plot_w

    # Vertical gridlines (5 ticks)
    grid_top = chart_y + chart_header_h - 4.0
    grid_bottom = chart_y + chart_header_h + len(rows) * row_h + 6.0
    for tick_idx in range(5):
        frac = tick_idx / 4.0
        val = axis_max * frac
        gx = plot_x0 + frac * plot_w
        lines.append(
            f'    <line x1="{gx:.1f}" y1="{grid_top:.1f}" x2="{gx:.1f}" y2="{grid_bottom:.1f}" '
            f'stroke="{SAGE}" stroke-width="{"0.9" if tick_idx == 0 else "0.6"}" '
            f'stroke-dasharray="{"none" if tick_idx == 0 else "3 3"}" stroke-opacity="0.6"/>'
        )
        lines.append(
            f'    <text x="{gx:.1f}" y="{grid_bottom + 15:.1f}" text-anchor="middle" font-size="8.8" '
            f'fill="{MUTED_INK}" font-family="system-ui, -apple-system, sans-serif">'
            f'{escape(units_mod.format_currency(round(val, -2) if val >= 1000 else round(val), currency))}</text>'
        )

    for idx, row in enumerate(rows):
        ry = chart_y + chart_header_h + idx * row_h
        cy = ry + row_h / 2.0
        if idx % 2 == 1:
            lines.append(
                f'    <rect x="41" y="{ry:.1f}" width="1198" height="{row_h:.1f}" fill="#f2eee4" fill-opacity="0.5"/>'
            )
        lines.append(
            f'    <text x="58" y="{cy - 3:.1f}" font-size="10.4" font-weight="700" fill="{INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(row["label"], 36))}</text>'
        )
        lines.append(
            f'    <text x="58" y="{cy + 11:.1f}" font-size="8.6" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(row["sublabel"], 46))}</text>'
        )

        x_lo = x_for(row["low"])
        x_md = x_for(row["mid"])
        x_hi = x_for(row["high"])
        col = row["colour"]

        # Mid fill bar from 0 to mid
        lines.append(
            f'    <rect x="{plot_x0:.1f}" y="{cy - 9:.1f}" width="{max(3.0, x_md - plot_x0):.1f}" '
            f'height="18" rx="3" fill="{col}" fill-opacity="0.88"/>'
        )
        # Low-to-high range uncertainty band overlay
        lines.append(
            f'    <rect x="{x_lo:.1f}" y="{cy - 4:.1f}" width="{max(4.0, x_hi - x_lo):.1f}" '
            f'height="8" rx="2" fill="{AMBER}" fill-opacity="0.38" stroke="{INK}" stroke-width="0.9"/>'
        )
        # Crisp mid marker diamond
        lines.append(
            f'    <polygon points="{x_md:.1f},{cy - 7:.1f} {x_md + 5.5:.1f},{cy:.1f} {x_md:.1f},{cy + 7:.1f} {x_md - 5.5:.1f},{cy:.1f}" '
            f'fill="{PAPER_CARD}" stroke="{INK}" stroke-width="1.3"/>'
        )

        # Right-aligned formatted mid + range
        lines.append(
            f'    <text x="1222" y="{cy - 2:.1f}" text-anchor="end" font-size="10.6" font-weight="700" '
            f'fill="{INK}" font-family="system-ui, -apple-system, sans-serif">{escape(row["formatted_mid"])}</text>'
        )
        lines.append(
            f'    <text x="1222" y="{cy + 12:.1f}" text-anchor="end" font-size="8.6" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(row["formatted_range"])}</text>'
        )
    lines.append("  </g>")

    # === FOOTER: KEY, EXCLUSIONS & CAVEAT ===
    lines.append('  <g class="footer-key">')
    lines.append(
        f'    <rect x="40" y="{footer_y:.1f}" width="1200" height="{footer_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    key_entries = [
        (f'<rect x="0" y="-6" width="22" height="12" rx="2" fill="{FOREST}"/>', "Construction package (mid)"),
        (f'<rect x="0" y="-6" width="22" height="12" rx="2" fill="{PASS_GREEN}"/>', "Furnishing allowance"),
        (f'<rect x="0" y="-4" width="22" height="8" rx="2" fill="{AMBER}" fill-opacity="0.45" stroke="{INK}" stroke-width="0.9"/>', "Low-to-high range"),
        (f'<rect x="0" y="-6" width="22" height="12" rx="2" fill="{AMBER}"/>', "Contingency reserve"),
        (f'<rect x="0" y="-6" width="22" height="12" rx="2" fill="{RUST}"/>', "Statutory tax / VAT"),
    ]
    for idx, (icon, klbl) in enumerate(key_entries):
        kx = 58.0 + idx * 234.0
        ky = footer_y + 22.0
        lines.append(f'    <g transform="translate({kx:.1f} {ky:.1f})">')
        lines.append(f"      {icon}")
        lines.append(
            f'      <text x="30" y="3.5" font-size="9.1" fill="{INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(klbl)}</text>'
        )
        lines.append("    </g>")

    excl_summary = "Key exclusions: " + "; ".join(exclusions[:4]) + "."
    lines.append(
        f'    <text x="58" y="{footer_y + 49:.1f}" font-size="9.2" font-weight="600" fill="{RUST}" '
        f'font-family="system-ui, -apple-system, sans-serif">{escape(_truncate(excl_summary, 142))}</text>'
    )
    lines.append(
        f'    <line x1="56" y1="{footer_y + 62:.1f}" x2="1224" y2="{footer_y + 62:.1f}" stroke="{SAGE}" stroke-width="0.8"/>'
    )
    lines.append(
        f'    <rect x="56" y="{footer_y + 76:.1f}" width="142" height="24" rx="4" fill="{AMBER}"/>'
    )
    lines.append(
        f'    <text x="127" y="{footer_y + 91.5:.1f}" text-anchor="middle" font-size="8.5" font-weight="700" '
        f'letter-spacing="0.5" fill="{PAPER_CARD}" font-family="system-ui, -apple-system, sans-serif">PLANNING ALLOWANCE</text>'
    )
    caveat_lines = _wrap_text(caveat, 118)[:3]
    for i, cline in enumerate(caveat_lines):
        lines.append(
            f'    <text x="212" y="{footer_y + 84 + i * 15:.1f}" font-size="9.2" fill="{MUTED_INK}" '
            f'font-family="system-ui, -apple-system, sans-serif">{escape(cline)}</text>'
        )
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
