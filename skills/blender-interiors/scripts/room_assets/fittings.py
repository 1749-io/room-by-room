"""Architectural fitting, lighting, door, window-dressing and decor stand-ins.

Wall-mounted and hanging fittings sit above the floor while keeping their root on the floor directly below,
so every asset is placed from a plan position. Each of those returns the extent it occupies in the root's axes.
"""

import bpy

from . import parts


def pendant(root, size, finishes, underside_mm, ceiling_mm, light_watts):
    """A drum pendant on a flex: shade, glowing diffuser and an optional point light just below."""
    width, depth, height = size
    if abs(width - depth) > 1e-6:
        raise ValueError("A round pendant needs the same width and depth")
    radius, underside, ceiling = width / 2, underside_mm / 1000, ceiling_mm / 1000
    if not 0 < underside < underside + height < ceiling:
        raise ValueError("The shade needs to hang between the floor and the ceiling")
    parts.cylinder(root, "shade", 0, 0, underside + 0.005, underside + height, radius, finishes["shade"])
    parts.cylinder(root, "diffuser", 0, 0, underside, underside + 0.02, radius * 0.875, finishes["diffuser"])
    parts.cylinder(root, "flex", 0, 0, underside + height, ceiling, 0.006, finishes["flex"], segments=8)
    if light_watts:
        lamp = bpy.data.lights.new(f"{root.name} | light", "POINT")
        lamp.energy = light_watts
        lamp.color = (1.0, 0.86, 0.68)
        holder = bpy.data.objects.new(f"{root.name} | light", lamp)
        root.users_collection[0].objects.link(holder)
        holder.parent = root
        holder.location = (0, 0, underside - 0.04)
    return [-radius, -radius, underside, radius, radius, ceiling]


def roller_blind(root, size, finishes, head_mm, drop_mm):
    """A roller blind: a cassette at the head of the opening and the fabric lowered by the stated drop."""
    width, depth, height = size
    head, drop = head_mm / 1000, drop_mm / 1000
    if not 0 <= drop <= head - height:
        raise ValueError("The fabric cannot drop below the floor")
    half_w, half_d = width / 2, depth / 2
    parts.box(root, "cassette", -half_w, -half_d, head - height, half_w, half_d, head, finishes["cassette"], bevel=0.006)
    if drop:
        parts.box(root, "fabric", -half_w + 0.015, -0.001, head - height - drop, half_w - 0.015, 0.001, head - height, finishes["fabric"])
    return [-half_w, -half_d, head - height - drop, half_w, half_d, head]


