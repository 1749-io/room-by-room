"""Pure-Python Euler-Bernoulli structural beam trial pre-check (UK UB & US W-Shapes).

Zero external dependencies beyond the Python 3.11+ standard library.
Evaluates simply-supported beams under uniform distributed load (UDL) plus
arbitrary point loads using exact analytical Euler-Bernoulli superposition,
checks elastic bending stress and serviceability deflection (L/360 and L/250),
selects the lightest passing UK Universal Beam or US Wide Flange section, and
renders a publication-grade 3-panel engineering SVG sheet.
"""

from __future__ import annotations

import math
from typing import Any
from xml.sax.saxutils import escape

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

BEAM_CAVEAT = (
    "Trial feasibility pre-check only, prepared to brief a chartered structural "
    "engineer. Excludes lateral-torsional buckling, web shear/bearing, padstones, "
    "partial load/material factors (Eurocode 3 / AISC LRFD), and fire protection. "
    "Not for construction or Building Control submission."
)

# Verified BS 4-1 / EN 10365 UK Universal Beam section properties (major axis x-x)
UK_UB_SECTIONS: dict[str, dict[str, Any]] = {
    "152x89x16 UB": {
        "name": "152x89x16 UB",
        "standard": "UK",
        "depth_mm": 152.4,
        "width_mm": 88.7,
        "mass_kg_m": 16.0,
        "I_xx_cm4": 834.0,
        "W_el_cm3": 109.0,
    },
    "178x102x19 UB": {
        "name": "178x102x19 UB",
        "standard": "UK",
        "depth_mm": 177.8,
        "width_mm": 101.2,
        "mass_kg_m": 19.0,
        "I_xx_cm4": 1356.0,
        "W_el_cm3": 153.0,
    },
    "203x102x23 UB": {
        "name": "203x102x23 UB",
        "standard": "UK",
        "depth_mm": 203.2,
        "width_mm": 101.8,
        "mass_kg_m": 23.1,
        "I_xx_cm4": 2105.0,
        "W_el_cm3": 207.0,
    },
    "203x133x25 UB": {
        "name": "203x133x25 UB",
        "standard": "UK",
        "depth_mm": 203.2,
        "width_mm": 133.2,
        "mass_kg_m": 25.1,
        "I_xx_cm4": 2340.0,
        "W_el_cm3": 230.0,
    },
    "203x133x30 UB": {
        "name": "203x133x30 UB",
        "standard": "UK",
        "depth_mm": 206.8,
        "width_mm": 133.9,
        "mass_kg_m": 30.0,
        "I_xx_cm4": 2896.0,
        "W_el_cm3": 280.0,
    },
    "254x102x28 UB": {
        "name": "254x102x28 UB",
        "standard": "UK",
        "depth_mm": 260.4,
        "width_mm": 102.2,
        "mass_kg_m": 28.3,
        "I_xx_cm4": 4005.0,
        "W_el_cm3": 308.0,
    },
    "254x146x31 UB": {
        "name": "254x146x31 UB",
        "standard": "UK",
        "depth_mm": 251.4,
        "width_mm": 146.1,
        "mass_kg_m": 31.1,
        "I_xx_cm4": 4413.0,
        "W_el_cm3": 351.0,
    },
    "254x146x37 UB": {
        "name": "254x146x37 UB",
        "standard": "UK",
        "depth_mm": 256.0,
        "width_mm": 146.4,
        "mass_kg_m": 37.0,
        "I_xx_cm4": 5537.0,
        "W_el_cm3": 433.0,
    },
    "305x165x40 UB": {
        "name": "305x165x40 UB",
        "standard": "UK",
        "depth_mm": 303.4,
        "width_mm": 165.0,
        "mass_kg_m": 40.3,
        "I_xx_cm4": 8503.0,
        "W_el_cm3": 560.0,
    },
}

# Verified AISC Wide Flange (W-Shape) section properties converted to SI metric
US_W_SECTIONS: dict[str, dict[str, Any]] = {
    "W6x15": {
        "name": "W6x15",
        "standard": "US",
        "depth_mm": 152.1,
        "width_mm": 152.1,
        "mass_kg_m": 22.3,
        "I_xx_cm4": 1211.2,
        "W_el_cm3": 159.3,
    },
    "W8x18": {
        "name": "W8x18",
        "standard": "US",
        "depth_mm": 206.8,
        "width_mm": 133.4,
        "mass_kg_m": 26.8,
        "I_xx_cm4": 2576.5,
        "W_el_cm3": 249.1,
    },
    "W8x24": {
        "name": "W8x24",
        "standard": "US",
        "depth_mm": 201.4,
        "width_mm": 165.1,
        "mass_kg_m": 35.7,
        "I_xx_cm4": 3442.2,
        "W_el_cm3": 342.5,
    },
    "W8x31": {
        "name": "W8x31",
        "standard": "US",
        "depth_mm": 203.2,
        "width_mm": 203.2,
        "mass_kg_m": 46.1,
        "I_xx_cm4": 4578.5,
        "W_el_cm3": 450.6,
    },
    "W10x22": {
        "name": "W10x22",
        "standard": "US",
        "depth_mm": 258.3,
        "width_mm": 146.1,
        "mass_kg_m": 32.7,
        "I_xx_cm4": 4911.5,
        "W_el_cm3": 380.2,
    },
    "W10x33": {
        "name": "W10x33",
        "standard": "US",
        "depth_mm": 247.1,
        "width_mm": 202.2,
        "mass_kg_m": 49.1,
        "I_xx_cm4": 7117.6,
        "W_el_cm3": 573.5,
    },
    "W12x26": {
        "name": "W12x26",
        "standard": "US",
        "depth_mm": 310.4,
        "width_mm": 164.8,
        "mass_kg_m": 38.7,
        "I_xx_cm4": 8491.1,
        "W_el_cm3": 547.3,
    },
    "W12x40": {
        "name": "W12x40",
        "standard": "US",
        "depth_mm": 303.3,
        "width_mm": 203.5,
        "mass_kg_m": 59.5,
        "I_xx_cm4": 12778.3,
        "W_el_cm3": 843.9,
    },
}

ALL_SECTIONS: dict[str, dict[str, Any]] = {**UK_UB_SECTIONS, **US_W_SECTIONS}


def list_sections(standard: str | None = None) -> list[dict[str, Any]]:
    """Return available standard beam sections sorted by mass per metre."""
    if standard is None:
        pool = list(ALL_SECTIONS.values())
    else:
        key = standard.strip().upper()
        if key == "UK":
            pool = list(UK_UB_SECTIONS.values())
        elif key == "US":
            pool = list(US_W_SECTIONS.values())
        else:
            raise ValueError(f"Unknown section standard '{standard}'. Choose 'UK' or 'US'.")
    return [dict(s) for s in sorted(pool, key=lambda item: (item["mass_kg_m"], item["I_xx_cm4"]))]


