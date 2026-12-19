"""Bathroom sanitaryware and fitting stand-ins."""

from . import parts


def bathtub(root, size, finishes, rim_mm):
    """A rectangular bath with outer skirt panels, wide flat rim, recessed interior well and waste fittings."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    rim = rim_mm / 1000
    if not (0.04 <= rim <= min(width, depth) * 0.22):
        raise ValueError("Keep the bath rim between 40 mm and 22% of the narrowest side")
    tub = finishes["tub"]
    floor_z = 0.10
    end_rim = rim * 1.4
    parts.box(root, "base", -half_w, -half_d, 0, half_w, half_d, floor_z, tub)
    parts.box(root, "front wall", -half_w, half_d - rim, floor_z, half_w, half_d, height, tub,
              bevel=parts.safe_bevel(0.012, width, rim, height - floor_z))
    parts.box(root, "back wall", -half_w, -half_d, floor_z, half_w, -half_d + rim, height, tub,
              bevel=parts.safe_bevel(0.012, width, rim, height - floor_z))
    parts.box(root, "left wall", -half_w, -half_d + rim, floor_z, -half_w + end_rim, half_d - rim, height, tub,
              bevel=parts.safe_bevel(0.012, end_rim, depth - 2 * rim, height - floor_z))
    parts.box(root, "right wall", half_w - end_rim, -half_d + rim, floor_z, half_w, half_d - rim, height, tub,
              bevel=parts.safe_bevel(0.012, end_rim, depth - 2 * rim, height - floor_z))
    parts.cylinder(root, "waste", half_w - end_rim - 0.12, 0, floor_z, floor_z + 0.005, 0.032,
                   finishes["tap"], segments=16)
    parts.cylinder_x(root, "overflow", half_w - end_rim - 0.006, half_w - end_rim, 0, height - 0.08, 0.025,
                     finishes["tap"], segments=16)


def walk_in_shower(root, size, finishes, tray_mm, entry_mm):
    """A walk-in shower enclosure with low-profile tray, framed glass screen, riser rail and rain head."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    tray_h, entry = tray_mm / 1000, entry_mm / 1000
    if not (0.025 <= tray_h <= 0.12 and 0.35 <= entry <= width - 0.35):
        raise ValueError("Keep the tray between 25 and 120 mm high and leave at least 350 mm for the screen and entry")
    parts.box(root, "tray", -half_w, -half_d, 0, half_w, half_d, tray_h, finishes["tray"],
              bevel=parts.safe_bevel(0.004, width, depth, tray_h))
    parts.cylinder(root, "waste", -half_w + 0.18, 0, tray_h, tray_h + 0.004, 0.045, finishes["fixtures"], segments=16)
    screen_x1 = half_w - entry
    frame, glass, fix = finishes["frame"], finishes["glass"], finishes["fixtures"]
    parts.box(root, "wall channel", -half_w, half_d - 0.032, tray_h, -half_w + 0.024, half_d, height, frame)
    parts.box(root, "bottom channel", -half_w + 0.024, half_d - 0.032, tray_h, screen_x1, half_d, tray_h + 0.024, frame)
    parts.box(root, "top bar", -half_w + 0.024, half_d - 0.024, height - 0.016, screen_x1, half_d - 0.008, height, frame)
    parts.box(root, "screen", -half_w + 0.024, half_d - 0.020, tray_h + 0.024, screen_x1 - 0.008, half_d - 0.010,
              height - 0.016, glass)
    parts.box(root, "stabiliser bar", screen_x1 - 0.05, -half_d, height - 0.032, screen_x1 - 0.034,
              half_d - 0.024, height - 0.016, frame)
    valve_x = (-half_w + screen_x1) / 2
    parts.cylinder_x(root, "mixer valve", valve_x - 0.11, valve_x + 0.11, -half_d + 0.055, 1.10, 0.022, fix, segments=16)
    parts.cylinder(root, "riser rail", valve_x, -half_d + 0.055, 1.10, height - 0.06, 0.012, fix, segments=16)
    arm_len = min(0.34, depth * 0.42)
    parts.cylinder_y(root, "shower arm", valve_x, -half_d + 0.055, -half_d + 0.055 + arm_len, height - 0.06,
                     0.012, fix, segments=16)
    parts.cylinder(root, "rain head", valve_x, -half_d + 0.055 + arm_len, height - 0.088, height - 0.070,
                   0.105, fix, segments=24)