def glazed_leaf(root, size, finishes, stile_mm, bottom_rail_mm):
    """One glazed door leaf, hinged or sliding: two stiles, a top and bottom rail and a single clear pane."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    stile, rail = stile_mm / 1000, bottom_rail_mm / 1000
    if not (2 * stile < width - 0.1 and stile + rail < height - 0.1 and depth > 0.012):
        raise ValueError("The stiles and rails leave no room for a pane")
    frame = finishes["frame"]
    parts.box(root, "stile 1", -half_w, -half_d, 0, -half_w + stile, half_d, height, frame)
    parts.box(root, "stile 2", half_w - stile, -half_d, 0, half_w, half_d, height, frame)
    parts.box(root, "top rail", -half_w + stile, -half_d, height - stile, half_w - stile, half_d, height, frame)
    parts.box(root, "bottom rail", -half_w + stile, -half_d, 0, half_w - stile, half_d, rail, frame)
    parts.box(root, "pane", -half_w + stile, -0.006, rail, half_w - stile, 0.006, height - stile, finishes["pane"])


def panel_door_leaf(root, size, finishes, stile_mm, bottom_rail_mm):
    """A solid four-panel interior door leaf with stiles, rails, recessed panels and flush latch roses."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    stile, bottom_rail = stile_mm / 1000, bottom_rail_mm / 1000
    lock_h = 0.14
    if not (2 * stile < width - 0.12 and stile + bottom_rail + lock_h < height - 0.20 and depth >= 0.025):
        raise ValueError("The door stiles and rails leave too little room for the recessed panels")
    door = finishes["door"]
    lock_z0 = height * 0.44
    lock_z1 = lock_z0 + lock_h
    mullion_w = min(0.06, (width - 2 * stile) * 0.22)
    parts.box(root, "stile 1", -half_w, -half_d, 0, -half_w + stile, half_d, height, door)
    parts.box(root, "stile 2", half_w - stile, -half_d, 0, half_w, half_d, height, door)
    parts.box(root, "top rail", -half_w + stile, -half_d, height - stile, half_w - stile, half_d, height, door)
    parts.box(root, "lock rail", -half_w + stile, -half_d, lock_z0, half_w - stile, half_d, lock_z1, door)
    parts.box(root, "bottom rail", -half_w + stile, -half_d, 0, half_w - stile, half_d, bottom_rail, door)
    parts.box(root, "mullion lower", -mullion_w / 2, -half_d, bottom_rail, mullion_w / 2, half_d, lock_z0, door)
    parts.box(root, "mullion upper", -mullion_w / 2, -half_d, lock_z1, mullion_w / 2, half_d, height - stile, door)
    recess = min(0.010, depth * 0.24)
    bays = [
        (-half_w + stile, -mullion_w / 2, bottom_rail, lock_z0),
        (mullion_w / 2, half_w - stile, bottom_rail, lock_z0),
        (-half_w + stile, -mullion_w / 2, lock_z1, height - stile),
        (mullion_w / 2, half_w - stile, lock_z1, height - stile),
    ]
    for index, (x0, x1, z0, z1) in enumerate(bays):
        parts.box(root, f"panel {index + 1}", x0, -half_d + recess, z0, x1, half_d - recess, z1, door,
                  bevel=parts.safe_bevel(0.003, x1 - x0, depth - 2 * recess, z1 - z0))
    rose_x = half_w - stile / 2
    rose_z = (lock_z0 + lock_z1) / 2
    rose_r = min(0.024, stile * 0.35)
    parts.cylinder_y(root, "escutcheon back", rose_x, -half_d, -half_d + 0.004, rose_z, rose_r,
                     finishes["hardware"], segments=16)
    parts.cylinder_y(root, "escutcheon front", rose_x, half_d - 0.004, half_d, rose_z, rose_r,
                     finishes["hardware"], segments=16)