def _resolve_section(
    section: str | None,
    custom_section: dict[str, Any] | None,
) -> dict[str, Any]:
    """Resolve either a catalogue section or a custom/rectangular section definition."""
    if custom_section is not None:
        name = str(custom_section.get("name", "Custom section"))
        std = str(custom_section.get("standard", "UK")).upper()
        if std not in {"UK", "US"}:
            std = "UK"
        width_mm = float(custom_section.get("width_mm", 0.0))
        depth_mm = float(custom_section.get("depth_mm", 0.0))
        mass_kg_m = float(custom_section.get("mass_kg_m", 0.0))

        if "I_xx_cm4" in custom_section or "I_xx" in custom_section:
            ixx_cm4 = float(custom_section.get("I_xx_cm4", custom_section.get("I_xx")))
            if "W_el_cm3" in custom_section or "W_el" in custom_section:
                w_el_cm3 = float(custom_section.get("W_el_cm3", custom_section.get("W_el")))
            elif depth_mm > 0.0:
                # W_el = I / (h/2); I in cm4, h/2 in cm -> cm3
                w_el_cm3 = ixx_cm4 / ((depth_mm / 10.0) / 2.0)
            else:
                raise ValueError("custom_section requires W_el_cm3 or positive depth_mm.")
        elif width_mm > 0.0 and depth_mm > 0.0:
            # Solid rectangular section: I = b * h^3 / 12, W_el = b * h^2 / 6
            i_mm4 = width_mm * (depth_mm ** 3) / 12.0
            w_mm3 = width_mm * (depth_mm ** 2) / 6.0
            ixx_cm4 = i_mm4 / 1e4
            w_el_cm3 = w_mm3 / 1e3
        else:
            raise ValueError(
                "custom_section must provide either I_xx_cm4 (and W_el_cm3/depth_mm) "
                "or rectangular width_mm and depth_mm."
            )

        if ixx_cm4 <= 0.0 or w_el_cm3 <= 0.0:
            raise ValueError("Section I_xx_cm4 and W_el_cm3 must be positive.")

        return {
            "name": name,
            "standard": std,
            "depth_mm": depth_mm,
            "width_mm": width_mm,
            "mass_kg_m": mass_kg_m,
            "I_xx_cm4": ixx_cm4,
            "W_el_cm3": w_el_cm3,
        }

    if not section:
        raise ValueError("Either section name or custom_section must be supplied.")
    if section in ALL_SECTIONS:
        return dict(ALL_SECTIONS[section])

    # Case-insensitive and whitespace-normalised lookup
    norm = section.strip().lower().replace(" ", "")
    for key, val in ALL_SECTIONS.items():
        if key.lower().replace(" ", "") == norm:
            return dict(val)

    available = ", ".join(ALL_SECTIONS.keys())
    raise ValueError(f"Unknown section '{section}'. Available sections: {available}")


def _normalise_point_loads(
    point_loads: Any,
    span_m: float,
) -> list[dict[str, Any]]:
    """Normalise point loads from dicts or (load_kn, position_m) tuples."""
    normalised: list[dict[str, Any]] = []
    if not point_loads:
        return normalised
    for idx, item in enumerate(point_loads):
        if isinstance(item, dict):
            load_kn = float(item.get("load_kn", item.get("P_kn", item.get("load", 0.0))))
            pos_m = float(item.get("position_m", item.get("a_m", item.get("x_m", 0.0))))
            label = str(item.get("label") or f"P{idx + 1}")
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            load_kn = float(item[0])
            pos_m = float(item[1])
            label = str(item[2]) if len(item) >= 3 else f"P{idx + 1}"
        else:
            raise ValueError(
                "Each point load must be a (load_kn, position_m) tuple or dict with load_kn and position_m."
            )
        if load_kn < 0.0:
            raise ValueError(f"Point load '{label}' must be non-negative (downward positive).")
        if not (0.0 <= pos_m <= span_m):
            raise ValueError(
                f"Point load '{label}' position {pos_m} m lies outside beam span [0, {span_m}] m."
            )
        normalised.append({"label": label, "load_kn": load_kn, "position_m": pos_m})
    normalised.sort(key=lambda p: p["position_m"])
    return normalised