def vanity_unit(root, size, finishes, basin_height_mm):
    """A bathroom vanity cabinet with double drawers, recessed ceramic basin and pillar mixer tap."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    basin_z = basin_height_mm / 1000
    if not (0.72 <= basin_z <= height - 0.06):
        raise ValueError("Keep the basin rim between 720 mm and at least 60 mm below the top of the tap")
    plinth_h, rim_t, front_t, handle_d = 0.08, 0.042, 0.018, 0.018
    carcass_y1 = half_d - handle_d - front_t
    bowl_w = min(0.56, width - 0.10)
    bowl_d = min(0.32, depth - 0.13)
    bowl_x0, bowl_x1 = -bowl_w / 2, bowl_w / 2
    bowl_y0, bowl_y1 = -half_d + 0.09, -half_d + 0.09 + bowl_d
    bowl_z0 = basin_z - 0.14
    carcass, basin = finishes["carcass"], finishes["basin"]
    parts.box(root, "plinth", -half_w + 0.01, -half_d, 0, half_w - 0.01, carcass_y1 - 0.03, plinth_h, carcass)
    parts.box(root, "carcass lower", -half_w, -half_d, plinth_h, half_w, carcass_y1, bowl_z0, carcass)
    parts.box(root, "carcass left", -half_w, -half_d, bowl_z0, bowl_x0 - 0.008, carcass_y1, basin_z - rim_t, carcass)
    parts.box(root, "carcass right", bowl_x1 + 0.008, -half_d, bowl_z0, half_w, carcass_y1, basin_z - rim_t, carcass)
    parts.box(root, "carcass back", bowl_x0 - 0.008, -half_d, bowl_z0, bowl_x1 + 0.008, -half_d + 0.025,
              basin_z - rim_t, carcass)
    gap = 0.006
    drawer_h = (basin_z - rim_t - plinth_h - 3 * gap) / 2
    for index in range(2):
        z0 = plinth_h + gap + index * (drawer_h + gap)
        z1 = z0 + drawer_h
        parts.box(root, f"drawer {index + 1}", -half_w + 0.006, carcass_y1, z0, half_w - 0.006, half_d - handle_d, z1,
                  carcass, bevel=parts.safe_bevel(0.003, width - 0.012, front_t, drawer_h))
        hw = min(0.09, width * 0.18)
        parts.box(root, f"handle {index + 1}", -hw, half_d - handle_d, z1 - 0.042, hw, half_d - 0.002, z1 - 0.028,
                  finishes["handles"])
    parts.box(root, "basin left", -half_w, -half_d, basin_z - rim_t, bowl_x0, half_d, basin_z, basin)
    parts.box(root, "basin right", bowl_x1, -half_d, basin_z - rim_t, half_w, half_d, basin_z, basin)
    parts.box(root, "basin back", bowl_x0, -half_d, basin_z - rim_t, bowl_x1, bowl_y0, basin_z, basin)
    parts.box(root, "basin front", bowl_x0, bowl_y1, basin_z - rim_t, bowl_x1, half_d, basin_z, basin)
    parts.box(root, "bowl bottom", bowl_x0, bowl_y0, bowl_z0, bowl_x1, bowl_y1, bowl_z0 + 0.012, basin)
    tap_y = -half_d + 0.045
    spout_r = 0.011
    spout_z = height - spout_r
    parts.cylinder(root, "tap body", 0, tap_y, basin_z, spout_z, 0.017, finishes["tap"], segments=16)
    parts.cylinder_y(root, "tap spout", 0, tap_y, tap_y + 0.11, spout_z, spout_r, finishes["tap"], segments=16)


def toilet(root, size, finishes, seat_height_mm):
    """A close-coupled WC with rear cistern, dual flush button, pedestal base, contoured bowl and closed lid."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    seat_z = seat_height_mm / 1000
    if not (0.36 <= seat_z <= height - 0.25):
        raise ValueError("Keep the WC seat between 360 mm and 250 mm below the cistern lid")
    ceramic = finishes["ceramic"]
    cistern_d = min(0.20, depth * 0.30)
    parts.box(root, "cistern", -half_w, -half_d, seat_z, half_w, -half_d + cistern_d, height - 0.02, ceramic,
              bevel=parts.safe_bevel(0.015, width, cistern_d, height - 0.02 - seat_z))
    parts.box(root, "cistern lid", -half_w, -half_d, height - 0.02, half_w, -half_d + cistern_d, height, ceramic,
              bevel=parts.safe_bevel(0.005, width, cistern_d, 0.02))
    parts.cylinder(root, "flush button", 0, -half_d + cistern_d / 2, height - 0.004, height, 0.022,
                   finishes["flush"], segments=16)
    parts.box(root, "shroud", -half_w * 0.80, -half_d + 0.02, 0, half_w * 0.80, -half_d + cistern_d, seat_z, ceramic)
    bowl_r = min(half_w * 0.94, (depth - cistern_d) * 0.48)
    bowl_cy = half_d - bowl_r
    bowl_z0 = seat_z - 0.16
    parts.frustum(root, "pedestal", 0, bowl_cy - 0.03, 0, bowl_z0, bowl_r * 0.65, bowl_r * 0.55, ceramic, segments=24)
    parts.box(root, "bowl rear", -bowl_r, -half_d + cistern_d - 0.02, bowl_z0, bowl_r, bowl_cy, seat_z - 0.03, ceramic)
    parts.frustum(root, "bowl front", 0, bowl_cy, bowl_z0, seat_z - 0.03, bowl_r * 0.68, bowl_r, ceramic, segments=24)
    parts.cylinder(root, "seat ring", 0, bowl_cy, seat_z - 0.03, seat_z - 0.015, bowl_r * 0.98, ceramic, segments=24)
    parts.box(root, "seat rear", -bowl_r * 0.98, -half_d + cistern_d, seat_z - 0.03,
              bowl_r * 0.98, bowl_cy, seat_z - 0.015, ceramic)
    parts.cylinder(root, "lid", 0, bowl_cy, seat_z - 0.015, seat_z, bowl_r * 0.96, ceramic, segments=24)
    parts.box(root, "lid rear", -bowl_r * 0.96, -half_d + cistern_d, seat_z - 0.015,
              bowl_r * 0.96, bowl_cy, seat_z, ceramic)