def radiator(root, size, finishes, base_mm):
    """A wall-mounted double-panel convector radiator with fluted front, top grille and end valves."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    base = base_mm / 1000
    if not (0.05 <= base <= 1.20):
        raise ValueError("Mount the radiator between 50 and 1200 mm above the floor")
    body, valves = finishes["body"], finishes["valves"]
    valve_w = 0.045
    body_x0, body_x1 = -half_w + valve_w, half_w - valve_w
    body_w = body_x1 - body_x0
    bracket_d = min(0.025, depth * 0.28)
    panel_t = min(0.022, (depth - bracket_d) * 0.30)
    parts.box(root, "bracket 1", body_x0 + 0.05, -half_d, base + 0.06,
              body_x0 + 0.08, -half_d + bracket_d, base + height - 0.06, body)
    parts.box(root, "bracket 2", body_x1 - 0.08, -half_d, base + 0.06,
              body_x1 - 0.05, -half_d + bracket_d, base + height - 0.06, body)
    parts.box(root, "back panel", body_x0, -half_d + bracket_d, base, body_x1, -half_d + bracket_d + panel_t,
              base + height, body)
    parts.box(root, "core", body_x0 + 0.01, -half_d + bracket_d + panel_t, base + 0.015,
              body_x1 - 0.01, half_d - panel_t - 0.005, base + height - 0.015, body)
    parts.box(root, "front panel", body_x0, half_d - panel_t - 0.005, base, body_x1, half_d - 0.005,
              base + height, body)
    parts.box(root, "top grille", body_x0, -half_d + bracket_d, base + height - 0.014, body_x1, half_d,
              base + height, body)
    flutes = max(4, min(20, int(body_w / 0.055)))
    step = body_w / flutes
    flute_w = step * 0.55
    for index in range(flutes):
        fx0 = body_x0 + index * step + (step - flute_w) / 2
        parts.box(root, f"flute {index + 1}", fx0, half_d - 0.005, base + 0.012,
                  fx0 + flute_w, half_d, base + height - 0.014, body)
    valve_z = base + 0.05
    parts.cylinder_x(root, "valve left", -half_w, body_x0, 0, valve_z, 0.014, valves, segments=16)
    parts.cylinder(root, "valve head left", -half_w + 0.018, 0, valve_z, valve_z + 0.065, 0.015, valves, segments=16)
    parts.cylinder_x(root, "valve right", body_x1, half_w, 0, valve_z, 0.014, valves, segments=16)
    parts.cylinder(root, "valve head right", half_w - 0.018, 0, valve_z, valve_z + 0.055, 0.015, valves, segments=16)
    return [-half_w, -half_d, base, half_w, half_d, base + height]


def fireplace_surround(root, size, finishes, hearth_mm, opening_width_mm, opening_height_mm):
    """A fireplace surround with raised hearth, jambs, frieze, projecting mantel shelf and recessed firebox."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    hearth_h = hearth_mm / 1000
    open_w, open_h = opening_width_mm / 1000, opening_height_mm / 1000
    if not (0.03 <= hearth_h <= 0.12 and 0.30 <= open_w <= width - 0.24
            and 0.35 <= open_h <= height - hearth_h - 0.12):
        raise ValueError("The hearth and firebox opening do not fit inside the requested fireplace surround")
    surround, hearth, firebox = finishes["surround"], finishes["hearth"], finishes["firebox"]
    mantel_h = 0.055
    jamb_d = depth * 0.62
    mantel_d = depth * 0.78
    parts.box(root, "hearth", -half_w, -half_d, 0, half_w, half_d, hearth_h, hearth,
              bevel=parts.safe_bevel(0.005, width, depth, hearth_h))
    parts.box(root, "mantel", -half_w, -half_d, height - mantel_h, half_w, -half_d + mantel_d, height, surround,
              bevel=parts.safe_bevel(0.006, width, mantel_d, mantel_h))
    parts.box(root, "frieze", -half_w + 0.04, -half_d, hearth_h + open_h, half_w - 0.04, -half_d + jamb_d,
              height - mantel_h, surround,
              bevel=parts.safe_bevel(0.004, width - 0.08, jamb_d, height - mantel_h - hearth_h - open_h))
    parts.box(root, "jamb left", -half_w + 0.04, -half_d, hearth_h, -open_w / 2, -half_d + jamb_d,
              hearth_h + open_h, surround,
              bevel=parts.safe_bevel(0.004, half_w - 0.04 - open_w / 2, jamb_d, open_h))
    parts.box(root, "jamb right", open_w / 2, -half_d, hearth_h, half_w - 0.04, -half_d + jamb_d,
              hearth_h + open_h, surround,
              bevel=parts.safe_bevel(0.004, half_w - 0.04 - open_w / 2, jamb_d, open_h))
    parts.box(root, "firebox back", -open_w / 2, -half_d, hearth_h, open_w / 2, -half_d + 0.03,
              hearth_h + open_h, firebox)
    parts.box(root, "firebox left", -open_w / 2, -half_d + 0.03, hearth_h, -open_w / 2 + 0.025,
              -half_d + jamb_d - 0.02, hearth_h + open_h, firebox)
    parts.box(root, "firebox right", open_w / 2 - 0.025, -half_d + 0.03, hearth_h, open_w / 2,
              -half_d + jamb_d - 0.02, hearth_h + open_h, firebox)


