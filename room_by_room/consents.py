"""Pure-Python UK & US Planning, Permitted Development, Party Wall & Building Consents Pre-Screener.

Zero external dependencies beyond the Python 3.11+ standard library.
Evaluates structured residential renovation parameters against deterministic
statutory pre-screening rules for England (GPDO 2015 / Party Wall etc. Act 1996 /
Approved Documents), Scotland (Scottish GPDO / Building Warrant prior to work /
common law), Wales (Welsh GPDO / Party Wall etc. Act 1996 / Welsh Approved
Documents), Northern Ireland (Planning Act NI / NI Building Regulations via
District Council), and the United States (IRC / NEC / IPC / IMC / IECC / local
zoning / HOA / Historic Preservation Commission), and renders an architectural
editorial SVG decision flowchart and summary card (1120x680).

All outputs are transparent pre-screening guidance only and never replace formal
statutory advice from a Local Planning Authority (LPA), municipal building
department, planning consultant, architect, structural engineer, or party wall
surveyor.
"""

from __future__ import annotations

import math
from typing import Any
from xml.sax.saxutils import escape

# Room by Room editorial palette
PAPER = "#faf7f0"
PAPER_CARD = "#ffffff"
SOFT_TINT = "#f3eee3"
FOREST = "#163c32"
INK = "#1f332c"
MUTED_INK = "#4c5f58"
PASS_GREEN = "#205d48"
TERRACOTTA = "#a65a2d"
AMBER = "#c88a3b"
BORDER = "#d7d0c2"
SAGE = "#8fa396"

CONSENTS_CAVEAT = (
    "Pre-screening guide only, not legal or statutory planning advice; always "
    "verify with your Local Planning Authority (LPA), municipal building "
    "department or qualified planning consultant/architect before starting work."
)

VALID_JURISDICTIONS: tuple[str, ...] = (
    "UK_ENGLAND",
    "UK_SCOTLAND",
    "UK_WALES",
    "UK_NI",
    "US",
)

_JURISDICTION_ALIASES: dict[str, str] = {
    "UK": "UK_ENGLAND",
    "UK_ENGLAND": "UK_ENGLAND",
    "ENGLAND": "UK_ENGLAND",
    "EN": "UK_ENGLAND",
    "GB_ENG": "UK_ENGLAND",
    "UK_SCOTLAND": "UK_SCOTLAND",
    "SCOTLAND": "UK_SCOTLAND",
    "SCT": "UK_SCOTLAND",
    "GB_SCT": "UK_SCOTLAND",
    "UK_WALES": "UK_WALES",
    "WALES": "UK_WALES",
    "CYMRU": "UK_WALES",
    "GB_WLS": "UK_WALES",
    "UK_NI": "UK_NI",
    "NI": "UK_NI",
    "NORTHERN_IRELAND": "UK_NI",
    "UK_NORTHERN_IRELAND": "UK_NI",
    "GB_NIR": "UK_NI",
    "US": "US",
    "USA": "US",
    "UNITED_STATES": "US",
}

JURISDICTION_LABELS: dict[str, str] = {
    "UK_ENGLAND": "UK: England",
    "UK_SCOTLAND": "UK: Scotland",
    "UK_WALES": "UK: Wales",
    "UK_NI": "UK: Northern Ireland",
    "US": "United States",
}

JURISDICTION_SHORT_BADGE: dict[str, str] = {
    "UK_ENGLAND": "UK / ENGLAND",
    "UK_SCOTLAND": "UK / SCOTLAND",
    "UK_WALES": "UK / WALES",
    "UK_NI": "UK / N. IRELAND",
    "US": "UNITED STATES",
}

VALID_PROPERTY_TYPES: tuple[str, ...] = (
    "detached",
    "semi_detached",
    "terraced",
    "flat_or_maisonette",
)

_PROPERTY_TYPE_ALIASES: dict[str, str] = {
    "detached": "detached",
    "single_family": "detached",
    "semi_detached": "semi_detached",
    "semi": "semi_detached",
    "terraced": "terraced",
    "terrace": "terraced",
    "mid_terrace": "terraced",
    "end_terrace": "terraced",
    "townhouse": "terraced",
    "flat_or_maisonette": "flat_or_maisonette",
    "flat": "flat_or_maisonette",
    "maisonette": "flat_or_maisonette",
    "apartment": "flat_or_maisonette",
    "condo": "flat_or_maisonette",
}

PROPERTY_TYPE_LABELS: dict[str, str] = {
    "detached": "Detached House",
    "semi_detached": "Semi-Detached House",
    "terraced": "Terraced / Townhouse",
    "flat_or_maisonette": "Flat / Maisonette",
}

VALID_WORKS: tuple[str, ...] = (
    "internal_structural_wall",
    "rear_extension",
    "side_extension",
    "loft_conversion",
    "conservatory_upgrade",
    "external_window_or_door",
    "mep_rewire_or_bathroom",
    "garden_outbuilding",
    "adu_or_conversion",
)

WORK_LABELS: dict[str, str] = {
    "internal_structural_wall": "Internal Structural Wall",
    "rear_extension": "Rear Extension",
    "side_extension": "Side Extension",
    "loft_conversion": "Loft Conversion",
    "conservatory_upgrade": "Conservatory Upgrade",
    "external_window_or_door": "External Window / Door",
    "mep_rewire_or_bathroom": "MEP Rewire / Bathroom",
    "garden_outbuilding": "Garden Outbuilding",
    "adu_or_conversion": "ADU / Conversion",
}

EXTERNAL_WORKS: frozenset[str] = frozenset(
    {
        "rear_extension",
        "side_extension",
        "loft_conversion",
        "conservatory_upgrade",
        "external_window_or_door",
        "garden_outbuilding",
        "adu_or_conversion",
    }
)

FOOTPRINT_WORKS: frozenset[str] = frozenset(
    {
        "rear_extension",
        "side_extension",
        "conservatory_upgrade",
        "garden_outbuilding",
        "adu_or_conversion",
    }
)

_UK_ROUTE_RANK: dict[str, int] = {
    "no_planning_required": 0,
    "permitted_development": 1,
    "verify_nation_rules": 2,
    "prior_approval_required": 3,
    "listed_building_consent_required": 4,
    "full_planning_likely": 5,
    "full_planning_required": 6,
}

_UK_ROUTE_LABELS: dict[str, str] = {
    "no_planning_required": "No Planning Permission Likely",
    "permitted_development": "Permitted Development Likely",
    "verify_nation_rules": "Verify Nation PD & Planning Rules",
    "prior_approval_required": "Prior Approval Required (42 Days)",
    "listed_building_consent_required": "Listed Building Consent Required",
    "full_planning_likely": "Full Planning Permission Likely",
    "full_planning_required": "Full Planning Permission Required",
}

_US_ROUTE_LABELS: dict[str, str] = {
    "no_permit_indicated": "No Municipal Works Specified",
    "building_permit_required": "Municipal Building / Trade Permit",
    "zoning_and_permit_required": "Zoning Review & Building Permit",
    "historic_and_permit_required": "Historic COA & Building Permit",
}


def _normalise_token(value: Any) -> str:
    return str(value).strip().lower().replace("-", "_").replace(" ", "_")


def _normalise_jurisdiction(raw: Any) -> str:
    if raw is None or str(raw).strip() == "":
        return "UK_ENGLAND"
    key = str(raw).strip().upper().replace("-", "_").replace(" ", "_")
    if key in _JURISDICTION_ALIASES:
        return _JURISDICTION_ALIASES[key]
    supported = ", ".join(VALID_JURISDICTIONS)
    raise ValueError(f"Unsupported jurisdiction {raw!r}. Supported: {supported} (or 'UK').")


def _normalise_property_type(raw: Any) -> str:
    if raw is None or str(raw).strip() == "":
        return "semi_detached"
    key = _normalise_token(raw)
    if key in _PROPERTY_TYPE_ALIASES:
        return _PROPERTY_TYPE_ALIASES[key]
    supported = ", ".join(VALID_PROPERTY_TYPES)
    raise ValueError(f"Unsupported property_type {raw!r}. Supported: {supported}.")


def _normalise_works(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        items: list[Any] = [raw] if raw.strip() else []
    elif isinstance(raw, (list, tuple, set)):
        items = list(raw)
    else:
        raise ValueError("works must be a list of work type strings.")
    result: list[str] = []
    seen: set[str] = set()
    valid_set = set(VALID_WORKS)
    for item in items:
        if not isinstance(item, str):
            raise ValueError(f"Each work entry must be a string, got {type(item).__name__}.")
        token = _normalise_token(item)
        if token not in valid_set:
            supported = ", ".join(VALID_WORKS)
            raise ValueError(f"Unknown work type {item!r}. Supported: {supported}.")
        if token not in seen:
            seen.add(token)
            result.append(token)
    return result


def _parse_non_negative_float(params: dict[str, Any], key: str, default: float) -> float:
    raw = params.get(key, default)
    if raw is None:
        return default
    if isinstance(raw, bool):
        raise ValueError(f"Parameter '{key}' must be a number, not bool.")
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Parameter '{key}' must be a finite number.") from exc
    if not math.isfinite(val) or val < 0.0:
        raise ValueError(f"Parameter '{key}' must be finite and >= 0.0 (got {raw!r}).")
    return val


def _parse_percentage(params: dict[str, Any], key: str, default: float) -> float:
    val = _parse_non_negative_float(params, key, default)
    if val > 100.0:
        raise ValueError(f"Parameter '{key}' must be between 0.0 and 100.0 (got {val}).")
    return val


def _parse_storeys(params: dict[str, Any]) -> int:
    raw = params.get("storeys", 1)
    if raw is None:
        return 1
    if isinstance(raw, bool):
        raise ValueError("Parameter 'storeys' must be an integer >= 1, not bool.")
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("Parameter 'storeys' must be an integer >= 1.") from exc
    if float(raw) != float(val) or val < 1:
        raise ValueError(f"Parameter 'storeys' must be an integer >= 1 (got {raw!r}).")
    return val


def _parse_bool(params: dict[str, Any], key: str, default: bool = False) -> bool:
    raw = params.get(key, default)
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)) and raw in (0, 1):
        return bool(raw)
    if isinstance(raw, str):
        low = raw.strip().lower()
        if low in {"true", "yes", "1"}:
            return True
        if low in {"false", "no", "0", ""}:
            return False
    raise ValueError(f"Parameter '{key}' must be a boolean (got {raw!r}).")


def _make_trigger(
    code: str,
    category: str,
    severity: str,
    statutory_ref: str,
    summary: str,
) -> dict[str, str]:
    return {
        "code": code,
        "category": category,
        "severity": severity,
        "statutory_ref": statutory_ref,
        "summary": summary,
    }


def _dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _evaluate_party_wall(
    jurisdiction: str,
    property_type: str,
    works: list[str],
    cuts_into_party_wall: bool,
    excavation_within_3m_of_neighbour: bool,
    excavation_within_6m_deep: bool,
    builds_on_boundary_line: bool,
) -> dict[str, Any]:
    """Evaluate Party Wall etc. Act 1996 (England & Wales) or nation-specific equivalent."""
    any_boundary_flag = (
        cuts_into_party_wall
        or excavation_within_3m_of_neighbour
        or excavation_within_6m_deep
        or builds_on_boundary_line
    )

    if jurisdiction == "UK_SCOTLAND":
        notes = [
            "The Party Wall etc. Act 1996 applies ONLY to England and Wales and does NOT apply in Scotland.",
            "Shared walls, gables, and excavations in Scotland are governed by Scottish common law (common interest and mutual gables), property title deeds, and the Tenements (Scotland) Act 2004.",
        ]
        if any_boundary_flag:
            notes.append(
                "Because your works affect a mutual wall, boundary, or nearby excavation, consult a Scottish solicitor and structural engineer to obtain neighbour agreement and review title burdens before starting."
            )
        return {
            "applicable": False,
            "triggered": False,
            "sections": [],
            "min_notice_months": 0,
            "notes": notes,
        }

    if jurisdiction == "UK_NI":
        notes = [
            "The Party Wall etc. Act 1996 applies ONLY to England and Wales and does NOT apply in Northern Ireland.",
            "Verify boundary ownership, mutual wall obligations, and common-law rights of support through title deeds and a Northern Ireland solicitor before work begins.",
        ]
        if any_boundary_flag:
            notes.append(
                "Works cutting into a shared wall or excavating near a neighbour still require careful structural engineering and written neighbour agreement under Northern Ireland property law."
            )
        return {
            "applicable": False,
            "triggered": False,
            "sections": [],
            "min_notice_months": 0,
            "notes": notes,
        }

    if jurisdiction == "US":
        notes = [
            "The UK Party Wall etc. Act 1996 does not apply in the United States.",
            "Check local municipal adjacent-property protection codes, lot-line shoring requirements, and recorded party-wall easements in your property deed.",
        ]
        if any_boundary_flag:
            notes.append(
                "Work affecting a shared townhouse/brownstone party wall or deep excavation near a lot line typically requires engineer-designed underpinning/monitoring and formal neighbor notice under local municipal building code."
            )
        return {
            "applicable": False,
            "triggered": False,
            "sections": [],
            "min_notice_months": 0,
            "notes": notes,
        }

    # England and Wales: Party Wall etc. Act 1996 applies
    sections: list[dict[str, Any]] = []
    if cuts_into_party_wall:
        sections.append(
            {
                "section": "Section 2",
                "notice_type": "Party Structure Notice",
                "notice_months": 2,
                "reason": "Cutting into a party wall (such as steel beam padstone pockets, chimney breast removal, or raising/underpinning a party wall).",
            }
        )
    if excavation_within_3m_of_neighbour:
        sections.append(
            {
                "section": "Section 6(1)",
                "notice_type": "Adjacent Excavation Notice (within 3 m)",
                "notice_months": 1,
                "reason": "Excavating within 3.0 m of a neighbouring building or structure to a level lower than the bottom of its foundations.",
            }
        )
    if excavation_within_6m_deep:
        sections.append(
            {
                "section": "Section 6(2)",
                "notice_type": "Deep Excavation Notice (within 6 m)",
                "notice_months": 1,
                "reason": "Deep excavation within 6.0 m cutting a 45-degree plane projected downwards from a neighbouring foundation (e.g. piled or basement foundations).",
            }
        )
    if builds_on_boundary_line:
        sections.append(
            {
                "section": "Section 1",
                "notice_type": "Line of Junction Notice",
                "notice_months": 1,
                "reason": "Building a new wall up to or astride the boundary line (line of junction).",
            }
        )

    triggered = len(sections) > 0
    min_notice_months = max((int(s["notice_months"]) for s in sections), default=0)
    notes: list[str] = []
    if triggered:
        notes.append(
            f"Party Wall etc. Act 1996 applies in England and Wales: serve written statutory notice at least {min_notice_months} month{'s' if min_notice_months != 1 else ''} before notifiable work starts."
        )
        notes.append(
            "Serve every Adjoining Owner (freeholders and long leaseholders over 1 year). If a neighbour dissents or does not reply within 14 days, a Party Wall Award by an agreed surveyor or two surveyors is required before starting."
        )
    else:
        notes.append(
            "No Party Wall etc. Act 1996 triggers were flagged from the supplied parameters."
        )
        if property_type in {"semi_detached", "terraced", "flat_or_maisonette"} and any(
            w in {"internal_structural_wall", "rear_extension", "side_extension", "loft_conversion", "adu_or_conversion"}
            for w in works
        ):
            notes.append(
                "Attached property reminder: confirm with your structural engineer whether any beam bearing padstone cuts into a party wall (Section 2) or new foundations fall within 3.0 m of neighbouring foundations (Section 6)."
            )

    return {
        "applicable": True,
        "triggered": triggered,
        "sections": sections,
        "min_notice_months": min_notice_months,
        "notes": notes,
    }


