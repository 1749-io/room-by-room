"""Unit conversion and multi-market locale helpers for Room by Room.

Internal geometry always stays in exact millimetres (or metres in Blender).
This module formats dimensions, areas and budgets cleanly in metric or imperial
units across UK, US, EU, AU and CA renovation markets.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MM_PER_INCH = 25.4
MM_PER_FOOT = 304.8
SQM_PER_SQFT = 0.09290304


@dataclass(frozen=True)
class MarketProfile:
    code: str
    label: str
    default_units: str
    currency: str
    currency_symbol: str
    listing_examples: tuple[str, ...]
    authority_note: str


MARKETS: dict[str, MarketProfile] = {
    "UK": MarketProfile(
        code="UK",
        label="United Kingdom",
        default_units="metric",
        currency="GBP",
        currency_symbol="£",
        listing_examples=("Rightmove", "Zoopla", "OnTheMarket", "architect survey"),
        authority_note="Check nation-specific planning permission, permitted development, conservation area and Building Regulations.",
    ),
    "US": MarketProfile(
        code="US",
        label="United States",
        default_units="imperial",
        currency="USD",
        currency_symbol="$",
        listing_examples=("Zillow", "Redfin", "Realtor.com", "architectural plan"),
        authority_note="Check municipal zoning, HOA rules, IRC/IBC building permits and licensed structural engineer sign-off.",
    ),
    "EU": MarketProfile(
        code="EU",
        label="Europe",
        default_units="metric",
        currency="EUR",
        currency_symbol="€",
        listing_examples=("ImmoScout24", "Idealista", "SeLoger", "architectural plan"),
        authority_note="Check local municipal building permits, heritage constraints and national energy/thermal regulations.",
    ),
    "CA": MarketProfile(
        code="CA",
        label="Canada",
        default_units="imperial",
        currency="CAD",
        currency_symbol="CA$",
        listing_examples=("Realtor.ca", "HouseSigma", "architectural plan"),
        authority_note="Check municipal zoning bylaws, provincial building codes and structural engineering requirements.",
    ),
    "AU": MarketProfile(
        code="AU",
        label="Australia",
        default_units="metric",
        currency="AUD",
        currency_symbol="A$",
        listing_examples=("Domain", "realestate.com.au", "architectural plan"),
        authority_note="Check local council DA/CDC pathways, NCC requirements and licensed builder or certifier sign-off.",
    ),
}


def market_profile(code: str | None) -> MarketProfile:
    key = (code or "UK").strip().upper()
    if key not in MARKETS:
        raise ValueError(f"Unsupported market {code!r}. Choose from: {', '.join(sorted(MARKETS))}")
    return MARKETS[key]


def normalise_units(units: str | None) -> str:
    value = (units or "metric").strip().lower()
    if value in {"metric", "mm", "m", "si"}:
        return "metric"
    if value in {"imperial", "us", "ft", "in", "ft-in"}:
        return "imperial"
    raise ValueError(f"Unsupported unit system {units!r}. Choose 'metric' or 'imperial'.")


def mm_to_inches(mm: float) -> float:
    return float(mm) / MM_PER_INCH


def inches_to_mm(inches: float) -> float:
    return float(inches) * MM_PER_INCH


def feet_inches_to_mm(feet: float, inches: float = 0.0) -> float:
    return (float(feet) * 12.0 + float(inches)) * MM_PER_INCH


def format_length(mm: float, units: str = "metric", *, compact: bool = False) -> str:
    """Format a millimetre length for drawings, UI and reports."""
    if not math.isfinite(mm):
        raise ValueError("Length must be finite")
    system = normalise_units(units)
    if system == "metric":
        if abs(mm) >= 1000 and not compact:
            return f"{mm / 1000:.2f} m"
        return f"{round(mm):,} mm"
    total_inches = mm / MM_PER_INCH
    sign = "-" if total_inches < 0 else ""
    total_inches = abs(total_inches)
    if total_inches < 24.0:
        return f"{sign}{total_inches:.1f} in"
    feet = int(total_inches // 12)
    rem_inches = round(total_inches - feet * 12, 1)
    if rem_inches >= 12.0:
        feet += 1
        rem_inches = 0.0
    if abs(rem_inches - round(rem_inches)) < 1e-6:
        inch_text = f"{int(round(rem_inches))}"
    else:
        inch_text = f"{rem_inches:.1f}"
    return f"{sign}{feet}' {inch_text}\""


def format_dimensions_3d(size_mm: tuple[float, float, float] | list[float], units: str = "metric") -> str:
    """Format width x depth x height in the requested display system."""
    w, d, h = size_mm
    system = normalise_units(units)
    if system == "metric":
        return f"{round(w):,} × {round(d):,} × {round(h):,} mm"
    return (
        f"{mm_to_inches(w):.1f}\" × {mm_to_inches(d):.1f}\" × {mm_to_inches(h):.1f}\""
    )


def format_area(area_m2: float, units: str = "metric") -> str:
    if not math.isfinite(area_m2) or area_m2 < 0:
        raise ValueError("Area must be non-negative and finite")
    system = normalise_units(units)
    if system == "metric":
        return f"{area_m2:.1f} m²"
    return f"{area_m2 / SQM_PER_SQFT:,.0f} sq ft"


def format_currency(amount: float, currency: str = "GBP") -> str:
    if not math.isfinite(amount):
        raise ValueError("Amount must be finite")
    code = (currency or "GBP").strip().upper()
    symbols = {"GBP": "£", "USD": "$", "EUR": "€", "CAD": "CA$", "AUD": "A$"}
    symbol = symbols.get(code, f"{code} ")
    sign = "-" if amount < 0 else ""
    value = abs(amount)
    if abs(value - round(value)) < 1e-6:
        return f"{sign}{symbol}{int(round(value)):,}"
    return f"{sign}{symbol}{value:,.2f}"