def curtain_pair(root, size, finishes, bottom_mm, open_ratio):
    """A pair of pleated curtains hanging from a wall-bracketed pole with end finials."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    bottom = bottom_mm / 1000
    if not (0.0 <= bottom <= 1.80 and 0.0 <= open_ratio <= 0.80):
        raise ValueError("Keep the curtain hem between 0 and 1800 mm and open_ratio between 0 and 0.8")
    fabric, pole = finishes["fabric"], finishes["pole"]
    finial_r = min(0.025, depth * 0.25)
    finial_w = 0.045
    pole_r = min(0.015, finial_r * 0.70)
    z_pole = bottom + height - finial_r
    parts.cylinder_x(root, "pole", -half_w + finial_w, half_w - finial_w, 0, z_pole, pole_r, pole, segments=16)
    parts.ellipsoid(root, "finial left", (-half_w + finial_w / 2, 0, z_pole),
                    (finial_w / 2, finial_r, finial_r), pole)
    parts.ellipsoid(root, "finial right", (half_w - finial_w / 2, 0, z_pole),
                    (finial_w / 2, finial_r, finial_r), pole)
    bracket_x = half_w - finial_w - min(0.08, width * 0.08)
    parts.cylinder_y(root, "bracket 1", -bracket_x, -half_d, 0, z_pole, 0.010, pole, segments=16)
    parts.cylinder_y(root, "bracket 2", bracket_x, -half_d, 0, z_pole, 0.010, pole, segments=16)
    inner_w = width - 2 * finial_w
    panel_w = max(0.10, inner_w * (1.0 - open_ratio) / 2)
    pleats = 5
    pleat_w = panel_w / pleats
    pleat_d = min(0.055, depth * 0.42)
    drop_z1 = z_pole - pole_r
    for side, start_x in (("left", -half_w + finial_w), ("right", half_w - finial_w - panel_w)):
        for index in range(pleats):
            x0 = start_x + index * pleat_w
            x1 = x0 + pleat_w
            if index % 2 == 0:
                y0, y1 = half_d - pleat_d, half_d
            else:
                y0, y1 = half_d - pleat_d * 1.4, half_d - pleat_d * 0.4
            parts.box(root, f"{side} pleat {index + 1}", x0, y0, bottom, x1, y1, drop_z1, fabric,
                      bevel=parts.safe_bevel(0.010, pleat_w, y1 - y0, drop_z1 - bottom))
    return [-half_w, -half_d, bottom, half_w, half_d, bottom + height]


def rug(root, size, finishes, border_mm):
    """A flat-weave or piled rectangular floor rug with a contrasting perimeter border."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    border = border_mm / 1000
    if not (0.0 <= border <= min(width, depth) * 0.25):
        raise ValueError("Keep the rug border between 0 and 25% of the shortest side")
    pile, edge = finishes["pile"], finishes["border"]
    split = height * 0.45
    parts.box(root, "backing", -half_w, -half_d, 0, half_w, half_d, split, edge)
    if border > 0:
        parts.box(root, "border 1", -half_w, -half_d, split, half_w, -half_d + border, height, edge,
                  bevel=parts.safe_bevel(0.002, width, border, height - split))
        parts.box(root, "border 2", -half_w, half_d - border, split, half_w, half_d, height, edge,
                  bevel=parts.safe_bevel(0.002, width, border, height - split))
        parts.box(root, "border 3", -half_w, -half_d + border, split, -half_w + border, half_d - border, height, edge,
                  bevel=parts.safe_bevel(0.002, border, depth - 2 * border, height - split))
        parts.box(root, "border 4", half_w - border, -half_d + border, split, half_w, half_d - border, height, edge,
                  bevel=parts.safe_bevel(0.002, border, depth - 2 * border, height - split))
        parts.box(root, "field", -half_w + border, -half_d + border, split, half_w - border, half_d - border,
                  height, pile, bevel=parts.safe_bevel(0.002, width - 2 * border, depth - 2 * border, height - split))
    else:
        parts.box(root, "field", -half_w, -half_d, split, half_w, half_d, height, pile,
                  bevel=parts.safe_bevel(0.002, width, depth, height - split))


