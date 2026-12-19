"""Kitchen cabinetry and appliance stand-ins."""

from . import parts


def kitchen_base_unit(root, size, finishes, worktop_mm, plinth_mm):
    """A fitted kitchen base cupboard with recessed plinth, doors, bar handles and overhanging worktop."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    top, plinth = worktop_mm / 1000, plinth_mm / 1000
    if not (0.02 <= top <= 0.08 and 0.08 <= plinth <= height - top - 0.30):
        raise ValueError("Keep the worktop between 20 and 80 mm and the plinth below the cupboard body")
    overhang, door_t = 0.025, 0.020
    carcass_y1 = half_d - overhang - door_t
    parts.box(root, "worktop", -half_w, -half_d, height - top, half_w, half_d, height, finishes["worktop"],
              bevel=parts.safe_bevel(0.003, width, depth, top))
    parts.box(root, "carcass", -half_w, -half_d, plinth, half_w, carcass_y1, height - top, finishes["carcass"])
    parts.box(root, "plinth", -half_w, -half_d, 0, half_w, carcass_y1 - 0.05, plinth, finishes["plinth"])
    count = 2 if width >= 0.75 else 1
    gap = 0.004
    door_w = (width - (count + 1) * gap) / count
    door_z0, door_z1 = plinth + 0.004, height - top - 0.004
    handle_z0, handle_z1 = door_z1 - 0.055, door_z1 - 0.041
    for index in range(count):
        x0 = -half_w + gap + index * (door_w + gap)
        x1 = x0 + door_w
        parts.box(root, f"door {index + 1}", x0, carcass_y1, door_z0, x1, half_d - overhang, door_z1,
                  finishes["carcass"], bevel=parts.safe_bevel(0.003, door_w, door_t, door_z1 - door_z0))
        mid_x = (x0 + x1) / 2
        hw = min(0.075, door_w * 0.30)
        parts.box(root, f"handle {index + 1}", mid_x - hw, half_d - overhang, handle_z0,
                  mid_x + hw, half_d - overhang + 0.018, handle_z1, finishes["handles"])


def kitchen_wall_unit(root, size, finishes, base_mm):
    """A wall-hung kitchen cupboard mounted above the worktop with flush doors and pulls."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    base = base_mm / 1000
    if not (0.80 <= base <= 2.40):
        raise ValueError("Mount the wall cupboard between 800 and 2400 mm above the floor")
    handle_d, door_t = 0.018, 0.020
    carcass_y1 = half_d - handle_d - door_t
    parts.box(root, "carcass", -half_w, -half_d, base, half_w, carcass_y1, base + height, finishes["carcass"])
    count = 2 if width >= 0.75 else 1
    gap = 0.004
    door_w = (width - (count + 1) * gap) / count
    for index in range(count):
        x0 = -half_w + gap + index * (door_w + gap)
        x1 = x0 + door_w
        parts.box(root, f"door {index + 1}", x0, carcass_y1, base + 0.003, x1, half_d - handle_d,
                  base + height - 0.003, finishes["carcass"],
                  bevel=parts.safe_bevel(0.003, door_w, door_t, height - 0.006))
        mid_x = (x0 + x1) / 2
        hw = min(0.065, door_w * 0.28)
        parts.box(root, f"handle {index + 1}", mid_x - hw, half_d - handle_d, base + 0.04,
                  mid_x + hw, half_d, base + 0.054, finishes["handles"])
    return [-half_w, -half_d, base, half_w, half_d, base + height]


