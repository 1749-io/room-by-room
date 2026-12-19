"""Table and storage stand-ins."""

from . import parts


def dining_table(root, size, finishes, top_thickness_mm, leg_mm, leg_inset_mm):
    """A rectangular table: a top on four square legs set in from the corners."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    top, leg, inset = top_thickness_mm / 1000, leg_mm / 1000, leg_inset_mm / 1000
    if not (0 < top < height and 2 * (inset + leg) < min(width, depth)):
        raise ValueError("The top and the four legs do not fit inside the requested size")
    parts.box(root, "top", -half_w, -half_d, height - top, half_w, half_d, height, finishes["top"], bevel=0.004)
    for index, (x, y) in enumerate([(-half_w + inset, -half_d + inset), (half_w - inset - leg, -half_d + inset),
                                    (-half_w + inset, half_d - inset - leg), (half_w - inset - leg, half_d - inset - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, height - top, finishes["legs"])


def sideboard(root, size, finishes, leg_height_mm):
    """A long low cabinet on two sledge legs. The front faces +Y and the back stands against a wall."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    lift = leg_height_mm / 1000
    if not 0 < lift < height - 0.2:
        raise ValueError("Leave at least 200 mm of cabinet above the legs")
    parts.box(root, "carcass", -half_w, -half_d, lift, half_w, half_d, height, finishes["carcass"], bevel=0.004)
    for index, x in enumerate([-half_w + 0.06, half_w - 0.10]):
        parts.box(root, f"leg {index + 1}", x, -half_d + 0.06, 0, x + 0.04, half_d - 0.06, lift, finishes["legs"])


def side_table(root, size, finishes, top_thickness_mm):
    """A round occasional table: a disc top on a slim stem and a small floor plate."""
    width, depth, height = size
    if abs(width - depth) > 1e-6:
        raise ValueError("A round table needs the same width and depth")
    radius, top = width / 2, top_thickness_mm / 1000
    parts.cylinder(root, "top", 0, 0, height - top, height, radius, finishes["top"])
    parts.cylinder(root, "stem", 0, 0, 0.012, height - top, 0.025, finishes["stem"])
    parts.cylinder(root, "floor plate", 0, 0, 0, 0.012, radius * 0.6, finishes["stem"])


def round_dining_table(root, size, finishes, top_thickness_mm):
    """A round dining table: a circular top on a tapered central pedestal column and circular base."""
    width, depth, height = size
    if abs(width - depth) > 1e-6:
        raise ValueError("A round dining table needs the same width and depth")
    radius, top = width / 2, top_thickness_mm / 1000
    if not (0.015 <= top <= height - 0.30):
        raise ValueError("Keep the table top between 15 mm and 300 mm above the floor")
    parts.cylinder(root, "top", 0, 0, height - top, height, radius, finishes["top"], segments=32)
    parts.cylinder(root, "apron", 0, 0, height - top - 0.04, height - top, radius * 0.55, finishes["base"], segments=32)
    parts.frustum(root, "pedestal", 0, 0, 0.04, height - top - 0.04, radius * 0.22, radius * 0.16,
                  finishes["base"], segments=32)
    parts.cylinder(root, "base", 0, 0, 0, 0.04, radius * 0.52, finishes["base"], segments=32)