def _evaluate_building_control(
    jurisdiction: str,
    works: list[str],
    storeys: int,
) -> dict[str, Any]:
    """Map works to statutory Building Regulations Approved Documents or US IRC/trade codes."""
    work_set = set(works)
    parts: list[dict[str, str]] = []

    def add_part(code: str, title: str, reason: str) -> None:
        for existing in parts:
            if existing["code"] == code:
                return
        parts.append({"code": code, "title": title, "reason": reason})

    if jurisdiction == "US":
        if not work_set:
            return {
                "required": False,
                "regime": "US Municipal Building Department (IRC / Trade Codes)",
                "approval_before_start_required": False,
                "parts_or_codes": [],
            }
        if work_set & {
            "internal_structural_wall",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "conservatory_upgrade",
            "external_window_or_door",
            "garden_outbuilding",
            "adu_or_conversion",
        }:
            add_part(
                "IRC",
                "Building Permit (International Residential Code)",
                "Municipal Building Permit, plan review, and staged inspections for structural, framing, egress, or addition works (check local small-shed size exemptions).",
            )
        if work_set & {
            "internal_structural_wall",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "adu_or_conversion",
        }:
            add_part(
                "PE Stamp",
                "Structural Engineering Calculations & Stamp",
                "Licensed PE-stamped beam, foundation, lateral wind/seismic, and load-path calculations required for load-bearing wall removals, additions, or ADUs.",
            )
        if work_set & {
            "mep_rewire_or_bathroom",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "conservatory_upgrade",
            "garden_outbuilding",
            "adu_or_conversion",
        }:
            add_part(
                "NEC",
                "Electrical Trade Permit (NFPA 70)",
                "Electrical permit and rough/final inspections for new circuits, panel upgrades, bathroom GFCI/AFCI protection, or exterior power.",
            )
        if work_set & {
            "mep_rewire_or_bathroom",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "adu_or_conversion",
        }:
            add_part(
                "IPC",
                "Plumbing Trade Permit",
                "Plumbing permit for new or relocated supply, drain-waste-vent (DWV) lines, fixtures, or ADU utility connections.",
            )
        if work_set & {
            "mep_rewire_or_bathroom",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "conservatory_upgrade",
            "adu_or_conversion",
        }:
            add_part(
                "IMC",
                "Mechanical Trade Permit",
                "Mechanical permit for HVAC extensions, ducting, bathroom/kitchen exhaust, and Manual J heat-load sizing.",
            )
        if work_set & {
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "conservatory_upgrade",
            "external_window_or_door",
            "adu_or_conversion",
        }:
            add_part(
                "IECC",
                "Energy Code Compliance (REScheck)",
                "Envelope insulation R-values, glazing U-factor/SHGC, and air-sealing verification under local IECC edition.",
            )
        return {
            "required": len(parts) > 0,
            "regime": "US Municipal Building Department (IRC / NEC / IPC / IMC / IECC)",
            "approval_before_start_required": len(parts) > 0,
            "parts_or_codes": parts,
        }

    if jurisdiction == "UK_SCOTLAND":
        if not work_set:
            return {
                "required": False,
                "regime": "Scottish Building Standards (Building Warrant required BEFORE work starts)",
                "approval_before_start_required": False,
                "parts_or_codes": [],
            }
        # Scottish Building Warrant applies to structural, extensions, lofts, ADUs, conversions, and many alterations
        warrant_needed = bool(
            work_set
            & {
                "internal_structural_wall",
                "rear_extension",
                "side_extension",
                "loft_conversion",
                "conservatory_upgrade",
                "adu_or_conversion",
                "mep_rewire_or_bathroom",
                "external_window_or_door",
                "garden_outbuilding",
            }
        )
        if warrant_needed:
            add_part(
                "Warrant",
                "Scottish Building Warrant (Pre-Start)",
                "Mandatory under Building (Scotland) Act 2003: MUST be granted by the Local Authority Verifier BEFORE starting regulated works on site (verify small-work Schedule 3 exemptions).",
            )
        if work_set & {
            "internal_structural_wall",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "conservatory_upgrade",
            "adu_or_conversion",
        }:
            add_part(
                "Section 1",
                "Structure (SER Certifier of Design)",
                "Structural stability, load-bearing alterations, beams, and foundations under Scottish Technical Handbook Section 1.",
            )
        if work_set & {
            "internal_structural_wall",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "adu_or_conversion",
        }:
            add_part(
                "Section 2",
                "Fire Safety & Escape",
                "Protected escape routes, compartmentation, interlinked fire detection, and structural fire resistance.",
            )
        if work_set & {
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "mep_rewire_or_bathroom",
            "conservatory_upgrade",
            "external_window_or_door",
            "adu_or_conversion",
        }:
            add_part(
                "Section 3",
                "Environment, Drainage & Ventilation",
                "Mechanical extract ventilation, moisture control, and foul/surface drainage compliance.",
            )
        if work_set & {
            "mep_rewire_or_bathroom",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "garden_outbuilding",
            "adu_or_conversion",
        }:
            add_part(
                "Section 4",
                "Safety & Electrical (BS 7671)",
                "Electrical installation certification (SELECT / NICEIC Approved Certifier of Construction) and stair/guarding safety.",
            )
        if work_set & {
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "conservatory_upgrade",
            "external_window_or_door",
            "adu_or_conversion",
        }:
            add_part(
                "Section 6",
                "Energy & Thermal Performance",
                "Thermal envelope U-values, glazing limits, and heating controls under Scottish Section 6.",
            )
        return {
            "required": len(parts) > 0,
            "regime": "Scottish Building Standards (Building Warrant REQUIRED BEFORE work starts)",
            "approval_before_start_required": True,
            "parts_or_codes": parts,
        }

    if jurisdiction == "UK_NI":
        if not work_set:
            return {
                "required": False,
                "regime": "Northern Ireland Building Regulations (District Council Building Control)",
                "approval_before_start_required": False,
                "parts_or_codes": [],
            }
        if work_set & {
            "internal_structural_wall",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "conservatory_upgrade",
            "external_window_or_door",
            "adu_or_conversion",
        }:
            add_part(
                "Part D",
                "Structure (NI Technical Booklet D)",
                "Structural calculations and District Council inspection for beams, foundations, roof modifications, or new openings.",
            )
        if work_set & {
            "internal_structural_wall",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "adu_or_conversion",
        }:
            add_part(
                "Part E",
                "Fire Safety (NI Technical Booklet E)",
                "Means of escape, fire doors, structural fire resistance, and smoke detection.",
            )
        if work_set & {
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "conservatory_upgrade",
            "external_window_or_door",
            "adu_or_conversion",
        }:
            add_part(
                "Part F",
                "Conservation of Fuel & Power (NI)",
                "Thermal insulation, glazing efficiency, and conservatory thermal separation compliance.",
            )
        if work_set & {
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "mep_rewire_or_bathroom",
            "conservatory_upgrade",
            "external_window_or_door",
            "adu_or_conversion",
        }:
            add_part(
                "Part K",
                "Ventilation (NI Technical Booklet K)",
                "Extract and background ventilation for kitchens, bathrooms, extensions, and replacement glazing.",
            )
        if work_set & {"rear_extension", "side_extension", "external_window_or_door", "adu_or_conversion"}:
            add_part(
                "Part R",
                "Access to & Use of Buildings (NI)",
                "Ensure entrance thresholds and ground-floor WC access are not made less compliant.",
            )
        if work_set & {
            "mep_rewire_or_bathroom",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "garden_outbuilding",
            "adu_or_conversion",
        }:
            add_part(
                "BS 7671",
                "Electrical Safety Certification",
                "Verify BS 7671 IET Wiring Regulations testing and certification by a competent electrician (NI does not use England Part P).",
            )
        return {
            "required": len(parts) > 0,
            "regime": "Northern Ireland Building Regulations (District Council Building Control only)",
            "approval_before_start_required": False,
            "parts_or_codes": parts,
        }

    # England and Wales: Building Regulations Approved Documents (Part A, B, F, L, M, P)
    nation_tag = "Wales" if jurisdiction == "UK_WALES" else "England"
    if not work_set:
        return {
            "required": False,
            "regime": f"UK Building Regulations ({nation_tag} Approved Documents)",
            "approval_before_start_required": False,
            "parts_or_codes": [],
        }

    if work_set & {
        "internal_structural_wall",
        "rear_extension",
        "side_extension",
        "loft_conversion",
        "conservatory_upgrade",
        "external_window_or_door",
        "adu_or_conversion",
    }:
        reason_a = "Structural calculations and Building Control inspection for load-bearing wall removal, beams, foundations, roof alterations, or new lintels."
        if "conservatory_upgrade" in work_set and len(work_set) == 1:
            reason_a = "Check existing conservatory frames and foundations for increased dead load if installing a solid warm roof or widening the house opening."
        add_part("Part A", "Structure", reason_a)

    if work_set & {
        "internal_structural_wall",
        "rear_extension",
        "side_extension",
        "loft_conversion",
        "adu_or_conversion",
    }:
        reason_b = "Means of escape, protected stairways, fire doors (FD30), interlinked detection, and structural fire protection."
        if "loft_conversion" in work_set:
            reason_b = "Protected stair escape route, FD30 fire doors, interlinked smoke alarms, and fire-resisting loft floor construction (especially 3-storey dwellings)."
        elif storeys >= 2:
            reason_b = "Protected means of escape, structural fire resistance, and inner-room/open-plan kitchen escape checks."
        add_part("Part B", "Fire Safety", reason_b)

    if work_set & {
        "rear_extension",
        "side_extension",
        "loft_conversion",
        "mep_rewire_or_bathroom",
        "conservatory_upgrade",
        "external_window_or_door",
        "adu_or_conversion",
    }:
        add_part(
            "Part F",
            "Ventilation",
            "Intermittent/continuous extract fans in kitchens and bathrooms plus background trickle vents on replacement windows.",
        )

    if work_set & {
        "rear_extension",
        "side_extension",
        "loft_conversion",
        "conservatory_upgrade",
        "external_window_or_door",
        "adu_or_conversion",
    }:
        reason_l = "Thermal envelope U-values, glazing limits (25% floor area check on extensions), air-tightness, and heating controls."
        if "conservatory_upgrade" in work_set:
            reason_l = "Conservatory thermal separation: removing external-grade separating doors or extending central heating removes the Building Regulations exemption and triggers full Part L compliance."
        add_part("Part L", "Conservation of Fuel & Power", reason_l)

    if work_set & {
        "rear_extension",
        "side_extension",
        "external_window_or_door",
        "adu_or_conversion",
    }:
        add_part(
            "Part M",
            "Access to & Use of Buildings",
            "Alterations must not make principal entrance thresholds, door widths, or WC accessibility worse than existing.",
        )

    if work_set & {
        "mep_rewire_or_bathroom",
        "rear_extension",
        "side_extension",
        "loft_conversion",
        "garden_outbuilding",
        "adu_or_conversion",
    }:
        add_part(
            "Part P",
            "Electrical Safety (Dwellings)",
            "Notifiable work (new circuits, consumer unit changes, bathroom Zones 0/1/2, or outbuilding supply) via NICEIC/NAPIT competent person or Building Control.",
        )

    if "garden_outbuilding" in work_set and len(work_set) == 1:
        regime = (
            f"UK Building Regulations ({nation_tag} Approved Documents; detached outbuildings <= 15 m2 "
            "or <= 30 m2 non-combustible without sleeping are generally exempt except Part P electrics)"
        )
    else:
        regime = f"UK Building Regulations ({nation_tag} Approved Documents)"

    return {
        "required": len(parts) > 0,
        "regime": regime,
        "approval_before_start_required": False,
        "parts_or_codes": parts,
    }