def kitchen_tall_unit(root, size, finishes, plinth_mm):
    """A full-height kitchen housing unit with plinth, lower and upper cupboards and built-in oven."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    plinth = plinth_mm / 1000
    if not (0.08 <= plinth <= 0.25):
        raise ValueError("Keep the tall unit plinth between 80 and 250 mm")
    handle_d, door_t = 0.020, 0.020
    carcass_y1 = half_d - handle_d - door_t
    parts.box(root, "plinth", -half_w, -half_d, 0, half_w, carcass_y1 - 0.05, plinth, finishes["plinth"])
    parts.box(root, "carcass", -half_w, -half_d, plinth, half_w, carcass_y1, height, finishes["carcass"])
    oven_z0, oven_z1 = 0.85, 1.44
    parts.box(root, "lower door", -half_w + 0.004, carcass_y1, plinth + 0.004, half_w - 0.004, half_d - handle_d,
              oven_z0 - 0.006, finishes["carcass"],
              bevel=parts.safe_bevel(0.003, width - 0.008, door_t, oven_z0 - plinth - 0.01))
    hw = min(0.09, width * 0.22)
    parts.box(root, "lower handle", -hw, half_d - handle_d, oven_z0 - 0.06, hw, half_d, oven_z0 - 0.046,
              finishes["handles"])
    parts.box(root, "oven fascia", -half_w + 0.004, carcass_y1, oven_z0, half_w - 0.004, half_d - handle_d,
              oven_z1, finishes["oven"], bevel=parts.safe_bevel(0.003, width - 0.008, door_t, oven_z1 - oven_z0))
    parts.box(root, "oven window", -half_w + 0.07, half_d - handle_d, oven_z0 + 0.09,
              half_w - 0.07, half_d - handle_d + 0.004, oven_z1 - 0.14, "glass")
    parts.box(root, "oven handle", -half_w + 0.06, half_d - handle_d, oven_z1 - 0.12,
              half_w - 0.06, half_d, oven_z1 - 0.104, finishes["handles"])
    parts.box(root, "upper door", -half_w + 0.004, carcass_y1, oven_z1 + 0.006, half_w - 0.004, half_d - handle_d,
              height - 0.004, finishes["carcass"],
              bevel=parts.safe_bevel(0.003, width - 0.008, door_t, height - oven_z1 - 0.01))
    parts.box(root, "upper handle", -hw, half_d - handle_d, oven_z1 + 0.046, hw, half_d, oven_z1 + 0.060,
              finishes["handles"])


def kitchen_island(root, size, finishes, worktop_mm, overhang_mm):
    """A freestanding kitchen island with cupboards on the working face and a breakfast-bar overhang on +Y."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    top, overhang = worktop_mm / 1000, overhang_mm / 1000
    plinth = 0.14
    if not (0.02 <= top <= 0.08 and 0.05 <= overhang <= depth - 0.40):
        raise ValueError("Keep the worktop between 20 and 80 mm and leave at least 400 mm for the island carcass")
    parts.box(root, "worktop", -half_w, -half_d, height - top, half_w, half_d, height, finishes["worktop"],
              bevel=parts.safe_bevel(0.004, width, depth, top))
    end_inset = 0.025
    front_overhang = 0.025
    door_t = 0.020
    carcass_y0 = -half_d + front_overhang + door_t
    carcass_y1 = half_d - overhang
    parts.box(root, "carcass", -half_w + end_inset, carcass_y0, plinth, half_w - end_inset, carcass_y1,
              height - top, finishes["carcass"])
    parts.box(root, "plinth", -half_w + end_inset + 0.02, carcass_y0 + 0.05, 0,
              half_w - end_inset - 0.02, carcass_y1 - 0.03, plinth, finishes["plinth"])
    count = 3 if width >= 1.50 else 2
    gap = 0.004
    usable_w = width - 2 * end_inset
    door_w = (usable_w - (count + 1) * gap) / count
    door_z0, door_z1 = plinth + 0.004, height - top - 0.004
    for index in range(count):
        x0 = -half_w + end_inset + gap + index * (door_w + gap)
        x1 = x0 + door_w
        parts.box(root, f"door {index + 1}", x0, -half_d + front_overhang, door_z0, x1, carcass_y0, door_z1,
                  finishes["carcass"], bevel=parts.safe_bevel(0.003, door_w, door_t, door_z1 - door_z0))
        mid_x = (x0 + x1) / 2
        hw = min(0.075, door_w * 0.25)
        parts.box(root, f"handle {index + 1}", mid_x - hw, -half_d + 0.007, door_z1 - 0.055,
                  mid_x + hw, -half_d + front_overhang, door_z1 - 0.041, finishes["handles"])