def _evaluate_mechanics(
    span_m: float,
    udl_kn_m: float,
    point_loads: list[dict[str, Any]],
    E_gpa: float,
    ixx_cm4: float,
    w_el_cm3: float,
    fy_mpa: float,
    deflection_limit_ratio: float,
    n_samples: int = 121,
) -> dict[str, Any]:
    """Run exact Euler-Bernoulli superposition for a simply-supported beam."""
    L = span_m
    w = udl_kn_m  # kN/m
    # E in GPa -> kN/m^2 = E_gpa * 1e6; I in cm^4 -> m^4 = ixx_cm4 * 1e-8
    # Therefore E*I in kN*m^2 = E_gpa * ixx_cm4 * 1e-2
    ei_kn_m2 = E_gpa * ixx_cm4 * 1e-2

    r_a = 0.5 * w * L
    r_b = 0.5 * w * L
    for pl in point_loads:
        p = pl["load_kn"]
        a = pl["position_m"]
        r_a += p * (L - a) / L
        r_b += p * a / L

    def shear_at(x: float, include_at_x: bool = False) -> float:
        v = r_a - w * x
        for pl in point_loads:
            if (pl["position_m"] <= x) if include_at_x else (pl["position_m"] < x):
                v -= pl["load_kn"]
        return v

    def moment_at(x: float) -> float:
        m = r_a * x - 0.5 * w * x * x
        for pl in point_loads:
            if pl["position_m"] < x:
                m -= pl["load_kn"] * (x - pl["position_m"])
        return m

    def deflection_mm_at(x: float) -> float:
        # Downward positive in millimetres
        defl_m = 0.0
        if w != 0.0:
            defl_m += (w * x / (24.0 * ei_kn_m2)) * (L**3 - 2.0 * L * x * x + x**3)
        for pl in point_loads:
            p = pl["load_kn"]
            a = pl["position_m"]
            b = L - a
            if a <= 0.0 or b <= 0.0:
                continue
            if x <= a:
                defl_m += (p * b * x / (6.0 * ei_kn_m2 * L)) * (L * L - b * b - x * x)
            else:
                xr = L - x
                defl_m += (p * a * xr / (6.0 * ei_kn_m2 * L)) * (L * L - a * a - xr * xr)
        return defl_m * 1000.0

    # Exact peak shear (evaluate left and right of every point load and ends)
    shear_candidates = [abs(shear_at(0.0, False)), abs(shear_at(0.0, True)), abs(shear_at(L, False)), abs(shear_at(L, True))]
    for pl in point_loads:
        ax = pl["position_m"]
        shear_candidates.append(abs(shear_at(ax, False)))
        shear_candidates.append(abs(shear_at(ax, True)))
    v_max_kn = max(shear_candidates) if shear_candidates else 0.0

    # Exact peak bending moment: endpoints, point-load positions, and zero-shear roots in each segment
    breakpoints = sorted({0.0, L, *(pl["position_m"] for pl in point_loads)})
    moment_candidates: list[float] = list(breakpoints)
    if w > 0.0:
        for i in range(len(breakpoints) - 1):
            seg_lo = breakpoints[i]
            seg_hi = breakpoints[i + 1]
            # Cumulative point load to the left of seg_lo (inclusive of seg_lo)
            p_left = sum(pl["load_kn"] for pl in point_loads if pl["position_m"] <= seg_lo)
            x_zero = (r_a - p_left) / w
            if seg_lo < x_zero < seg_hi:
                moment_candidates.append(x_zero)

    m_max_knm = 0.0
    m_max_x_m = 0.5 * L
    for xc in moment_candidates:
        mv = moment_at(xc)
        if mv > m_max_knm:
            m_max_knm = mv
            m_max_x_m = xc

    # Exact peak deflection: dense grid + golden-section refinement around peak
    grid_x = sorted({*(L * i / (n_samples - 1) for i in range(n_samples)), 0.5 * L, *(pl["position_m"] for pl in point_loads)})
    best_idx = 0
    best_defl = -1.0
    for idx, xg in enumerate(grid_x):
        dv = deflection_mm_at(xg)
        if dv > best_defl:
            best_defl = dv
            best_idx = idx

    lo_x = grid_x[max(0, best_idx - 1)]
    hi_x = grid_x[min(len(grid_x) - 1, best_idx + 1)]
    inv_phi = (math.sqrt(5.0) - 1.0) / 2.0
    for _ in range(45):
        if hi_x - lo_x < 1e-11:
            break
        c1 = hi_x - inv_phi * (hi_x - lo_x)
        c2 = lo_x + inv_phi * (hi_x - lo_x)
        if deflection_mm_at(c1) > deflection_mm_at(c2):
            hi_x = c2
        else:
            lo_x = c1
    delta_max_x_m = 0.5 * (lo_x + hi_x)
    delta_max_mm = deflection_mm_at(delta_max_x_m)
    # Check exact midpoint in symmetric case so rounding drift cannot occur
    mid_d = deflection_mm_at(0.5 * L)
    if mid_d >= delta_max_mm - 1e-12:
        delta_max_mm = mid_d
        delta_max_x_m = 0.5 * L

    # Elastic outer-fibre bending stress: M (kNm) * 1e6 (Nmm) / (W_el (cm3) * 1e3 (mm3)) = M * 1000 / W_el
    sigma_max_mpa = (m_max_knm * 1000.0) / w_el_cm3
    stress_util = sigma_max_mpa / fy_mpa

    span_mm = L * 1000.0
    limit_target_mm = span_mm / deflection_limit_ratio
    limit_360_mm = span_mm / 360.0
    limit_250_mm = span_mm / 250.0
    span_over_delta = (span_mm / delta_max_mm) if delta_max_mm > 1e-12 else None

    passes_stress = stress_util <= 1.0
    passes_target = delta_max_mm <= limit_target_mm
    passes_l360 = delta_max_mm <= limit_360_mm
    passes_l250 = delta_max_mm <= limit_250_mm
    overall_pass = passes_stress and passes_target

    profile = []
    for xg in grid_x:
        profile.append(
            {
                "x_m": round(xg, 5),
                "moment_knm": round(moment_at(xg), 5),
                "shear_kn": round(shear_at(xg, False), 5),
                "deflection_mm": round(deflection_mm_at(xg), 6),
            }
        )

    return {
        "reaction_a_kn": round(r_a, 5),
        "reaction_b_kn": round(r_b, 5),
        "v_max_kn": round(v_max_kn, 5),
        "m_max_knm": round(m_max_knm, 6),
        "m_max_x_m": round(m_max_x_m, 5),
        "sigma_max_mpa": round(sigma_max_mpa, 6),
        "fy_mpa": float(fy_mpa),
        "stress_utilisation": round(stress_util, 4),
        "stress_utilisation_pct": round(stress_util * 100.0, 1),
        "delta_max_mm": round(delta_max_mm, 6),
        "delta_max_x_m": round(delta_max_x_m, 5),
        "span_to_deflection_ratio": round(span_over_delta, 1) if span_over_delta is not None else None,
        "deflection_limit_ratio": float(deflection_limit_ratio),
        "deflection_limit_mm": round(limit_target_mm, 3),
        "deflection_limit_l360_mm": round(limit_360_mm, 3),
        "deflection_limit_l250_mm": round(limit_250_mm, 3),
        "passes_stress": passes_stress,
        "passes_target_deflection": passes_target,
        "passes_l360": passes_l360,
        "passes_l250": passes_l250,
        "overall_pass": overall_pass,
        "profile": profile,
    }