def _escalate_uk_route(current: str, candidate: str) -> str:
    if _UK_ROUTE_RANK[candidate] > _UK_ROUTE_RANK[current]:
        return candidate
    return current


def _screen_uk_england(
    property_type: str,
    works: list[str],
    rear_projection_m: float,
    storeys: int,
    max_height_m: float,
    eaves_height_m: float,
    within_2m_of_boundary: bool,
    loft_added_volume_m3: float,
    curtilage_coverage_pct: float,
    listed_building: bool,
    conservation_area: bool,
    article_4_direction: bool,
    aonb_or_national_park: bool,
) -> tuple[str, str, list[dict[str, str]]]:
    """Evaluate England GPDO 2015 Class A / B / E and Listed Building Consent rules."""
    triggers: list[dict[str, str]] = []
    route = "no_planning_required"
    work_set = set(works)
    has_external = bool(work_set & EXTERNAL_WORKS)
    has_footprint = bool(work_set & FOOTPRINT_WORKS)
    is_designated = conservation_area or aonb_or_national_park
    designated_names: list[str] = []
    if conservation_area:
        designated_names.append("Conservation Area")
    if aonb_or_national_park:
        designated_names.append("AONB / National Park")
    designated_desc = " & ".join(designated_names) if designated_names else "designated land"

    # 1. Listed building ALWAYS flags Listed Building Consent (even internal works)
    if listed_building:
        route = _escalate_uk_route(route, "listed_building_consent_required")
        triggers.append(
            _make_trigger(
                code="UK_LISTED_BUILDING_CONSENT",
                category="heritage",
                severity="required",
                statutory_ref="Planning (Listed Buildings and Conservation Areas) Act 1990, s.7",
                summary=(
                    "Listed Building Consent (LBC) is strictly required for any internal or external "
                    "alteration affecting historic fabric or character (unauthorised work is a criminal offence)."
                ),
            )
        )

    # 2. Flats / maisonettes have no householder Class A/B/E PD rights
    if property_type == "flat_or_maisonette":
        if has_external:
            route = _escalate_uk_route(route, "full_planning_required")
            triggers.append(
                _make_trigger(
                    code="UK_FLAT_NO_HOUSEHOLDER_PD",
                    category="planning",
                    severity="required",
                    statutory_ref="GPDO 2015 Schedule 2 Part 1 (Dwellinghouses only)",
                    summary=(
                        "Flats and maisonettes do not have standard householder Class A/B/E Permitted "
                        "Development rights; external alterations or extensions require Full Planning Permission."
                    ),
                )
            )
        else:
            triggers.append(
                _make_trigger(
                    code="UK_FLAT_LEASEHOLD_CHECK",
                    category="planning",
                    severity="advisory",
                    statutory_ref="Leasehold Covenants / Licence to Alter",
                    summary=(
                        "Purely internal works in an unlisted flat normally avoid planning permission, "
                        "but require checking the lease and obtaining a freeholder Licence to Alter."
                    ),
                )
            )

    # 3. Article 4 Direction restricts PD rights
    if article_4_direction and has_external:
        route = _escalate_uk_route(route, "full_planning_likely")
        triggers.append(
            _make_trigger(
                code="UK_ARTICLE_4_DIRECTION",
                category="planning",
                severity="likely",
                statutory_ref="GPDO 2015 Article 4 Direction",
                summary=(
                    "Article 4 Direction restricts Permitted Development rights on this plot; inspect "
                    "the LPA direction schedule as Full Planning Permission is likely required."
                ),
            )
        )

    # 4. Curtilage 50% coverage cap (Class A.1(b) / Class E.1(b))
    if has_footprint and curtilage_coverage_pct > 50.0:
        route = _escalate_uk_route(route, "full_planning_required")
        triggers.append(
            _make_trigger(
                code="UK_GPDO_CURTILAGE_50PCT",
                category="planning",
                severity="required",
                statutory_ref="GPDO 2015 Part 1 Class A.1(b) / Class E.1(b)",
                summary=(
                    f"Proposed curtilage coverage ({curtilage_coverage_pct:.1f}%) exceeds the 50% "
                    "Permitted Development limit; Full Planning Permission is required."
                ),
            )
        )

    # 5. Rear extension (Class A - dwellinghouses only; flats handled above)
    if "rear_extension" in work_set and property_type != "flat_or_maisonette":
        if storeys > 2:
            route = _escalate_uk_route(route, "full_planning_required")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_A_STOREYS",
                    category="planning",
                    severity="required",
                    statutory_ref="GPDO 2015 Part 1 Class A.1(h)",
                    summary=f"A {storeys}-storey rear extension exceeds Class A householder PD; Full Planning Permission required.",
                )
            )
        elif storeys == 2:
            if is_designated:
                route = _escalate_uk_route(route, "full_planning_required")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CLASS_A2_TWO_STOREY_DESIGNATED",
                        category="planning",
                        severity="required",
                        statutory_ref="GPDO 2015 Part 1 Class A.2(c)",
                        summary=(
                            f"Two-storey rear extensions are excluded from Permitted Development on "
                            f"Article 2(3) designated land ({designated_desc}); Full Planning Permission required."
                        ),
                    )
                )
            if rear_projection_m > 3.0:
                route = _escalate_uk_route(route, "full_planning_required")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CLASS_A_TWO_STOREY_PROJECTION",
                        category="planning",
                        severity="required",
                        statutory_ref="GPDO 2015 Part 1 Class A.1(h)(i)",
                        summary=(
                            f"Two-storey rear projection ({rear_projection_m:.2f} m) exceeds the 3.0 m "
                            "Permitted Development limit; Full Planning Permission required."
                        ),
                    )
                )
            if within_2m_of_boundary and eaves_height_m > 3.0:
                route = _escalate_uk_route(route, "full_planning_required")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CLASS_A_EAVES_BOUNDARY",
                        category="planning",
                        severity="required",
                        statutory_ref="GPDO 2015 Part 1 Class A.1(i)",
                        summary=(
                            f"Eaves height ({eaves_height_m:.2f} m) exceeds 3.0 m within 2.0 m of a "
                            "boundary; Full Planning Permission required."
                        ),
                    )
                )
            if not is_designated and rear_projection_m <= 3.0 and not (within_2m_of_boundary and eaves_height_m > 3.0):
                route = _escalate_uk_route(route, "permitted_development")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CLASS_A_TWO_STOREY_PD",
                        category="planning",
                        severity="compliant",
                        statutory_ref="GPDO 2015 Part 1 Class A.1(h)",
                        summary=(
                            f"Two-storey rear projection ({rear_projection_m:.2f} m <= 3.0 m) is within Class A "
                            "PD projection limits (also verify >= 7.0 m to rear boundary, matching roof pitch, and obscure upper side windows)."
                        ),
                    )
                )
        else:
            # Single-storey rear extension
            std_limit = 4.0 if property_type == "detached" else 3.0
            pa_limit = 8.0 if property_type == "detached" else 6.0
            prop_txt = "detached house" if property_type == "detached" else f"{property_type.replace('_', '-')} house"

            if rear_projection_m > pa_limit:
                route = _escalate_uk_route(route, "full_planning_required")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CLASS_A_EXCEEDS_MAX",
                        category="planning",
                        severity="required",
                        statutory_ref="GPDO 2015 Part 1 Class A.1(g)",
                        summary=(
                            f"Single-storey rear projection ({rear_projection_m:.2f} m) exceeds the {pa_limit:.1f} m "
                            f"maximum Larger Home Extension limit for a {prop_txt}; Full Planning Permission required."
                        ),
                    )
                )
            elif rear_projection_m > std_limit:
                if is_designated:
                    route = _escalate_uk_route(route, "full_planning_required")
                    triggers.append(
                        _make_trigger(
                            code="UK_GPDO_CLASS_A_DESIGNATED_NO_PA",
                            category="planning",
                            severity="required",
                            statutory_ref="GPDO 2015 Part 1 Class A.1(g) / Article 2(3)",
                            summary=(
                                f"Single-storey rear projection ({rear_projection_m:.2f} m > {std_limit:.1f} m) cannot "
                                f"use the Larger Home Extension Prior Approval scheme on {designated_desc}; Full Planning Permission required."
                            ),
                        )
                    )
                else:
                    route = _escalate_uk_route(route, "prior_approval_required")
                    triggers.append(
                        _make_trigger(
                            code="UK_GPDO_CLASS_A_PRIOR_APPROVAL",
                            category="planning",
                            severity="likely",
                            statutory_ref="GPDO 2015 Part 1 Class A.1(g) & Paragraph A.4",
                            summary=(
                                f"Single-storey rear projection ({rear_projection_m:.2f} m; between {std_limit:.1f} m "
                                f"and {pa_limit:.1f} m for a {prop_txt}) requires Prior Approval under the "
                                "Neighbour Consultation Scheme (42-day determination)."
                            ),
                        )
                    )
            else:
                route = _escalate_uk_route(route, "permitted_development")
                proj_phrase = (
                    f"{rear_projection_m:.2f} m <= {std_limit:.1f} m"
                    if rear_projection_m > 0.0
                    else f"depth not specified; confirm <= {std_limit:.1f} m from original rear wall"
                )
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CLASS_A_STANDARD_PD",
                        category="planning",
                        severity="compliant",
                        statutory_ref="GPDO 2015 Part 1 Class A.1(f)",
                        summary=(
                            f"Single-storey rear projection ({proj_phrase} for a "
                            f"{prop_txt}) falls within standard Class A Permitted Development limits (verify no prior extensions or conditions)."
                        ),
                    )
                )

            if max_height_m > 4.0:
                route = _escalate_uk_route(route, "full_planning_required")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CLASS_A_HEIGHT",
                        category="planning",
                        severity="required",
                        statutory_ref="GPDO 2015 Part 1 Class A.1(f)(ii)",
                        summary=(
                            f"Single-storey extension height ({max_height_m:.2f} m) exceeds the 4.0 m "
                            "Permitted Development cap; Full Planning Permission required."
                        ),
                    )
                )
            if within_2m_of_boundary and eaves_height_m > 3.0:
                route = _escalate_uk_route(route, "full_planning_required")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CLASS_A_EAVES_BOUNDARY",
                        category="planning",
                        severity="required",
                        statutory_ref="GPDO 2015 Part 1 Class A.1(i)",
                        summary=(
                            f"Eaves height ({eaves_height_m:.2f} m) exceeds 3.0 m within 2.0 m of a "
                            "boundary; Full Planning Permission required."
                        ),
                    )
                )

    # 6. Side extension (Class A.1(j) & A.2(b) - dwellinghouses only)
    if "side_extension" in work_set and property_type != "flat_or_maisonette":
        if is_designated:
            route = _escalate_uk_route(route, "full_planning_required")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_A2_SIDE_DESIGNATED",
                    category="planning",
                    severity="required",
                    statutory_ref="GPDO 2015 Part 1 Class A.2(b)",
                    summary=(
                        f"Side extensions are excluded from Permitted Development on {designated_desc}; "
                        "Full Planning Permission required."
                    ),
                )
            )
        elif storeys >= 2 or max_height_m > 4.0:
            route = _escalate_uk_route(route, "full_planning_required")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_A_SIDE_HEIGHT",
                    category="planning",
                    severity="required",
                    statutory_ref="GPDO 2015 Part 1 Class A.1(j)",
                    summary=(
                        f"Side extension ({storeys} storey(s), {max_height_m:.2f} m height) exceeds single-storey "
                        "/ 4.0 m Class A PD limits; Full Planning Permission required."
                    ),
                )
            )
        elif within_2m_of_boundary and eaves_height_m > 3.0:
            route = _escalate_uk_route(route, "full_planning_required")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_A_SIDE_EAVES",
                    category="planning",
                    severity="required",
                    statutory_ref="GPDO 2015 Part 1 Class A.1(i)",
                    summary=(
                        f"Side extension eaves height ({eaves_height_m:.2f} m) exceeds 3.0 m within 2.0 m "
                        "of a boundary; Full Planning Permission required."
                    ),
                )
            )
        else:
            route = _escalate_uk_route(route, "permitted_development")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_A_SIDE_PD",
                    category="planning",
                    severity="compliant",
                    statutory_ref="GPDO 2015 Part 1 Class A.1(j)",
                    summary=(
                        "Single-storey side extension may fall under Class A PD provided its width does "
                        "not exceed 50% of the original house width and it does not project forward of the principal elevation."
                    ),
                )
            )

    # 7. Loft conversion (Class B - dwellinghouses only)
    if "loft_conversion" in work_set and property_type != "flat_or_maisonette":
        vol_limit = 40.0 if property_type == "terraced" else 50.0
        prop_txt = "terraced house" if property_type == "terraced" else f"{property_type.replace('_', '-')} house"
        if is_designated:
            route = _escalate_uk_route(route, "full_planning_required")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_B_DESIGNATED",
                    category="planning",
                    severity="required",
                    statutory_ref="GPDO 2015 Part 1 Class B.1(e)",
                    summary=(
                        f"Loft roof enlargements and dormers under Class B are NOT Permitted Development "
                        f"on {designated_desc}; Full Planning Permission required."
                    ),
                )
            )
        elif loft_added_volume_m3 > vol_limit:
            route = _escalate_uk_route(route, "full_planning_required")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_B_VOLUME_EXCEEDED",
                    category="planning",
                    severity="required",
                    statutory_ref="GPDO 2015 Part 1 Class B.1(d)",
                    summary=(
                        f"Added loft volume ({loft_added_volume_m3:.1f} m3) exceeds the {vol_limit:.0f} m3 "
                        f"Class B Permitted Development cap for a {prop_txt}; Full Planning Permission required."
                    ),
                )
            )
        else:
            route = _escalate_uk_route(route, "permitted_development")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_B_PD",
                    category="planning",
                    severity="compliant",
                    statutory_ref="GPDO 2015 Part 1 Class B.1(d)",
                    summary=(
                        f"Added loft volume ({loft_added_volume_m3:.1f} m3 <= {vol_limit:.0f} m3 for a {prop_txt}) "
                        "is within Class B Permitted Development limits (subject to no front roof slope extension, "
                        "ridge height limit, 200 mm eaves set-back, and matching materials)."
                    ),
                )
            )

    # 8. Conservatory upgrade (dwellinghouses Class A check; Part L applies to all)
    if "conservatory_upgrade" in work_set:
        if "rear_extension" not in work_set and property_type != "flat_or_maisonette":
            if rear_projection_m > (8.0 if property_type == "detached" else 6.0):
                route = _escalate_uk_route(route, "full_planning_required")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CONSERVATORY_PROJECTION",
                        category="planning",
                        severity="required",
                        statutory_ref="GPDO 2015 Part 1 Class A",
                        summary=(
                            f"Conservatory projection ({rear_projection_m:.2f} m) exceeds Class A maximum limits; "
                            "Full Planning Permission required."
                        ),
                    )
                )
            elif max_height_m > 4.0 or (within_2m_of_boundary and eaves_height_m > 3.0):
                route = _escalate_uk_route(route, "full_planning_required")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CONSERVATORY_HEIGHT",
                        category="planning",
                        severity="required",
                        statutory_ref="GPDO 2015 Part 1 Class A.1(f)/(i)",
                        summary=(
                            "Conservatory height or eaves height within 2.0 m of boundary exceeds Class A PD limits; "
                            "Full Planning Permission required."
                        ),
                    )
                )
            else:
                route = _escalate_uk_route(route, "permitted_development")
                triggers.append(
                    _make_trigger(
                        code="UK_GPDO_CONSERVATORY_UPGRADE",
                        category="planning",
                        severity="advisory",
                        statutory_ref="GPDO 2015 Part 1 Class A & Approved Document L",
                        summary=(
                            "Upgrading an existing conservatory roof or opening into the house is normally "
                            "Class A PD (check prior conditions), but removing thermal separation doors triggers full Part L Building Regulations."
                        ),
                    )
                )
        else:
            triggers.append(
                _make_trigger(
                    code="UK_CONSERVATORY_PART_L",
                    category="building_control",
                    severity="advisory",
                    statutory_ref="Building Regulations Approved Document L",
                    summary=(
                        "Conservatory upgrade removing external-grade separating doors or adding fixed heating "
                        "removes the Building Regulations conservatory exemption (full Part L compliance required)."
                    ),
                )
            )

    # 9. Garden outbuilding (Class E - dwellinghouses only)
    if "garden_outbuilding" in work_set and property_type != "flat_or_maisonette":
        if listed_building:
            route = _escalate_uk_route(route, "full_planning_required")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_E_LISTED",
                    category="planning",
                    severity="required",
                    statutory_ref="GPDO 2015 Part 1 Class E.1(g)",
                    summary=(
                        "Outbuildings within the curtilage of a listed building are excluded from Class E "
                        "Permitted Development; Full Planning Permission and Listed Building Consent required."
                    ),
                )
            )
        elif (within_2m_of_boundary and max_height_m > 2.5) or max_height_m > 4.0 or eaves_height_m > 2.5:
            route = _escalate_uk_route(route, "full_planning_required")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_E_HEIGHT",
                    category="planning",
                    severity="required",
                    statutory_ref="GPDO 2015 Part 1 Class E.1(e)",
                    summary=(
                        f"Garden outbuilding height ({max_height_m:.2f} m, eaves {eaves_height_m:.2f} m) exceeds "
                        "Class E PD limits (max 2.5 m overall within 2.0 m of boundary, max 2.5 m eaves, max 4.0 m dual-pitched); Full Planning Permission required."
                    ),
                )
            )
        elif is_designated:
            route = _escalate_uk_route(route, "full_planning_likely")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_E_DESIGNATED",
                    category="planning",
                    severity="likely",
                    statutory_ref="GPDO 2015 Part 1 Class E.2 / E.3",
                    summary=(
                        f"On {designated_desc}, Class E prohibits outbuildings to the side of the house and "
                        "caps footprint at 10 m2 beyond 20 m in National Parks/AONBs; verify siting with LPA."
                    ),
                )
            )
        else:
            route = _escalate_uk_route(route, "permitted_development")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_CLASS_E_PD",
                    category="planning",
                    severity="compliant",
                    statutory_ref="GPDO 2015 Part 1 Class E",
                    summary=(
                        "Garden outbuilding appears within Class E PD height limits (must remain incidental "
                        "to enjoyment of the dwellinghouse, not self-contained sleeping accommodation)."
                    ),
                )
            )

    # 10. External window or door
    if "external_window_or_door" in work_set:
        if not listed_building and property_type != "flat_or_maisonette":
            route = _escalate_uk_route(route, "permitted_development")
            triggers.append(
                _make_trigger(
                    code="UK_GPDO_OPENINGS",
                    category="planning",
                    severity="advisory" if is_designated else "compliant",
                    statutory_ref="GPDO 2015 Part 1 Class A.3",
                    summary=(
                        "Replacement or new external windows/doors are normally Class A PD if materials match "
                        "existing and upper-floor side windows are obscure-glazed and non-opening below 1.7 m"
                        + (f" (verify {designated_desc} design controls)." if is_designated else ".")
                    ),
                )
            )

    # 11. ADU or conversion (self-contained unit / annexe / flat conversion)
    if "adu_or_conversion" in work_set:
        route = _escalate_uk_route(route, "full_planning_required")
        triggers.append(
            _make_trigger(
                code="UK_CHANGE_OF_USE_ADU",
                category="planning",
                severity="required",
                statutory_ref="Town and Country Planning Act 1990, s.55",
                summary=(
                    "Creating a separate self-contained residential unit, flat conversion, or independent "
                    "annexe falls outside householder PD and requires Full Planning Permission."
                ),
            )
        )

    # 12. Conservation Area / AONB general advisory when external works remain PD
    if is_designated and has_external and route == "permitted_development":
        triggers.append(
            _make_trigger(
                code="UK_DESIGNATED_LAND_MATERIALS",
                category="heritage",
                severity="advisory",
                statutory_ref="GPDO 2015 Article 2(3) & Class A.2/A.3",
                summary=(
                    f"Property lies in {designated_desc}: external cladding is excluded from PD, matching "
                    "materials are required, and local Article 4 directions must be checked before starting."
                ),
            )
        )

    # 13. Internal-only works on unlisted dwelling
    if not has_external and work_set and not listed_building:
        triggers.append(
            _make_trigger(
                code="UK_INTERNAL_WORKS_NO_PLANNING",
                category="planning",
                severity="compliant",
                statutory_ref="Town and Country Planning Act 1990, s.55(2)(a)",
                summary=(
                    "Purely internal works to an unlisted dwelling generally do not require planning "
                    "permission, but Building Regulations and Party Wall requirements still apply."
                ),
            )
        )

    # Compute final status label
    label = _UK_ROUTE_LABELS[route]
    has_prior_approval_trig = any(t["code"] == "UK_GPDO_CLASS_A_PRIOR_APPROVAL" for t in triggers)
    if listed_building and route == "full_planning_required":
        label = "Full Planning & Listed Building Consent"
    elif listed_building and route == "full_planning_likely":
        label = "Listed Building Consent & Likely Full Planning"
    elif listed_building and route == "listed_building_consent_required":
        label = (
            "Listed Building Consent & Prior Approval"
            if has_prior_approval_trig
            else "Listed Building Consent Required"
        )

    return route, label, triggers


