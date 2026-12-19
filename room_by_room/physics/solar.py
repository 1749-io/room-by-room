"""Pure-Python solar position, 3D obstruction shading, and rooftop PV pre-check.

Zero external dependencies beyond the Python 3.11+ standard library.
Provides NOAA/Meeus solar ephemeris accurate well within 0.5 degrees of pvlib,
3D ray-obstruction shading and glare analysis for trees, walls and hedges,
rooftop solar PV array layout and yield estimation, and publication-grade
architectural SVG sun-path diagrams.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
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

SOLAR_CAVEAT = (
    "Trial feasibility pre-check only, prepared to brief a qualified daylight "
    "consultant, architect or MCS-certified solar installer. Not a statutory "
    "BRE daylight/sunlight report, MCS yield guarantee, or compliance calculation."
)

PV_CAVEAT = (
    "Trial feasibility pre-check only, prepared to brief a qualified solar PV "
    "installer and structural engineer (for roof loading). Not an MCS-certified "
    "yield estimate, DNO export approval, or financial guarantee."
)

MONTH_NAMES = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)
MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
MONTH_MID_DOY = (17, 47, 75, 105, 135, 162, 198, 228, 258, 288, 318, 344)


def _to_utc_datetime(dt_utc: datetime | str) -> datetime:
    """Normalise a datetime or ISO-8601 string to an aware UTC datetime."""
    if isinstance(dt_utc, str):
        text = dt_utc.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    elif isinstance(dt_utc, datetime):
        dt = dt_utc
    else:
        raise TypeError("dt_utc must be a datetime or ISO-8601 string.")

    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _julian_day(dt: datetime) -> float:
    """Compute Julian Day (UTC) from a UTC datetime using Meeus algorithm."""
    year = dt.year
    month = dt.month
    day_frac = (
        dt.day
        + (dt.hour + (dt.minute + (dt.second + dt.microsecond / 1e6) / 60.0) / 60.0) / 24.0
    )
    if month <= 2:
        year -= 1
        month += 12
    a = year // 100
    b = 2 - a + (a // 4)
    return math.floor(365.25 * (year + 4716)) + math.floor(30.6001 * (month + 1)) + day_frac + b - 1524.5


def _atmospheric_refraction_deg(true_alt_deg: float) -> float:
    """NOAA/Zimmerman atmospheric refraction correction in degrees."""
    if true_alt_deg > 85.0:
        return 0.0
    if true_alt_deg > 5.0:
        te = math.tan(math.radians(true_alt_deg))
        return (58.1 / te - 0.07 / (te ** 3) + 0.000086 / (te ** 5)) / 3600.0
    if true_alt_deg > -0.575:
        e = true_alt_deg
        return (1735.0 + e * (-518.2 + e * (103.4 + e * (-12.79 + e * 0.711)))) / 3600.0
    te = math.tan(math.radians(true_alt_deg))
    if abs(te) < 1e-9:
        return 0.0
    return (-20.774 / te) / 3600.0


def solar_position(lat_deg: float, lon_deg: float, dt_utc: datetime | str) -> dict[str, Any]:
    """Compute apparent solar altitude, azimuth (0=N, 90=E, 180=S, 270=W) and zenith.

    Uses the NOAA / Jean Meeus solar ephemeris equations with atmospheric
    refraction, typically within 0.02 degrees of NOAA and pvlib SPA.
    """
    lat = float(lat_deg)
    lon = float(lon_deg)
    if not (-90.0 <= lat <= 90.0):
        raise ValueError(f"lat_deg must be within [-90, 90], got {lat_deg}.")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError(f"lon_deg must be within [-180, 180], got {lon_deg}.")

    dt = _to_utc_datetime(dt_utc)
    jd = _julian_day(dt)
    jc = (jd - 2451545.0) / 36525.0

    # Geometric mean longitude and anomaly of the Sun (degrees)
    l0 = (280.46646 + jc * (36000.76983 + 0.0003032 * jc)) % 360.0
    m_deg = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    m_rad = math.radians(m_deg)

    # Eccentricity of Earth's orbit
    ecc = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)

    # Sun equation of centre and true longitude
    eq_ctr = (
        math.sin(m_rad) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
        + math.sin(2.0 * m_rad) * (0.019993 - 0.000101 * jc)
        + math.sin(3.0 * m_rad) * 0.000289
    )
    true_long = l0 + eq_ctr

    # Apparent longitude (nutation and aberration)
    omega = math.radians(125.04 - 1934.136 * jc)
    app_long = true_long - 0.00569 - 0.00478 * math.sin(omega)

    # Mean and corrected obliquity of the ecliptic
    mean_obliq = (
        23.0
        + (26.0 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60.0) / 60.0
    )
    obliq_corr = mean_obliq + 0.00256 * math.cos(omega)

    # Solar declination
    sin_dec = math.sin(math.radians(obliq_corr)) * math.sin(math.radians(app_long))
    dec_rad = math.asin(max(-1.0, min(1.0, sin_dec)))
    dec_deg = math.degrees(dec_rad)

    # Equation of time (minutes)
    y = math.tan(math.radians(obliq_corr / 2.0)) ** 2
    l0_rad = math.radians(l0)
    eot_rad = (
        y * math.sin(2.0 * l0_rad)
        - 2.0 * ecc * math.sin(m_rad)
        + 4.0 * ecc * y * math.sin(m_rad) * math.cos(2.0 * l0_rad)
        - 0.5 * y * y * math.sin(4.0 * l0_rad)
        - 1.25 * ecc * ecc * math.sin(2.0 * m_rad)
    )
    eot_min = 4.0 * math.degrees(eot_rad)

    # True solar time and hour angle (degrees, negative morning, positive afternoon)
    utc_minutes = dt.hour * 60.0 + dt.minute + (dt.second + dt.microsecond / 1e6) / 60.0
    tst_min = (utc_minutes + eot_min + 4.0 * lon) % 1440.0
    hour_angle_deg = tst_min / 4.0 - 180.0
    ha_rad = math.radians(hour_angle_deg)

    lat_rad = math.radians(lat)
    cos_zenith = (
        math.sin(lat_rad) * math.sin(dec_rad)
        + math.cos(lat_rad) * math.cos(dec_rad) * math.cos(ha_rad)
    )
    cos_zenith = max(-1.0, min(1.0, cos_zenith))
    true_zenith_rad = math.acos(cos_zenith)
    true_zenith_deg = math.degrees(true_zenith_rad)
    true_alt_deg = 90.0 - true_zenith_deg

    # Atmospheric refraction
    refraction = _atmospheric_refraction_deg(true_alt_deg)
    app_alt_deg = true_alt_deg + refraction
    zenith_deg = 90.0 - app_alt_deg

    # Solar azimuth (0=North, 90=East, 180=South, 270=West)
    # Using atan2 avoids sign ambiguity near poles and equinoxes.
    sin_az_num = -math.sin(ha_rad) * math.cos(dec_rad)
    cos_az_num = (
        math.sin(dec_rad) * math.cos(lat_rad)
        - math.cos(dec_rad) * math.sin(lat_rad) * math.cos(ha_rad)
    )
    azimuth_deg = math.degrees(math.atan2(sin_az_num, cos_az_num)) % 360.0

    # Kasten-Young (1989) relative air mass
    air_mass: float | None = None
    if app_alt_deg > 0.0:
        z_clamped = min(89.5, max(0.0, zenith_deg))
        air_mass = round(
            1.0 / (math.cos(math.radians(z_clamped)) + 0.50572 * ((96.07995 - z_clamped) ** -1.6364)),
            4,
        )

    return {
        "altitude_deg": round(app_alt_deg, 4),
        "true_altitude_deg": round(true_alt_deg, 4),
        "azimuth_deg": round(azimuth_deg, 4),
        "zenith_deg": round(zenith_deg, 4),
        "declination_deg": round(dec_deg, 4),
        "equation_of_time_min": round(eot_min, 3),
        "air_mass": air_mass,
        "timestamp_utc": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "caveat": SOLAR_CAVEAT,
    }


def _sun_ray_vector(altitude_deg: float, azimuth_deg: float) -> tuple[float, float, float]:
    """Return unit ray vector (east, north, up) from observer towards the Sun."""
    alt = math.radians(altitude_deg)
    az = math.radians(azimuth_deg)
    cos_alt = math.cos(alt)
    return (cos_alt * math.sin(az), cos_alt * math.cos(az), math.sin(alt))


def _normalise_obstruction(raw: dict[str, Any], index: int) -> dict[str, Any]:
    """Normalise a tree ellipsoid or wall/hedge/building box obstruction."""
    kind = str(raw.get("kind") or raw.get("type") or "").strip().lower()
    if not kind:
        kind = "tree" if ("radius_m" in raw or "radius" in raw) else "wall"
    name = str(raw.get("name") or f"{kind.capitalize()} {index + 1}")

    if kind == "tree":
        east = float(raw.get("east_m", raw.get("east", 0.0)))
        north = float(raw.get("north_m", raw.get("north", 0.0)))
        radius = float(raw.get("radius_m", raw.get("radius", 2.0)))
        if radius <= 0.0:
            raise ValueError(f"Tree '{name}' radius_m must be positive.")
        base = float(raw.get("base_m", raw.get("base", 1.5)))
        if "top_m" in raw or "top" in raw:
            top = float(raw.get("top_m", raw.get("top")))
        else:
            raw_h = float(raw.get("height_m", raw.get("height", base + 2.0 * radius)))
            top = raw_h if raw_h > base else base + raw_h
        if top <= base:
            raise ValueError(f"Tree '{name}' top height must exceed base_m.")
        summer_t = float(raw.get("summer_transmission", 0.18))
        winter_t = float(raw.get("winter_transmission", 0.72))
        return {
            "name": name,
            "kind": "tree",
            "east_m": east,
            "north_m": north,
            "radius_m": radius,
            "base_m": base,
            "height_m": top,
            "summer_transmission": max(0.0, min(1.0, summer_t)),
            "winter_transmission": max(0.0, min(1.0, winter_t)),
        }

    # Box-like obstruction: wall, hedge, building, fence, box
    if kind not in {"wall", "hedge", "building", "fence", "box"}:
        raise ValueError(f"Unsupported obstruction kind '{kind}' for '{name}'.")

    base = float(raw.get("base_m", raw.get("base", 0.0)))
    if "top_m" in raw or "top" in raw:
        top = float(raw.get("top_m", raw.get("top")))
    else:
        raw_h = float(raw.get("height_m", raw.get("height", 2.0)))
        top = raw_h if raw_h > base else base + raw_h
    if top <= base:
        raise ValueError(f"Obstruction '{name}' height must exceed base_m.")

    default_t = 0.05 if kind == "hedge" else 0.0
    summer_t = float(raw.get("summer_transmission", raw.get("transmission", default_t)))
    winter_t = float(
        raw.get(
            "winter_transmission",
            raw.get("transmission", 0.20 if kind == "hedge" else default_t),
        )
    )

    if "start_en_m" in raw and "end_en_m" in raw:
        e0, n0 = float(raw["start_en_m"][0]), float(raw["start_en_m"][1])
        e1, n1 = float(raw["end_en_m"][0]), float(raw["end_en_m"][1])
        length = math.hypot(e1 - e0, n1 - n0)
        if length <= 1e-6:
            raise ValueError(f"Obstruction '{name}' start and end points must be distinct.")
        thickness = float(raw.get("thickness_m", 0.4))
        cx = 0.5 * (e0 + e1)
        cy = 0.5 * (n0 + n1)
        yaw_deg = math.degrees(math.atan2(n1 - n0, e1 - e0))
        width_m = length
        depth_m = max(0.05, thickness)
    elif "east_min_m" in raw and "east_max_m" in raw and "north_min_m" in raw and "north_max_m" in raw:
        e0, e1 = float(raw["east_min_m"]), float(raw["east_max_m"])
        n0, n1 = float(raw["north_min_m"]), float(raw["north_max_m"])
        cx = 0.5 * (e0 + e1)
        cy = 0.5 * (n0 + n1)
        width_m = max(0.05, abs(e1 - e0))
        depth_m = max(0.05, abs(n1 - n0))
        yaw_deg = float(raw.get("yaw_deg", 0.0))
    else:
        cx = float(raw.get("east_m", raw.get("east", 0.0)))
        cy = float(raw.get("north_m", raw.get("north", 0.0)))
        width_m = max(0.05, float(raw.get("width_m", raw.get("length_m", 0.5))))
        depth_m = max(0.05, float(raw.get("depth_m", raw.get("thickness_m", 0.5))))
        yaw_deg = float(raw.get("yaw_deg", 0.0))

    return {
        "name": name,
        "kind": kind,
        "east_m": cx,
        "north_m": cy,
        "width_m": width_m,
        "depth_m": depth_m,
        "yaw_deg": yaw_deg,
        "base_m": base,
        "height_m": top,
        "summer_transmission": max(0.0, min(1.0, summer_t)),
        "winter_transmission": max(0.0, min(1.0, winter_t)),
    }


def _ray_hits_obstruction(
    origin: tuple[float, float, float],
    direction: tuple[float, float, float],
    obs: dict[str, Any],
) -> bool:
    """Test whether forward ray from origin along unit direction intersects obstruction."""
    ox, oy, oz = origin
    dx, dy, dz = direction

    if obs["kind"] == "tree":
        mid_z = 0.5 * (obs["base_m"] + obs["height_m"])
        rx = obs["radius_m"]
        ry = obs["radius_m"]
        rz = max(0.05, 0.5 * (obs["height_m"] - obs["base_m"]))

        qx = (ox - obs["east_m"]) / rx
        qy = (oy - obs["north_m"]) / ry
        qz = (oz - mid_z) / rz
        ux = dx / rx
        uy = dy / ry
        uz = dz / rz

        a = ux * ux + uy * uy + uz * uz
        b = ux * qx + uy * qy + uz * qz
        c = qx * qx + qy * qy + qz * qz - 1.0
        disc = b * b - a * c
        if disc < 0.0:
            return False
        t_far = (-b + math.sqrt(disc)) / a
        return t_far > 1e-6

    # Oriented box slab test in local frame centred at (east_m, north_m, mid_z)
    mid_z = 0.5 * (obs["base_m"] + obs["height_m"])
    hx = 0.5 * obs["width_m"]
    hy = 0.5 * obs["depth_m"]
    hz = 0.5 * (obs["height_m"] - obs["base_m"])

    rel_x = ox - obs["east_m"]
    rel_y = oy - obs["north_m"]
    rel_z = oz - mid_z

    yaw = math.radians(obs.get("yaw_deg", 0.0))
    cos_y = math.cos(yaw)
    sin_y = math.sin(yaw)

    lx = cos_y * rel_x + sin_y * rel_y
    ly = -sin_y * rel_x + cos_y * rel_y
    lz = rel_z

    ldx = cos_y * dx + sin_y * dy
    ldy = -sin_y * dx + cos_y * dy
    ldz = dz

    t_min = 0.0
    t_max = 1e9
    for coord, vel, half in ((lx, ldx, hx), (ly, ldy, hy), (lz, ldz, hz)):
        if abs(vel) < 1e-12:
            if coord < -half or coord > half:
                return False
        else:
            t1 = (-half - coord) / vel
            t2 = (half - coord) / vel
            if t1 > t2:
                t1, t2 = t2, t1
            t_min = max(t_min, t1)
            t_max = min(t_max, t2)
            if t_min > t_max:
                return False
    return t_max > 1e-6


def _angular_diff_deg(a_deg: float, b_deg: float) -> float:
    return abs(((a_deg - b_deg + 180.0) % 360.0) - 180.0)


def _compute_horizon_profile(
    seat_xyz: tuple[float, float, float],
    obstructions: list[dict[str, Any]],
    step_deg: int = 3,
) -> list[dict[str, Any]]:
    """Trace skyline elevation angle blocked by obstructions around 0..360 degrees."""
    profile: list[dict[str, Any]] = []
    if not obstructions:
        for az in range(0, 361, step_deg):
            profile.append(
                {
                    "azimuth_deg": float(az % 360),
                    "plot_azimuth_deg": float(az),
                    "max_altitude_deg": 0.0,
                    "base_altitude_deg": 0.0,
                    "obstruction": None,
                    "kind": None,
                }
            )
        return profile

    for az in range(0, 361, step_deg):
        az_mod = float(az % 360)
        best_alt = 0.0
        best_base = 0.0
        best_name: str | None = None
        best_kind: str | None = None

        # Coarse scan 1..85 deg then refine with binary search on highest hit
        hit_alts: list[tuple[float, dict[str, Any]]] = []
        for alt_i in range(1, 86, 2):
            ray = _sun_ray_vector(float(alt_i), az_mod)
            for obs in obstructions:
                if _ray_hits_obstruction(seat_xyz, ray, obs):
                    hit_alts.append((float(alt_i), obs))
                    break

        if hit_alts:
            low_hit, top_obs = hit_alts[-1]
            # Refine top altitude between low_hit and low_hit + 2.0
            lo, hi = low_hit, min(89.5, low_hit + 2.0)
            for _ in range(7):
                mid = 0.5 * (lo + hi)
                ray = _sun_ray_vector(mid, az_mod)
                if any(_ray_hits_obstruction(seat_xyz, ray, obs) for obs in obstructions):
                    lo = mid
                else:
                    hi = mid
            best_alt = round(lo, 2)
            best_base = round(max(0.0, hit_alts[0][0] - 1.0), 2)
            best_name = top_obs["name"]
            best_kind = top_obs["kind"]

        profile.append(
            {
                "azimuth_deg": az_mod,
                "plot_azimuth_deg": float(az),
                "max_altitude_deg": best_alt,
                "base_altitude_deg": best_base,
                "obstruction": best_name,
                "kind": best_kind,
            }
        )
    return profile


def analyse_shading(
    lat_deg: float,
    lon_deg: float,
    seat_xyz_m: tuple[float, float, float] | list[float],
    obstructions: list[dict[str, Any]],
    *,
    months: tuple[int, ...] = (3, 6, 9, 12),
    day: int = 21,
    tz_offset_hours: float = 0.0,
    year: int = 2026,
    step_minutes: int = 30,
    gaze_azimuth_deg: float | None = None,
    gaze_half_angle_deg: float | None = None,
    glare_max_altitude_deg: float = 28.0,
    summer_months: tuple[int, ...] | None = None,
    site_name: str = "Sun Path & Shading Pre-Check",
) -> dict[str, Any]:
    """Trace direct solar rays from a seated viewpoint against 3D obstructions.

    Evaluates solstice/equinox (or custom) dates at 30-minute intervals,
    returning unshaded direct-sun hours, shaded hours, low-angle glare-risk
    hours, key sample points, and a 360-degree obstruction horizon profile.
    """
    if len(seat_xyz_m) != 3:
        raise ValueError("seat_xyz_m must contain exactly 3 coordinates: (east_m, north_m, height_m).")
    seat = (float(seat_xyz_m[0]), float(seat_xyz_m[1]), float(seat_xyz_m[2]))
    if step_minutes <= 0 or 1440 % step_minutes != 0:
        raise ValueError("step_minutes must be a positive divisor of 1440 (e.g. 15, 30, 60).")

    norm_obs = [_normalise_obstruction(raw, idx) for idx, raw in enumerate(obstructions)]

    # Hemisphere-aware defaults
    hemisphere = "north" if float(lat_deg) >= 0.0 else "south"
    if summer_months is None:
        summer_months = (5, 6, 7, 8, 9) if hemisphere == "north" else (11, 12, 1, 2, 3)

    if gaze_azimuth_deg is None:
        eff_gaze_az = 180.0 if hemisphere == "north" else 0.0
        eff_gaze_half = 90.0 if gaze_half_angle_deg is None else float(gaze_half_angle_deg)
    else:
        eff_gaze_az = float(gaze_azimuth_deg) % 360.0
        eff_gaze_half = 55.0 if gaze_half_angle_deg is None else float(gaze_half_angle_deg)

    dt_hours = step_minutes / 60.0
    tz_delta = timedelta(hours=float(tz_offset_hours))
    dates_out: list[dict[str, Any]] = []

    date_labels = {
        3: "Equinox (Mar)",
        6: "Summer Solstice (Jun)" if hemisphere == "north" else "Winter Solstice (Jun)",
        9: "Equinox (Sep)",
        12: "Winter Solstice (Dec)" if hemisphere == "north" else "Summer Solstice (Dec)",
    }

    for month in months:
        m_int = int(month)
        if not (1 <= m_int <= 12):
            raise ValueError(f"Month must be between 1 and 12, got {month}.")
        d_int = min(int(day), MONTH_DAYS[m_int - 1])
        is_summer = m_int in summer_months

        daylight_h = 0.0
        unshaded_h = 0.0
        shaded_h = 0.0
        effective_sun_h = 0.0
        glare_h = 0.0
        max_alt = -90.0
        sunrise_local: str | None = None
        sunset_local: str | None = None
        samples: list[dict[str, Any]] = []

        steps = 1440 // step_minutes
        for step in range(steps):
            mins = step * step_minutes
            hh, mm = divmod(mins, 60)
            local_dt = datetime(year, m_int, d_int, hh, mm, tzinfo=timezone.utc)
            utc_dt = local_dt - tz_delta
            pos = solar_position(lat_deg, lon_deg, utc_dt)
            alt = pos["altitude_deg"]
            az = pos["azimuth_deg"]
            if alt > max_alt:
                max_alt = alt

            local_label = f"{hh:02d}:{mm:02d}"
            if alt <= 0.0:
                samples.append(
                    {
                        "local_time": local_label,
                        "altitude_deg": alt,
                        "azimuth_deg": az,
                        "above_horizon": False,
                        "transmission": 0.0,
                        "shaded": False,
                        "glare_risk": False,
                        "hit_obstructions": [],
                    }
                )
                continue

            if sunrise_local is None:
                sunrise_local = local_label
            sunset_local = local_label

            ray = _sun_ray_vector(alt, az)
            transmission = 1.0
            hits: list[str] = []
            for obs in norm_obs:
                if _ray_hits_obstruction(seat, ray, obs):
                    hits.append(obs["name"])
                    t_obs = obs["summer_transmission"] if is_summer else obs["winter_transmission"]
                    transmission *= t_obs

            shaded = bool(hits) and transmission < 0.5
            daylight_h += dt_hours
            effective_sun_h += dt_hours * transmission
            if shaded:
                shaded_h += dt_hours
            else:
                unshaded_h += dt_hours

            in_gaze = _angular_diff_deg(az, eff_gaze_az) <= eff_gaze_half
            glare = (alt < float(glare_max_altitude_deg)) and (transmission >= 0.5) and in_gaze
            if glare:
                glare_h += dt_hours

            samples.append(
                {
                    "local_time": local_label,
                    "altitude_deg": round(alt, 2),
                    "azimuth_deg": round(az, 2),
                    "above_horizon": True,
                    "transmission": round(transmission, 3),
                    "shaded": shaded,
                    "glare_risk": glare,
                    "hit_obstructions": hits,
                }
            )

        dates_out.append(
            {
                "label": date_labels.get(m_int, f"{MONTH_NAMES[m_int - 1]} {d_int}"),
                "month": m_int,
                "day": d_int,
                "date_iso": f"{year:04d}-{m_int:02d}-{d_int:02d}",
                "is_summer_foliage": is_summer,
                "daylight_hours": round(daylight_h, 2),
                "unshaded_sun_hours": round(unshaded_h, 2),
                "shaded_hours": round(shaded_h, 2),
                "effective_sun_hours": round(effective_sun_h, 2),
                "glare_risk_hours": round(glare_h, 2),
                "max_altitude_deg": round(max(0.0, max_alt), 2),
                "sunrise_local": sunrise_local,
                "sunset_local": sunset_local,
                "samples": samples,
            }
        )

    horizon_profile = _compute_horizon_profile(seat, norm_obs, step_deg=3)

    most_shaded = max(dates_out, key=lambda d: d["shaded_hours"]) if dates_out else None
    highest_glare = max(dates_out, key=lambda d: d["glare_risk_hours"]) if dates_out else None

    return {
        "site_name": site_name,
        "latitude_deg": float(lat_deg),
        "longitude_deg": float(lon_deg),
        "hemisphere": hemisphere,
        "seat_xyz_m": [round(seat[0], 3), round(seat[1], 3), round(seat[2], 3)],
        "tz_offset_hours": float(tz_offset_hours),
        "step_minutes": step_minutes,
        "gaze_azimuth_deg": round(eff_gaze_az, 1),
        "gaze_half_angle_deg": round(eff_gaze_half, 1),
        "glare_max_altitude_deg": float(glare_max_altitude_deg),
        "obstructions": norm_obs,
        "horizon_profile": horizon_profile,
        "dates": dates_out,
        "summary": {
            "total_daylight_hours": round(sum(d["daylight_hours"] for d in dates_out), 2),
            "total_unshaded_sun_hours": round(sum(d["unshaded_sun_hours"] for d in dates_out), 2),
            "total_shaded_hours": round(sum(d["shaded_hours"] for d in dates_out), 2),
            "total_glare_risk_hours": round(sum(d["glare_risk_hours"] for d in dates_out), 2),
            "most_shaded_date": most_shaded["label"] if most_shaded else None,
            "highest_glare_date": highest_glare["label"] if highest_glare else None,
        },
        "caveat": SOLAR_CAVEAT,
    }


def _arc_style_for_date(date_entry: dict[str, Any], hemisphere: str) -> tuple[str, str, str]:
    """Return (stroke_colour, dasharray, short_tag) for a date's solar arc."""
    m = int(date_entry["month"])
    if (m == 6 and hemisphere == "north") or (m == 12 and hemisphere == "south"):
        return (AMBER, "", "Summer Solstice")
    if (m == 12 and hemisphere == "north") or (m == 6 and hemisphere == "south"):
        return (FOREST, "", "Winter Solstice")
    if m == 3:
        return (PASS_GREEN, "", "Mar Equinox")
    if m == 9:
        return (PASS_GREEN, "6 4", "Sep Equinox")
    return (MUTED_INK, "4 3", date_entry["label"])