def coffee_table(root, size, finishes, top_thickness_mm, shelf_height_mm):
    """A low rectangular coffee table with a bevelled top, four slim legs and an open lower shelf."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    top, shelf_z = top_thickness_mm / 1000, shelf_height_mm / 1000
    shelf_t = 0.02
    if not (0.015 <= top < height - 0.12 and 0.04 <= shelf_z <= height - top - 0.06):
        raise ValueError("The top and lower shelf do not fit cleanly inside the coffee table height")
    parts.box(root, "top", -half_w, -half_d, height - top, half_w, half_d, height, finishes["top"],
              bevel=parts.safe_bevel(0.004, width, depth, top))
    leg, inset = 0.035, 0.04
    for index, (x, y) in enumerate([(-half_w + inset, -half_d + inset), (half_w - inset - leg, -half_d + inset),
                                    (-half_w + inset, half_d - inset - leg), (half_w - inset - leg, half_d - inset - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, height - top, finishes["frame"])
    parts.box(root, "shelf", -half_w + inset + leg, -half_d + inset + leg, shelf_z - shelf_t,
              half_w - inset - leg, half_d - inset - leg, shelf_z, finishes["top"],
              bevel=parts.safe_bevel(0.003, width - 2 * (inset + leg), depth - 2 * (inset + leg), shelf_t))


def desk(root, size, finishes, top_thickness_mm, pedestal_width_mm):
    """A writing or home-office desk with top, modesty apron, left legs and right three-drawer pedestal."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    top, ped_w = top_thickness_mm / 1000, pedestal_width_mm / 1000
    if not (0.015 <= top <= height - 0.40 and 0.25 <= ped_w <= width - 0.45):
        raise ValueError("The desk top and drawer pedestal do not fit inside the requested size")
    parts.box(root, "top", -half_w, -half_d, height - top, half_w, half_d, height, finishes["top"],
              bevel=parts.safe_bevel(0.004, width, depth, top))
    leg, inset = 0.04, 0.035
    parts.box(root, "leg 1", -half_w + inset, -half_d + inset, 0, -half_w + inset + leg, -half_d + inset + leg,
              height - top, finishes["frame"])
    parts.box(root, "leg 2", -half_w + inset, half_d - inset - leg, 0, -half_w + inset + leg, half_d - inset,
              height - top, finishes["frame"])
    parts.box(root, "side rail", -half_w + inset + 0.006, -half_d + inset + leg, 0.08,
              -half_w + inset + leg - 0.006, half_d - inset - leg, 0.11, finishes["frame"])
    ped_x0, ped_x1 = half_w - inset - ped_w, half_w - inset
    ped_y0, ped_y1 = -half_d + inset, half_d - inset - 0.02
    plinth_h = 0.05
    parts.box(root, "pedestal plinth", ped_x0 + 0.015, ped_y0 + 0.01, 0, ped_x1 - 0.015, ped_y1 - 0.02,
              plinth_h, finishes["frame"])
    parts.box(root, "pedestal", ped_x0, ped_y0, plinth_h, ped_x1, ped_y1, height - top, finishes["frame"])
    gap = 0.006
    drawer_h = (height - top - plinth_h - 4 * gap) / 3
    for index in range(3):
        z0 = plinth_h + gap + index * (drawer_h + gap)
        z1 = z0 + drawer_h
        parts.box(root, f"drawer {index + 1}", ped_x0 + 0.006, ped_y1, z0, ped_x1 - 0.006, ped_y1 + 0.016, z1,
                  finishes["top"], bevel=parts.safe_bevel(0.003, ped_w - 0.012, 0.016, drawer_h))
        mid_x, mid_z = (ped_x0 + ped_x1) / 2, (z0 + z1) / 2
        parts.box(root, f"handle {index + 1}", mid_x - 0.045, ped_y1 + 0.016, mid_z - 0.007,
                  mid_x + 0.045, ped_y1 + 0.028, mid_z + 0.007, finishes["handles"])
    parts.box(root, "apron", -half_w + inset + leg, -half_d + inset + 0.01, height - top - 0.24,
              ped_x0, -half_d + inset + 0.03, height - top, finishes["frame"])