def fridge_freezer(root, size, finishes, freezer_height_mm):
    """A freestanding fridge-freezer with lower freezer door, upper fridge door and vertical bar handles."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    freezer_h = freezer_height_mm / 1000
    if not (0.35 <= freezer_h <= height - 0.55):
        raise ValueError("Keep the freezer section between 350 mm and 550 mm below the top")
    handle_d, door_t, base_h = 0.032, 0.045, 0.04
    body_y1 = half_d - handle_d - door_t
    parts.box(root, "base", -half_w + 0.02, -half_d + 0.02, 0, half_w - 0.02, half_d - handle_d - 0.02,
              base_h, finishes["base"])
    parts.box(root, "body", -half_w, -half_d, base_h, half_w, body_y1, height, finishes["body"])
    parts.box(root, "freezer door", -half_w, body_y1 + 0.004, base_h, half_w, half_d - handle_d,
              freezer_h - 0.006, finishes["body"],
              bevel=parts.safe_bevel(0.008, width, door_t - 0.004, freezer_h - base_h - 0.006))
    parts.box(root, "fridge door", -half_w, body_y1 + 0.004, freezer_h + 0.006, half_w, half_d - handle_d,
              height, finishes["body"],
              bevel=parts.safe_bevel(0.008, width, door_t - 0.004, height - freezer_h - 0.006))
    hx0, hx1 = -half_w + 0.05, -half_w + 0.068
    parts.box(root, "freezer handle", hx0, half_d - 0.014, freezer_h - 0.26, hx1, half_d, freezer_h - 0.04,
              finishes["handles"])
    parts.box(root, "freezer mount 1", hx0, half_d - handle_d, freezer_h - 0.24, hx1, half_d - 0.014,
              freezer_h - 0.22, finishes["handles"])
    parts.box(root, "freezer mount 2", hx0, half_d - handle_d, freezer_h - 0.08, hx1, half_d - 0.014,
              freezer_h - 0.06, finishes["handles"])
    parts.box(root, "fridge handle", hx0, half_d - 0.014, freezer_h + 0.06, hx1, half_d, freezer_h + 0.42,
              finishes["handles"])
    parts.box(root, "fridge mount 1", hx0, half_d - handle_d, freezer_h + 0.09, hx1, half_d - 0.014,
              freezer_h + 0.11, finishes["handles"])
    parts.box(root, "fridge mount 2", hx0, half_d - handle_d, freezer_h + 0.37, hx1, half_d - 0.014,
              freezer_h + 0.39, finishes["handles"])


def range_cooker(root, size, finishes, upstand_mm):
    """A freestanding range cooker with twin ovens, control knobs, hob burners and rear upstand."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    upstand = upstand_mm / 1000
    if not (0.02 <= upstand <= 0.12):
        raise ValueError("Keep the rear upstand between 20 and 120 mm above the hob")
    hob_z = height - upstand
    handle_d, plinth_h, fascia_h, hob_t = 0.032, 0.07, 0.11, 0.028
    body_y1 = half_d - handle_d
    parts.box(root, "plinth", -half_w + 0.015, -half_d, 0, half_w - 0.015, body_y1 - 0.03, plinth_h, finishes["body"])
    parts.box(root, "body", -half_w, -half_d, plinth_h, half_w, body_y1, hob_z - hob_t, finishes["body"])
    parts.box(root, "hob", -half_w, -half_d, hob_z - hob_t, half_w, body_y1, hob_z, finishes["hob"],
              bevel=parts.safe_bevel(0.003, width, depth - handle_d, hob_t))
    parts.box(root, "upstand", -half_w, -half_d, hob_z, half_w, -half_d + 0.024, height, finishes["body"])
    oven_z0, oven_z1 = plinth_h + 0.01, hob_z - hob_t - fascia_h
    ovens = 2 if width >= 0.72 else 1
    gap = 0.012
    oven_w = (width - (ovens + 1) * gap) / ovens
    for index in range(ovens):
        x0 = -half_w + gap + index * (oven_w + gap)
        x1 = x0 + oven_w
        parts.box(root, f"oven door {index + 1}", x0, body_y1 - 0.004, oven_z0, x1, body_y1 + 0.010, oven_z1,
                  finishes["body"], bevel=parts.safe_bevel(0.004, oven_w, 0.014, oven_z1 - oven_z0))
        parts.box(root, f"oven glass {index + 1}", x0 + 0.055, body_y1 + 0.006, oven_z0 + 0.08,
                  x1 - 0.055, body_y1 + 0.013, oven_z1 - 0.11, finishes["glass"])
        parts.box(root, f"oven handle {index + 1}", x0 + 0.035, body_y1 + 0.010, oven_z1 - 0.055,
                  x1 - 0.035, half_d, oven_z1 - 0.038, finishes["handles"])
    knobs = 6 if width >= 0.85 else 4
    knob_z = hob_z - hob_t - fascia_h / 2
    for index in range(knobs):
        kx = -half_w + width * (index + 1) / (knobs + 1)
        parts.cylinder_y(root, f"knob {index + 1}", kx, body_y1, body_y1 + 0.022, knob_z, 0.016,
                         finishes["handles"], segments=16)
    burners = [(-width * 0.28, -depth * 0.16, 0.065), (width * 0.28, -depth * 0.16, 0.065),
               (-width * 0.28, depth * 0.14, 0.055), (width * 0.28, depth * 0.14, 0.055)]
    if width >= 0.85:
        burners.append((0.0, 0.0, 0.075))
    for index, (bx, by, br) in enumerate(burners):
        parts.cylinder(root, f"burner {index + 1}", bx, by, hob_z, hob_z + 0.012, br, "black", segments=16)