def _screen_uk_devolved(
    jurisdiction: str,
    property_type: str,
    works: list[str],
    rear_projection_m: float,
    storeys: int,
    max_height_m: float,
    curtilage_coverage_pct: float,
    listed_building: bool,
    conservation_area: bool,
    article_4_direction: bool,
    aonb_or_national_park: bool,
) -> tuple[str, str, list[dict[str, str]]]:
    """Evaluate Scotland, Wales, or Northern Ireland with explicit nation-specific frameworks."""
    triggers: list[dict[str, str]] = []
    route = "no_planning_required"
    work_set = set(works)
    has_external = bool(work_set & EXTERNAL_WORKS)
    has_footprint = bool(work_set & FOOTPRINT_WORKS)
    is_designated = conservation_area or aonb_or_national_park

    if jurisdiction == "UK_SCOTLAND":
        triggers.append(
            _make_trigger(
                code="UK_SCOTLAND_FRAMEWORK",
                category="nation_framework",
                severity="advisory",
                statutory_ref="Town & Country Planning (GPDO) (Scotland) Order 1992 & Building (Scotland) Act 2003",
                summary=(
                    "Scotland operates a separate planning order and Building Warrant regime: do NOT "
                    "assume England GPDO 2015 limits (no England 6 m / 8 m Prior Approval scheme). "
                    "A Scottish Building Warrant MUST be granted BEFORE regulated work starts on site."
                ),
            )
        )
        lbc_ref = "Planning (Listed Buildings and Conservation Areas) (Scotland) Act 1997"
    elif jurisdiction == "UK_WALES":
        triggers.append(
            _make_trigger(
                code="UK_WALES_FRAMEWORK",
                category="nation_framework",
                severity="advisory",
                statutory_ref="Town & Country Planning (GPDO) Order 1995 (as amended for Wales)",
                summary=(
                    "Wales uses the Welsh-amended GPDO 1995 and Welsh Approved Documents: England's "
                    "2015 GPDO and Larger Home Extension (6 m / 8 m) Prior Approval scheme do NOT apply. "
                    "Verify Welsh householder PD rules with your Welsh Local Planning Authority."
                ),
            )
        )
        lbc_ref = "Historic Environment (Wales) Act 2023"
    else:
        triggers.append(
            _make_trigger(
                code="UK_NI_FRAMEWORK",
                category="nation_framework",
                severity="advisory",
                statutory_ref="Planning Act (Northern Ireland) 2011 & GPDO (Northern Ireland) 2015",
                summary=(
                    "Northern Ireland is governed by the Planning Act (NI) 2011, GPDO (NI) 2015, and "
                    "District Council Building Control: do NOT assume England GPDO 2015 limits. "
                    "Verify householder PD rules and local designations directly with your NI District Council."
                ),
            )
        )
        lbc_ref = "Planning Act (Northern Ireland) 2011 (Listed Building Consent)"

    if listed_building:
        route = _escalate_uk_route(route, "listed_building_consent_required")
        triggers.append(
            _make_trigger(
                code=f"{jurisdiction}_LBC",
                category="heritage",
                severity="required",
                statutory_ref=lbc_ref,
                summary=(
                    "Listed Building Consent (LBC) is required for internal or external alterations "
                    "affecting special architectural or historic interest."
                ),
            )
        )

    if property_type == "flat_or_maisonette" and has_external:
        route = _escalate_uk_route(route, "full_planning_required")
        triggers.append(
            _make_trigger(
                code=f"{jurisdiction}_FLAT_NO_PD",
                category="planning",
                severity="required",
                statutory_ref=f"{JURISDICTION_LABELS[jurisdiction]} Householder Planning Order",
                summary=(
                    "Flats, tenements, and maisonettes do not have standard householder extension PD "
                    "rights; Full Planning Permission (and title/lease consent) is required."
                ),
            )
        )

    if "adu_or_conversion" in work_set:
        route = _escalate_uk_route(route, "full_planning_required")
        triggers.append(
            _make_trigger(
                code=f"{jurisdiction}_ADU_CONVERSION",
                category="planning",
                severity="required",
                statutory_ref=f"{JURISDICTION_LABELS[jurisdiction]} Planning Legislation",
                summary="Creating a separate residential unit or conversion requires Full Planning Permission.",
            )
        )

    if has_footprint and curtilage_coverage_pct > 50.0:
        route = _escalate_uk_route(route, "full_planning_required")
        triggers.append(
            _make_trigger(
                code=f"{jurisdiction}_CURTILAGE_50PCT",
                category="planning",
                severity="required",
                statutory_ref=f"{JURISDICTION_LABELS[jurisdiction]} Householder PD Order",
                summary=(
                    f"Proposed curtilage coverage ({curtilage_coverage_pct:.1f}%) exceeds 50%; "
                    "Full Planning Permission is required."
                ),
            )
        )

    if article_4_direction and has_external:
        route = _escalate_uk_route(route, "full_planning_likely")
        triggers.append(
            _make_trigger(
                code=f"{jurisdiction}_ARTICLE_4",
                category="planning",
                severity="likely",
                statutory_ref="Article 4 Direction",
                summary="Article 4 Direction restricts PD rights; Full Planning Permission is likely required.",
            )
        )

    if is_designated and has_external:
        route = _escalate_uk_route(route, "full_planning_likely")
        triggers.append(
            _make_trigger(
                code=f"{jurisdiction}_DESIGNATED_LAND",
                category="heritage",
                severity="likely",
                statutory_ref=f"{JURISDICTION_LABELS[jurisdiction]} Conservation / Designated Land Rules",
                summary=(
                    "Conservation Area, National Park, AONB, or National Scenic Area status heavily "
                    "restricts householder PD; Full Planning Permission is likely required."
                ),
            )
        )

    if "rear_extension" in work_set:
        # Without England's Larger Home Prior Approval scheme, projections > 4m detached / > 3m attached generally need Full Planning
        indicative_limit = 4.0 if property_type == "detached" else 3.0
        if rear_projection_m > indicative_limit or storeys >= 2 or max_height_m > 4.0:
            route = _escalate_uk_route(route, "full_planning_likely")
            triggers.append(
                _make_trigger(
                    code=f"{jurisdiction}_REAR_EXT_VERIFY",
                    category="planning",
                    severity="likely",
                    statutory_ref=f"{JURISDICTION_LABELS[jurisdiction]} Householder PD Rules",
                    summary=(
                        f"Rear extension ({rear_projection_m:.2f} m, {storeys} storey(s), {max_height_m:.2f} m height) "
                        "likely exceeds local householder PD thresholds without England's Prior Approval scheme; "
                        "verify exact nation limits and boundary rules with the Local Planning Authority."
                    ),
                )
            )
        else:
            route = _escalate_uk_route(route, "verify_nation_rules")

    if has_external and route == "no_planning_required":
        route = _escalate_uk_route(route, "verify_nation_rules")
        triggers.append(
            _make_trigger(
                code=f"{jurisdiction}_VERIFY_LOCAL_PD",
                category="planning",
                severity="advisory",
                statutory_ref=f"{JURISDICTION_LABELS[jurisdiction]} Local Planning Authority",
                summary=(
                    f"External works may qualify under local {JURISDICTION_LABELS[jurisdiction]} Permitted "
                    "Development rules, but exact dimensional, boundary, and roof limits must be verified "
                    "against that nation's order rather than England GPDO 2015."
                ),
            )
        )

    label = _UK_ROUTE_LABELS[route]
    if listed_building and route == "full_planning_required":
        label = "Full Planning & Listed Building Consent"
    elif listed_building and route == "full_planning_likely":
        label = "LBC & Likely Full Planning (Verify Nation)"
    elif jurisdiction == "UK_SCOTLAND" and route == "no_planning_required" and work_set:
        label = "No Planning Likely (Building Warrant Req.)"

    return route, label, triggers