def towel_rail(root, size, finishes, base_mm, bars):
    """A wall-mounted heated ladder towel rail with vertical collectors, cross bars and wall brackets."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    base = base_mm / 1000
    count = int(bars)
    if not (0.20 <= base <= 1.80) or count != bars or not (4 <= count <= 24):
        raise ValueError("Mount the towel rail between 200 and 1800 mm high with 4 to 24 cross bars")
    rail = finishes["rail"]
    post_r = 0.016
    bar_r = 0.010
    col_y = half_d - post_r
    left_x, right_x = -half_w + post_r, half_w - post_r
    parts.cylinder(root, "collector 1", left_x, col_y, base, base + height, post_r, rail, segments=16)
    parts.cylinder(root, "collector 2", right_x, col_y, base, base + height, post_r, rail, segments=16)
    bracket_positions = [(left_x, base + 0.09), (right_x, base + 0.09),
                         (left_x, base + height - 0.09), (right_x, base + height - 0.09)]
    for index, (bx, bz) in enumerate(bracket_positions):
        parts.cylinder_y(root, f"bracket {index + 1}", bx, -half_d, col_y, bz, 0.012, rail, segments=16)
    z0, z1 = base + 0.07, base + height - 0.07
    step = (z1 - z0) / (count - 1)
    for index in range(count):
        parts.cylinder_x(root, f"bar {index + 1}", left_x, right_x, col_y, z0 + index * step, bar_r, rail, segments=16)
    return [-half_w, -half_d, base, half_w, half_d, base + height]