def wall_mirror(root, size, finishes, base_mm, frame_mm):
    """A framed rectangular wall mirror mounted at a stated height above the floor."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    base, fw = base_mm / 1000, frame_mm / 1000
    if not (0.20 <= base <= 2.20 and 0.01 <= fw <= min(width, height) * 0.22):
        raise ValueError("Keep the mirror base between 200 and 2200 mm and the frame at most 22% of the shortest side")
    frame = finishes["frame"]
    z0, z1 = base, base + height
    parts.box(root, "frame left", -half_w, -half_d, z0, -half_w + fw, half_d, z1, frame)
    parts.box(root, "frame right", half_w - fw, -half_d, z0, half_w, half_d, z1, frame)
    parts.box(root, "frame top", -half_w + fw, -half_d, z1 - fw, half_w - fw, half_d, z1, frame)
    parts.box(root, "frame bottom", -half_w + fw, -half_d, z0, half_w - fw, half_d, z0 + fw, frame)
    parts.box(root, "backing", -half_w + fw, -half_d, z0 + fw, half_w - fw, 0.0, z1 - fw, frame)
    parts.box(root, "mirror", -half_w + fw, 0.0, z0 + fw, half_w - fw, half_d - 0.004, z1 - fw, finishes["glass"])
    return [-half_w, -half_d, z0, half_w, half_d, z1]


def framed_artwork(root, size, finishes, centre_height_mm, frame_mm):
    """A framed wall print or painting centred at eye height, with outer frame, mount and artwork panel."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    centre_z, fw = centre_height_mm / 1000, frame_mm / 1000
    z0, z1 = centre_z - height / 2, centre_z + height / 2
    if not (z0 >= 0.10 and 0.01 <= fw <= min(width, height) * 0.20):
        raise ValueError("Keep the bottom of the frame at least 100 mm off the floor and the frame within 20% of the size")
    frame = finishes["frame"]
    parts.box(root, "frame left", -half_w, -half_d, z0, -half_w + fw, half_d, z1, frame)
    parts.box(root, "frame right", half_w - fw, -half_d, z0, half_w, half_d, z1, frame)
    parts.box(root, "frame top", -half_w + fw, -half_d, z1 - fw, half_w - fw, half_d, z1, frame)
    parts.box(root, "frame bottom", -half_w + fw, -half_d, z0, half_w - fw, half_d, z0 + fw, frame)
    parts.box(root, "mount", -half_w + fw, -half_d, z0 + fw, half_w - fw, half_d - 0.008, z1 - fw, finishes["mount"])
    mat_w = min(0.06, (min(width, height) - 2 * fw) * 0.22)
    parts.box(root, "artwork", -half_w + fw + mat_w, half_d - 0.008, z0 + fw + mat_w,
              half_w - fw - mat_w, half_d - 0.004, z1 - fw - mat_w, finishes["artwork"])
    return [-half_w, -half_d, z0, half_w, half_d, z1]


def floor_lamp(root, size, finishes, shade_height_mm, light_watts):
    """A standing floor lamp with weighted circular base, slim stem, tapered shade and optional point light."""
    width, depth, height = size
    if abs(width - depth) > 1e-6:
        raise ValueError("A round floor lamp needs the same width and depth")
    radius, shade_h = width / 2, shade_height_mm / 1000
    if not (0.15 <= shade_h <= height * 0.45):
        raise ValueError("Keep the shade height between 150 mm and 45% of the lamp height")
    parts.cylinder(root, "base", 0, 0, 0, 0.028, radius * 0.68, finishes["base"], segments=32)
    parts.cylinder(root, "stem", 0, 0, 0.028, height - shade_h * 0.25, 0.012, finishes["base"], segments=16)
    parts.frustum(root, "shade", 0, 0, height - shade_h, height, radius, radius * 0.85,
                  finishes["shade"], segments=32)
    parts.cylinder(root, "diffuser", 0, 0, height - shade_h * 0.55, height - shade_h * 0.35,
                   min(0.045, radius * 0.30), finishes["diffuser"], segments=16)
    if light_watts:
        lamp = bpy.data.lights.new(f"{root.name} | light", "POINT")
        lamp.energy = light_watts
        lamp.color = (1.0, 0.86, 0.68)
        holder = bpy.data.objects.new(f"{root.name} | light", lamp)
        root.users_collection[0].objects.link(holder)
        holder.parent = root
        holder.location = (0, 0, height - shade_h * 0.45)