def _screen_us(
    property_type: str,
    works: list[str],
    rear_projection_m: float,
    storeys: int,
    max_height_m: float,
    curtilage_coverage_pct: float,
    listed_building: bool,
    us_hoa: bool,
    us_historic_district: bool,
) -> tuple[str, str, list[dict[str, str]]]:
    """Evaluate US municipal zoning, IRC building permit, HOA ARC, and Historic Preservation triggers."""
    triggers: list[dict[str, str]] = []
    work_set = set(works)
    has_external = bool(work_set & EXTERNAL_WORKS)
    has_footprint = bool(work_set & FOOTPRINT_WORKS)
    historic = us_historic_district or listed_building

    if not work_set:
        return "no_permit_indicated", _US_ROUTE_LABELS["no_permit_indicated"], triggers

    # Municipal Building Permit (IRC)
    triggers.append(
        _make_trigger(
            code="US_IRC_BUILDING_PERMIT",
            category="building_control",
            severity="required",
            statutory_ref="International Residential Code (IRC) / Local Building Department",
            summary=(
                "Municipal Building Permit and staged inspections are generally required for structural "
                "changes, additions, ADUs, and trade alterations (confirm local adoption edition and minor-work exemptions)."
            ),
        )
    )

    # Structural Engineering PE stamp
    if work_set & {
        "internal_structural_wall",
        "rear_extension",
        "side_extension",
        "loft_conversion",
        "adu_or_conversion",
    }:
        triggers.append(
            _make_trigger(
                code="US_STRUCTURAL_PE_STAMP",
                category="building_control",
                severity="required",
                statutory_ref="IRC Chapter 3 & State Professional Engineer Licensing",
                summary=(
                    "Licensed Structural Engineer (PE) stamped drawings and load calculations are typically "
                    "required for load-bearing wall removals, structural additions, loft framing, or ADUs."
                ),
            )
        )

    # Zoning Setback / Lot Coverage / ADU Ordinance
    if has_footprint or "loft_conversion" in work_set:
        proj_note = (
            f" Proposed rear projection ({rear_projection_m:.1f} m) must satisfy rear-yard setback minimums."
            if rear_projection_m > 0.0 and "rear_extension" in work_set
            else ""
        )
        lot_note = (
            f" Declared lot coverage ({curtilage_coverage_pct:.1f}%) requires close review against local maximum lot-coverage and impervious-surface caps."
            if curtilage_coverage_pct > 40.0
            else ""
        )
        triggers.append(
            _make_trigger(
                code="US_ZONING_SETBACK_LOT_COVERAGE",
                category="zoning",
                severity="required",
                statutory_ref="Local Municipal Zoning Ordinance (Setbacks / FAR / Lot Coverage)",
                summary=(
                    f"Zoning plan check required for rear/side yard setbacks, maximum height ({max_height_m:.1f} m, "
                    f"{storeys} storey(s)), Floor Area Ratio (FAR), and lot coverage.{proj_note}{lot_note}"
                ),
            )
        )

    if "adu_or_conversion" in work_set:
        triggers.append(
            _make_trigger(
                code="US_ADU_ZONING_UTILITIES",
                category="zoning",
                severity="required",
                statutory_ref="Local & State ADU Ordinance / IRC Dwelling Unit Separation",
                summary=(
                    "Accessory Dwelling Unit (ADU) or conversion triggers ADU zoning rules (size cap, "
                    "owner-occupancy/parking, utility metering/impact fees) plus IRC fire-separation and egress standards."
                ),
            )
        )

    # Trade & Energy Code summary trigger
    trade_codes: list[str] = []
    if work_set & {"mep_rewire_or_bathroom", "rear_extension", "side_extension", "loft_conversion", "conservatory_upgrade", "garden_outbuilding", "adu_or_conversion"}:
        trade_codes.append("NEC Electrical")
    if work_set & {"mep_rewire_or_bathroom", "rear_extension", "side_extension", "loft_conversion", "adu_or_conversion"}:
        trade_codes.append("IPC Plumbing")
    if work_set & {"mep_rewire_or_bathroom", "rear_extension", "side_extension", "loft_conversion", "conservatory_upgrade", "adu_or_conversion"}:
        trade_codes.append("IMC Mechanical")
    if work_set & {"rear_extension", "side_extension", "loft_conversion", "conservatory_upgrade", "external_window_or_door", "adu_or_conversion"}:
        trade_codes.append("IECC Energy Code")
    if trade_codes:
        triggers.append(
            _make_trigger(
                code="US_TRADE_AND_ENERGY_CODES",
                category="building_control",
                severity="required",
                statutory_ref=", ".join(trade_codes),
                summary=(
                    f"Separate municipal trade permits and energy compliance apply ({', '.join(trade_codes)}); "
                    "check whether licensed trade pull-permits and REScheck calculations are required."
                ),
            )
        )

    # HOA Architectural Review Committee
    if us_hoa:
        triggers.append(
            _make_trigger(
                code="US_HOA_ARC",
                category="hoa",
                severity="required" if has_external else "likely",
                statutory_ref="HOA Covenants, Conditions & Restrictions (CC&Rs)",
                summary=(
                    "HOA Architectural Review Committee (ARC) written approval is required independently of "
                    "municipal permits for exterior changes, additions, outbuildings, windows, or ADUs (check state ADU override laws)."
                ),
            )
        )

    # Historic Preservation Commission
    if historic:
        triggers.append(
            _make_trigger(
                code="US_HISTORIC_PRESERVATION",
                category="heritage",
                severity="required",
                statutory_ref="Local Historic Preservation Commission (Certificate of Appropriateness)",
                summary=(
                    "Historic Preservation Commission (HPC) review and a Certificate of Appropriateness (COA) "
                    "are required before the municipal building department will issue permits for exterior or landmark alterations."
                ),
            )
        )

    # Condo / Co-op board notice
    if property_type == "flat_or_maisonette":
        triggers.append(
            _make_trigger(
                code="US_CONDO_COOP_BOARD",
                category="hoa",
                severity="required",
                statutory_ref="Condo Association / Co-op Alteration Agreement",
                summary=(
                    "Condo or co-op board alteration agreement, contractor insurance certificates, and "
                    "managing-agent sign-off are required in addition to municipal permits."
                ),
            )
        )

    # Determine US route & status label
    if historic:
        route = "historic_and_permit_required"
        label = "Historic COA + Zoning & Permit" if (has_footprint or "loft_conversion" in work_set) else "Historic COA & Building Permit"
    elif has_footprint or "loft_conversion" in work_set or us_hoa:
        route = "zoning_and_permit_required"
        label = "Zoning, HOA ARC & Building Permit" if us_hoa else "Zoning Review & Building Permit"
    else:
        route = "building_permit_required"
        label = _US_ROUTE_LABELS[route]

    return route, label, triggers


def _estimate_lead_time_weeks(
    jurisdiction: str,
    planning_route: str,
    listed_building: bool,
    party_wall: dict[str, Any],
    building_control: dict[str, Any],
    us_hoa: bool,
    us_historic_district: bool,
) -> dict[str, int]:
    """Compute realistic statutory pre-construction lead times in weeks (min, typical, max)."""
    if jurisdiction == "US":
        if planning_route == "no_permit_indicated":
            return {"min": 0, "typical": 0, "max": 2}
        if planning_route == "building_permit_required":
            lo, typ, hi = 2, 5, 10
        else:
            lo, typ, hi = 6, 12, 22
        if us_hoa:
            typ += 2
            hi += 6
        if us_historic_district or listed_building:
            lo = max(lo, 8)
            typ += 4
            hi += 10
        return {"min": lo, "typical": typ, "max": hi}

    # UK nations
    route_bands: dict[str, tuple[int, int, int]] = {
        "no_planning_required": (0, 0, 2),
        "permitted_development": (4, 8, 12),
        "verify_nation_rules": (6, 10, 16),
        "prior_approval_required": (6, 8, 12),
        "listed_building_consent_required": (10, 14, 24),
        "full_planning_likely": (8, 12, 18),
        "full_planning_required": (8, 12, 18),
    }
    lo, typ, hi = route_bands.get(planning_route, (4, 8, 14))

    if listed_building:
        lo = max(lo, 10)
        typ = max(typ, 14)
        hi = max(hi, 24)

    if building_control.get("required"):
        if jurisdiction == "UK_SCOTLAND":
            # Scottish Building Warrant must be granted before work starts
            lo = max(lo, 6)
            typ = max(typ, 10)
            hi = max(hi, 16)
            if planning_route not in {"no_planning_required"}:
                lo = max(lo, 10)
                typ = max(typ, 16)
                hi = max(hi, 26)
        else:
            lo = max(lo, 2)
            typ = max(typ, 5)
            hi = max(hi, 8)

    if party_wall.get("triggered"):
        notice_mo = int(party_wall.get("min_notice_months", 0))
        if notice_mo >= 2:
            lo = max(lo, 9)
            typ = max(typ, 12)
            hi = max(hi, 18)
        elif notice_mo >= 1:
            lo = max(lo, 5)
            typ = max(typ, 8)
            hi = max(hi, 14)

    return {"min": lo, "typical": max(lo, typ), "max": max(lo, typ, hi)}


def _recommend_professionals(
    jurisdiction: str,
    property_type: str,
    works: list[str],
    planning_route: str,
    listed_building: bool,
    conservation_area: bool,
    party_wall: dict[str, Any],
    building_control: dict[str, Any],
    us_hoa: bool,
    us_historic_district: bool,
) -> list[str]:
    """Assemble tailored list of professionals to brief before construction."""
    work_set = set(works)
    profs: list[str] = []

    if jurisdiction == "US":
        if work_set & {
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "adu_or_conversion",
            "conservatory_upgrade",
        } or us_historic_district or listed_building:
            profs.append("Licensed Architect (AIA) or Residential Designer")
        if work_set & {
            "internal_structural_wall",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "adu_or_conversion",
        }:
            profs.append("Licensed Structural Engineer (PE)")
        if us_historic_district or listed_building:
            profs.append("Historic Preservation Consultant")
        if building_control.get("required"):
            profs.append("Municipal Building & Zoning Department")
        if work_set & {
            "mep_rewire_or_bathroom",
            "rear_extension",
            "side_extension",
            "loft_conversion",
            "adu_or_conversion",
            "garden_outbuilding",
        }:
            profs.append("Licensed Trade Contractors (Electrical / Plumbing / HVAC)")
        if us_hoa or property_type == "flat_or_maisonette":
            profs.append("HOA / Condo Association ARC & Real Estate Attorney")
        return _dedupe_preserve(profs)

    # UK nations
    if listed_building or (conservation_area and (work_set & EXTERNAL_WORKS)):
        profs.append("Conservation Architect (RIBA / ARB) or Heritage Consultant")
    elif planning_route != "no_planning_required" or (work_set & EXTERNAL_WORKS):
        profs.append("Architect (ARB / RIBA) or Planning Consultant (RTPI)")

    if work_set & {
        "internal_structural_wall",
        "rear_extension",
        "side_extension",
        "loft_conversion",
        "conservatory_upgrade",
        "adu_or_conversion",
    }:
        if jurisdiction == "UK_SCOTLAND":
            profs.append("Chartered Structural Engineer (SER Approved Certifier of Design)")
        else:
            profs.append("Chartered Structural Engineer (IStructE / ICE)")

    if party_wall.get("triggered"):
        profs.append("Party Wall Surveyor (RICS / FPWS)")

    if building_control.get("required"):
        if jurisdiction == "UK_SCOTLAND":
            profs.append("Local Authority Building Standards Verifier")
        elif jurisdiction == "UK_NI":
            profs.append("District Council Building Control Officer")
        else:
            profs.append("Building Control Body (LABC or Registered Approver)")

    if work_set & {
        "mep_rewire_or_bathroom",
        "external_window_or_door",
        "rear_extension",
        "side_extension",
        "loft_conversion",
        "garden_outbuilding",
        "adu_or_conversion",
    }:
        if jurisdiction == "UK_SCOTLAND":
            profs.append("Approved Certifier of Construction (SELECT / NICEIC / SNIPEF)")
        else:
            profs.append("Competent Person Trades (Part P NICEIC/NAPIT, FENSA/CERTASS)")

    if property_type == "flat_or_maisonette" or (
        jurisdiction in {"UK_SCOTLAND", "UK_NI"} and any("title" in n.lower() for n in party_wall.get("notes", []))
    ):
        profs.append("Property Solicitor (Lease / Title Deeds & Covenants)")

    return _dedupe_preserve(profs)