def console_table(root, size, finishes, top_thickness_mm):
    """A narrow hallway console table with slim top, four tall legs and recessed lower shelf."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    top = top_thickness_mm / 1000
    if not (0.015 <= top <= height - 0.30):
        raise ValueError("Keep the console top between 15 mm and 300 mm above the floor")
    parts.box(root, "top", -half_w, -half_d, height - top, half_w, half_d, height, finishes["top"],
              bevel=parts.safe_bevel(0.003, width, depth, top))
    leg, inset = 0.025, 0.02
    for index, (x, y) in enumerate([(-half_w + inset, -half_d + inset), (half_w - inset - leg, -half_d + inset),
                                    (-half_w + inset, half_d - inset - leg), (half_w - inset - leg, half_d - inset - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, height - top, finishes["frame"])
    parts.box(root, "apron front", -half_w + inset + leg, half_d - inset - leg + 0.004, height - top - 0.045,
              half_w - inset - leg, half_d - inset - 0.004, height - top, finishes["frame"])
    parts.box(root, "apron back", -half_w + inset + leg, -half_d + inset + 0.004, height - top - 0.045,
              half_w - inset - leg, -half_d + inset + leg - 0.004, height - top, finishes["frame"])
    parts.box(root, "shelf", -half_w + inset + leg, -half_d + inset + leg, 0.16,
              half_w - inset - leg, half_d - inset - leg, 0.18, finishes["top"],
              bevel=parts.safe_bevel(0.002, width - 2 * (inset + leg), depth - 2 * (inset + leg), 0.02))


def bookcase(root, size, finishes, shelves):
    """A tall open bookcase with side gables, plinth, cornice top, back panel and evenly spaced shelves."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    count = int(shelves)
    if count != shelves or not (1 <= count <= 10):
        raise ValueError("Use between 1 and 10 interior shelves")
    side_t, back_t, plinth_h, top_t, shelf_t = 0.024, 0.012, 0.08, 0.028, 0.022
    carcass = finishes["carcass"]
    parts.box(root, "left gable", -half_w, -half_d, 0, -half_w + side_t, half_d, height - top_t, carcass)
    parts.box(root, "right gable", half_w - side_t, -half_d, 0, half_w, half_d, height - top_t, carcass)
    parts.box(root, "top", -half_w, -half_d, height - top_t, half_w, half_d, height, carcass,
              bevel=parts.safe_bevel(0.003, width, depth, top_t))
    parts.box(root, "plinth", -half_w + side_t, -half_d + back_t, 0, half_w - side_t, half_d - 0.02, plinth_h, carcass)
    parts.box(root, "base shelf", -half_w + side_t, -half_d + back_t, plinth_h, half_w - side_t, half_d - 0.004,
              plinth_h + shelf_t, carcass)
    parts.box(root, "back panel", -half_w + side_t, -half_d, 0, half_w - side_t, -half_d + back_t,
              height - top_t, finishes["back"])
    clear_z0 = plinth_h + shelf_t
    clear_z1 = height - top_t
    step = (clear_z1 - clear_z0) / (count + 1)
    for index in range(count):
        z0 = clear_z0 + step * (index + 1) - shelf_t / 2
        parts.box(root, f"shelf {index + 1}", -half_w + side_t, -half_d + back_t, z0,
                  half_w - side_t, half_d - 0.006, z0 + shelf_t, carcass)


