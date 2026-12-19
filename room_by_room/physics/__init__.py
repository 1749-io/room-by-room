"""Pure-Python, zero-external-dependency engineering pre-check engines for Room by Room.

Provides four fast (< 1 s) feasibility screening modules:
- solar: NOAA/Meeus solar position, 3D obstruction shading/glare, rooftop PV yield, sun-path SVG
- beam: Euler-Bernoulli beam sizing (UK UB & US W-shapes) and 3-panel structural SVG
- thermal: 8,760-hour lumped-capacitance room comfort screener, synthetic TMY / CSV loader, comfort SVG
- phasing: Critical Path Method (CPM) programme, facility conflict audit, slip sensitivity, Gantt SVG
"""

from __future__ import annotations

from room_by_room.physics.beam import (
    ALL_SECTIONS,
    UK_UB_SECTIONS,
    US_W_SECTIONS,
    analyse_beam,
    list_sections,
    render_beam_svg,
)
from room_by_room.physics.phasing import (
    analyse_programme,
    render_gantt_svg,
)
from room_by_room.physics.solar import (
    analyse_shading,
    estimate_rooftop_pv,
    render_sun_path_svg,
    solar_position,
)
from room_by_room.physics.thermal import (
    CITY_PROFILES,
    DEFAULT_RETROFIT_OPTIONS,
    generate_climate_8760,
    load_climate_csv,
    render_thermal_svg,
    simulate_room_year,
)

__all__ = [
    "ALL_SECTIONS",
    "CITY_PROFILES",
    "DEFAULT_RETROFIT_OPTIONS",
    "UK_UB_SECTIONS",
    "US_W_SECTIONS",
    "analyse_beam",
    "analyse_programme",
    "analyse_shading",
    "estimate_rooftop_pv",
    "generate_climate_8760",
    "list_sections",
    "load_climate_csv",
    "render_beam_svg",
    "render_gantt_svg",
    "render_sun_path_svg",
    "render_thermal_svg",
    "simulate_room_year",
    "solar_position",
]