def analyse_beam(
    span_m: float,
    udl_kn_m: float,
    *,
    section: str = "203x133x30 UB",
    point_loads: tuple[Any, ...] | list[Any] = (),
    E_gpa: float = 210.0,
    fy_mpa: float = 275.0,
    deflection_limit_ratio: float = 360.0,
    custom_section: dict[str, Any] | None = None,
    standard: str | None = None,
    include_self_weight: bool = False,
    title: str = "Structural Opening Beam Pre-Check",
) -> dict[str, Any]:
    """Run an Euler-Bernoulli simply-supported beam trial pre-check.

    Computes exact end reactions, maximum bending moment, peak shear, elastic
    bending stress and utilisation, exact mid/peak deflection, L/360 and L/250
    pass/fail flags, and the lightest passing section in the UK UB or US W-shape
    catalogue.
    """
    L = float(span_m)
    w_applied = float(udl_kn_m)
    e_val = float(E_gpa)
    fy_val = float(fy_mpa)
    defl_ratio = float(deflection_limit_ratio)

    if L <= 0.0:
        raise ValueError(f"span_m must be positive, got {span_m}.")
    if w_applied < 0.0:
        raise ValueError(f"udl_kn_m must be non-negative, got {udl_kn_m}.")
    if e_val <= 0.0 or fy_val <= 0.0 or defl_ratio <= 0.0:
        raise ValueError("E_gpa, fy_mpa, and deflection_limit_ratio must be positive.")

    sec = _resolve_section(section, custom_section)
    norm_points = _normalise_point_loads(point_loads, L)

    self_weight_kn_m = (sec["mass_kg_m"] * 9.81 / 1000.0) if include_self_weight else 0.0
    total_udl = w_applied + self_weight_kn_m

    mech = _evaluate_mechanics(
        span_m=L,
        udl_kn_m=total_udl,
        point_loads=norm_points,
        E_gpa=e_val,
        ixx_cm4=sec["I_xx_cm4"],
        w_el_cm3=sec["W_el_cm3"],
        fy_mpa=fy_val,
        deflection_limit_ratio=defl_ratio,
    )

    # Determine active catalogue standard for lightest-passing recommendation
    active_std = (standard or sec.get("standard") or "UK").strip().upper()
    if active_std not in {"UK", "US"}:
        active_std = "UK"
    catalogue = list_sections(active_std)

    catalogue_check: list[dict[str, Any]] = []
    lightest_passing: dict[str, Any] | None = None
    for cand in catalogue:
        cand_sw = (cand["mass_kg_m"] * 9.81 / 1000.0) if include_self_weight else 0.0
        cm = _evaluate_mechanics(
            span_m=L,
            udl_kn_m=w_applied + cand_sw,
            point_loads=norm_points,
            E_gpa=e_val,
            ixx_cm4=cand["I_xx_cm4"],
            w_el_cm3=cand["W_el_cm3"],
            fy_mpa=fy_val,
            deflection_limit_ratio=defl_ratio,
            n_samples=41,
        )
        entry = {
            "name": cand["name"],
            "standard": cand["standard"],
            "mass_kg_m": cand["mass_kg_m"],
            "depth_mm": cand["depth_mm"],
            "I_xx_cm4": cand["I_xx_cm4"],
            "W_el_cm3": cand["W_el_cm3"],
            "sigma_max_mpa": round(cm["sigma_max_mpa"], 2),
            "stress_utilisation_pct": cm["stress_utilisation_pct"],
            "delta_max_mm": round(cm["delta_max_mm"], 3),
            "span_to_deflection_ratio": cm["span_to_deflection_ratio"],
            "passes_l360": cm["passes_l360"],
            "passes_l250": cm["passes_l250"],
            "overall_pass": cm["overall_pass"],
        }
        catalogue_check.append(entry)
        if cm["overall_pass"] and lightest_passing is None:
            lightest_passing = entry

    return {
        "title": title,
        "inputs": {
            "span_m": L,
            "udl_kn_m": w_applied,
            "self_weight_kn_m": round(self_weight_kn_m, 4),
            "total_udl_kn_m": round(total_udl, 4),
            "point_loads": norm_points,
            "E_gpa": e_val,
            "fy_mpa": fy_val,
            "deflection_limit_ratio": defl_ratio,
            "standard": active_std,
        },
        "section": sec,
        "reactions": {
            "R_A_kn": mech["reaction_a_kn"],
            "R_B_kn": mech["reaction_b_kn"],
        },
        "forces": {
            "M_max_knm": mech["m_max_knm"],
            "M_max_x_m": mech["m_max_x_m"],
            "V_max_kn": mech["v_max_kn"],
        },
        "stress": {
            "sigma_max_mpa": mech["sigma_max_mpa"],
            "fy_mpa": mech["fy_mpa"],
            "utilisation": mech["stress_utilisation"],
            "utilisation_pct": mech["stress_utilisation_pct"],
            "passes": mech["passes_stress"],
        },
        "deflection": {
            "delta_max_mm": mech["delta_max_mm"],
            "delta_max_x_m": mech["delta_max_x_m"],
            "span_to_deflection_ratio": mech["span_to_deflection_ratio"],
            "limit_ratio": mech["deflection_limit_ratio"],
            "limit_mm": mech["deflection_limit_mm"],
            "limit_l360_mm": mech["deflection_limit_l360_mm"],
            "limit_l250_mm": mech["deflection_limit_l250_mm"],
            "passes_target": mech["passes_target_deflection"],
            "passes_l360": mech["passes_l360"],
            "passes_l250": mech["passes_l250"],
        },
        "overall_pass": mech["overall_pass"],
        "lightest_passing_section": lightest_passing,
        "catalogue_check": catalogue_check,
        "profile": mech["profile"],
        "caveat": BEAM_CAVEAT,
    }


