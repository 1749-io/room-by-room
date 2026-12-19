"""Pure-Python 8,760-hour lumped-capacitance room thermal comfort screener.

Zero external dependencies beyond the Python 3.11+ standard library.
Provides a deterministic synthetic Typical Meteorological Year (TMY) 8,760-hour
climate generator for ten UK, US, European and Australian cities, a CSV loader
compatible with real hourly datasets (including Orchard Fold's hourly.csv),
a fast exact-step lumped-capacitance thermal solver comparing retrofit options,
and a publication-grade architectural comfort comparison SVG.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path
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

THERMAL_CAVEAT = (
    "Trial feasibility pre-check only, prepared to brief a qualified M&E "
    "engineer or thermal modeller. Single-zone lumped-capacitance screening "
    "model; not a Building Regulations Part O, CIBSE TM59, PHPP, or EnergyPlus "
    "compliance submission."
)

MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
SEASON_ORDER = ("Winter", "Spring", "Summer", "Autumn")

# Representative climate parameters calibrated against TMY / IWEC climatology
CITY_PROFILES: dict[str, dict[str, Any]] = {
    "london": {
        "label": "London, UK",
        "latitude_deg": 51.48,
        "longitude_deg": -0.12,
        "mean_c": 11.2,
        "season_amp_c": 7.0,
        "diurnal_amp_c": 4.2,
        "synoptic_amp_c": 4.2,
        "kt_mean": 0.39,
        "kt_season_amp": 0.09,
    },
    "manchester": {
        "label": "Manchester, UK",
        "latitude_deg": 53.48,
        "longitude_deg": -2.24,
        "mean_c": 10.1,
        "season_amp_c": 6.4,
        "diurnal_amp_c": 3.8,
        "synoptic_amp_c": 4.0,
        "kt_mean": 0.36,
        "kt_season_amp": 0.08,
    },
    "edinburgh": {
        "label": "Edinburgh, UK",
        "latitude_deg": 55.95,
        "longitude_deg": -3.19,
        "mean_c": 9.2,
        "season_amp_c": 5.9,
        "diurnal_amp_c": 3.6,
        "synoptic_amp_c": 3.8,
        "kt_mean": 0.35,
        "kt_season_amp": 0.09,
    },
    "new_york": {
        "label": "New York, US",
        "latitude_deg": 40.71,
        "longitude_deg": -74.01,
        "mean_c": 12.8,
        "season_amp_c": 12.4,
        "diurnal_amp_c": 4.8,
        "synoptic_amp_c": 5.2,
        "kt_mean": 0.52,
        "kt_season_amp": 0.07,
    },
    "chicago": {
        "label": "Chicago, US",
        "latitude_deg": 41.88,
        "longitude_deg": -87.63,
        "mean_c": 10.4,
        "season_amp_c": 14.3,
        "diurnal_amp_c": 5.0,
        "synoptic_amp_c": 5.8,
        "kt_mean": 0.50,
        "kt_season_amp": 0.09,
    },
    "austin": {
        "label": "Austin, US",
        "latitude_deg": 30.27,
        "longitude_deg": -97.74,
        "mean_c": 20.6,
        "season_amp_c": 9.8,
        "diurnal_amp_c": 6.2,
        "synoptic_amp_c": 4.5,
        "kt_mean": 0.60,
        "kt_season_amp": 0.07,
    },
    "seattle": {
        "label": "Seattle, US",
        "latitude_deg": 47.61,
        "longitude_deg": -122.33,
        "mean_c": 11.4,
        "season_amp_c": 6.8,
        "diurnal_amp_c": 4.5,
        "synoptic_amp_c": 3.5,
        "kt_mean": 0.45,
        "kt_season_amp": 0.16,
    },
    "san_francisco": {
        "label": "San Francisco, US",
        "latitude_deg": 37.77,
        "longitude_deg": -122.42,
        "mean_c": 14.2,
        "season_amp_c": 3.6,
        "diurnal_amp_c": 4.0,
        "synoptic_amp_c": 3.0,
        "kt_mean": 0.58,
        "kt_season_amp": 0.10,
    },
    "berlin": {
        "label": "Berlin, Germany",
        "latitude_deg": 52.52,
        "longitude_deg": 13.40,
        "mean_c": 10.2,
        "season_amp_c": 9.8,
        "diurnal_amp_c": 4.8,
        "synoptic_amp_c": 4.6,
        "kt_mean": 0.45,
        "kt_season_amp": 0.11,
    },
    "sydney": {
        "label": "Sydney, Australia",
        "latitude_deg": -33.87,
        "longitude_deg": 151.21,
        "mean_c": 18.2,
        "season_amp_c": 5.5,
        "diurnal_amp_c": 4.6,
        "synoptic_amp_c": 3.4,
        "kt_mean": 0.58,
        "kt_season_amp": 0.06,
    },
}

DEFAULT_RETROFIT_OPTIONS: list[dict[str, Any]] = [
    {
        "name": "Existing",
        "roof_insulated": False,
        "glass_g": 0.68,
        "glass_u": 2.80,
        "roof_u": 2.80,
        "external_screens": False,
        "screen_transmission": 0.16,
        "vent_ach": 2.5,
        "base_ach": 0.65,
        "heat_kw": 1.8,
        "preheat": False,
        "cool_kw": 0.0,
    },
    {
        "name": "External screens",
        "roof_insulated": False,
        "glass_g": 0.68,
        "glass_u": 2.80,
        "roof_u": 2.80,
        "external_screens": True,
        "screen_transmission": 0.16,
        "vent_ach": 2.5,
        "base_ach": 0.65,
        "heat_kw": 1.8,
        "preheat": False,
        "cool_kw": 0.0,
    },
    {
        "name": "Cross ventilation",
        "roof_insulated": False,
        "glass_g": 0.68,
        "glass_u": 2.80,
        "roof_u": 2.80,
        "external_screens": False,
        "screen_transmission": 0.16,
        "vent_ach": 6.0,
        "base_ach": 0.65,
        "heat_kw": 1.8,
        "preheat": False,
        "cool_kw": 0.0,
    },
    {
        "name": "Insulated roof + low-g glazing",
        "roof_insulated": True,
        "glass_g": 0.40,
        "glass_u": 1.25,
        "roof_u": 0.18,
        "external_screens": False,
        "screen_transmission": 0.16,
        "vent_ach": 2.5,
        "base_ach": 0.65,
        "heat_kw": 1.8,
        "preheat": False,
        "cool_kw": 0.0,
    },
    {
        "name": "Combined passive",
        "roof_insulated": True,
        "glass_g": 0.40,
        "glass_u": 1.25,
        "roof_u": 0.18,
        "external_screens": True,
        "screen_transmission": 0.16,
        "vent_ach": 6.0,
        "base_ach": 0.65,
        "heat_kw": 1.8,
        "preheat": False,
        "cool_kw": 0.0,
    },
    {
        "name": "All-season heated",
        "roof_insulated": True,
        "glass_g": 0.40,
        "glass_u": 1.25,
        "roof_u": 0.18,
        "external_screens": True,
        "screen_transmission": 0.16,
        "vent_ach": 6.0,
        "base_ach": 0.65,
        "heat_kw": 2.8,
        "preheat": True,
        "cool_kw": 1.8,
    },
]

_ORIENTATION_MAP = {
    "north": 0.0,
    "n": 0.0,
    "ne": 45.0,
    "east": 90.0,
    "e": 90.0,
    "se": 135.0,
    "south": 180.0,
    "s": 180.0,
    "sw": 225.0,
    "west": 270.0,
    "w": 270.0,
    "nw": 315.0,
}


def _normalise_city_key(city: str) -> str:
    key = city.strip().lower().replace("-", "_").replace(" ", "_")
    if key not in CITY_PROFILES:
        supported = ", ".join(sorted(CITY_PROFILES.keys()))
        raise ValueError(f"Unsupported city '{city}'. Supported cities: {supported}")
    return key


def generate_climate_8760(city: str = "london") -> dict[str, Any]:
    """Generate a deterministic 8,760-hour representative synthetic TMY climate file."""
    key = _normalise_city_key(city)
    prof = CITY_PROFILES[key]
    lat = float(prof["latitude_deg"])
    lon = float(prof["longitude_deg"])
    hemisphere = "north" if lat >= 0.0 else "south"
    lat_rad = math.radians(lat)
    sin_lat = math.sin(lat_rad)
    cos_lat = math.cos(lat_rad)

    mean_c = float(prof["mean_c"])
    s_amp = float(prof["season_amp_c"])
    d_amp = float(prof["diurnal_amp_c"])
    syn_amp = float(prof["synoptic_amp_c"])
    kt_mean = float(prof["kt_mean"])
    kt_amp = float(prof["kt_season_amp"])

    # Peak warmth ~ day 202 in Northern Hemisphere, ~ day 20 in Southern Hemisphere
    warm_peak_doy = 202.0 if hemisphere == "north" else 20.0
    sun_peak_doy = 172.0 if hemisphere == "north" else 355.0

    months: list[int] = []
    hours: list[int] = []
    outside_c: list[float] = []
    sun_alt_deg: list[float] = []
    sun_az_deg: list[float] = []
    dni_w_m2: list[float] = []
    dhi_w_m2: list[float] = []
    ghi_w_m2: list[float] = []
    beam_trans: list[float] = []

    doy = 0
    two_pi = 2.0 * math.pi
    for m_idx, ndays in enumerate(MONTH_DAYS):
        m_num = m_idx + 1
        for _ in range(ndays):
            doy += 1
            # Spencer (1971) solar declination & equation of time
            b = two_pi * (doy - 1) / 365.0
            dec_rad = (
                0.006918
                - 0.399912 * math.cos(b)
                + 0.070257 * math.sin(b)
                - 0.006758 * math.cos(2.0 * b)
                + 0.000907 * math.sin(2.0 * b)
                - 0.002697 * math.cos(3.0 * b)
                + 0.001480 * math.sin(3.0 * b)
            )
            sin_dec = math.sin(dec_rad)
            cos_dec = math.cos(dec_rad)
            e0 = 1361.0 * (1.0 + 0.033 * math.cos(two_pi * doy / 365.0))

            # Deterministic multi-day synoptic temperature and cloud waves
            season_temp = s_amp * math.cos(two_pi * (doy - warm_peak_doy) / 365.0)
            syn_temp = syn_amp * (
                0.55 * math.sin(two_pi * doy / 11.3 + 0.7)
                + 0.30 * math.cos(two_pi * doy / 5.7 + 1.9)
                + 0.15 * math.sin(two_pi * doy / 23.1 + 0.2)
            )
            season_kt = kt_amp * math.cos(two_pi * (doy - sun_peak_doy) / 365.0)
            # Clearer skies correlate positively with warm high-pressure spells
            cloud_wave = (
                0.15 * math.sin(two_pi * doy / 6.4 + 1.1)
                + 0.10 * math.cos(two_pi * doy / 13.7 + 0.4)
                + 0.05 * (syn_temp / max(1.0, syn_amp))
            )
            day_kt = max(0.16, min(0.78, kt_mean + season_kt + cloud_wave))
            day_diurnal = d_amp * (0.65 + 0.75 * day_kt)

            for hr in range(24):
                months.append(m_num)
                hours.append(hr)

                # Local midpoint hour (hr + 0.5); diurnal peak around 15:00 local
                t_local = hr + 0.5
                diurnal_val = -day_diurnal * math.cos(two_pi * (t_local - 3.0) / 24.0)
                t_out = mean_c + season_temp + syn_temp + diurnal_val
                outside_c.append(round(t_out, 2))

                # Solar geometry at local solar time (hr + 0.5)
                ha_rad = math.radians(15.0 * (t_local - 12.0))
                cos_z = max(-1.0, min(1.0, sin_lat * sin_dec + cos_lat * cos_dec * math.cos(ha_rad)))
                alt_rad = math.asin(cos_z)
                alt_deg = math.degrees(alt_rad)

                sin_az_num = -math.sin(ha_rad) * cos_dec
                cos_az_num = sin_dec * cos_lat - cos_dec * sin_lat * math.cos(ha_rad)
                az_deg = math.degrees(math.atan2(sin_az_num, cos_az_num)) % 360.0

                sun_alt_deg.append(round(alt_deg, 2))
                sun_az_deg.append(round(az_deg, 2))

                if alt_deg <= 0.5:
                    ghi_w_m2.append(0.0)
                    dhi_w_m2.append(0.0)
                    dni_w_m2.append(0.0)
                else:
                    sin_alt = math.sin(alt_rad)
                    # Mild hourly cloud flicker around daily clearness
                    hr_kt = max(0.12, min(0.80, day_kt * (1.0 + 0.08 * math.sin(hr * 1.3 + doy * 0.7))))
                    ghi = e0 * sin_alt * hr_kt
                    # Erbs (1982) diffuse fraction correlation
                    if hr_kt <= 0.22:
                        diff_frac = 1.0 - 0.09 * hr_kt
                    elif hr_kt <= 0.80:
                        diff_frac = (
                            0.9511
                            - 0.1604 * hr_kt
                            + 4.388 * (hr_kt ** 2)
                            - 16.638 * (hr_kt ** 3)
                            + 12.336 * (hr_kt ** 4)
                        )
                    else:
                        diff_frac = 0.165
                    diff_frac = max(0.165, min(0.95, diff_frac))
                    dhi = ghi * diff_frac
                    dni = min(980.0, max(0.0, (ghi - dhi) / max(0.08, sin_alt)))
                    ghi_w_m2.append(round(ghi, 1))
                    dhi_w_m2.append(round(dhi, 1))
                    dni_w_m2.append(round(dni, 1))
                beam_trans.append(1.0)

    return {
        "city": key,
        "label": prof["label"],
        "latitude_deg": lat,
        "longitude_deg": lon,
        "hemisphere": hemisphere,
        "source": "synthetic_tmy",
        "hours": len(outside_c),
        "month": months,
        "hour": hours,
        "outside_c": outside_c,
        "sun_altitude_deg": sun_alt_deg,
        "sun_azimuth_deg": sun_az_deg,
        "dni_w_m2": dni_w_m2,
        "dhi_w_m2": dhi_w_m2,
        "ghi_w_m2": ghi_w_m2,
        "beam_transmission": beam_trans,
        "caveat": THERMAL_CAVEAT,
    }


def _find_col(fieldnames: list[str], candidates: tuple[str, ...]) -> str | None:
    lower_map = {name.strip().lower(): name for name in fieldnames}
    for cand in candidates:
        if cand.lower() in lower_map:
            return lower_map[cand.lower()]
    return None


def load_climate_csv(
    path: str | Path,
    *,
    latitude_deg: float = 51.15,
    longitude_deg: float = -0.18,
    city_name: str | None = None,
) -> dict[str, Any]:
    """Load an hourly CSV weather/solar file (including Orchard Fold's hourly.csv).

    Supports explicit GHI/DNI/DHI columns when present, and derives physically
    consistent hourly irradiance from solar altitude and daily temperature
    range when the CSV contains temperatures and solar angles only.
    """
    csv_path = Path(path)
    if not csv_path.is_file():
        raise FileNotFoundError(f"Climate CSV not found: {csv_path}")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"Climate CSV '{csv_path}' has no header row.")
        fields = list(reader.fieldnames)
        col_time = _find_col(fields, ("local_time", "timestamp", "datetime", "time"))
        col_temp = _find_col(fields, ("outside_C", "outside_c", "temp_air", "temp_c", "dry_bulb_c"))
        col_alt = _find_col(fields, ("sun_altitude_deg", "altitude_deg", "apparent_elevation_deg", "elevation_deg"))
        col_az = _find_col(fields, ("sun_azimuth_deg", "azimuth_deg"))
        col_dni = _find_col(fields, ("dni_w_m2", "dni"))
        col_dhi = _find_col(fields, ("dhi_w_m2", "dhi"))
        col_ghi = _find_col(fields, ("ghi_w_m2", "ghi"))
        col_trans = _find_col(fields, ("seat_beam_transmission", "beam_transmission", "shade_transmission"))

        if col_temp is None:
            raise ValueError(f"Climate CSV '{csv_path}' is missing an outside temperature column.")

        months: list[int] = []
        hours: list[int] = []
        outside_c: list[float] = []
        sun_alt_deg: list[float] = []
        sun_az_deg: list[float] = []
        dni_w_m2: list[float] = []
        dhi_w_m2: list[float] = []
        ghi_w_m2: list[float] = []
        beam_trans: list[float] = []

        has_rad = col_ghi is not None and (col_dni is not None or col_dhi is not None)
        for idx, row in enumerate(reader):
            if col_time and row.get(col_time):
                ts = row[col_time].strip()
                # Fast parse for ISO strings like 2019-01-01 00:30:00+00:00 or 2019-01-01T00:30:00Z
                m_val = int(ts[5:7])
                h_val = int(ts[11:13])
            else:
                doy_idx = (idx // 24) % 365
                m_val = 1
                rem = doy_idx
                for mi, nd in enumerate(MONTH_DAYS):
                    if rem < nd:
                        m_val = mi + 1
                        break
                    rem -= nd
                h_val = idx % 24

            months.append(m_val)
            hours.append(h_val)
            outside_c.append(float(row[col_temp]))
            sun_alt_deg.append(float(row[col_alt]) if col_alt and row.get(col_alt) else 0.0)
            sun_az_deg.append(float(row[col_az]) if col_az and row.get(col_az) else 180.0)
            beam_trans.append(float(row[col_trans]) if col_trans and row.get(col_trans) else 1.0)

            if has_rad:
                ghi_v = float(row[col_ghi]) if col_ghi and row.get(col_ghi) else 0.0
                dhi_v = float(row[col_dhi]) if col_dhi and row.get(col_dhi) else 0.0
                dni_v = float(row[col_dni]) if col_dni and row.get(col_dni) else 0.0
                ghi_w_m2.append(ghi_v)
                dhi_w_m2.append(dhi_v)
                dni_w_m2.append(dni_v)

    n_rows = len(outside_c)
    if n_rows == 0:
        raise ValueError(f"Climate CSV '{csv_path}' contains no data rows.")

    # Synthesise irradiance when CSV carries temperature and solar angles only
    if not has_rad:
        n_days = max(1, (n_rows + 23) // 24)
        daily_range: list[float] = []
        for d in range(n_days):
            chunk = outside_c[d * 24 : min(n_rows, (d + 1) * 24)]
            daily_range.append(max(chunk) - min(chunk))

        abs_lat = abs(float(latitude_deg))
        base_kt = max(0.36, min(0.65, 0.62 - 0.004 * max(0.0, abs_lat - 20.0)))
        for idx in range(n_rows):
            alt = sun_alt_deg[idx]
            if alt <= 0.5:
                ghi_w_m2.append(0.0)
                dhi_w_m2.append(0.0)
                dni_w_m2.append(0.0)
                continue
            d_idx = idx // 24
            dtr = daily_range[min(d_idx, len(daily_range) - 1)]
            # Bristow-Campbell inspired clearness boost from diurnal temperature range
            kt = max(0.16, min(0.75, base_kt * (0.62 + 0.052 * min(14.0, dtr))))
            doy = (d_idx % 365) + 1
            e0 = 1361.0 * (1.0 + 0.033 * math.cos(2.0 * math.pi * doy / 365.0))
            sin_alt = math.sin(math.radians(alt))
            ghi = e0 * sin_alt * kt
            if kt <= 0.22:
                diff_frac = 1.0 - 0.09 * kt
            elif kt <= 0.80:
                diff_frac = (
                    0.9511
                    - 0.1604 * kt
                    + 4.388 * (kt ** 2)
                    - 16.638 * (kt ** 3)
                    + 12.336 * (kt ** 4)
                )
            else:
                diff_frac = 0.165
            diff_frac = max(0.165, min(0.95, diff_frac))
            dhi = ghi * diff_frac
            dni = min(980.0, max(0.0, (ghi - dhi) / max(0.08, sin_alt)))
            ghi_w_m2.append(round(ghi, 1))
            dhi_w_m2.append(round(dhi, 1))
            dni_w_m2.append(round(dni, 1))

    hemisphere = "north" if float(latitude_deg) >= 0.0 else "south"
    label = city_name or csv_path.stem.replace("_", " ").title()
    return {
        "city": label.lower().replace(" ", "_"),
        "label": label,
        "latitude_deg": float(latitude_deg),
        "longitude_deg": float(longitude_deg),
        "hemisphere": hemisphere,
        "source": f"csv:{csv_path.name}",
        "hours": n_rows,
        "month": months,
        "hour": hours,
        "outside_c": outside_c,
        "sun_altitude_deg": sun_alt_deg,
        "sun_azimuth_deg": sun_az_deg,
        "dni_w_m2": dni_w_m2,
        "dhi_w_m2": dhi_w_m2,
        "ghi_w_m2": ghi_w_m2,
        "beam_transmission": beam_trans,
        "caveat": THERMAL_CAVEAT,
    }


def _build_apertures(room_spec: dict[str, Any], hemisphere: str) -> tuple[list[dict[str, Any]], float, float]:
    """Build list of glazed apertures plus volume (m3) and roof area (m2)."""
    w = float(room_spec.get("width_m", 5.4))
    d = float(room_spec.get("depth_m", 3.6))
    h = float(room_spec.get("height_m", 2.7))
    if w <= 0.0 or d <= 0.0 or h <= 0.0:
        raise ValueError("room_spec width_m, depth_m and height_m must be positive.")
    volume_m3 = w * d * h
    roof_area_m2 = w * d

    if "glazing" in room_spec and room_spec["glazing"]:
        apertures: list[dict[str, Any]] = []
        for idx, ap in enumerate(room_spec["glazing"]):
            orient = ap.get("orientation_deg", ap.get("azimuth_deg", 180.0))
            if isinstance(orient, str):
                orient = _ORIENTATION_MAP.get(orient.strip().lower(), 180.0)
            tilt = float(ap.get("tilt_deg", 0.0 if ap.get("is_roof") else 90.0))
            is_roof = bool(ap.get("is_roof", tilt < 15.0))
            area = float(ap.get("area_m2", 4.0))
            apertures.append(
                {
                    "name": str(ap.get("name") or f"Face {idx + 1}"),
                    "orientation_deg": float(orient) % 360.0,
                    "tilt_deg": tilt,
                    "area_m2": max(0.0, area),
                    "is_roof": is_roof,
                }
            )
        return (apertures, volume_m3, roof_area_m2)

    default_sides = ("south", "east", "west") if hemisphere == "north" else ("north", "east", "west")
    glazed_sides = room_spec.get("glazed_sides", default_sides)
    wall_ratio = float(room_spec.get("wall_glazing_ratio", 0.62))
    roof_ratio = float(room_spec.get("roof_glazing_ratio", 0.87))
    glazed_roof = bool(room_spec.get("glazed_roof", True))

    apertures = []
    for side in glazed_sides:
        s_key = str(side).strip().lower()
        az = _ORIENTATION_MAP.get(s_key, 180.0)
        wall_len = w if s_key in {"north", "south", "n", "s"} else d
        area = wall_len * h * wall_ratio
        apertures.append(
            {
                "name": f"{s_key.capitalize()} wall",
                "orientation_deg": az,
                "tilt_deg": 90.0,
                "area_m2": round(area, 3),
                "is_roof": False,
            }
        )
    if glazed_roof:
        apertures.append(
            {
                "name": "Glazed roof",
                "orientation_deg": 180.0 if hemisphere == "north" else 0.0,
                "tilt_deg": 0.0,
                "area_m2": round(roof_area_m2 * roof_ratio, 3),
                "is_roof": True,
            }
        )
    return (apertures, volume_m3, roof_area_m2)


def _normalise_options(options: Any) -> list[dict[str, Any]]:
    """Normalise retrofit option definitions into a list of full parameter dicts."""
    base_template = dict(DEFAULT_RETROFIT_OPTIONS[0])
    presets_by_name = {opt["name"].lower(): dict(opt) for opt in DEFAULT_RETROFIT_OPTIONS}

    if options is None:
        return [dict(opt) for opt in DEFAULT_RETROFIT_OPTIONS]

    out: list[dict[str, Any]] = []
    if isinstance(options, dict):
        for name, cfg in options.items():
            merged = dict(presets_by_name.get(str(name).lower(), base_template))
            merged.update(cfg)
            merged["name"] = str(name)
            out.append(merged)
        return out

    if isinstance(options, (list, tuple)):
        for item in options:
            if isinstance(item, str):
                key = item.strip().lower()
                if key not in presets_by_name:
                    raise ValueError(f"Unknown thermal preset '{item}'.")
                out.append(dict(presets_by_name[key]))
            elif isinstance(item, dict):
                name = str(item.get("name", f"Option {len(out) + 1}"))
                merged = dict(presets_by_name.get(name.lower(), base_template))
                merged.update(item)
                merged["name"] = name
                out.append(merged)
            else:
                raise TypeError("Each thermal option must be a dict or preset name string.")
        return out

    raise TypeError("options must be None, a list of dicts/names, or a dict mapping name -> config.")


def _precompute_aperture_flux(
    apertures: list[dict[str, Any]],
    climate: dict[str, Any],
    shade_factor: float,
) -> list[list[float]]:
    """Precompute hourly plane-of-array solar flux (W/m2) for each glazed aperture."""
    n = climate["hours"]
    alts = climate["sun_altitude_deg"]
    azs = climate["sun_azimuth_deg"]
    dnis = climate["dni_w_m2"]
    dhis = climate["dhi_w_m2"]
    ghis = climate["ghi_w_m2"]
    trans = climate["beam_transmission"]

    albedo = 0.20
    all_flux: list[list[float]] = []

    for ap in apertures:
        tilt_rad = math.radians(ap["tilt_deg"])
        cos_tilt = math.cos(tilt_rad)
        sin_tilt = math.sin(tilt_rad)
        sky_view = 0.5 * (1.0 + cos_tilt)
        gnd_view = 0.5 * (1.0 - cos_tilt)
        ap_az = ap["orientation_deg"]

        flux = [0.0] * n
        for i in range(n):
            alt = alts[i]
            if alt <= 0.0:
                continue
            ghi = ghis[i]
            if ghi <= 0.0:
                continue
            alt_rad = math.radians(alt)
            cos_inc = math.sin(alt_rad) * cos_tilt + math.cos(alt_rad) * sin_tilt * math.cos(
                math.radians(azs[i] - ap_az)
            )
            beam = dnis[i] * max(0.0, cos_inc) * shade_factor * trans[i]
            diffuse = dhis[i] * sky_view + ghi * albedo * gnd_view
            flux[i] = beam + diffuse
        all_flux.append(flux)
    return all_flux


def simulate_room_year(
    room_spec: dict[str, Any],
    options: Any = None,
    *,
    city: str = "london",
    climate: dict[str, Any] | None = None,
    occupied_hours: tuple[int, int] = (8, 18),
    comfort_band_c: tuple[float, float] = (18.0, 26.0),
    target_pct: float = 95.0,
) -> dict[str, Any]:
    """Run an 8,760-hour lumped-capacitance thermal comfort screening study.

    Evaluates each retrofit scenario side-by-side across all 8,760 hours of the
    year, returning seasonal comfort in-band percentages, occupied hot (>26 C)
    and cold (<18 C) hours, peak temperature, and annual heating/cooling energy.
    """
    clim = climate if climate is not None else generate_climate_8760(city)
    n = int(clim["hours"])
    hemisphere = str(clim.get("hemisphere", "north"))
    room_name = str(room_spec.get("name", "Garden Room"))

    occ_start, occ_end = int(occupied_hours[0]), int(occupied_hours[1])
    low_c, high_c = float(comfort_band_c[0]), float(comfort_band_c[1])
    if low_c >= high_c:
        raise ValueError("comfort_band_c must satisfy low_c < high_c.")

    apertures, volume_m3, roof_area_m2 = _build_apertures(room_spec, hemisphere)
    shade_factor = float(room_spec.get("shade_factor", 1.0))
    base_ua = float(room_spec.get("base_ua_w_k", 18.0))
    adj_ua = float(room_spec.get("adjacent_house_ua_w_k", 18.0))
    adj_temp = float(room_spec.get("adjacent_house_temp_c", 19.0))
    ground_ua = float(room_spec.get("ground_ua_w_k", 32.0))
    ground_temp = float(room_spec.get("ground_temp_c", 12.0))
    cap_j_k = max(0.5, float(room_spec.get("thermal_capacitance_mj_k", 7.0))) * 1e6
    internal_occ_w = float(room_spec.get("internal_gain_occupied_w", 150.0))
    vent_open_c = float(room_spec.get("vent_open_temp_c", 22.0))

    norm_opts = _normalise_options(options)
    aperture_flux = _precompute_aperture_flux(apertures, clim, shade_factor)

    months = clim["month"]
    hours = clim["hour"]
    outside = clim["outside_c"]
    ghis = clim["ghi_w_m2"]

    occupied = [occ_start <= hr < occ_end for hr in hours]

    # Hemisphere-aware meteorological season mapping
    if hemisphere == "north":
        month_to_season = {
            12: "Winter", 1: "Winter", 2: "Winter",
            3: "Spring", 4: "Spring", 5: "Spring",
            6: "Summer", 7: "Summer", 8: "Summer",
            9: "Autumn", 10: "Autumn", 11: "Autumn",
        }
    else:
        month_to_season = {
            6: "Winter", 7: "Winter", 8: "Winter",
            9: "Spring", 10: "Spring", 11: "Spring",
            12: "Summer", 1: "Summer", 2: "Summer",
            3: "Autumn", 4: "Autumn", 5: "Autumn",
        }
    seasons_per_hr = [month_to_season[m] for m in months]

    warmup_len = min(336, n)
    warmup_indices = list(range(n - warmup_len, n))
    run_indices = warmup_indices + list(range(n))

    scenarios_out: list[dict[str, Any]] = []
    by_name: dict[str, dict[str, Any]] = {}

    for opt in norm_opts:
        roof_ins = bool(opt.get("roof_insulated", False))
        glass_g = float(opt.get("glass_g", 0.68))
        glass_u = float(opt.get("glass_u", 2.80))
        roof_u = float(opt.get("roof_u", 0.18 if roof_ins else glass_u))
        ext_screens = bool(opt.get("external_screens", False))
        screen_t = float(opt.get("screen_transmission", 0.16))
        screen_flux_thresh = float(opt.get("screen_flux_w_m2", 160.0))
        screen_temp_thresh = float(opt.get("screen_outside_c", 13.0))
        base_ach = float(opt.get("base_ach", 0.65))
        vent_ach = float(opt.get("vent_ach", 2.5))
        heat_max_w = max(0.0, float(opt.get("heat_kw", 1.8))) * 1000.0
        heat_set_c = float(opt.get("heat_setpoint_c", 19.0))
        setback_c = float(opt.get("setback_c", 12.0))
        preheat = bool(opt.get("preheat", False))
        cool_max_w = max(0.0, float(opt.get("cool_kw", 0.0))) * 1000.0
        cool_set_c = float(opt.get("cool_setpoint_c", 25.0))

        # Active glazed area and fabric UA
        active_indices: list[int] = []
        glass_area = 0.0
        for idx, ap in enumerate(apertures):
            if roof_ins and ap["is_roof"]:
                continue
            active_indices.append(idx)
            glass_area += ap["area_m2"]

        ua_fabric = glass_area * glass_u + (roof_area_m2 * roof_u if roof_ins else 0.0) + base_ua
        # Opaque roof solar absorption factor (sol-air coupling: alpha * U_roof * R_se * A_roof)
        opaque_roof_sol_coeff = (0.60 * roof_u * 0.04 * roof_area_m2) if roof_ins else 0.0

        # Precompute exact decay constants for base vs open-vent ACH states
        h_ext_base = ua_fabric + 0.33 * base_ach * volume_m3
        h_tot_base = h_ext_base + ground_ua + adj_ua
        decay_base = math.exp(-3600.0 * h_tot_base / cap_j_k)
        one_minus_base = 1.0 - decay_base

        h_ext_vent = ua_fabric + 0.33 * vent_ach * volume_m3
        h_tot_vent = h_ext_vent + ground_ua + adj_ua
        decay_vent = math.exp(-3600.0 * h_tot_vent / cap_j_k)
        one_minus_vent = 1.0 - decay_vent

        fixed_couplings = ground_ua * ground_temp + adj_ua * adj_temp

        # Precompute hourly total solar gain (W)
        solar_gain = [0.0] * n
        for idx in active_indices:
            ap = apertures[idx]
            area_g = ap["area_m2"] * glass_g
            is_vert = not ap["is_roof"]
            fl = aperture_flux[idx]
            if ext_screens and is_vert:
                for i in range(n):
                    f_val = fl[i]
                    if f_val > 0.0:
                        if f_val > screen_flux_thresh and outside[i] > screen_temp_thresh:
                            solar_gain[i] += area_g * f_val * screen_t
                        else:
                            solar_gain[i] += area_g * f_val
            else:
                for i in range(n):
                    f_val = fl[i]
                    if f_val > 0.0:
                        solar_gain[i] += area_g * f_val

        if opaque_roof_sol_coeff > 0.0:
            for i in range(n):
                if ghis[i] > 0.0:
                    solar_gain[i] += opaque_roof_sol_coeff * ghis[i]

        # Run warm-up + 8,760-hour integration
        t_in = 18.0
        hot_hours = 0
        cold_hours = 0
        peak_occ_c = -100.0
        min_occ_c = 100.0
        total_heat_wh = 0.0
        total_cool_wh = 0.0
        season_occ = {s: 0 for s in SEASON_ORDER}
        season_ok = {s: 0 for s in SEASON_ORDER}

        preheat_start = max(0, occ_start - 4)

        for step_num, i in enumerate(run_indices):
            is_occ = occupied[i]
            t_out = outside[i]

            if is_occ and t_in > vent_open_c and t_out < t_in:
                h_ext = h_ext_vent
                h_tot = h_tot_vent
                decay = decay_vent
                one_minus = one_minus_vent
            else:
                h_ext = h_ext_base
                h_tot = h_tot_base
                decay = decay_base
                one_minus = one_minus_base

            q_int = internal_occ_w if is_occ else 0.0
            t_eq = (h_ext * t_out + fixed_couplings + solar_gain[i] + q_int) / h_tot
            t_free = t_eq + (t_in - t_eq) * decay

            hr = hours[i]
            is_preheat = preheat and (preheat_start <= hr < occ_start)
            setpoint = heat_set_c if (is_occ or is_preheat) else setback_c

            p_heat = 0.0
            if heat_max_w > 0.0 and t_free < setpoint:
                needed = (setpoint - t_free) * h_tot / one_minus
                p_heat = heat_max_w if needed > heat_max_w else needed

            p_cool = 0.0
            if cool_max_w > 0.0 and is_occ and t_free > cool_set_c:
                needed_c = (t_free - cool_set_c) * h_tot / one_minus
                p_cool = cool_max_w if needed_c > cool_max_w else needed_c

            t_in = t_free + (p_heat - p_cool) * one_minus / h_tot

            if step_num >= warmup_len:
                total_heat_wh += p_heat
                total_cool_wh += p_cool
                if is_occ:
                    s_name = seasons_per_hr[i]
                    season_occ[s_name] += 1
                    if t_in > peak_occ_c:
                        peak_occ_c = t_in
                    if t_in < min_occ_c:
                        min_occ_c = t_in
                    if t_in > high_c:
                        hot_hours += 1
                    elif t_in < low_c:
                        cold_hours += 1
                    else:
                        season_ok[s_name] += 1

        in_band_pct: dict[str, float] = {}
        for s_name in SEASON_ORDER:
            denom = season_occ[s_name]
            in_band_pct[s_name] = round(100.0 * season_ok[s_name] / denom, 1) if denom > 0 else 0.0

        tot_occ = sum(season_occ.values())
        tot_ok = sum(season_ok.values())
        overall_pct = round(100.0 * tot_ok / tot_occ, 1) if tot_occ > 0 else 0.0
        meets_all = all(pct >= float(target_pct) for pct in in_band_pct.values())

        rec_out = {
            "name": opt["name"],
            "in_band_pct": in_band_pct,
            "overall_in_band_pct": overall_pct,
            "min_season_pct": min(in_band_pct.values()) if in_band_pct else 0.0,
            "meets_target_all_seasons": meets_all,
            "occupied_hot_hours": hot_hours,
            "occupied_cold_hours": cold_hours,
            "peak_occupied_c": round(peak_occ_c, 1) if tot_occ > 0 else 0.0,
            "min_occupied_c": round(min_occ_c, 1) if tot_occ > 0 else 0.0,
            "annual_heating_kwh": round(total_heat_wh / 1000.0, 1),
            "annual_cooling_kwh": round(total_cool_wh / 1000.0, 1),
            "parameters": {
                "roof_insulated": roof_ins,
                "glass_g": glass_g,
                "glass_u": glass_u,
                "external_screens": ext_screens,
                "vent_ach": vent_ach,
                "heat_kw": round(heat_max_w / 1000.0, 2),
                "preheat": preheat,
                "cool_kw": round(cool_max_w / 1000.0, 2),
            },
        }
        scenarios_out.append(rec_out)
        by_name[opt["name"]] = rec_out

    passing = [s for s in scenarios_out if s["meets_target_all_seasons"]]
    recommended = (
        passing[0]["name"]
        if passing
        else (max(scenarios_out, key=lambda s: s["min_season_pct"])["name"] if scenarios_out else None)
    )

    return {
        "room_name": room_name,
        "city": clim["city"],
        "city_label": clim["label"],
        "climate_source": clim["source"],
        "latitude_deg": clim["latitude_deg"],
        "hemisphere": hemisphere,
        "hours_simulated": n,
        "room_volume_m3": round(volume_m3, 2),
        "roof_area_m2": round(roof_area_m2, 2),
        "occupied_hours": [occ_start, occ_end],
        "comfort_band_c": [low_c, high_c],
        "target_pct": float(target_pct),
        "scenarios": scenarios_out,
        "by_name": by_name,
        "recommended_scenario": recommended,
        "caveat": THERMAL_CAVEAT,
    }


def _comfort_bar_colour(pct: float, target_pct: float) -> str:
    if pct >= target_pct:
        return PASS_GREEN
    if pct >= 75.0:
        return AMBER
    return RUST


def render_thermal_svg(comparison: dict[str, Any]) -> str:
    """Render a publication-grade architectural SVG comparing thermal comfort options."""
    width = 1280
    height = 900

    room_name = str(comparison.get("room_name", "Room Thermal Screening"))
    city_label = str(comparison.get("city_label", comparison.get("city", "London")))
    occ = comparison.get("occupied_hours", [8, 18])
    band = comparison.get("comfort_band_c", [18.0, 26.0])
    target_pct = float(comparison.get("target_pct", 95.0))
    scenarios = list(comparison.get("scenarios", []))
    recommended = comparison.get("recommended_scenario")
    caveat = str(comparison.get("caveat", THERMAL_CAVEAT))

    passing_count = sum(1 for s in scenarios if s.get("meets_target_all_seasons"))
    status_col = PASS_GREEN if passing_count > 0 else AMBER
    status_txt = f"{passing_count} / {len(scenarios)} MEET TARGET"

    subtitle = (
        f"Climate: {city_label} ({comparison.get('hours_simulated', 8760)} h) | "
        f"Occupied {occ[0]:02d}:00 to {occ[1]:02d}:00 | "
        f"Comfort Band {band[0]:.0f} to {band[1]:.0f} deg C | Target >= {target_pct:.0f}% per season"
    )

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="thermal-title">',
        f'  <title id="thermal-title">{escape(room_name)} 8,760-Hour Thermal Comfort Screening</title>',
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{PAPER}"/>',
        f'  <rect x="14" y="14" width="{width - 28}" height="{height - 28}" rx="8" fill="none" stroke="{FOREST}" stroke-width="1.5"/>',
        # Header title block
        '  <g class="title-block">',
        f'    <text x="38" y="48" font-size="24" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{escape(room_name)} Thermal Comfort Screener</text>',
        f'    <text x="38" y="70" font-size="11" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(subtitle)}</text>',
        # Top-right chips
        f'    <rect x="854" y="28" width="204" height="46" rx="5" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>',
        f'    <text x="866" y="45" font-size="8.2" font-weight="700" fill="{MUTED_INK}" letter-spacing="0.6" font-family="system-ui, sans-serif">TOP PERFORMING OPTION</text>',
        f'    <text x="866" y="64" font-size="12.2" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{escape(str(recommended or "None")[:24])}</text>',
        f'    <rect x="1068" y="28" width="172" height="46" rx="5" fill="{status_col}"/>',
        f'    <text x="1154" y="46" text-anchor="middle" font-size="8.2" font-weight="700" fill="{PAPER_CARD}" fill-opacity="0.88" letter-spacing="0.7" font-family="system-ui, sans-serif">ALL-SEASON TARGET</text>',
        f'    <text x="1154" y="64" text-anchor="middle" font-size="12.5" font-weight="700" fill="{PAPER_CARD}" font-family="Georgia, serif">{status_txt}</text>',
        f'    <line x1="36" y1="86" x2="{width - 36}" y2="86" stroke="{FOREST}" stroke-width="1.2"/>',
        "  </g>",
    ]

    # === TOP PANEL: Seasonal Comfort Bars (0 to 100% with 95% Target Line) ===
    px, py, pw, ph = 40.0, 102.0, 1200.0, 356.0
    chart_l, chart_r = px + 58.0, px + pw - 26.0
    chart_t, chart_b = py + 52.0, py + ph - 62.0
    chart_w = chart_r - chart_l
    chart_h = chart_b - chart_t

    lines.append('  <g class="seasonal-comfort-chart">')
    lines.append(
        f'    <rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{px + 18:.1f}" y="{py + 25:.1f}" font-size="11.5" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">1. OCCUPIED HOURS IN COMFORT BAND ({band[0]:.0f} to {band[1]:.0f} deg C) BY SEASON</text>'
    )

    # Y-axis gridlines 0..100%
    for pct_tick in (0, 25, 50, 75, 100):
        gy = chart_b - (pct_tick / 100.0) * chart_h
        lines.append(
            f'    <line x1="{chart_l:.1f}" y1="{gy:.1f}" x2="{chart_r:.1f}" y2="{gy:.1f}" '
            f'stroke="{FOREST if pct_tick == 0 else SAGE}" stroke-width="{"1.2" if pct_tick == 0 else "0.7"}"'
            f'{"" if pct_tick == 0 else " stroke-dasharray=\"3 3\""}/>'
        )
        lines.append(
            f'    <text x="{chart_l - 8:.1f}" y="{gy + 3.5:.1f}" text-anchor="end" font-size="9.2" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{pct_tick}%</text>'
        )

    # Grouped seasonal bars per scenario
    n_scen = max(1, len(scenarios))
    group_w = chart_w / n_scen
    season_short = ("Win", "Spr", "Sum", "Aut")

    for s_idx, scen in enumerate(scenarios):
        gx0 = chart_l + s_idx * group_w
        pad_g = min(16.0, group_w * 0.10)
        inner_w = group_w - 2.0 * pad_g
        bar_gap = 4.0
        bar_w = max(8.0, (inner_w - 3.0 * bar_gap) / 4.0)

        # Subtle backdrop card for each scenario
        card_fill = "#edf4ef" if scen.get("meets_target_all_seasons") else "#f4f0e6"
        lines.append(
            f'    <rect x="{gx0 + pad_g * 0.5:.1f}" y="{chart_t:.1f}" width="{group_w - pad_g:.1f}" '
            f'height="{chart_h:.1f}" rx="4" fill="{card_fill}" fill-opacity="0.55"/>'
        )

        in_band = scen.get("in_band_pct", {})
        for bi, (s_full, s_abbr) in enumerate(zip(SEASON_ORDER, season_short)):
            pct = float(in_band.get(s_full, 0.0))
            bh = (max(0.0, min(100.0, pct)) / 100.0) * chart_h
            bx = gx0 + pad_g + bi * (bar_w + bar_gap)
            by = chart_b - bh
            col = _comfort_bar_colour(pct, target_pct)
            lines.append(
                f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{max(1.0, bh):.1f}" '
                f'rx="2.5" fill="{col}"/>'
            )
            lbl_y = max(chart_t + 11.0, by - 4.0)
            lines.append(
                f'    <text x="{bx + bar_w / 2.0:.1f}" y="{lbl_y:.1f}" text-anchor="middle" font-size="8.0" '
                f'font-weight="700" fill="{INK}" font-family="system-ui, sans-serif">{pct:.0f}%</text>'
            )
            lines.append(
                f'    <text x="{bx + bar_w / 2.0:.1f}" y="{chart_b + 14:.1f}" text-anchor="middle" font-size="8.0" '
                f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{s_abbr}</text>'
            )

        # Scenario name (wrapped onto two lines if long)
        name = str(scen["name"])
        cx = gx0 + group_w / 2.0
        if len(name) > 18 and " " in name:
            parts = name.split(" ")
            mid = len(parts) // 2
            l1 = " ".join(parts[:mid])
            l2 = " ".join(parts[mid:])
            lines.append(
                f'    <text x="{cx:.1f}" y="{chart_b + 31:.1f}" text-anchor="middle" font-size="9.4" '
                f'font-weight="700" fill="{FOREST}" font-family="system-ui, sans-serif">{escape(l1)}</text>'
            )
            lines.append(
                f'    <text x="{cx:.1f}" y="{chart_b + 43:.1f}" text-anchor="middle" font-size="9.4" '
                f'font-weight="700" fill="{FOREST}" font-family="system-ui, sans-serif">{escape(l2)}</text>'
            )
        else:
            lines.append(
                f'    <text x="{cx:.1f}" y="{chart_b + 34:.1f}" text-anchor="middle" font-size="9.5" '
                f'font-weight="700" fill="{FOREST}" font-family="system-ui, sans-serif">{escape(name)}</text>'
            )

    # Dashed 95% target reference line drawn on top of bars
    target_y = chart_b - (target_pct / 100.0) * chart_h
    lines.append(
        f'    <line x1="{chart_l:.1f}" y1="{target_y:.1f}" x2="{chart_r:.1f}" y2="{target_y:.1f}" '
        f'stroke="{FOREST}" stroke-width="1.7" stroke-dasharray="7 4"/>'
    )
    lines.append(
        f'    <rect x="{chart_r - 122:.1f}" y="{target_y - 18:.1f}" width="118" height="16" rx="3" fill="{FOREST}"/>'
    )
    lines.append(
        f'    <text x="{chart_r - 63:.1f}" y="{target_y - 6.8:.1f}" text-anchor="middle" font-size="8.2" '
        f'font-weight="700" fill="{PAPER_CARD}" letter-spacing="0.5" font-family="system-ui, sans-serif">{target_pct:.0f}% COMFORT TARGET</text>'
    )
    lines.append("  </g>")

    # === BOTTOM LEFT PANEL: Hot (>26 C) & Cold (<18 C) Occupied Hours ===
    bl_x, bl_y, bl_w, bl_h = 40.0, 474.0, 620.0, 290.0
    lines.append('  <g class="discomfort-hours-panel">')
    lines.append(
        f'    <rect x="{bl_x:.1f}" y="{bl_y:.1f}" width="{bl_w:.1f}" height="{bl_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{bl_x + 16:.1f}" y="{bl_y + 24:.1f}" font-size="11" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">2. OCCUPIED OVERHEATING (&gt;{band[1]:.0f} C) vs COLD (&lt;{band[0]:.0f} C) HOURS</text>'
    )
    max_discomfort = max(
        [100]
        + [int(s["occupied_hot_hours"]) + int(s["occupied_cold_hours"]) for s in scenarios]
    )
    bar_x0 = bl_x + 178.0
    bar_max_w = bl_w - 252.0
    row_step = min(38.0, (bl_h - 54.0) / max(1, len(scenarios)))

    for idx, scen in enumerate(scenarios):
        ry = bl_y + 48.0 + idx * row_step
        hot_h = int(scen["occupied_hot_hours"])
        cold_h = int(scen["occupied_cold_hours"])
        hot_w = (hot_h / max_discomfort) * bar_max_w
        cold_w = (cold_h / max_discomfort) * bar_max_w
        s_lbl = scen["name"] if len(scen["name"]) <= 24 else scen["name"][:22] + "..."
        lines.append(
            f'    <text x="{bar_x0 - 10:.1f}" y="{ry + 12:.1f}" text-anchor="end" font-size="9.2" '
            f'font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{escape(s_lbl)}</text>'
        )
        # Background track
        lines.append(
            f'    <rect x="{bar_x0:.1f}" y="{ry + 1:.1f}" width="{bar_max_w:.1f}" height="15" rx="3" fill="#efeae0"/>'
        )
        if hot_w > 0.5:
            lines.append(
                f'    <rect x="{bar_x0:.1f}" y="{ry + 1:.1f}" width="{hot_w:.1f}" height="15" rx="2" fill="{RUST}"/>'
            )
        if cold_w > 0.5:
            lines.append(
                f'    <rect x="{bar_x0 + hot_w:.1f}" y="{ry + 1:.1f}" width="{cold_w:.1f}" height="15" rx="2" fill="{FOREST}"/>'
            )
        lines.append(
            f'    <text x="{bar_x0 + hot_w + cold_w + 8:.1f}" y="{ry + 12:.1f}" font-size="8.6" font-weight="600" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{hot_h}h hot / {cold_h}h cold</text>'
        )
    lines.append("  </g>")

    # === BOTTOM RIGHT PANEL: Summary Engineering Table ===
    br_x, br_y, br_w, br_h = 678.0, 474.0, 562.0, 290.0
    lines.append('  <g class="thermal-summary-table">')
    lines.append(
        f'    <rect x="{br_x:.1f}" y="{br_y:.1f}" width="{br_w:.1f}" height="{br_h:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{br_x + 16:.1f}" y="{br_y + 24:.1f}" font-size="11" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">3. SCENARIO METRICS &amp; HEATING DEMAND</text>'
    )
    th_y = br_y + 45.0
    cols = (br_x + 16.0, br_x + 252.0, br_x + 314.0, br_x + 372.0, br_x + 458.0, br_x + 544.0)
    for cx_col, htxt, anchor in (
        (cols[0], "Scenario", "start"),
        (cols[1], "Peak C", "end"),
        (cols[2], "Hot h", "end"),
        (cols[3], "Cold h", "end"),
        (cols[4], "Heat kWh", "end"),
        (cols[5], "Target", "end"),
    ):
        lines.append(
            f'    <text x="{cx_col:.1f}" y="{th_y:.1f}" text-anchor="{anchor}" font-size="8.6" '
            f'font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{htxt}</text>'
        )
    lines.append(
        f'    <line x1="{br_x + 14:.1f}" y1="{th_y + 6:.1f}" x2="{br_x + br_w - 14:.1f}" y2="{th_y + 6:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.9"/>'
    )

    t_step = min(35.0, (br_h - 68.0) / max(1, len(scenarios)))
    for idx, scen in enumerate(scenarios):
        ry = th_y + 24.0 + idx * t_step
        s_lbl = scen["name"] if len(scen["name"]) <= 27 else scen["name"][:25] + "..."
        meets = bool(scen.get("meets_target_all_seasons"))
        badge_col = PASS_GREEN if meets else RUST
        badge_txt = "PASS" if meets else "MISS"
        lines.append(
            f'    <text x="{cols[0]:.1f}" y="{ry:.1f}" font-size="9.2" font-weight="600" '
            f'fill="{INK}" font-family="system-ui, sans-serif">{escape(s_lbl)}</text>'
        )
        lines.append(
            f'    <text x="{cols[1]:.1f}" y="{ry:.1f}" text-anchor="end" font-size="9.2" '
            f'fill="{RUST if scen["peak_occupied_c"] > 30 else INK}" font-weight="600" font-family="system-ui, sans-serif">{scen["peak_occupied_c"]:.1f}</text>'
        )
        lines.append(
            f'    <text x="{cols[2]:.1f}" y="{ry:.1f}" text-anchor="end" font-size="9.2" '
            f'fill="{INK}" font-family="system-ui, sans-serif">{scen["occupied_hot_hours"]}</text>'
        )
        lines.append(
            f'    <text x="{cols[3]:.1f}" y="{ry:.1f}" text-anchor="end" font-size="9.2" '
            f'fill="{INK}" font-family="system-ui, sans-serif">{scen["occupied_cold_hours"]}</text>'
        )
        lines.append(
            f'    <text x="{cols[4]:.1f}" y="{ry:.1f}" text-anchor="end" font-size="9.2" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{scen["annual_heating_kwh"]:.0f}</text>'
        )
        lines.append(
            f'    <rect x="{cols[5] - 42:.1f}" y="{ry - 10.5:.1f}" width="42" height="15" rx="3" fill="{badge_col}"/>'
        )
        lines.append(
            f'    <text x="{cols[5] - 21:.1f}" y="{ry + 0.5:.1f}" text-anchor="middle" font-size="7.8" '
            f'font-weight="700" fill="{PAPER_CARD}" font-family="system-ui, sans-serif">{badge_txt}</text>'
        )
    lines.append("  </g>")

    # === FOOTER: Drawing Key & Caveat ===
    fx, fy, fw, fh = 40.0, 778.0, 1200.0, 96.0
    lines.append('  <g class="footer-key">')
    lines.append(
        f'    <rect x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" height="{fh:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    key_items = [
        (PASS_GREEN, f"Comfort >= {target_pct:.0f}% target"),
        (AMBER, "Comfort 75% to 94%"),
        (RUST, "Comfort < 75% / Hot hours"),
        (FOREST, "Cold hours (< 18 C) / Target line"),
    ]
    for idx, (col, lbl) in enumerate(key_items):
        kx = fx + 18.0 + idx * 290.0
        ky = fy + 26.0
        lines.append(f'    <rect x="{kx:.1f}" y="{ky - 9:.1f}" width="18" height="10" rx="2" fill="{col}"/>')
        lines.append(f'    <text x="{kx + 26:.1f}" y="{ky:.1f}" font-size="9.4" fill="{INK}" font-family="system-ui, sans-serif">{escape(lbl)}</text>')

    lines.append(
        f'    <line x1="{fx + 16:.1f}" y1="{fy + 44:.1f}" x2="{fx + fw - 16:.1f}" y2="{fy + 44:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.8"/>'
    )
    lines.append(
        f'    <rect x="{fx + 16:.1f}" y="{fy + 56:.1f}" width="118" height="22" rx="3" fill="{AMBER}"/>'
    )
    lines.append(
        f'    <text x="{fx + 75:.1f}" y="{fy + 70.5:.1f}" text-anchor="middle" font-size="8.4" font-weight="700" '
        f'fill="{PAPER_CARD}" letter-spacing="0.5" font-family="system-ui, sans-serif">TRIAL PRE-CHECK</text>'
    )
    lines.append(
        f'    <text x="{fx + 146:.1f}" y="{fy + 70.5:.1f}" font-size="9.2" fill="{MUTED_INK}" '
        f'font-family="system-ui, sans-serif">{escape(caveat)}</text>'
    )
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