def _build_checklist(
    jurisdiction: str,
    property_type: str,
    works: list[str],
    planning_route: str,
    listed_building: bool,
    article_4_direction: bool,
    party_wall: dict[str, Any],
    building_control: dict[str, Any],
    us_hoa: bool,
    us_historic_district: bool,
) -> list[str]:
    """Produce ordered pre-submission action checklist tailored to the screened scope."""
    work_set = set(works)
    items: list[str] = []

    if jurisdiction == "US":
        items.append(
            "Verify parcel zoning district, setbacks, lot coverage, FAR, and prior permits with the municipal Planning & Zoning department."
        )
        if us_historic_district or listed_building:
            items.append(
                "Submit exterior/landmark plans to the Historic Preservation Commission for a Certificate of Appropriateness (COA) prior to permit issuance."
            )
        if us_hoa:
            items.append(
                "Submit architectural drawings, finishes, and site plan to the HOA Architectural Review Committee (ARC) for written CC&R approval."
            )
        if building_control.get("required"):
            items.append(
                "Prepare permit plan set (architectural plans, PE-stamped structural calculations if applicable, REScheck IECC energy report) and obtain Building & Trade Permits BEFORE starting work."
            )
        if property_type == "flat_or_maisonette":
            items.append(
                "Execute the Condo Association or Co-op Board Alteration Agreement and file contractor Certificates of Insurance."
            )
        items.append(
            "Call 811 before any excavation, confirm utility locates, and notify your homeowner insurance carrier prior to construction."
        )
        return items

    # UK nations
    items.append(
        "Check the Local Planning Authority register for earlier planning permissions, restrictive conditions (removed PD rights or parking conditions), Article 4 directions, and heritage/tree constraints."
    )

    if listed_building:
        items.append(
            "Prepare a Heritage Impact Assessment and obtain Listed Building Consent (LBC) BEFORE altering any internal or external historic fabric."
        )

    if planning_route == "full_planning_required":
        items.append(
            "Commission measured existing/proposed drawings and submit a Full Householder Planning Application to the LPA (allow 8+ weeks from validation)."
        )
    elif planning_route == "full_planning_likely":
        items.append(
            "Verify local restrictions (Article 4 / designated land / nation rules) via LPA pre-application enquiry and prepare for a Full Planning Application."
        )
    elif planning_route == "prior_approval_required":
        items.append(
            "Submit a Larger Home Extension Prior Approval notification (Neighbour Consultation Scheme, 42-day determination) before committing to construction orders."
        )
    elif planning_route == "permitted_development":
        items.append(
            "Apply for a Lawful Development Certificate (LDC) before starting to obtain formal written confirmation of Permitted Development status for future conveyancing."
        )
    elif planning_route == "verify_nation_rules":
        items.append(
            f"Confirm exact householder Permitted Development rules directly against {JURISDICTION_LABELS[jurisdiction]} guidance and the local authority register (do not rely on England GPDO 2015 limits)."
        )

    if article_4_direction:
        items.append(
            "Obtain and read the full text of the Article 4 Direction map and schedule to confirm which PD classes are withdrawn."
        )

    if jurisdiction == "UK_SCOTLAND" and building_control.get("required"):
        items.append(
            "Submit structural/architectural drawings and obtain a granted Scottish Building Warrant from the Local Authority Verifier BEFORE starting regulated works on site."
        )
    elif building_control.get("required"):
        items.append(
            "Submit a Building Regulations application (Full Plans recommended over Building Notice for structural/extension works) and coordinate structural calculations and fire/ventilation/thermal details."
        )

    if party_wall.get("triggered"):
        notice_mo = int(party_wall.get("min_notice_months", 1))
        items.append(
            f"Serve formal Party Wall etc. Act 1996 notices at least {notice_mo} month{'s' if notice_mo != 1 else ''} before notifiable work starts and budget for a Schedule of Condition / Party Wall Award if neighbours dissent."
        )
    elif jurisdiction == "UK_SCOTLAND":
        items.append(
            "Review Scottish title deeds and Tenements Act obligations with a solicitor before cutting into any mutual gable or excavating near a boundary."
        )

    if work_set & {"rear_extension", "side_extension", "conservatory_upgrade", "adu_or_conversion"}:
        items.append(
            "Check water undertaker asset maps for public sewers within 3.0 m of proposed foundations (a Build Over Agreement may be required)."
        )

    if property_type == "flat_or_maisonette":
        items.append(
            "Review lease covenants and secure a written Licence to Alter from the freeholder or management company before instructing contractors."
        )

    items.append(
        "Notify buildings insurance provider and mortgage lender (where required) before structural or extension works commence."
    )
    return items


def screen_consents(params: dict[str, Any] | None) -> dict[str, Any]:
    """Run deterministic UK / US Planning, Party Wall, and Building Consents pre-screening.

    Args:
        params: Structured work parameters dictionary (partial dicts supported
            with safe defaults).

    Returns:
        JSON-serialisable dictionary containing statutory route verdict,
        triggers, Party Wall status, Building Control parts/codes, statutory
        lead times, recommended professionals, checklist, and explicit caveat.
    """
    if params is None:
        raw: dict[str, Any] = {}
    elif isinstance(params, dict):
        raw = params
    else:
        raise ValueError(f"params must be a dict or None, got {type(params).__name__}.")

    jurisdiction = _normalise_jurisdiction(raw.get("jurisdiction"))
    property_type = _normalise_property_type(raw.get("property_type"))
    works = _normalise_works(raw.get("works"))

    rear_projection_m = _parse_non_negative_float(raw, "rear_projection_m", 0.0)
    storeys = _parse_storeys(raw)
    max_height_m = _parse_non_negative_float(raw, "max_height_m", 3.0)
    eaves_height_m = _parse_non_negative_float(raw, "eaves_height_m", 2.8)
    within_2m_of_boundary = _parse_bool(raw, "within_2m_of_boundary", False)
    loft_added_volume_m3 = _parse_non_negative_float(raw, "loft_added_volume_m3", 0.0)
    curtilage_coverage_pct = _parse_percentage(raw, "curtilage_coverage_pct", 20.0)

    listed_building = _parse_bool(raw, "listed_building", False)
    conservation_area = _parse_bool(raw, "conservation_area", False)
    article_4_direction = _parse_bool(raw, "article_4_direction", False)
    aonb_or_national_park = _parse_bool(raw, "aonb_or_national_park", False)

    cuts_into_party_wall = _parse_bool(raw, "cuts_into_party_wall", False)
    excavation_within_3m_of_neighbour = _parse_bool(raw, "excavation_within_3m_of_neighbour", False)
    excavation_within_6m_deep = _parse_bool(raw, "excavation_within_6m_deep", False)
    builds_on_boundary_line = _parse_bool(raw, "builds_on_boundary_line", False)

    us_hoa = _parse_bool(raw, "us_hoa", False)
    us_historic_district = _parse_bool(raw, "us_historic_district", False)

    project_name_raw = raw.get("project_name") or raw.get("house_name") or ""
    project_name = str(project_name_raw).strip()

    # 1. Planning / Zoning screening
    if jurisdiction == "UK_ENGLAND":
        planning_route, planning_status_label, triggers = _screen_uk_england(
            property_type=property_type,
            works=works,
            rear_projection_m=rear_projection_m,
            storeys=storeys,
            max_height_m=max_height_m,
            eaves_height_m=eaves_height_m,
            within_2m_of_boundary=within_2m_of_boundary,
            loft_added_volume_m3=loft_added_volume_m3,
            curtilage_coverage_pct=curtilage_coverage_pct,
            listed_building=listed_building,
            conservation_area=conservation_area,
            article_4_direction=article_4_direction,
            aonb_or_national_park=aonb_or_national_park,
        )
    elif jurisdiction in {"UK_SCOTLAND", "UK_WALES", "UK_NI"}:
        planning_route, planning_status_label, triggers = _screen_uk_devolved(
            jurisdiction=jurisdiction,
            property_type=property_type,
            works=works,
            rear_projection_m=rear_projection_m,
            storeys=storeys,
            max_height_m=max_height_m,
            curtilage_coverage_pct=curtilage_coverage_pct,
            listed_building=listed_building,
            conservation_area=conservation_area,
            article_4_direction=article_4_direction,
            aonb_or_national_park=aonb_or_national_park,
        )
    else:
        planning_route, planning_status_label, triggers = _screen_us(
            property_type=property_type,
            works=works,
            rear_projection_m=rear_projection_m,
            storeys=storeys,
            max_height_m=max_height_m,
            curtilage_coverage_pct=curtilage_coverage_pct,
            listed_building=listed_building,
            us_hoa=us_hoa,
            us_historic_district=us_historic_district,
        )

    # 2. Party Wall screening
    party_wall = _evaluate_party_wall(
        jurisdiction=jurisdiction,
        property_type=property_type,
        works=works,
        cuts_into_party_wall=cuts_into_party_wall,
        excavation_within_3m_of_neighbour=excavation_within_3m_of_neighbour,
        excavation_within_6m_deep=excavation_within_6m_deep,
        builds_on_boundary_line=builds_on_boundary_line,
    )
    if party_wall["triggered"]:
        sec_names = ", ".join(s["section"] for s in party_wall["sections"])
        notice_mo = party_wall["min_notice_months"]
        triggers.append(
            _make_trigger(
                code="UK_PARTY_WALL_ACT_1996",
                category="party_wall",
                severity="required",
                statutory_ref=f"Party Wall etc. Act 1996 ({sec_names})",
                summary=(
                    f"Party Wall notice required ({sec_names}): serve Adjoining Owners at least "
                    f"{notice_mo} month{'s' if notice_mo != 1 else ''} before notifiable works start."
                ),
            )
        )

    # 3. Building Control / Technical Code screening
    building_control = _evaluate_building_control(
        jurisdiction=jurisdiction,
        works=works,
        storeys=storeys,
    )

    # 4. Lead time, professionals, and checklist
    statutory_lead_time_weeks = _estimate_lead_time_weeks(
        jurisdiction=jurisdiction,
        planning_route=planning_route,
        listed_building=listed_building,
        party_wall=party_wall,
        building_control=building_control,
        us_hoa=us_hoa,
        us_historic_district=us_historic_district,
    )
    recommended_professionals = _recommend_professionals(
        jurisdiction=jurisdiction,
        property_type=property_type,
        works=works,
        planning_route=planning_route,
        listed_building=listed_building,
        conservation_area=conservation_area,
        party_wall=party_wall,
        building_control=building_control,
        us_hoa=us_hoa,
        us_historic_district=us_historic_district,
    )
    checklist = _build_checklist(
        jurisdiction=jurisdiction,
        property_type=property_type,
        works=works,
        planning_route=planning_route,
        listed_building=listed_building,
        article_4_direction=article_4_direction,
        party_wall=party_wall,
        building_control=building_control,
        us_hoa=us_hoa,
        us_historic_district=us_historic_district,
    )

    report: dict[str, Any] = {
        "jurisdiction": jurisdiction,
        "property_type": property_type,
        "works": works,
        "listed_building_consent_required": bool(listed_building and jurisdiction != "US"),
        "planning_route": planning_route,
        "planning_status_label": planning_status_label,
        "triggers": triggers,
        "party_wall": party_wall,
        "building_control": building_control,
        "statutory_lead_time_weeks": statutory_lead_time_weeks,
        "recommended_professionals": recommended_professionals,
        "checklist": checklist,
        "caveat": CONSENTS_CAVEAT,
    }
    if project_name:
        report["project_name"] = project_name
    return report


# ---------------------------------------------------------------------------
# Architectural Editorial SVG Renderer (1120x680)
# ---------------------------------------------------------------------------

def _truncate(text: str, max_len: int) -> str:
    clean = " ".join(str(text).replace("\u2014", "-").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max(0, max_len - 3)].rstrip() + "..."