def render_beam_svg(result: dict[str, Any]) -> str:
    """Render a razor-sharp 3-panel structural beam pre-check engineering SVG."""
    width = 1280
    height = 940

    title = str(result.get("title", "Structural Opening Beam Pre-Check"))
    inputs = result["inputs"]
    sec = result["section"]
    rx = result["reactions"]
    forces = result["forces"]
    stress = result["stress"]
    defl = result["deflection"]
    overall_pass = bool(result["overall_pass"])
    rec = result.get("lightest_passing_section")
    profile = list(result.get("profile", []))
    caveat = str(result.get("caveat", BEAM_CAVEAT))

    span_m = float(inputs["span_m"])
    udl = float(inputs["total_udl_kn_m"])
    points = list(inputs.get("point_loads", []))
    m_max = float(forces["M_max_knm"])
    m_max_x = float(forces["M_max_x_m"])
    delta_max = float(defl["delta_max_mm"])
    delta_max_x = float(defl["delta_max_x_m"])
    limit_mm = float(defl["limit_mm"])
    limit_ratio = float(defl["limit_ratio"])
    limit_250 = float(defl["limit_l250_mm"])
    span_ratio = defl.get("span_to_deflection_ratio")
    span_ratio_txt = f"L/{span_ratio:.0f}" if span_ratio is not None else "n/a"

    status_col = PASS_GREEN if overall_pass else RUST
    status_txt = "PRE-CHECK PASS" if overall_pass else "PRE-CHECK FAIL"

    # Left column for 3 stacked engineering panels, right column for section card & summary
    px_l, px_r = 40.0, 916.0
    pw = px_r - px_l
    beam_x0, beam_x1 = px_l + 78.0, px_r - 48.0
    beam_w = beam_x1 - beam_x0

    def bx(x_m: float) -> float:
        return beam_x0 + (x_m / max(1e-9, span_m)) * beam_w

    # Right sidebar
    sx, sw = 934.0, 306.0

    subtitle = (
        f"Section: {sec['name']} | Span {span_m:.2f} m | "
        f"UDL {udl:.2f} kN/m | {len(points)} point load(s) | E = {inputs['E_gpa']:.0f} GPa, fy = {inputs['fy_mpa']:.0f} MPa"
    )

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="beam-title">',
        f'  <title id="beam-title">{escape(title)} ({escape(sec["name"])})</title>',
        "  <defs>",
        f'    <pattern id="beam-steel" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">',
        f'      <rect width="8" height="8" fill="#d7e1da"/>',
        f'      <line x1="0" y1="0" x2="0" y2="8" stroke="{FOREST}" stroke-width="1.0" stroke-opacity="0.45"/>',
        "    </pattern>",
        f'    <marker id="arrow-amber" viewBox="0 0 10 10" refX="5" refY="9" markerWidth="6" markerHeight="6" orient="auto">',
        f'      <path d="M 1 1 L 5 9 L 9 1 z" fill="{AMBER}"/>',
        "    </marker>",
        f'    <marker id="arrow-rust" viewBox="0 0 10 10" refX="5" refY="9" markerWidth="7" markerHeight="7" orient="auto">',
        f'      <path d="M 1 1 L 5 9 L 9 1 z" fill="{RUST}"/>',
        "    </marker>",
        f'    <marker id="arrow-forest" viewBox="0 0 10 10" refX="5" refY="1" markerWidth="7" markerHeight="7" orient="auto">',
        f'      <path d="M 1 9 L 5 1 L 9 9 z" fill="{FOREST}"/>',
        "    </marker>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{PAPER}"/>',
        f'  <rect x="14" y="14" width="{width - 28}" height="{height - 28}" rx="8" fill="none" stroke="{FOREST}" stroke-width="1.5"/>',
        # Header title block + bold engineering stamp
        '  <g class="title-block">',
        f'    <text x="38" y="46" font-size="23" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{escape(title)}</text>',
        f'    <text x="38" y="68" font-size="10.8" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(subtitle)}</text>',
        # Bold structural engineer stamp
        f'    <rect x="738" y="28" width="326" height="44" rx="5" fill="{PAPER_CARD}" stroke="{RUST}" stroke-width="1.8" stroke-dasharray="6 3"/>',
        f'    <text x="901" y="46" text-anchor="middle" font-size="9.5" font-weight="700" fill="{RUST}" letter-spacing="0.9" font-family="system-ui, sans-serif">TRIAL PRE-CHECK FOR STRUCTURAL ENGINEER</text>',
        f'    <text x="901" y="61" text-anchor="middle" font-size="8.4" fill="{MUTED_INK}" font-family="system-ui, sans-serif">Linear Euler-Bernoulli elastic sizing only (unfactored)</text>',
        # Pass/fail status chip
        f'    <rect x="1076" y="28" width="164" height="44" rx="5" fill="{status_col}"/>',
        f'    <text x="1158" y="46" text-anchor="middle" font-size="8.2" font-weight="700" fill="{PAPER_CARD}" fill-opacity="0.88" letter-spacing="0.7" font-family="system-ui, sans-serif">CHECK RESULT</text>',
        f'    <text x="1158" y="63" text-anchor="middle" font-size="12" font-weight="700" fill="{PAPER_CARD}" font-family="Georgia, serif">{status_txt}</text>',
        f'    <line x1="36" y1="84" x2="{width - 36}" y2="84" stroke="{FOREST}" stroke-width="1.2"/>',
        "  </g>",
    ]

    # === PANEL 1: LOAD SCHEMATIC ===
    p1_y, p1_h = 100.0, 210.0
    beam_y = p1_y + 118.0
    lines.append('  <g class="panel-load-schematic">')
    lines.append(
        f'    <rect x="{px_l:.1f}" y="{p1_y:.1f}" width="{pw:.1f}" height="{p1_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{px_l + 16:.1f}" y="{p1_y + 23:.1f}" font-size="11" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">1. LOAD SCHEMATIC &amp; SUPPORT REACTIONS</text>'
    )

    # UDL band and downward arrows
    if udl > 0.0:
        udl_top = beam_y - 44.0
        lines.append(
            f'    <rect x="{beam_x0:.1f}" y="{udl_top:.1f}" width="{beam_w:.1f}" height="38" '
            f'fill="{AMBER}" fill-opacity="0.12" stroke="{AMBER}" stroke-width="1.2"/>'
        )
        n_arrows = 13
        for i in range(n_arrows):
            ax = beam_x0 + (i / (n_arrows - 1)) * beam_w
            lines.append(
                f'    <line x1="{ax:.1f}" y1="{udl_top:.1f}" x2="{ax:.1f}" y2="{beam_y - 9:.1f}" '
                f'stroke="{AMBER}" stroke-width="1.2" marker-end="url(#arrow-amber)"/>'
            )
        lines.append(
            f'    <text x="{(beam_x0 + beam_x1) / 2.0:.1f}" y="{udl_top - 7:.1f}" text-anchor="middle" '
            f'font-size="9.6" font-weight="700" fill="{AMBER}" font-family="system-ui, sans-serif">'
            f'UDL w = {udl:.2f} kN/m</text>'
        )

    # Point loads
    for pl in points:
        px_pt = bx(pl["position_m"])
        top_pt = beam_y - 72.0
        lines.append(
            f'    <line x1="{px_pt:.1f}" y1="{top_pt:.1f}" x2="{px_pt:.1f}" y2="{beam_y - 9:.1f}" '
            f'stroke="{RUST}" stroke-width="2.4" marker-end="url(#arrow-rust)"/>'
        )
        lines.append(
            f'    <text x="{px_pt:.1f}" y="{top_pt - 5:.1f}" text-anchor="middle" font-size="9.2" '
            f'font-weight="700" fill="{RUST}" font-family="system-ui, sans-serif">'
            f'{escape(pl["label"])} = {pl["load_kn"]:.1f} kN @ {pl["position_m"]:.2f} m</text>'
        )

    # Beam bar
    lines.append(
        f'    <rect x="{beam_x0:.1f}" y="{beam_y - 6:.1f}" width="{beam_w:.1f}" height="12" '
        f'fill="url(#beam-steel)" stroke="{FOREST}" stroke-width="1.8"/>'
    )
    # Pin support at A (triangle)
    lines.append(
        f'    <polygon points="{beam_x0:.1f},{beam_y + 6:.1f} {beam_x0 - 11:.1f},{beam_y + 23:.1f} {beam_x0 + 11:.1f},{beam_y + 23:.1f}" '
        f'fill="{PAPER}" stroke="{FOREST}" stroke-width="1.6"/>'
    )
    # Roller support at B (triangle + small circle)
    lines.append(
        f'    <polygon points="{beam_x1:.1f},{beam_y + 6:.1f} {beam_x1 - 11:.1f},{beam_y + 20:.1f} {beam_x1 + 11:.1f},{beam_y + 20:.1f}" '
        f'fill="{PAPER}" stroke="{FOREST}" stroke-width="1.6"/>'
    )
    lines.append(
        f'    <circle cx="{beam_x1:.1f}" cy="{beam_y + 24.5:.1f}" r="3.5" fill="{PAPER}" stroke="{FOREST}" stroke-width="1.4"/>'
    )

    # Upward reaction arrows and callouts
    lines.append(
        f'    <line x1="{beam_x0:.1f}" y1="{beam_y + 62:.1f}" x2="{beam_x0:.1f}" y2="{beam_y + 29:.1f}" '
        f'stroke="{FOREST}" stroke-width="2.0" marker-end="url(#arrow-forest)"/>'
    )
    lines.append(
        f'    <text x="{beam_x0:.1f}" y="{beam_y + 76:.1f}" text-anchor="middle" font-size="9.5" '
        f'font-weight="700" fill="{FOREST}" font-family="system-ui, sans-serif">R_A = {rx["R_A_kn"]:.2f} kN</text>'
    )
    lines.append(
        f'    <line x1="{beam_x1:.1f}" y1="{beam_y + 62:.1f}" x2="{beam_x1:.1f}" y2="{beam_y + 29:.1f}" '
        f'stroke="{FOREST}" stroke-width="2.0" marker-end="url(#arrow-forest)"/>'
    )
    lines.append(
        f'    <text x="{beam_x1:.1f}" y="{beam_y + 76:.1f}" text-anchor="middle" font-size="9.5" '
        f'font-weight="700" fill="{FOREST}" font-family="system-ui, sans-serif">R_B = {rx["R_B_kn"]:.2f} kN</text>'
    )

    # Span dimension line
    dim_y = beam_y + 46.0
    lines.append(
        f'    <line x1="{beam_x0 + 18:.1f}" y1="{dim_y:.1f}" x2="{beam_x1 - 18:.1f}" y2="{dim_y:.1f}" '
        f'stroke="{MUTED_INK}" stroke-width="1.0" stroke-dasharray="3 2"/>'
    )
    lines.append(
        f'    <text x="{(beam_x0 + beam_x1) / 2.0:.1f}" y="{dim_y - 5:.1f}" text-anchor="middle" '
        f'font-size="9.8" font-weight="700" fill="{INK}" font-family="Georgia, serif">Clear Span L = {span_m:.2f} m ({span_m * 1000:.0f} mm)</text>'
    )
    lines.append("  </g>")

    # === PANEL 2: BENDING MOMENT DIAGRAM ===
    p2_y, p2_h = 324.0, 224.0
    m_base_y = p2_y + 44.0
    m_plot_h = 142.0
    m_scale_max = max(1.0, m_max * 1.18)

    def my(m_val: float) -> float:
        # Sagging moment plotted downward from baseline (structural convention)
        return m_base_y + (max(0.0, m_val) / m_scale_max) * m_plot_h

    lines.append('  <g class="panel-bending-moment">')
    lines.append(
        f'    <rect x="{px_l:.1f}" y="{p2_y:.1f}" width="{pw:.1f}" height="{p2_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{px_l + 16:.1f}" y="{p2_y + 23:.1f}" font-size="11" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">2. BENDING MOMENT DIAGRAM (SAGGING, kNm)</text>'
    )
    # Gridlines at 0, 50%, 100% of scale
    for frac in (0.0, 0.5, 1.0):
        gv = frac * m_scale_max
        gy = my(gv)
        lines.append(
            f'    <line x1="{beam_x0:.1f}" y1="{gy:.1f}" x2="{beam_x1:.1f}" y2="{gy:.1f}" '
            f'stroke="{FOREST if frac == 0 else SAGE}" stroke-width="{"1.2" if frac == 0 else "0.7"}"'
            f'{"" if frac == 0 else " stroke-dasharray=\"3 3\""}/>'
        )
        lines.append(
            f'    <text x="{beam_x0 - 8:.1f}" y="{gy + 3.5:.1f}" text-anchor="end" font-size="9" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{gv:.1f}</text>'
        )
    lines.append(
        f'    <text x="{px_l + 18:.1f}" y="{m_base_y + m_plot_h / 2.0:.1f}" font-size="8.8" '
        f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">kNm</text>'
    )

    if profile:
        poly_pts = [(beam_x0, m_base_y)]
        curve_pts = []
        for pt in profile:
            cx, cy = bx(pt["x_m"]), my(pt["moment_knm"])
            poly_pts.append((cx, cy))
            curve_pts.append((cx, cy))
        poly_pts.append((beam_x1, m_base_y))
        m_col = AMBER if stress["passes"] else RUST
        lines.append(
            f'    <polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in poly_pts)}" '
            f'fill="{m_col}" fill-opacity="0.18" stroke="none"/>'
        )
        lines.append(
            f'    <polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in curve_pts)}" '
            f'fill="none" stroke="{m_col}" stroke-width="2.4" stroke-linejoin="round"/>'
        )
        # Peak callout
        pk_x, pk_y = bx(m_max_x), my(m_max)
        lines.append(f'    <circle cx="{pk_x:.1f}" cy="{pk_y:.1f}" r="4.5" fill="{m_col}" stroke="{PAPER_CARD}" stroke-width="1.5"/>')
        lbl_y = min(p2_y + p2_h - 14.0, pk_y + 18.0)
        lines.append(
            f'    <text x="{pk_x:.1f}" y="{lbl_y:.1f}" text-anchor="middle" font-size="9.6" font-weight="700" '
            f'fill="{INK}" font-family="system-ui, sans-serif">'
            f'M_max = {m_max:.2f} kNm @ {m_max_x:.2f} m | sigma = {stress["sigma_max_mpa"]:.1f} MPa ({stress["utilisation_pct"]:.1f}% fy)</text>'
        )
    lines.append("  </g>")

    # === PANEL 3: DEFLECTION CURVE ===
    p3_y, p3_h = 562.0, 232.0
    d_base_y = p3_y + 44.0
    d_plot_h = 148.0
    d_scale_max = max(1.0, max(delta_max, limit_mm, limit_250) * 1.18)

    def dy(d_val: float) -> float:
        return d_base_y + (max(0.0, d_val) / d_scale_max) * d_plot_h

    lines.append('  <g class="panel-deflection">')
    lines.append(
        f'    <rect x="{px_l:.1f}" y="{p3_y:.1f}" width="{pw:.1f}" height="{p3_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{px_l + 16:.1f}" y="{p3_y + 23:.1f}" font-size="11" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">3. ELASTIC DEFLECTION CURVE (mm) &amp; SERVICEABILITY LIMITS</text>'
    )

    for frac in (0.0, 0.5, 1.0):
        gv = frac * d_scale_max
        gy = dy(gv)
        lines.append(
            f'    <line x1="{beam_x0:.1f}" y1="{gy:.1f}" x2="{beam_x1:.1f}" y2="{gy:.1f}" '
            f'stroke="{FOREST if frac == 0 else SAGE}" stroke-width="{"1.2" if frac == 0 else "0.7"}"'
            f'{"" if frac == 0 else " stroke-dasharray=\"3 3\""}/>'
        )
        lines.append(
            f'    <text x="{beam_x0 - 8:.1f}" y="{gy + 3.5:.1f}" text-anchor="end" font-size="9" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{gv:.1f}</text>'
        )
    lines.append(
        f'    <text x="{px_l + 18:.1f}" y="{d_base_y + d_plot_h / 2.0:.1f}" font-size="8.8" '
        f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">mm</text>'
    )

    # Target limit line (e.g. L/360) and secondary L/250 reference
    lim_y = dy(limit_mm)
    lines.append(
        f'    <line x1="{beam_x0:.1f}" y1="{lim_y:.1f}" x2="{beam_x1:.1f}" y2="{lim_y:.1f}" '
        f'stroke="{RUST}" stroke-width="1.5" stroke-dasharray="6 4"/>'
    )
    lines.append(
        f'    <text x="{beam_x1 - 4:.1f}" y="{lim_y - 5:.1f}" text-anchor="end" font-size="8.8" '
        f'font-weight="700" fill="{RUST}" font-family="system-ui, sans-serif">Target L/{limit_ratio:.0f} = {limit_mm:.2f} mm</text>'
    )
    if abs(limit_ratio - 250.0) > 1.0:
        lim250_y = dy(limit_250)
        lines.append(
            f'    <line x1="{beam_x0:.1f}" y1="{lim250_y:.1f}" x2="{beam_x1:.1f}" y2="{lim250_y:.1f}" '
            f'stroke="{AMBER}" stroke-width="1.1" stroke-dasharray="3 3"/>'
        )
        lines.append(
            f'    <text x="{beam_x1 - 4:.1f}" y="{lim250_y - 4:.1f}" text-anchor="end" font-size="8.2" '
            f'fill="{AMBER}" font-family="system-ui, sans-serif">L/250 = {limit_250:.2f} mm</text>'
        )

    if profile:
        d_col = PASS_GREEN if defl["passes_target"] else RUST
        poly_d = [(beam_x0, d_base_y)]
        curve_d = []
        for pt in profile:
            cx, cy = bx(pt["x_m"]), dy(pt["deflection_mm"])
            poly_d.append((cx, cy))
            curve_d.append((cx, cy))
        poly_d.append((beam_x1, d_base_y))
        lines.append(
            f'    <polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in poly_d)}" '
            f'fill="{d_col}" fill-opacity="0.14" stroke="none"/>'
        )
        lines.append(
            f'    <polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in curve_d)}" '
            f'fill="none" stroke="{d_col}" stroke-width="2.6" stroke-linejoin="round"/>'
        )
        dp_x, dp_y = bx(delta_max_x), dy(delta_max)
        lines.append(f'    <circle cx="{dp_x:.1f}" cy="{dp_y:.1f}" r="4.5" fill="{d_col}" stroke="{PAPER_CARD}" stroke-width="1.5"/>')
        dlbl_y = min(p3_y + p3_h - 14.0, dp_y + 18.0)
        lines.append(
            f'    <text x="{dp_x:.1f}" y="{dlbl_y:.1f}" text-anchor="middle" font-size="9.6" font-weight="700" '
            f'fill="{d_col}" font-family="system-ui, sans-serif">'
            f'delta_max = {delta_max:.2f} mm ({span_ratio_txt}) @ {delta_max_x:.2f} m</text>'
        )
    lines.append("  </g>")

    # === RIGHT SIDEBAR: SECTION CARD, METRICS & LIGHTEST PASSING ===
    lines.append('  <g class="beam-sidebar">')
    lines.append(
        f'    <rect x="{sx:.1f}" y="100" width="{sw:.1f}" height="694" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{sx + 16:.1f}" y="124" font-size="11" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">TRIAL SECTION PROPERTIES</text>'
    )
    lines.append(
        f'    <text x="{sx + 16:.1f}" y="150" font-size="17" font-weight="700" '
        f'fill="{FOREST}" font-family="Georgia, serif">{escape(sec["name"])}</text>'
    )

    # Mini I-beam cross-section diagram
    icx = sx + sw - 54.0
    icy = 180.0
    lines.append(
        f'    <path d="M {icx - 22:.1f} {icy - 28:.1f} h 44 v 8 h -17 v 40 h 17 v 8 h -44 v -8 h 17 v -40 h -17 z" '
        f'fill="url(#beam-steel)" stroke="{FOREST}" stroke-width="1.5"/>'
    )

    prop_rows = [
        ("Standard", f"{sec.get('standard', 'UK')} catalogue"),
        ("Depth x Width", f"{sec['depth_mm']:.1f} x {sec['width_mm']:.1f} mm"),
        ("Unit Mass", f"{sec['mass_kg_m']:.1f} kg/m"),
        ("Second Moment I_xx", f"{sec['I_xx_cm4']:.1f} cm4"),
        ("Elastic Modulus W_el", f"{sec['W_el_cm3']:.1f} cm3"),
    ]
    for idx, (k, v) in enumerate(prop_rows):
        ry = 176.0 + idx * 22.0
        lines.append(f'    <text x="{sx + 16:.1f}" y="{ry:.1f}" font-size="9.2" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{k}</text>')
        lines.append(f'    <text x="{sx + 196:.1f}" y="{ry:.1f}" text-anchor="end" font-size="9.4" font-weight="700" fill="{INK}" font-family="system-ui, sans-serif">{escape(v)}</text>')

    lines.append(f'    <line x1="{sx + 14:.1f}" y1="296" x2="{sx + sw - 14:.1f}" y2="296" stroke="{SAGE}" stroke-width="0.9"/>')
    lines.append(
        f'    <text x="{sx + 16:.1f}" y="318" font-size="11" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">DESIGN CHECK SUMMARY</text>'
    )

    check_rows = [
        ("End Reactions R_A / R_B", f"{rx['R_A_kn']:.1f} / {rx['R_B_kn']:.1f} kN", INK),
        ("Peak Shear V_max", f"{forces['V_max_kn']:.2f} kN", INK),
        ("Peak Moment M_max", f"{m_max:.2f} kNm", INK),
        ("Bending Stress sigma", f"{stress['sigma_max_mpa']:.1f} MPa", PASS_GREEN if stress["passes"] else RUST),
        ("Stress Utilisation", f"{stress['utilisation_pct']:.1f}% of {stress['fy_mpa']:.0f} MPa", PASS_GREEN if stress["passes"] else RUST),
        ("Max Deflection delta", f"{delta_max:.2f} mm ({span_ratio_txt})", PASS_GREEN if defl["passes_target"] else RUST),
        ("L/360 Limit Check", "PASS" if defl["passes_l360"] else "FAIL", PASS_GREEN if defl["passes_l360"] else RUST),
        ("L/250 Limit Check", "PASS" if defl["passes_l250"] else "FAIL", PASS_GREEN if defl["passes_l250"] else RUST),
    ]
    for idx, (k, v, col) in enumerate(check_rows):
        ry = 342.0 + idx * 25.0
        lines.append(f'    <text x="{sx + 16:.1f}" y="{ry:.1f}" font-size="9.3" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{k}</text>')
        lines.append(f'    <text x="{sx + sw - 16:.1f}" y="{ry:.1f}" text-anchor="end" font-size="9.6" font-weight="700" fill="{col}" font-family="system-ui, sans-serif">{escape(v)}</text>')

    lines.append(f'    <line x1="{sx + 14:.1f}" y1="552" x2="{sx + sw - 14:.1f}" y2="552" stroke="{SAGE}" stroke-width="0.9"/>')
    lines.append(
        f'    <text x="{sx + 16:.1f}" y="575" font-size="10.5" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">LIGHTEST PASSING ({escape(inputs["standard"])})</text>'
    )

    if rec:
        lines.append(
            f'    <rect x="{sx + 16:.1f}" y="588" width="{sw - 32:.1f}" height="82" rx="5" '
            f'fill="#e6f0ea" stroke="{PASS_GREEN}" stroke-width="1.2"/>'
        )
        lines.append(
            f'    <text x="{sx + 28:.1f}" y="611" font-size="14.5" font-weight="700" '
            f'fill="{FOREST}" font-family="Georgia, serif">{escape(rec["name"])}</text>'
        )
        lines.append(
            f'    <text x="{sx + 28:.1f}" y="631" font-size="9.2" fill="{INK}" font-family="system-ui, sans-serif">'
            f'Mass {rec["mass_kg_m"]:.1f} kg/m | Depth {rec["depth_mm"]:.0f} mm</text>'
        )
        rec_ratio = f"L/{rec['span_to_deflection_ratio']:.0f}" if rec["span_to_deflection_ratio"] else "n/a"
        lines.append(
            f'    <text x="{sx + 28:.1f}" y="650" font-size="9.2" font-weight="600" fill="{PASS_GREEN}" '
            f'font-family="system-ui, sans-serif">delta = {rec["delta_max_mm"]:.2f} mm ({rec_ratio}) | {rec["stress_utilisation_pct"]:.1f}% fy</text>'
        )
    else:
        lines.append(
            f'    <rect x="{sx + 16:.1f}" y="588" width="{sw - 32:.1f}" height="74" rx="5" '
            f'fill="#f5e3dc" stroke="{RUST}" stroke-width="1.2"/>'
        )
        lines.append(
            f'    <text x="{sx + 28:.1f}" y="614" font-size="11" font-weight="700" '
            f'fill="{RUST}" font-family="system-ui, sans-serif">No standard section passes</text>'
        )
        lines.append(
            f'    <text x="{sx + 28:.1f}" y="636" font-size="9.2" fill="{INK}" '
            f'font-family="system-ui, sans-serif">Refer to engineer for deeper section</text>'
        )
        lines.append(
            f'    <text x="{sx + 28:.1f}" y="651" font-size="9.2" fill="{INK}" '
            f'font-family="system-ui, sans-serif">or twin-beam / column arrangement.</text>'
        )

    # Compact legend inside sidebar footer
    lines.append(
        f'    <text x="{sx + 16:.1f}" y="704" font-size="9.5" font-weight="700" fill="{FOREST}" '
        f'letter-spacing="0.6" font-family="system-ui, sans-serif">KEY</text>'
    )
    key_rows = [
        (AMBER, "UDL / Bending moment curve"),
        (RUST, "Point load / Deflection limit"),
        (PASS_GREEN, "Passing elastic deflection"),
    ]
    for idx, (col, lbl) in enumerate(key_rows):
        ky = 724.0 + idx * 20.0
        lines.append(f'    <rect x="{sx + 16:.1f}" y="{ky - 8:.1f}" width="16" height="8" rx="2" fill="{col}"/>')
        lines.append(f'    <text x="{sx + 40:.1f}" y="{ky:.1f}" font-size="9" fill="{INK}" font-family="system-ui, sans-serif">{lbl}</text>')
    lines.append("  </g>")

    # === FOOTER CAVEAT BANNER ===
    lines.append('  <g class="footer-caveat">')
    lines.append(
        f'    <rect x="40" y="810" width="1200" height="96" rx="6" fill="{PAPER_CARD}" stroke="{RUST}" stroke-width="1.2"/>'
    )
    lines.append(
        f'    <rect x="56" y="826" width="188" height="24" rx="3" fill="{RUST}"/>'
    )
    lines.append(
        f'    <text x="150" y="841.5" text-anchor="middle" font-size="8.6" font-weight="700" '
        f'fill="{PAPER_CARD}" letter-spacing="0.6" font-family="system-ui, sans-serif">STRUCTURAL ENGINEER BRIEF</text>'
    )
    # Split caveat cleanly across two lines for readability
    mid_split = caveat.find("Not for ")
    line1 = caveat[:mid_split].strip() if mid_split > 0 else caveat
    line2 = caveat[mid_split:].strip() if mid_split > 0 else ""
    lines.append(
        f'    <text x="258" y="842" font-size="9.6" font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(line1)}</text>'
    )
    if line2:
        lines.append(
            f'    <text x="258" y="861" font-size="9.4" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(line2)}</text>'
        )
    lines.append(
        f'    <text x="56" y="886" font-size="8.8" fill="{MUTED_INK}" font-family="system-ui, sans-serif">'
        f'Formula: Euler-Bernoulli superposition (UDL 5wL^4/384EI + point loads). Verify bearings, lateral restraint, shear, and Eurocode 3 / AISC load combinations with a chartered engineer.</text>'
    )
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