def kitchen_sink_unit(root, size, finishes, worktop_height_mm, plinth_mm):
    """A kitchen sink base cupboard with framed worktop cutout, recessed stainless bowl and mixer tap."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    worktop_z, plinth = worktop_height_mm / 1000, plinth_mm / 1000
    top_t = 0.038
    if not (0.78 <= worktop_z <= height - 0.10 and 0.08 <= plinth <= worktop_z - 0.40):
        raise ValueError("Keep the worktop between 780 mm and 100 mm below the tap top, with room for the bowl")
    overhang, door_t = 0.025, 0.020
    carcass_y1 = half_d - overhang - door_t
    bowl_w = min(0.50, width - 0.16)
    bowl_d = min(0.38, depth - 0.18)
    bowl_x0, bowl_x1 = -bowl_w / 2, bowl_w / 2
    bowl_y0, bowl_y1 = -half_d + 0.11, -half_d + 0.11 + bowl_d
    bowl_z0 = worktop_z - 0.18
    parts.box(root, "plinth", -half_w, -half_d, 0, half_w, carcass_y1 - 0.05, plinth, finishes["carcass"])
    parts.box(root, "carcass lower", -half_w, -half_d, plinth, half_w, carcass_y1, bowl_z0, finishes["carcass"])
    parts.box(root, "carcass left", -half_w, -half_d, bowl_z0, bowl_x0 - 0.01, carcass_y1, worktop_z - top_t,
              finishes["carcass"])
    parts.box(root, "carcass right", bowl_x1 + 0.01, -half_d, bowl_z0, half_w, carcass_y1, worktop_z - top_t,
              finishes["carcass"])
    parts.box(root, "carcass back", bowl_x0 - 0.01, -half_d, bowl_z0, bowl_x1 + 0.01, -half_d + 0.03,
              worktop_z - top_t, finishes["carcass"])
    parts.box(root, "worktop left", -half_w, -half_d, worktop_z - top_t, bowl_x0, half_d, worktop_z, finishes["worktop"])
    parts.box(root, "worktop right", bowl_x1, -half_d, worktop_z - top_t, half_w, half_d, worktop_z, finishes["worktop"])
    parts.box(root, "worktop back", bowl_x0, -half_d, worktop_z - top_t, bowl_x1, bowl_y0, worktop_z, finishes["worktop"])
    parts.box(root, "worktop front", bowl_x0, bowl_y1, worktop_z - top_t, bowl_x1, half_d, worktop_z, finishes["worktop"])
    wall = 0.008
    parts.box(root, "sink bottom", bowl_x0, bowl_y0, bowl_z0, bowl_x1, bowl_y1, bowl_z0 + wall, finishes["sink"])
    parts.box(root, "sink wall 1", bowl_x0, bowl_y0, bowl_z0, bowl_x0 + wall, bowl_y1, worktop_z + 0.004, finishes["sink"])
    parts.box(root, "sink wall 2", bowl_x1 - wall, bowl_y0, bowl_z0, bowl_x1, bowl_y1, worktop_z + 0.004, finishes["sink"])
    parts.box(root, "sink wall 3", bowl_x0 + wall, bowl_y0, bowl_z0, bowl_x1 - wall, bowl_y0 + wall,
              worktop_z + 0.004, finishes["sink"])
    parts.box(root, "sink wall 4", bowl_x0 + wall, bowl_y1 - wall, bowl_z0, bowl_x1 - wall, bowl_y1,
              worktop_z + 0.004, finishes["sink"])
    tap_y = -half_d + 0.055
    spout_r = 0.012
    spout_z = height - spout_r
    parts.cylinder(root, "tap body", 0, tap_y, worktop_z, spout_z, 0.018, finishes["tap"], segments=16)
    parts.cylinder_y(root, "tap spout", 0, tap_y, tap_y + 0.16, spout_z, spout_r, finishes["tap"], segments=16)
    parts.cylinder(root, "tap tip", 0, tap_y + 0.148, spout_z - 0.032, spout_z, 0.011, finishes["tap"], segments=16)
    parts.cylinder_x(root, "tap lever", 0.018, 0.075, tap_y, worktop_z + 0.05, 0.006, finishes["tap"], segments=12)
    count = 2 if width >= 0.75 else 1
    gap = 0.004
    door_w = (width - (count + 1) * gap) / count
    door_z0, door_z1 = plinth + 0.004, worktop_z - top_t - 0.004
    for index in range(count):
        x0 = -half_w + gap + index * (door_w + gap)
        x1 = x0 + door_w
        parts.box(root, f"door {index + 1}", x0, carcass_y1, door_z0, x1, half_d - overhang, door_z1,
                  finishes["carcass"], bevel=parts.safe_bevel(0.003, door_w, door_t, door_z1 - door_z0))
        mid_x = (x0 + x1) / 2
        hw = min(0.075, door_w * 0.28)
        parts.box(root, f"handle {index + 1}", mid_x - hw, half_d - overhang, door_z1 - 0.055,
                  mid_x + hw, half_d - overhang + 0.018, door_z1 - 0.041, finishes["handles"])


def dishwasher(root, size, finishes, plinth_mm):
    """An under-counter dishwasher with recessed plinth, front door, upper control fascia and flush grip."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    plinth = plinth_mm / 1000
    if not (0.06 <= plinth <= 0.20):
        raise ValueError("Keep the dishwasher plinth between 60 and 200 mm")
    door_t, fascia_h = 0.025, 0.11
    parts.box(root, "plinth", -half_w + 0.01, -half_d, 0, half_w - 0.01, half_d - 0.05, plinth, finishes["plinth"])
    parts.box(root, "body", -half_w, -half_d, plinth, half_w, half_d - door_t, height, finishes["body"])
    parts.box(root, "door", -half_w, half_d - door_t, plinth, half_w, half_d, height - fascia_h, finishes["body"],
              bevel=parts.safe_bevel(0.004, width, door_t, height - fascia_h - plinth))
    parts.box(root, "fascia", -half_w, half_d - door_t, height - fascia_h, half_w, half_d, height, finishes["fascia"],
              bevel=parts.safe_bevel(0.003, width, door_t, fascia_h))
    parts.box(root, "grip", -width * 0.18, half_d - 0.008, height - fascia_h + 0.025,
              width * 0.18, half_d - 0.001, height - fascia_h + 0.055, finishes["plinth"])