def _wrap_text(text: str, max_chars: int) -> list[str]:
    clean = " ".join(str(text).replace("\u2014", "-").split())
    if not clean:
        return []
    words = clean.split(" ")
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= max_chars:
            current = f"{current} {word}"
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _route_colour(planning_route: str) -> str:
    if planning_route in {
        "full_planning_required",
        "listed_building_consent_required",
        "historic_and_permit_required",
    }:
        return TERRACOTTA
    if planning_route in {
        "prior_approval_required",
        "full_planning_likely",
        "verify_nation_rules",
        "zoning_and_permit_required",
        "building_permit_required",
    }:
        return AMBER
    return PASS_GREEN


def _severity_colour(severity: str) -> str:
    low = str(severity).lower()
    if low == "required":
        return TERRACOTTA
    if low in {"likely", "advisory"}:
        return AMBER
    return PASS_GREEN


def render_consents_svg(report: dict[str, Any]) -> str:
    """Render an architectural editorial SVG summary card and decision flowchart (1120x680).

    Args:
        report: Dictionary returned by `screen_consents(...)`.

    Returns:
        Well-formed UTF-8 SVG document string (`1120x680`).
    """
    if not isinstance(report, dict) or "jurisdiction" not in report or "planning_route" not in report:
        raise ValueError("report must be a consents screening dictionary produced by screen_consents().")

    width = 1120
    height = 680

    jurisdiction = str(report.get("jurisdiction", "UK_ENGLAND"))
    property_type = str(report.get("property_type", "semi_detached"))
    works = list(report.get("works", []))
    planning_route = str(report.get("planning_route", "no_planning_required"))
    planning_label = str(report.get("planning_status_label", planning_route.replace("_", " ").title()))
    triggers = list(report.get("triggers", []))
    party_wall = dict(report.get("party_wall", {}))
    building_control = dict(report.get("building_control", {}))
    lead = dict(report.get("statutory_lead_time_weeks", {"min": 0, "typical": 0, "max": 0}))
    professionals = list(report.get("recommended_professionals", []))
    checklist = list(report.get("checklist", []))
    caveat = str(report.get("caveat", CONSENTS_CAVEAT))
    project_name = str(report.get("project_name", "")).strip()

    verdict_col = _route_colour(planning_route)
    jur_badge = JURISDICTION_SHORT_BADGE.get(jurisdiction, jurisdiction.replace("_", " "))
    jur_label = JURISDICTION_LABELS.get(jurisdiction, jurisdiction)
    prop_label = PROPERTY_TYPE_LABELS.get(property_type, property_type.replace("_", " ").title())
    works_text = (
        ", ".join(WORK_LABELS.get(w, w.replace("_", " ").title()) for w in works)
        if works
        else "No specific works selected"
    )
    header_title = (
        f"Consents Pre-Screen: {project_name}"
        if project_name
        else "Planning, Party Wall & Building Consents Pre-Screen"
    )
    subtitle = f"{prop_label}  |  Scope: {works_text}  |  {jur_label}"

    pw_applicable = bool(party_wall.get("applicable", jurisdiction in {"UK_ENGLAND", "UK_WALES"}))
    pw_triggered = bool(party_wall.get("triggered", False))
    pw_sections = list(party_wall.get("sections", []))
    pw_notice = int(party_wall.get("min_notice_months", 0))
    pw_notes = list(party_wall.get("notes", []))

    if pw_triggered:
        pw_col = TERRACOTTA if pw_notice >= 2 else AMBER
        pw_pill = f"TRIGGERED ({pw_notice} MO NOTICE)"
        pw_stage_sub = f"{len(pw_sections)} section(s), {pw_notice} mo notice"
    elif not pw_applicable:
        pw_col = MUTED_INK
        pw_pill = "ACT N/A IN NATION"
        pw_stage_sub = "Check local / common law"
    else:
        pw_col = PASS_GREEN
        pw_pill = "NOT TRIGGERED"
        pw_stage_sub = "No statutory trigger"

    bc_required = bool(building_control.get("required", False))
    bc_parts = list(building_control.get("parts_or_codes", []))
    bc_regime = str(building_control.get("regime", "Building Control / Technical Codes"))
    bc_pre_start = bool(building_control.get("approval_before_start_required", False))
    if bc_required and bc_pre_start and jurisdiction == "UK_SCOTLAND":
        bc_col = TERRACOTTA
        bc_pill = "WARRANT BEFORE START"
        bc_stage_sub = "Warrant req. pre-start"
    elif bc_required:
        bc_col = TERRACOTTA if jurisdiction == "US" else AMBER
        bc_pill = f"REQUIRED ({len(bc_parts)} CODE{'S' if len(bc_parts) != 1 else ''})"
        bc_stage_sub = f"{len(bc_parts)} code(s) mapped"
    else:
        bc_col = PASS_GREEN
        bc_pill = "NOT TRIGGERED"
        bc_stage_sub = "No code triggers"

    lead_min = max(0, int(lead.get("min", 0)))
    lead_typ = max(lead_min, int(lead.get("typical", lead_min)))
    lead_max = max(lead_typ, int(lead.get("max", lead_typ)))

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="Room by Room Consents Pre-Screening Summary">'
        ),
        "  <defs>",
        '    <style type="text/css">',
        "      .serif { font-family: Georgia, 'Times New Roman', serif; }",
        "      .sans { font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; }",
        "    </style>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{PAPER}"/>',
    ]

    # === 1. TOP EDITORIAL HEADER BAND ===
    lines.append('  <g class="header-band">')
    lines.append(f'    <rect x="0" y="0" width="{width}" height="92" fill="{FOREST}"/>')
    lines.append(f'    <rect x="0" y="89" width="{width}" height="3" fill="{AMBER}"/>')
    lines.append(
        f'    <text x="28" y="25" class="sans" font-size="9.2" font-weight="700" letter-spacing="1.2" '
        f'fill="{AMBER}">ROOM BY ROOM  |  STATUTORY CONSENTS PRE-SCREENER</text>'
    )
    lines.append(
        f'    <text x="28" y="53" class="serif" font-size="20.5" font-weight="700" '
        f'fill="{PAPER}">{escape(_truncate(header_title, 48))}</text>'
    )
    lines.append(
        f'    <text x="28" y="75" class="sans" font-size="10.6" '
        f'fill="#d4e0da">{escape(_truncate(subtitle, 92))}</text>'
    )

    # Jurisdiction Badge
    lines.append(
        '    <rect x="662" y="20" width="140" height="52" rx="6" '
        'fill="#1e4c3f" stroke="#3c6e5f" stroke-width="1"/>'
    )
    lines.append(
        '    <text x="732" y="38" text-anchor="middle" class="sans" font-size="8.0" '
        'font-weight="700" letter-spacing="0.8" fill="#bed1c9">JURISDICTION</text>'
    )
    lines.append(
        f'    <text x="732" y="58" text-anchor="middle" class="sans" font-size="11.5" '
        f'font-weight="700" fill="{PAPER}">{escape(jur_badge)}</text>'
    )

    # Planning Route Verdict Pill
    lines.append(
        f'    <rect x="814" y="20" width="282" height="52" rx="6" fill="{verdict_col}"/>'
    )
    lines.append(
        f'    <text x="955" y="38" text-anchor="middle" class="sans" font-size="8.0" '
        f'font-weight="700" letter-spacing="0.8" fill="{PAPER}" fill-opacity="0.9">PLANNING / PERMIT ROUTE</text>'
    )
    lines.append(
        f'    <text x="955" y="58" text-anchor="middle" class="sans" font-size="11.4" '
        f'font-weight="700" fill="{PAPER}">{escape(_truncate(planning_label, 38))}</text>'
    )
    lines.append("  </g>")

    # === 2. ARCHITECTURAL DECISION FLOWCHART STRIP ===
    lines.append('  <g class="decision-flowchart">')
    lines.append(
        f'    <rect x="24" y="106" width="1072" height="64" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{BORDER}" stroke-width="1.1"/>'
    )
    stage_boxes = [
        (38, 232, "1. PROPERTY & SCOPE", _truncate(prop_label, 24), f"{len(works)} work item(s)", FOREST),
        (306, 240, "2. PLANNING / ZONING", _truncate(planning_label, 26), f"Route: {planning_route}", verdict_col),
        (582, 236, "3. PARTY WALL / NEIGHBOURS", pw_pill, pw_stage_sub, pw_col),
        (854, 228, "4. BUILDING CONTROL", bc_pill, bc_stage_sub, bc_col),
    ]
    for idx, (bx, bw, stitle, sval, ssub, scol) in enumerate(stage_boxes):
        lines.append(
            f'    <rect x="{bx}" y="114" width="{bw}" height="48" rx="5" '
            f'fill="{PAPER}" stroke="{scol}" stroke-width="1.35"/>'
        )
        lines.append(
            f'    <rect x="{bx}" y="114" width="5" height="48" rx="2" fill="{scol}"/>'
        )
        lines.append(
            f'    <text x="{bx + 13}" y="127" class="sans" font-size="7.6" font-weight="700" '
            f'letter-spacing="0.6" fill="{MUTED_INK}">{escape(stitle)}</text>'
        )
        lines.append(
            f'    <text x="{bx + 13}" y="142" class="sans" font-size="10.0" font-weight="700" '
            f'fill="{FOREST}">{escape(_truncate(sval, 29))}</text>'
        )
        lines.append(
            f'    <text x="{bx + 13}" y="155" class="sans" font-size="8.0" '
            f'fill="{MUTED_INK}">{escape(_truncate(ssub, 34))}</text>'
        )
        if idx < len(stage_boxes) - 1:
            ax1 = bx + bw + 4
            ax2 = stage_boxes[idx + 1][0] - 6
            ay = 138
            lines.append(
                f'    <line x1="{ax1}" y1="{ay}" x2="{ax2 - 4}" y2="{ay}" '
                f'stroke="{SAGE}" stroke-width="1.6"/>'
            )
            lines.append(
                f'    <polygon points="{ax2},{ay} {ax2 - 7},{ay - 4.5} {ax2 - 7},{ay + 4.5}" fill="{FOREST}"/>'
            )
    lines.append("  </g>")

    # === 3. LEFT COLUMN TOP: STATUTORY TRIGGERS ===
    lines.append('  <g class="triggers-card">')
    lines.append(
        f'    <rect x="24" y="184" width="550" height="222" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{BORDER}" stroke-width="1.1"/>'
    )
    lines.append(
        f'    <rect x="24" y="184" width="550" height="30" rx="6" fill="{SOFT_TINT}"/>'
    )
    lines.append(
        f'    <line x1="24" y1="214" x2="574" y2="214" stroke="{BORDER}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="38" y="203" class="sans" font-size="9.5" font-weight="700" letter-spacing="0.8" '
        f'fill="{FOREST}">STATUTORY TRIGGERS &amp; DECISION BASIS</text>'
    )
    trig_count_lbl = f"{len(triggers)} FINDING{'S' if len(triggers) != 1 else ''}"
    lines.append(
        f'    <rect x="484" y="191" width="78" height="17" rx="3.5" fill="{FOREST}"/>'
    )
    lines.append(
        f'    <text x="523" y="202.5" text-anchor="middle" class="sans" font-size="7.8" '
        f'font-weight="700" fill="{PAPER}">{escape(trig_count_lbl)}</text>'
    )

    if not triggers:
        lines.append(
            f'    <text x="38" y="246" class="sans" font-size="10.0" fill="{MUTED_INK}">'
            "No statutory planning or zoning triggers flagged for the supplied parameters."
            "</text>"
        )
    else:
        max_rows = 5
        display_triggers = triggers[:max_rows]
        overflow = len(triggers) - max_rows
        row_y = 222.0
        for idx, trig in enumerate(display_triggers):
            if idx % 2 == 1:
                lines.append(
                    f'    <rect x="32" y="{row_y - 2:.1f}" width="534" height="33" rx="3" '
                    f'fill="{PAPER}" fill-opacity="0.8"/>'
                )
            sev = str(trig.get("severity", "advisory"))
            scol = _severity_colour(sev)
            sref = str(trig.get("statutory_ref", trig.get("code", "Statutory Rule")))
            ssum = str(trig.get("summary", ""))
            if overflow > 0 and idx == max_rows - 1:
                ssum = f"{_truncate(ssum, 66)} (+{overflow} more in JSON)"
            else:
                ssum = _truncate(ssum, 88)
            lines.append(
                f'    <rect x="38" y="{row_y + 4:.1f}" width="56" height="16" rx="3" fill="{scol}"/>'
            )
            lines.append(
                f'    <text x="66" y="{row_y + 14.8:.1f}" text-anchor="middle" class="sans" '
                f'font-size="7.3" font-weight="700" fill="{PAPER}">{escape(sev.upper()[:9])}</text>'
            )
            lines.append(
                f'    <text x="104" y="{row_y + 11.5:.1f}" class="sans" font-size="8.8" font-weight="700" '
                f'fill="{FOREST}">{escape(_truncate(sref, 68))}</text>'
            )
            lines.append(
                f'    <text x="104" y="{row_y + 24.5:.1f}" class="sans" font-size="8.3" '
                f'fill="{MUTED_INK}">{escape(ssum)}</text>'
            )
            row_y += 35.5
    lines.append("  </g>")

    # === 4. LEFT COLUMN BOTTOM: BUILDING CONTROL / PERMIT PARTS GRID ===
    lines.append('  <g class="building-control-card">')
    lines.append(
        f'    <rect x="24" y="418" width="550" height="174" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{BORDER}" stroke-width="1.1"/>'
    )
    lines.append(
        f'    <rect x="24" y="418" width="550" height="30" rx="6" fill="{SOFT_TINT}"/>'
    )
    lines.append(
        f'    <line x1="24" y1="448" x2="574" y2="448" stroke="{BORDER}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="38" y="437" class="sans" font-size="9.5" font-weight="700" letter-spacing="0.8" '
        f'fill="{FOREST}">BUILDING CONTROL &amp; TECHNICAL CODES</text>'
    )
    lines.append(
        f'    <rect x="412" y="425" width="150" height="17" rx="3.5" fill="{bc_col}"/>'
    )
    lines.append(
        f'    <text x="487" y="436.5" text-anchor="middle" class="sans" font-size="7.6" '
        f'font-weight="700" fill="{PAPER}">{escape(_truncate(bc_pill, 24))}</text>'
    )
    lines.append(
        f'    <text x="38" y="463" class="sans" font-size="8.4" fill="{MUTED_INK}">'
        f'{escape(_truncate(bc_regime, 92))}</text>'
    )

    if not bc_parts:
        lines.append(
            f'    <text x="38" y="518" class="sans" font-size="9.6" fill="{MUTED_INK}">'
            "No statutory Building Regulations or permit codes triggered for this scope."
            "</text>"
        )
    else:
        for idx, part in enumerate(bc_parts[:6]):
            col_i = idx % 2
            row_i = idx // 2
            tx = 38 + col_i * 264
            ty = 473 + row_i * 37
            pcode = str(part.get("code", "Code"))
            ptitle = str(part.get("title", ""))
            preason = str(part.get("reason", ""))
            tag_col = TERRACOTTA if pcode in {"Warrant", "PE Stamp", "IRC"} else PASS_GREEN
            lines.append(
                f'    <rect x="{tx}" y="{ty}" width="256" height="32" rx="4" '
                f'fill="{PAPER}" stroke="{BORDER}" stroke-width="0.9"/>'
            )
            lines.append(
                f'    <rect x="{tx + 5}" y="{ty + 5}" width="62" height="22" rx="3" fill="{tag_col}"/>'
            )
            lines.append(
                f'    <text x="{tx + 36}" y="{ty + 19}" text-anchor="middle" class="sans" '
                f'font-size="8.0" font-weight="700" fill="{PAPER}">{escape(_truncate(pcode, 10))}</text>'
            )
            lines.append(
                f'    <text x="{tx + 74}" y="{ty + 14}" class="sans" font-size="8.4" font-weight="700" '
                f'fill="{FOREST}">{escape(_truncate(ptitle, 27))}</text>'
            )
            lines.append(
                f'    <text x="{tx + 74}" y="{ty + 26}" class="sans" font-size="7.5" '
                f'fill="{MUTED_INK}">{escape(_truncate(preason, 33))}</text>'
            )
    lines.append("  </g>")

    # === 5. RIGHT COLUMN TOP: PARTY WALL STATUS CARD ===
    lines.append('  <g class="party-wall-card">')
    lines.append(
        f'    <rect x="590" y="184" width="506" height="144" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{BORDER}" stroke-width="1.1"/>'
    )
    lines.append(
        f'    <rect x="590" y="184" width="506" height="30" rx="6" fill="{SOFT_TINT}"/>'
    )
    lines.append(
        f'    <line x1="590" y1="214" x2="1096" y2="214" stroke="{BORDER}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="604" y="203" class="sans" font-size="9.5" font-weight="700" letter-spacing="0.8" '
        f'fill="{FOREST}">PARTY WALL &amp; NEIGHBOUR NOTICE</text>'
    )
    lines.append(
        f'    <rect x="932" y="191" width="152" height="17" rx="3.5" fill="{pw_col}"/>'
    )
    lines.append(
        f'    <text x="1008" y="202.5" text-anchor="middle" class="sans" font-size="7.6" '
        f'font-weight="700" fill="{PAPER}">{escape(_truncate(pw_pill, 24))}</text>'
    )

    if pw_triggered and pw_sections:
        py = 224.0
        for sec in pw_sections[:3]:
            scode = str(sec.get("section", "Section"))
            stype = str(sec.get("notice_type", ""))
            smo = int(sec.get("notice_months", 1))
            srea = str(sec.get("reason", ""))
            badge_c = TERRACOTTA if smo >= 2 else AMBER
            lines.append(
                f'    <rect x="604" y="{py:.1f}" width="72" height="18" rx="3" fill="{badge_c}"/>'
            )
            lines.append(
                f'    <text x="640" y="{py + 12:.1f}" text-anchor="middle" class="sans" '
                f'font-size="7.8" font-weight="700" fill="{PAPER}">{escape(_truncate(scode, 12))}</text>'
            )
            lines.append(
                f'    <text x="684" y="{py + 9.5:.1f}" class="sans" font-size="8.6" font-weight="700" '
                f'fill="{FOREST}">{escape(_truncate(f"{stype} ({smo} mo min notice)", 56))}</text>'
            )
            lines.append(
                f'    <text x="684" y="{py + 21.5:.1f}" class="sans" font-size="7.9" '
                f'fill="{MUTED_INK}">{escape(_truncate(srea, 70))}</text>'
            )
            py += 29.0
        if pw_notes:
            lines.append(
                f'    <text x="604" y="319" class="sans" font-size="7.8" fill="{MUTED_INK}">'
                f'{escape(_truncate(pw_notes[0], 86))}</text>'
            )
    else:
        note_text = " ".join(pw_notes) if pw_notes else "No Party Wall triggers recorded."
        wrapped = _wrap_text(note_text, 78)[:5]
        ny = 234.0
        for nline in wrapped:
            lines.append(
                f'    <text x="604" y="{ny:.1f}" class="sans" font-size="8.8" fill="{INK}">'
                f'{escape(nline)}</text>'
            )
            ny += 16.5
    lines.append("  </g>")

    # === 6. RIGHT COLUMN MIDDLE: STATUTORY LEAD-TIME BAR (WEEKS) ===
    lines.append('  <g class="lead-time-card">')
    lines.append(
        f'    <rect x="590" y="340" width="506" height="108" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{BORDER}" stroke-width="1.1"/>'
    )
    lines.append(
        f'    <rect x="590" y="340" width="506" height="30" rx="6" fill="{SOFT_TINT}"/>'
    )
    lines.append(
        f'    <line x1="590" y1="370" x2="1096" y2="370" stroke="{BORDER}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="604" y="359" class="sans" font-size="9.5" font-weight="700" letter-spacing="0.8" '
        f'fill="{FOREST}">STATUTORY LEAD TIME (WEEKS)</text>'
    )
    lead_summary = f"{lead_min}-{lead_max} wks (typical {lead_typ} wks)"
    lines.append(
        f'    <text x="1082" y="359" text-anchor="end" class="sans" font-size="9.0" font-weight="700" '
        f'fill="{FOREST}">{escape(lead_summary)}</text>'
    )

    bar_x = 610.0
    bar_w = 462.0
    bar_y = 392.0
    bar_h = 16.0
    scale_max = float(max(24, int(math.ceil(lead_max / 6.0) * 6)))

    def wk_to_x(w: float) -> float:
        return bar_x + (min(max(w, 0.0), scale_max) / scale_max) * bar_w

    # Track
    lines.append(
        f'    <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
        f'rx="4" fill="{SOFT_TINT}" stroke="{BORDER}" stroke-width="0.9"/>'
    )
    # 0 to min segment (green)
    x_min = wk_to_x(lead_min)
    x_typ = wk_to_x(lead_typ)
    x_max = wk_to_x(lead_max)
    if x_min > bar_x + 1.0:
        lines.append(
            f'    <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{x_min - bar_x:.1f}" height="{bar_h:.1f}" '
            f'rx="4" fill="{PASS_GREEN}" fill-opacity="0.82"/>'
        )
    # min to max range bar (amber)
    if x_max > x_min + 1.0:
        lines.append(
            f'    <rect x="{x_min:.1f}" y="{bar_y:.1f}" width="{x_max - x_min:.1f}" height="{bar_h:.1f}" '
            f'rx="3" fill="{AMBER}" fill-opacity="0.72" stroke="{AMBER}" stroke-width="1"/>'
        )
    # Typical marker diamond (terracotta)
    cy = bar_y + bar_h / 2.0
    lines.append(
        f'    <polygon points="{x_typ:.1f},{cy - 7:.1f} {x_typ + 6:.1f},{cy:.1f} '
        f'{x_typ:.1f},{cy + 7:.1f} {x_typ - 6:.1f},{cy:.1f}" fill="{TERRACOTTA}" stroke="{PAPER_CARD}" stroke-width="1.2"/>'
    )

    # Axis ticks
    tick_step = max(4, int(scale_max // 4))
    tick = 0
    while tick <= int(scale_max):
        tx = wk_to_x(float(tick))
        lines.append(
            f'    <line x1="{tx:.1f}" y1="{bar_y + bar_h + 2:.1f}" x2="{tx:.1f}" y2="{bar_y + bar_h + 6:.1f}" '
            f'stroke="{SAGE}" stroke-width="1"/>'
        )
        lines.append(
            f'    <text x="{tx:.1f}" y="{bar_y + bar_h + 17:.1f}" text-anchor="middle" class="sans" '
            f'font-size="8.0" fill="{MUTED_INK}">{tick}w</text>'
        )
        tick += tick_step

    # Micro legend on lead-time card
    lines.append(f'    <rect x="610" y="432" width="10" height="7" rx="1.5" fill="{PASS_GREEN}"/>')
    lines.append(f'    <text x="625" y="438.5" class="sans" font-size="7.8" fill="{MUTED_INK}">Min ({lead_min}w)</text>')
    lines.append(f'    <rect x="706" y="432" width="10" height="7" rx="1.5" fill="{AMBER}"/>')
    lines.append(f'    <text x="721" y="438.5" class="sans" font-size="7.8" fill="{MUTED_INK}">Range to Max ({lead_max}w)</text>')
    lines.append(f'    <polygon points="848,431 853,435.5 848,440 843,435.5" fill="{TERRACOTTA}"/>')
    lines.append(f'    <text x="859" y="438.5" class="sans" font-size="7.8" fill="{MUTED_INK}">Typical ({lead_typ}w)</text>')
    lines.append("  </g>")

    # === 7. RIGHT COLUMN BOTTOM: RECOMMENDED PROFESSIONALS ===
    lines.append('  <g class="professionals-card">')
    lines.append(
        f'    <rect x="590" y="460" width="506" height="132" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{BORDER}" stroke-width="1.1"/>'
    )
    lines.append(
        f'    <rect x="590" y="460" width="506" height="30" rx="6" fill="{SOFT_TINT}"/>'
    )
    lines.append(
        f'    <line x1="590" y1="490" x2="1096" y2="490" stroke="{BORDER}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="604" y="479" class="sans" font-size="9.5" font-weight="700" letter-spacing="0.8" '
        f'fill="{FOREST}">RECOMMENDED PROFESSIONALS</text>'
    )
    lines.append(
        f'    <text x="1082" y="479" text-anchor="end" class="sans" font-size="8.4" font-weight="700" '
        f'fill="{MUTED_INK}">{len(professionals)} ROLE{"S" if len(professionals) != 1 else ""}</text>'
    )

    if not professionals:
        lines.append(
            f'    <text x="604" y="520" class="sans" font-size="9.0" fill="{MUTED_INK}">'
            "No specialist consultant roles flagged for the current empty scope."
            "</text>"
        )
    else:
        for idx, prof in enumerate(professionals[:6]):
            col_i = idx % 2
            row_i = idx // 2
            px = 604 + col_i * 244
            py = 500 + row_i * 21
            lines.append(f'    <circle cx="{px + 4}" cy="{py + 5}" r="3.2" fill="{PASS_GREEN}"/>')
            lines.append(
                f'    <text x="{px + 13}" y="{py + 8.5}" class="sans" font-size="8.3" font-weight="600" '
                f'fill="{INK}">{escape(_truncate(prof, 35))}</text>'
            )

    lines.append(
        f'    <line x1="604" y1="565" x2="1082" y2="565" stroke="{BORDER}" stroke-width="0.8"/>'
    )
    first_action = checklist[0] if checklist else "Verify local planning and building control registers before starting."
    lines.append(
        f'    <text x="604" y="581" class="sans" font-size="8.1" font-weight="700" fill="{FOREST}">FIRST STEP: </text>'
    )
    lines.append(
        f'    <text x="665" y="581" class="sans" font-size="8.1" fill="{MUTED_INK}">'
        f'{escape(_truncate(first_action, 76))}</text>'
    )
    lines.append("  </g>")

    # === 8. BOTTOM CAVEAT STRIP ===
    lines.append('  <g class="caveat-strip">')
    lines.append(
        f'    <rect x="24" y="604" width="1072" height="62" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{TERRACOTTA}" stroke-width="1.2"/>'
    )
    lines.append(
        f'    <rect x="24" y="604" width="7" height="62" rx="3" fill="{TERRACOTTA}"/>'
    )
    lines.append(
        f'    <rect x="44" y="622" width="138" height="24" rx="4" fill="{TERRACOTTA}"/>'
    )
    lines.append(
        f'    <text x="113" y="637.5" text-anchor="middle" class="sans" font-size="8.4" '
        f'font-weight="700" letter-spacing="0.6" fill="{PAPER}">PRE-SCREENING ONLY</text>'
    )
    cav_lines = _wrap_text(caveat, 118)[:2]
    cy_start = 630.0 if len(cav_lines) > 1 else 638.0
    for idx, cline in enumerate(cav_lines):
        lines.append(
            f'    <text x="196" y="{cy_start + idx * 16.0:.1f}" class="sans" font-size="9.4" '
            f'fill="{INK}">{escape(cline)}</text>'
        )
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