def render_sun_path_svg(result: dict[str, Any]) -> str:
    """Render an architectural Sun-Path & Obstruction Horizon/Polar SVG diagram."""
    width = 1280
    height = 840

    site_name = str(result.get("site_name", "Sun Path & Shading Pre-Check"))
    lat = float(result.get("latitude_deg", 51.5))
    lon = float(result.get("longitude_deg", 0.0))
    hemisphere = str(result.get("hemisphere", "north" if lat >= 0 else "south"))
    seat = result.get("seat_xyz_m", [0.0, 0.0, 1.15])
    glare_alt = float(result.get("glare_max_altitude_deg", 28.0))
    gaze_az = float(result.get("gaze_azimuth_deg", 180.0 if hemisphere == "north" else 0.0))
    gaze_half = float(result.get("gaze_half_angle_deg", 90.0))
    dates = list(result.get("dates", []))
    horizon = list(result.get("horizon_profile", []))
    summary = result.get("summary", {})
    caveat = str(result.get("caveat", SOLAR_CAVEAT))

    # Centre azimuth axis on South (180) in Northern Hemisphere, North (0) in Southern Hemisphere
    centre_az = 180.0 if hemisphere == "north" else 0.0

    def shift_az(az: float) -> float:
        """Map azimuth into [-180, +180] offset from centre_az."""
        return ((az - centre_az + 180.0) % 360.0) - 180.0

    # Horizon panel geometry (left)
    hx, hy, hw, hh = 42.0, 106.0, 744.0, 560.0
    plot_l, plot_r = hx + 54.0, hx + hw - 24.0
    plot_t, plot_b = hy + 46.0, hy + hh - 52.0
    plot_w = plot_r - plot_l
    plot_h = plot_b - plot_t

    def h_xy(az_deg: float, alt_deg: float) -> tuple[float, float]:
        rel = shift_az(az_deg)  # -180 .. +180
        px = plot_l + ((rel + 180.0) / 360.0) * plot_w
        py = plot_b - (max(0.0, min(90.0, alt_deg)) / 90.0) * plot_h
        return (px, py)

    # Polar panel geometry (top right)
    rx, ry, rw, rh = 804.0, 106.0, 434.0, 336.0
    pcx = rx + rw / 2.0
    pcy = ry + 182.0
    pr = 122.0

    def p_xy(az_deg: float, alt_deg: float) -> tuple[float, float]:
        rad_frac = max(0.0, min(1.0, (90.0 - max(0.0, alt_deg)) / 90.0))
        r = rad_frac * pr
        a = math.radians(az_deg)
        return (pcx + r * math.sin(a), pcy - r * math.cos(a))

    # Summary table panel (bottom right)
    tx, ty, tw, th = 804.0, 456.0, 434.0, 210.0

    # Overall glare badge
    total_glare = float(summary.get("total_glare_risk_hours", 0.0))
    total_shaded = float(summary.get("total_shaded_hours", 0.0))
    total_sun = float(summary.get("total_unshaded_sun_hours", 0.0))
    glare_col = RUST if total_glare >= 6.0 else (AMBER if total_glare > 0.0 else PASS_GREEN)
    glare_tag = "GLARE CHECK" if total_glare > 0.0 else "LOW GLARE"

    lat_s = f"{abs(lat):.2f} deg {'N' if lat >= 0 else 'S'}"
    lon_s = f"{abs(lon):.2f} deg {'E' if lon >= 0 else 'W'}"
    subtitle = (
        f"Lat {lat_s} | Lon {lon_s} | Viewpoint ({seat[0]:.1f}E, {seat[1]:.1f}N, {seat[2]:.2f}m) | "
        f"Gaze {gaze_az:.0f} deg +/- {gaze_half:.0f} deg"
    )

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="solar-title">',
        f'  <title id="solar-title">{escape(site_name)} Sun-Path &amp; Obstruction Diagram</title>',
        "  <defs>",
        f'    <pattern id="obs-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">',
        f'      <rect width="8" height="8" fill="#d7e1da"/>',
        f'      <line x1="0" y1="0" x2="0" y2="8" stroke="{FOREST}" stroke-width="1.1" stroke-opacity="0.38"/>',
        "    </pattern>",
        f'    <pattern id="glare-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">',
        f'      <rect width="8" height="8" fill="{RUST}" fill-opacity="0.07"/>',
        f'      <line x1="0" y1="0" x2="0" y2="8" stroke="{RUST}" stroke-width="0.9" stroke-opacity="0.22"/>',
        "    </pattern>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{PAPER}"/>',
        f'  <rect x="14" y="14" width="{width - 28}" height="{height - 28}" rx="8" fill="none" stroke="{FOREST}" stroke-width="1.5"/>',
        # Header title block
        '  <g class="title-block">',
        f'    <text x="36" y="48" font-size="24" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{escape(site_name)}</text>',
        f'    <text x="36" y="70" font-size="11" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{escape(subtitle)}</text>',
        # Top-right summary chips
        f'    <rect x="734" y="28" width="154" height="46" rx="5" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>',
        f'    <text x="746" y="45" font-size="8.2" font-weight="700" fill="{MUTED_INK}" letter-spacing="0.6" font-family="system-ui, sans-serif">DIRECT SUN (DATES)</text>',
        f'    <text x="746" y="64" font-size="13.5" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{total_sun:.1f} h unshaded</text>',
        f'    <rect x="898" y="28" width="154" height="46" rx="5" fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>',
        f'    <text x="910" y="45" font-size="8.2" font-weight="700" fill="{MUTED_INK}" letter-spacing="0.6" font-family="system-ui, sans-serif">SHADED HOURS</text>',
        f'    <text x="910" y="64" font-size="13.5" font-weight="700" fill="{FOREST}" font-family="Georgia, serif">{total_shaded:.1f} h blocked</text>',
        f'    <rect x="1062" y="28" width="176" height="46" rx="5" fill="{glare_col}"/>',
        f'    <text x="1150" y="46" text-anchor="middle" font-size="8.2" font-weight="700" fill="{PAPER_CARD}" fill-opacity="0.88" letter-spacing="0.7" font-family="system-ui, sans-serif">{glare_tag}</text>',
        f'    <text x="1150" y="64" text-anchor="middle" font-size="12.5" font-weight="700" fill="{PAPER_CARD}" font-family="Georgia, serif">{total_glare:.1f} h &lt; {glare_alt:.0f} deg</text>',
        f'    <line x1="34" y1="86" x2="{width - 34}" y2="86" stroke="{FOREST}" stroke-width="1.2"/>',
        "  </g>",
    ]

    # --- LEFT PANEL: Cylindrical Horizon Sun-Path Chart ---
    lines.append('  <g class="horizon-panel">')
    lines.append(
        f'    <rect x="{hx:.1f}" y="{hy:.1f}" width="{hw:.1f}" height="{hh:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{hx + 16:.1f}" y="{hy + 25:.1f}" font-size="11.5" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">HORIZON SUN-PATH &amp; OBSTRUCTION SKYLINE</text>'
    )

    # Glare zone band(s) below glare_max_altitude_deg within gaze cone
    glare_y = plot_b - (min(90.0, glare_alt) / 90.0) * plot_h
    gaze_rel_c = shift_az(gaze_az)
    gaze_intervals: list[tuple[float, float]] = []
    lo_r = gaze_rel_c - gaze_half
    hi_r = gaze_rel_c + gaze_half
    if hi_r - lo_r >= 360.0:
        gaze_intervals.append((-180.0, 180.0))
    else:
        if lo_r < -180.0:
            gaze_intervals.append((lo_r + 360.0, 180.0))
            gaze_intervals.append((-180.0, hi_r))
        elif hi_r > 180.0:
            gaze_intervals.append((lo_r, 180.0))
            gaze_intervals.append((-180.0, hi_r - 360.0))
        else:
            gaze_intervals.append((lo_r, hi_r))

    for g_lo, g_hi in gaze_intervals:
        gx1 = plot_l + ((g_lo + 180.0) / 360.0) * plot_w
        gx2 = plot_l + ((g_hi + 180.0) / 360.0) * plot_w
        lines.append(
            f'    <rect x="{gx1:.1f}" y="{glare_y:.1f}" width="{max(1.0, gx2 - gx1):.1f}" '
            f'height="{plot_b - glare_y:.1f}" fill="url(#glare-hatch)" stroke="{RUST}" '
            f'stroke-width="0.9" stroke-dasharray="4 3" stroke-opacity="0.55"/>'
        )
    # Glare band label
    gx_lbl = plot_l + ((max(-150.0, min(150.0, gaze_rel_c)) + 180.0) / 360.0) * plot_w
    lines.append(
        f'    <text x="{gx_lbl:.1f}" y="{glare_y + 14:.1f}" text-anchor="middle" font-size="8.6" '
        f'font-weight="700" fill="{RUST}" font-family="system-ui, sans-serif">LOW-ANGLE GLARE WINDOW (&lt; {glare_alt:.0f} deg)</text>'
    )

    # Altitude gridlines (0..90 every 15 deg)
    for alt_tick in range(0, 91, 15):
        gy = plot_b - (alt_tick / 90.0) * plot_h
        stroke_c = FOREST if alt_tick == 0 else SAGE
        stroke_w = "1.2" if alt_tick == 0 else "0.7"
        dash = "" if alt_tick == 0 else ' stroke-dasharray="3 3"'
        lines.append(
            f'    <line x1="{plot_l:.1f}" y1="{gy:.1f}" x2="{plot_r:.1f}" y2="{gy:.1f}" '
            f'stroke="{stroke_c}" stroke-width="{stroke_w}"{dash}/>'
        )
        lines.append(
            f'    <text x="{plot_l - 8:.1f}" y="{gy + 3.5:.1f}" text-anchor="end" font-size="9.5" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{alt_tick} deg</text>'
        )

    # Azimuth compass gridlines every 45 deg
    compass_names = {
        0: "N", 45: "NE", 90: "E", 135: "SE",
        180: "S", 225: "SW", 270: "W", 315: "NW", 360: "N",
    }
    for rel_tick in range(-180, 181, 45):
        az_val = int((centre_az + rel_tick) % 360)
        gx = plot_l + ((rel_tick + 180.0) / 360.0) * plot_w
        is_cardinal = az_val in (0, 90, 180, 270)
        lines.append(
            f'    <line x1="{gx:.1f}" y1="{plot_t:.1f}" x2="{gx:.1f}" y2="{plot_b:.1f}" '
            f'stroke="{SAGE}" stroke-width="{"0.9" if is_cardinal else "0.55"}" stroke-dasharray="3 3"/>'
        )
        lbl = f"{compass_names.get(az_val, str(az_val))} ({az_val} deg)" if is_cardinal else compass_names.get(az_val, "")
        lines.append(
            f'    <text x="{gx:.1f}" y="{plot_b + 18:.1f}" text-anchor="middle" font-size="{"10" if is_cardinal else "8.8"}" '
            f'font-weight="{"700" if is_cardinal else "500"}" fill="{INK if is_cardinal else MUTED_INK}" '
            f'font-family="system-ui, sans-serif">{escape(lbl)}</text>'
        )

    # Obstruction silhouette polygon sorted by plot X coordinate
    if horizon:
        sorted_h = sorted(horizon, key=lambda item: shift_az(item["azimuth_deg"]))
        poly_pts: list[tuple[float, float]] = [(plot_l, plot_b)]
        for item in sorted_h:
            px, py = h_xy(item["azimuth_deg"], item["max_altitude_deg"])
            poly_pts.append((px, py))
        poly_pts.append((plot_r, plot_b))
        pts_attr = " ".join(f"{x:.1f},{y:.1f}" for x, y in poly_pts)
        lines.append(
            f'    <polygon points="{pts_attr}" fill="url(#obs-hatch)" stroke="{FOREST}" '
            f'stroke-width="1.4" stroke-linejoin="round" fill-opacity="0.88"/>'
        )

        # Label peaks of distinct obstructions
        obs_peaks: dict[str, tuple[float, float]] = {}
        for item in sorted_h:
            obs_name = item.get("obstruction")
            alt_val = float(item.get("max_altitude_deg", 0.0))
            if obs_name and alt_val > 2.0:
                prev = obs_peaks.get(obs_name)
                if prev is None or alt_val > prev[1]:
                    obs_peaks[obs_name] = (float(item["azimuth_deg"]), alt_val)
        for obs_name, (peak_az, peak_alt) in obs_peaks.items():
            px, py = h_xy(peak_az, peak_alt)
            lbl_y = max(plot_t + 14.0, py - 8.0)
            lines.append(
                f'    <text x="{px:.1f}" y="{lbl_y:.1f}" text-anchor="middle" font-size="9" '
                f'font-weight="700" fill="{FOREST}" font-family="system-ui, sans-serif">{escape(obs_name)}</text>'
            )

    # Solar arcs for each analysed date
    for date_entry in dates:
        colour, dash, _ = _arc_style_for_date(date_entry, hemisphere)
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        above = [s for s in date_entry.get("samples", []) if s.get("above_horizon")]
        if not above:
            continue

        # Split polylines if azimuth wraps across chart edges
        segments: list[list[tuple[float, float]]] = []
        current_seg: list[tuple[float, float]] = []
        prev_x: float | None = None
        for s in above:
            px, py = h_xy(s["azimuth_deg"], s["altitude_deg"])
            if prev_x is not None and abs(px - prev_x) > plot_w * 0.45:
                if len(current_seg) >= 2:
                    segments.append(current_seg)
                current_seg = [(px, py)]
            else:
                current_seg.append((px, py))
            prev_x = px
        if len(current_seg) >= 2:
            segments.append(current_seg)

        for seg in segments:
            pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in seg)
            lines.append(
                f'    <polyline points="{pts_str}" fill="none" stroke="{colour}" '
                f'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"{dash_attr}/>'
            )

        # Hourly markers & shade/glare state dots
        for s in above:
            t_str = str(s["local_time"])
            px, py = h_xy(s["azimuth_deg"], s["altitude_deg"])
            if s.get("glare_risk"):
                lines.append(
                    f'    <circle cx="{px:.1f}" cy="{py:.1f}" r="5.2" fill="{RUST}" fill-opacity="0.22" '
                    f'stroke="{RUST}" stroke-width="1.3"/>'
                )
            if t_str.endswith(":00"):
                if s.get("shaded"):
                    lines.append(
                        f'    <circle cx="{px:.1f}" cy="{py:.1f}" r="3.4" fill="{PAPER_CARD}" '
                        f'stroke="{colour}" stroke-width="1.6"/>'
                    )
                else:
                    lines.append(
                        f'    <circle cx="{px:.1f}" cy="{py:.1f}" r="3.2" fill="{colour}"/>'
                    )
                hh = int(t_str.split(":")[0])
                if hh in (9, 12, 15, 18):
                    lines.append(
                        f'    <text x="{px:.1f}" y="{py - 7:.1f}" text-anchor="middle" font-size="8.2" '
                        f'font-weight="600" fill="{INK}" font-family="system-ui, sans-serif">{hh:02d}h</text>'
                    )

    # Axis titles
    lines.append(
        f'    <text x="{plot_l + plot_w / 2.0:.1f}" y="{hy + hh - 12:.1f}" text-anchor="middle" '
        f'font-size="9.5" font-weight="600" fill="{MUTED_INK}" font-family="system-ui, sans-serif">Compass Azimuth (True Bearing)</text>'
    )
    lines.append("  </g>")

    # --- TOP-RIGHT PANEL: Polar Sky Dome ---
    lines.append('  <g class="polar-panel">')
    lines.append(
        f'    <rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{rx + 16:.1f}" y="{ry + 25:.1f}" font-size="11.5" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">POLAR SKY DOME (ZENITH CENTRE)</text>'
    )
    # Concentric altitude rings (0, 30, 60 deg)
    for alt_ring in (0, 30, 60):
        rr = ((90.0 - alt_ring) / 90.0) * pr
        lines.append(
            f'    <circle cx="{pcx:.1f}" cy="{pcy:.1f}" r="{rr:.1f}" '
            f'fill="{"#f2efe6" if alt_ring == 0 else "none"}" stroke="{FOREST if alt_ring == 0 else SAGE}" '
            f'stroke-width="{"1.3" if alt_ring == 0 else "0.8"}"'
            f'{"" if alt_ring == 0 else " stroke-dasharray=\"3 3\""}/>'
        )
        if alt_ring > 0:
            lines.append(
                f'    <text x="{pcx + 4:.1f}" y="{pcy - rr + 11:.1f}" font-size="8" '
                f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{alt_ring} deg</text>'
            )

    # Crosshairs and cardinal labels
    for ang_deg, lbl in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
        a = math.radians(ang_deg)
        x2 = pcx + pr * math.sin(a)
        y2 = pcy - pr * math.cos(a)
        lx = pcx + (pr + 15.0) * math.sin(a)
        ly = pcy - (pr + 15.0) * math.cos(a) + 4.0
        lines.append(
            f'    <line x1="{pcx:.1f}" y1="{pcy:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{SAGE}" stroke-width="0.7" stroke-dasharray="2 3"/>'
        )
        lines.append(
            f'    <text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="10.5" '
            f'font-weight="700" fill="{FOREST}" font-family="system-ui, sans-serif">{lbl}</text>'
        )

    # Polar obstruction mask wedges (from horizon circle inward to obstruction altitude)
    if horizon:
        for item in horizon:
            alt_m = float(item.get("max_altitude_deg", 0.0))
            if alt_m <= 0.5:
                continue
            az0 = float(item["azimuth_deg"])
            az1 = az0 + 3.0
            p1 = p_xy(az0, 0.0)
            p2 = p_xy(az1, 0.0)
            p3 = p_xy(az1, alt_m)
            p4 = p_xy(az0, alt_m)
            pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (p1, p2, p3, p4))
            lines.append(
                f'    <polygon points="{pts}" fill="{FOREST}" fill-opacity="0.34" stroke="none"/>'
            )

    # Polar solar arcs
    for date_entry in dates:
        colour, dash, _ = _arc_style_for_date(date_entry, hemisphere)
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        above = [s for s in date_entry.get("samples", []) if s.get("above_horizon")]
        if len(above) < 2:
            continue
        pts = " ".join(
            f"{p_xy(s['azimuth_deg'], s['altitude_deg'])[0]:.1f},{p_xy(s['azimuth_deg'], s['altitude_deg'])[1]:.1f}"
            for s in above
        )
        lines.append(
            f'    <polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="2.0"{dash_attr}/>'
        )
    lines.append(f'    <circle cx="{pcx:.1f}" cy="{pcy:.1f}" r="2.2" fill="{FOREST}"/>')
    lines.append("  </g>")

    # --- BOTTOM-RIGHT PANEL: Date-by-Date Table ---
    lines.append('  <g class="summary-table">')
    lines.append(
        f'    <rect x="{tx:.1f}" y="{ty:.1f}" width="{tw:.1f}" height="{th:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{tx + 16:.1f}" y="{ty + 24:.1f}" font-size="11" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.7" font-family="system-ui, sans-serif">SEASONAL DIRECT SUN &amp; GLARE SUMMARY</text>'
    )
    hdr_y = ty + 46.0
    cols = (tx + 16.0, tx + 188.0, tx + 248.0, tx + 310.0, tx + 372.0)
    for cx_col, htxt, anchor in (
        (cols[0], "Date", "start"),
        (cols[1], "Daylight", "end"),
        (cols[2], "Sun", "end"),
        (cols[3], "Shaded", "end"),
        (cols[4], "Glare", "end"),
    ):
        lines.append(
            f'    <text x="{cx_col:.1f}" y="{hdr_y:.1f}" text-anchor="{anchor}" font-size="8.8" '
            f'font-weight="700" fill="{MUTED_INK}" font-family="system-ui, sans-serif">{htxt}</text>'
        )
    lines.append(
        f'    <line x1="{tx + 14:.1f}" y1="{hdr_y + 6:.1f}" x2="{tx + tw - 14:.1f}" y2="{hdr_y + 6:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.9"/>'
    )
    for idx, d in enumerate(dates[:4]):
        row_y = hdr_y + 28.0 + idx * 34.0
        col_arc, _, _ = _arc_style_for_date(d, hemisphere)
        lines.append(
            f'    <circle cx="{cols[0] + 5:.1f}" cy="{row_y - 3.5:.1f}" r="4" fill="{col_arc}"/>'
        )
        lbl_short = d["label"] if len(d["label"]) <= 22 else d["label"][:20] + "..."
        lines.append(
            f'    <text x="{cols[0] + 15:.1f}" y="{row_y:.1f}" font-size="9.5" font-weight="600" '
            f'fill="{INK}" font-family="system-ui, sans-serif">{escape(lbl_short)}</text>'
        )
        lines.append(
            f'    <text x="{cols[1]:.1f}" y="{row_y:.1f}" text-anchor="end" font-size="9.5" '
            f'fill="{MUTED_INK}" font-family="system-ui, sans-serif">{d["daylight_hours"]:.1f} h</text>'
        )
        lines.append(
            f'    <text x="{cols[2]:.1f}" y="{row_y:.1f}" text-anchor="end" font-size="9.5" font-weight="600" '
            f'fill="{PASS_GREEN}" font-family="system-ui, sans-serif">{d["unshaded_sun_hours"]:.1f} h</text>'
        )
        lines.append(
            f'    <text x="{cols[3]:.1f}" y="{row_y:.1f}" text-anchor="end" font-size="9.5" '
            f'fill="{INK}" font-family="system-ui, sans-serif">{d["shaded_hours"]:.1f} h</text>'
        )
        g_col = RUST if d["glare_risk_hours"] > 0 else PASS_GREEN
        lines.append(
            f'    <text x="{cols[4]:.1f}" y="{row_y:.1f}" text-anchor="end" font-size="9.5" font-weight="700" '
            f'fill="{g_col}" font-family="system-ui, sans-serif">{d["glare_risk_hours"]:.1f} h</text>'
        )
    lines.append("  </g>")

    # --- FOOTER: Drawing Key & Caveat ---
    fx, fy, fw, fh = 42.0, 682.0, 1196.0, 126.0
    lines.append('  <g class="footer-key">')
    lines.append(
        f'    <rect x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" height="{fh:.1f}" rx="6" '
        f'fill="{PAPER_CARD}" stroke="{SAGE}" stroke-width="1"/>'
    )
    lines.append(
        f'    <text x="{fx + 16:.1f}" y="{fy + 22:.1f}" font-size="10" font-weight="700" '
        f'fill="{FOREST}" letter-spacing="0.8" font-family="system-ui, sans-serif">DRAWING KEY</text>'
    )
    key_items = [
        (f'<line x1="0" y1="0" x2="22" y2="0" stroke="{AMBER}" stroke-width="2.6"/>', "Summer solstice arc"),
        (f'<line x1="0" y1="0" x2="22" y2="0" stroke="{PASS_GREEN}" stroke-width="2.6"/>', "Equinox arcs (Mar/Sep)"),
        (f'<line x1="0" y1="0" x2="22" y2="0" stroke="{FOREST}" stroke-width="2.6"/>', "Winter solstice arc"),
        (f'<rect x="0" y="-6" width="22" height="12" fill="url(#obs-hatch)" stroke="{FOREST}" stroke-width="1.2"/>', "Obstruction skyline"),
        (f'<circle cx="11" cy="0" r="4" fill="{PAPER_CARD}" stroke="{AMBER}" stroke-width="1.8"/>', "Shaded solar hour"),
        (f'<circle cx="11" cy="0" r="5.5" fill="{RUST}" fill-opacity="0.22" stroke="{RUST}" stroke-width="1.4"/>', "Low-angle glare risk"),
    ]
    for idx, (svg_icon, label) in enumerate(key_items):
        kx = fx + 16.0 + idx * 194.0
        ky = fy + 48.0
        lines.append(f'    <g transform="translate({kx:.1f} {ky:.1f})">')
        lines.append(f"      {svg_icon}")
        lines.append(
            f'      <text x="30" y="3.5" font-size="9.5" fill="{INK}" font-family="system-ui, sans-serif">{escape(label)}</text>'
        )
        lines.append("    </g>")

    lines.append(
        f'    <line x1="{fx + 16:.1f}" y1="{fy + 72:.1f}" x2="{fx + fw - 16:.1f}" y2="{fy + 72:.1f}" '
        f'stroke="{SAGE}" stroke-width="0.8"/>'
    )
    lines.append(
        f'    <rect x="{fx + 16:.1f}" y="{fy + 84:.1f}" width="118" height="22" rx="3" fill="{AMBER}"/>'
    )
    lines.append(
        f'    <text x="{fx + 75:.1f}" y="{fy + 98.5:.1f}" text-anchor="middle" font-size="8.5" font-weight="700" '
        f'fill="{PAPER_CARD}" letter-spacing="0.5" font-family="system-ui, sans-serif">TRIAL PRE-CHECK</text>'
    )
    lines.append(
        f'    <text x="{fx + 146:.1f}" y="{fy + 98.5:.1f}" font-size="9.4" fill="{MUTED_INK}" '
        f'font-family="system-ui, sans-serif">{escape(caveat)}</text>'
    )
    lines.append("  </g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def estimate_rooftop_pv(
    lat_deg: float,
    pitch_deg: float,
    azimuth_deg: float,
    roof_width_m: float,
    roof_slope_m: float,
    *,
    module_w: float = 430.0,
    module_width_m: float = 1.134,
    module_height_m: float = 1.722,
    edge_clearance_m: float = 0.30,
    module_gap_m: float = 0.02,
    shading_loss: float = 0.08,
    system_loss: float = 0.14,
    tariff_import: float = 0.25,
    tariff_export: float = 0.12,
    self_consumption: float = 0.45,
    currency: str = "GBP",
) -> dict[str, Any]:
    """Estimate rooftop solar PV array capacity, monthly AC generation, and bill benefit.

    Packs modules in portrait and landscape with 300 mm edge clearance, computes
    monthly clear-sky + latitude-adjusted plane-of-array (POA) insolation using
    exact solar geometry, applies shading and 14% system losses, and estimates
    annual self-consumption savings and export income.
    """
    lat = float(lat_deg)
    pitch = float(pitch_deg)
    roof_az = float(azimuth_deg) % 360.0
    width = float(roof_width_m)
    slope = float(roof_slope_m)

    if not (-90.0 <= lat <= 90.0):
        raise ValueError("lat_deg must be within [-90, 90].")
    if not (0.0 <= pitch <= 90.0):
        raise ValueError("pitch_deg must be within [0, 90].")
    if width <= 0.0 or slope <= 0.0:
        raise ValueError("roof_width_m and roof_slope_m must be positive.")
    if not (0.0 <= shading_loss < 1.0) or not (0.0 <= system_loss < 1.0):
        raise ValueError("shading_loss and system_loss must be in [0, 1).")
    if not (0.0 <= self_consumption <= 1.0):
        raise ValueError("self_consumption must be in [0, 1].")

    usable_w = max(0.0, width - 2.0 * float(edge_clearance_m))
    usable_s = max(0.0, slope - 2.0 * float(edge_clearance_m))
    gap = max(0.0, float(module_gap_m))

    def _pack(mw: float, mh: float) -> dict[str, int]:
        cols = int(math.floor((usable_w + gap) / (mw + gap))) if usable_w >= mw else 0
        rows = int(math.floor((usable_s + gap) / (mh + gap))) if usable_s >= mh else 0
        return {"columns": max(0, cols), "rows": max(0, rows), "count": max(0, cols) * max(0, rows)}

    portrait = _pack(float(module_width_m), float(module_height_m))
    landscape = _pack(float(module_height_m), float(module_width_m))

    if landscape["count"] > portrait["count"]:
        best_orient = "landscape"
        best_pack = landscape
    else:
        best_orient = "portrait"
        best_pack = portrait

    module_count = best_pack["count"]
    installed_kwp = module_count * float(module_w) / 1000.0
    array_area_m2 = module_count * float(module_width_m) * float(module_height_m)
    roof_area_m2 = width * slope

    # Monthly plane-of-array (POA) insolation via representative 15th-of-month solar integration.
    # Latitude-calibrated monthly clearness index Kt with Page/Klein monthly diffuse fraction
    # and Hay-Davies anisotropic circumsolar sky transposition.
    abs_lat = abs(lat)
    hemisphere_sign = 1.0 if lat >= 0.0 else -1.0
    base_kt = max(0.35, min(0.66, 0.62 - 0.0058 * max(0.0, abs_lat - 18.0)))
    seasonal_kt_amp = min(0.11, 0.0022 * abs_lat)

    pitch_rad = math.radians(pitch)
    cos_pitch = math.cos(pitch_rad)
    sin_pitch = math.sin(pitch_rad)
    sky_view = 0.5 * (1.0 + cos_pitch)
    ground_view = 0.5 * (1.0 - cos_pitch)
    albedo = 0.20
    performance_ratio = (1.0 - float(shading_loss)) * (1.0 - float(system_loss))

    # Also compute optimal south/north tilt baseline to report orientation factor
    opt_az = 180.0 if lat >= 0.0 else 0.0
    opt_pitch_rad = math.radians(min(45.0, max(15.0, abs_lat * 0.72)))
    cos_opt_p = math.cos(opt_pitch_rad)
    sin_opt_p = math.sin(opt_pitch_rad)
    opt_sky_view = 0.5 * (1.0 + cos_opt_p)
    opt_ground_view = 0.5 * (1.0 - cos_opt_p)

    monthly: list[dict[str, Any]] = []
    annual_poa_kwh_m2 = 0.0
    annual_opt_poa_kwh_m2 = 0.0
    annual_ac_kwh = 0.0

    for m_idx in range(12):
        month_num = m_idx + 1
        days_in_m = MONTH_DAYS[m_idx]
        doy = MONTH_MID_DOY[m_idx]
        # Seasonal clearness peaks in local summer (Jun/Jul in N, Dec/Jan in S)
        season_phase = math.cos(2.0 * math.pi * (doy - (172 if hemisphere_sign > 0 else 355)) / 365.0)
        kt = max(0.24, min(0.75, base_kt + seasonal_kt_amp * season_phase))
        # Page (1961) monthly-average diffuse fraction correlation
        diffuse_frac = max(0.18, min(0.78, 1.00 - 1.13 * kt))
        # Extraterrestrial normal irradiance
        e0 = 1361.0 * (1.0 + 0.033 * math.cos(2.0 * math.pi * doy / 365.0))

        day_poa_wh_m2 = 0.0
        day_opt_wh_m2 = 0.0

        # Integrate representative day every 30 minutes at lon=0 (solar time)
        for step in range(48):
            hh, mm = divmod(step * 30 + 15, 60)
            dt_rep = datetime(2026, month_num, 15, hh, mm, tzinfo=timezone.utc)
            pos = solar_position(lat, 0.0, dt_rep)
            alt = pos["altitude_deg"]
            if alt <= 0.5:
                continue
            az = pos["azimuth_deg"]
            alt_rad = math.radians(alt)
            sin_alt = math.sin(alt_rad)
            cos_alt = math.cos(alt_rad)

            # Global horizontal from extraterrestrial * Kt
            ghi = e0 * sin_alt * kt
            dhi = ghi * diffuse_frac
            dni = max(0.0, (ghi - dhi) / max(0.08, sin_alt))
            dni = min(dni, 1000.0)
            # Hay-Davies anisotropy index Ai = DNI / E0
            ai = min(0.85, max(0.0, dni / e0))

            # Target roof POA (Hay-Davies anisotropic sky + ground reflection)
            cos_inc = sin_alt * cos_pitch + cos_alt * sin_pitch * math.cos(math.radians(az - roof_az))
            rb = max(0.0, cos_inc) / max(0.087, sin_alt)
            poa_beam = dni * max(0.0, cos_inc)
            poa_diff = dhi * (ai * min(rb, 5.0) + (1.0 - ai) * sky_view)
            poa = poa_beam + poa_diff + ghi * albedo * ground_view
            day_poa_wh_m2 += poa * 0.5

            # Reference optimal POA
            cos_inc_opt = sin_alt * cos_opt_p + cos_alt * sin_opt_p * math.cos(math.radians(az - opt_az))
            rb_opt = max(0.0, cos_inc_opt) / max(0.087, sin_alt)
            poa_opt = (
                dni * max(0.0, cos_inc_opt)
                + dhi * (ai * min(rb_opt, 5.0) + (1.0 - ai) * opt_sky_view)
                + ghi * albedo * opt_ground_view
            )
            day_opt_wh_m2 += poa_opt * 0.5

        month_poa_kwh_m2 = (day_poa_wh_m2 / 1000.0) * days_in_m
        month_opt_kwh_m2 = (day_opt_wh_m2 / 1000.0) * days_in_m
        month_ac_kwh = month_poa_kwh_m2 * installed_kwp * performance_ratio

        annual_poa_kwh_m2 += month_poa_kwh_m2
        annual_opt_poa_kwh_m2 += month_opt_kwh_m2
        annual_ac_kwh += month_ac_kwh

        monthly.append(
            {
                "month": month_num,
                "month_name": MONTH_NAMES[m_idx],
                "poa_kwh_m2": round(month_poa_kwh_m2, 1),
                "ac_kwh": round(month_ac_kwh, 1),
            }
        )

    specific_yield = (annual_ac_kwh / installed_kwp) if installed_kwp > 0 else 0.0
    orientation_factor = (annual_poa_kwh_m2 / annual_opt_poa_kwh_m2) if annual_opt_poa_kwh_m2 > 0 else 0.0

    self_consumed_kwh = annual_ac_kwh * float(self_consumption)
    exported_kwh = annual_ac_kwh * (1.0 - float(self_consumption))
    self_consumed_savings = round(self_consumed_kwh * float(tariff_import), 2)
    export_income = round(exported_kwh * float(tariff_export), 2)
    total_benefit = round(self_consumed_savings + export_income, 2)

    return {
        "inputs": {
            "latitude_deg": lat,
            "pitch_deg": pitch,
            "azimuth_deg": roof_az,
            "roof_width_m": width,
            "roof_slope_m": slope,
            "module_w": float(module_w),
            "edge_clearance_m": float(edge_clearance_m),
            "shading_loss": float(shading_loss),
            "system_loss": float(system_loss),
        },
        "layout": {
            "portrait": portrait,
            "landscape": landscape,
            "recommended_orientation": best_orient,
            "columns": best_pack["columns"],
            "rows": best_pack["rows"],
            "module_count": module_count,
            "installed_kwp": round(installed_kwp, 3),
            "array_area_m2": round(array_area_m2, 2),
            "roof_area_m2": round(roof_area_m2, 2),
            "roof_utilisation_pct": round(100.0 * array_area_m2 / roof_area_m2, 1) if roof_area_m2 > 0 else 0.0,
        },
        "yield": {
            "annual_poa_kwh_m2": round(annual_poa_kwh_m2, 1),
            "specific_yield_kwh_per_kwp": round(specific_yield, 1),
            "annual_ac_kwh": round(annual_ac_kwh, 1),
            "orientation_factor": round(orientation_factor, 3),
            "performance_ratio": round(performance_ratio, 3),
            "monthly_ac_kwh": monthly,
        },
        "financials": {
            "currency": str(currency),
            "self_consumption_ratio": float(self_consumption),
            "self_consumed_kwh": round(self_consumed_kwh, 1),
            "exported_kwh": round(exported_kwh, 1),
            "tariff_import": float(tariff_import),
            "tariff_export": float(tariff_export),
            "self_consumed_savings": self_consumed_savings,
            "export_income": export_income,
            "total_annual_benefit": total_benefit,
        },
        "caveat": PV_CAVEAT,
    }