def tv_unit(root, size, finishes, leg_height_mm):
    """A low media cabinet with closed end cupboards, a central open shelf bay and four slim legs."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    lift = leg_height_mm / 1000
    if not (0.06 <= lift <= height - 0.20):
        raise ValueError("Leave at least 200 mm of cabinet body above the legs")
    carcass, legs, handles = finishes["carcass"], finishes["legs"], finishes["handles"]
    panel_t = 0.022
    parts.box(root, "top", -half_w, -half_d, height - panel_t, half_w, half_d, height, carcass,
              bevel=parts.safe_bevel(0.003, width, depth, panel_t))
    parts.box(root, "bottom", -half_w, -half_d, lift, half_w, half_d, lift + panel_t, carcass)
    body_y1 = half_d - 0.032
    parts.box(root, "side 1", -half_w, -half_d, lift + panel_t, -half_w + panel_t, body_y1, height - panel_t, carcass)
    parts.box(root, "side 2", half_w - panel_t, -half_d, lift + panel_t, half_w, body_y1, height - panel_t, carcass)
    parts.box(root, "back panel", -half_w + panel_t, -half_d, lift + panel_t, half_w - panel_t, -half_d + 0.014,
              height - panel_t, carcass)
    bay_w = width * 0.30
    div_l = -half_w + bay_w
    div_r = half_w - bay_w
    parts.box(root, "divider 1", div_l, -half_d + 0.014, lift + panel_t, div_l + panel_t, body_y1, height - panel_t, carcass)
    parts.box(root, "divider 2", div_r - panel_t, -half_d + 0.014, lift + panel_t, div_r, body_y1, height - panel_t, carcass)
    mid_z = (lift + height) / 2
    parts.box(root, "media shelf", div_l + panel_t, -half_d + 0.014, mid_z - 0.01,
              div_r - panel_t, body_y1 - 0.01, mid_z + 0.01, carcass)
    door_z0, door_z1 = lift + panel_t + 0.004, height - panel_t - 0.004
    parts.box(root, "door 1", -half_w + 0.004, body_y1, door_z0, div_l + panel_t - 0.004, half_d - 0.014, door_z1,
              carcass, bevel=parts.safe_bevel(0.003, bay_w, 0.018, door_z1 - door_z0))
    parts.box(root, "door 2", div_r - panel_t + 0.004, body_y1, door_z0, half_w - 0.004, half_d - 0.014, door_z1,
              carcass, bevel=parts.safe_bevel(0.003, bay_w, 0.018, door_z1 - door_z0))
    parts.box(root, "handle 1", div_l - 0.025, half_d - 0.014, mid_z - 0.045, div_l - 0.011, half_d - 0.002,
              mid_z + 0.045, handles)
    parts.box(root, "handle 2", div_r + 0.011, half_d - 0.014, mid_z - 0.045, div_r + 0.025, half_d - 0.002,
              mid_z + 0.045, handles)
    leg = 0.032
    for index, (x, y) in enumerate([(-half_w + 0.06, -half_d + 0.05), (half_w - 0.06 - leg, -half_d + 0.05),
                                    (-half_w + 0.06, half_d - 0.05 - leg), (half_w - 0.06 - leg, half_d - 0.05 - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, lift, legs)


def wardrobe(root, size, finishes, doors):
    """A full-height wardrobe with plinth, cornice top, flush doors and vertical bar handles."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    count = int(doors)
    if count != doors or not (1 <= count <= 4):
        raise ValueError("Use between 1 and 4 wardrobe doors")
    plinth_h, cornice_h, handle_d, door_t = 0.09, 0.045, 0.022, 0.020
    carcass_y1 = half_d - handle_d - door_t
    parts.box(root, "plinth", -half_w + 0.01, -half_d, 0, half_w - 0.01, carcass_y1 - 0.02, plinth_h, finishes["carcass"])
    parts.box(root, "carcass", -half_w, -half_d, plinth_h, half_w, carcass_y1, height - cornice_h, finishes["carcass"])
    parts.box(root, "cornice", -half_w, -half_d, height - cornice_h, half_w, half_d, height, finishes["carcass"],
              bevel=parts.safe_bevel(0.004, width, depth, cornice_h))
    gap = 0.004
    door_w = (width - (count + 1) * gap) / count
    for index in range(count):
        x0 = -half_w + gap + index * (door_w + gap)
        x1 = x0 + door_w
        parts.box(root, f"door {index + 1}", x0, carcass_y1, plinth_h + 0.004, x1, half_d - handle_d,
                  height - cornice_h - 0.004, finishes["doors"],
                  bevel=parts.safe_bevel(0.003, door_w, door_t, height - cornice_h - plinth_h - 0.008))
        hx = x1 - 0.045 if index % 2 == 0 else x0 + 0.031
        parts.box(root, f"handle {index + 1}", hx, half_d - handle_d, 0.94, hx + 0.014, half_d - 0.002, 1.18,
                  finishes["handles"])


def chest_of_drawers(root, size, finishes, drawers):
    """A bedroom chest of drawers with solid top, plinth base, stacked drawer fronts and turned knobs."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    count = int(drawers)
    if count != drawers or not (2 <= count <= 7):
        raise ValueError("Use between 2 and 7 drawers")
    plinth_h, top_t, knob_d, front_t = 0.07, 0.028, 0.020, 0.018
    carcass_y1 = half_d - knob_d - front_t
    parts.box(root, "top", -half_w, -half_d, height - top_t, half_w, half_d, height, finishes["carcass"],
              bevel=parts.safe_bevel(0.004, width, depth, top_t))
    parts.box(root, "carcass", -half_w + 0.012, -half_d, plinth_h, half_w - 0.012, carcass_y1,
              height - top_t, finishes["carcass"])
    parts.box(root, "plinth", -half_w + 0.02, -half_d, 0, half_w - 0.02, carcass_y1 - 0.02, plinth_h, finishes["carcass"])
    gap = 0.006
    drawer_h = (height - top_t - plinth_h - (count + 1) * gap) / count
    knob_index = 1
    for index in range(count):
        z0 = plinth_h + gap + index * (drawer_h + gap)
        z1 = z0 + drawer_h
        parts.box(root, f"drawer {index + 1}", -half_w + 0.018, carcass_y1, z0, half_w - 0.018, half_d - knob_d, z1,
                  finishes["drawers"], bevel=parts.safe_bevel(0.003, width - 0.036, front_t, drawer_h))
        mid_z = (z0 + z1) / 2
        positions = (-width * 0.24, width * 0.24) if width >= 0.70 else (0.0,)
        for kx in positions:
            parts.cylinder_y(root, f"knob {knob_index}", kx, half_d - knob_d, half_d - 0.002, mid_z, 0.012,
                             finishes["handles"], segments=16)
            knob_index += 1


def bedside_table(root, size, finishes, leg_height_mm):
    """A compact bedside cabinet with a solid top, two drawers, four legs and centred pulls."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    lift = leg_height_mm / 1000
    if not (0.06 <= lift <= height - 0.22):
        raise ValueError("Leave at least 220 mm of bedside cabinet above the legs")
    top_t, knob_d, front_t = 0.022, 0.016, 0.016
    carcass_y1 = half_d - knob_d - front_t
    parts.box(root, "top", -half_w, -half_d, height - top_t, half_w, half_d, height, finishes["carcass"],
              bevel=parts.safe_bevel(0.003, width, depth, top_t))
    parts.box(root, "carcass", -half_w + 0.006, -half_d, lift, half_w - 0.006, carcass_y1,
              height - top_t, finishes["carcass"])
    gap = 0.006
    drawer_h = (height - top_t - lift - 3 * gap) / 2
    for index in range(2):
        z0 = lift + gap + index * (drawer_h + gap)
        z1 = z0 + drawer_h
        parts.box(root, f"drawer {index + 1}", -half_w + 0.012, carcass_y1, z0, half_w - 0.012, half_d - knob_d, z1,
                  finishes["carcass"], bevel=parts.safe_bevel(0.003, width - 0.024, front_t, drawer_h))
        parts.cylinder_y(root, f"knob {index + 1}", 0, half_d - knob_d, half_d - 0.002, (z0 + z1) / 2, 0.010,
                         finishes["handles"], segments=16)
    leg = 0.030
    inset = 0.025
    for index, (x, y) in enumerate([(-half_w + inset, -half_d + inset), (half_w - inset - leg, -half_d + inset),
                                    (-half_w + inset, carcass_y1 - inset - leg), (half_w - inset - leg, carcass_y1 - inset - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, lift, finishes["legs"])
