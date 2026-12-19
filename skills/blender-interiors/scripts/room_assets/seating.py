"""Seating stand-ins. Each has a separate seat and back mesh for the layout read-back helper."""

import math

from . import parts


def dining_chair(root, size, finishes, seat_height_mm):
    """A plain timber side chair with a padded seat and a solid back."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    pad_top = seat_height_mm / 1000
    seat_top = pad_top - 0.025
    seat_under = seat_top - 0.04
    if not (0.2 < seat_under and pad_top + 0.15 < height):
        raise ValueError("The seat height needs to sit between 265 mm and 150 mm below the top of the back")
    frame, pad = finishes["frame"], finishes["pad"]
    parts.box(root, "seat", -half_w, -half_d, seat_under, half_w, half_d, seat_top, frame, bevel=0.004)
    parts.box(root, "seat pad", -half_w + 0.025, -half_d + 0.025, seat_top, half_w - 0.025, half_d - 0.025, pad_top, pad, bevel=0.008)
    parts.box(root, "back", -half_w, -half_d, seat_top, half_w, -half_d + 0.035, height, frame, bevel=0.004)
    leg = 0.04
    for index, (x, y) in enumerate([(-half_w + 0.015, -half_d + 0.015), (half_w - 0.015 - leg, -half_d + 0.015),
                                    (-half_w + 0.015, half_d - 0.015 - leg), (half_w - 0.015 - leg, half_d - 0.015 - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, seat_under, frame)


def block_armchair(root, size, finishes, seat_height_mm, arm_height_mm):
    """An upholstered armchair as plain blocks: base, back, two arms, a loose cushion and four feet."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    seat, arm = seat_height_mm / 1000, arm_height_mm / 1000
    base_top = seat - 0.07
    if not (0.22 <= base_top and seat < arm < height):
        raise ValueError("Use a seat at least 290 mm high, below the arms, and arms below the top of the back")
    cover, cushion, feet = finishes["upholstery"], finishes["cushion"], finishes["feet"]
    arm_w, back_d = width / 6, 0.17
    parts.box(root, "base", -half_w, -half_d, 0.12, half_w, half_d, base_top, cover, bevel=0.015)
    parts.box(root, "back", -half_w, -half_d, base_top, half_w, -half_d + back_d, height, cover, bevel=0.03)
    parts.box(root, "arm, left", -half_w, -half_d + back_d, base_top, -half_w + arm_w, half_d, arm, cover, bevel=0.03)
    parts.box(root, "arm, right", half_w - arm_w, -half_d + back_d, base_top, half_w, half_d, arm, cover, bevel=0.03)
    parts.box(root, "seat", -half_w + arm_w, -half_d + back_d, base_top, half_w - arm_w, half_d - 0.02, seat, cushion, bevel=0.025)
    foot = 0.04
    for index, (x, y) in enumerate([(-half_w + 0.035, -half_d + 0.03), (half_w - 0.035 - foot, -half_d + 0.03),
                                    (-half_w + 0.035, half_d - 0.03 - foot), (half_w - 0.035 - foot, half_d - 0.03 - foot)]):
        parts.box(root, f"foot {index + 1}", x, y, 0, x + foot, y + foot, 0.12, feet)


def rattan_armchair(root, size, finishes, seat_height_mm, arm_height_mm):
    """A rattan tub chair: a hoop that rises from the arms over the back, a cane-woven shell and two loose cushions.

    The shell is a U in plan, straight down each side and round the back, and leans outwards by 7% between the
    seat rail and the hoop. The frame is 34 mm rod, so the overall size follows from the centre lines below.
    """
    width, depth, height = size
    rod, cane, stations = 0.017, 0.0055, 72
    flare, lean, overhang = 0.07, 0.035, 0.057           # hoop wider than the seat, back leaning out, cushion past the front legs
    half = (width / 2 - rod) / (1 + flare)               # half width of the seat rail
    side = (depth - lean - rod - overhang) / (1 + (1 + flare) * 5 / 6)   # straight side, from the back curve's centre to the front
    back_radius = side * 5 / 6
    shift = (back_radius * (1 + flare) + lean + rod - side - overhang) / 2   # centres the footprint on the root
    rail = seat_height_mm / 1000 - 0.135                 # seat rail under a 123 mm cushion
    arm = arm_height_mm / 1000 - rod                     # centre of the hoop at the front of the arms
    crown = height - rod                                 # centre of the hoop at the top of the back
    if not (0.2 <= rail and rail + 0.2 <= arm <= crown - 0.1):
        raise ValueError("Use a seat at least 335 mm high, arms at least 217 mm above the seat rail and a back at least 117 mm above the arms")

    def shell(s, lift):
        """Plan point on the shell from the front left (0), round the back, to the front right (1). lift 0 is the seat rail, 1 the hoop."""
        arc = math.pi * (half + back_radius) / 2
        along = s * (2 * side + arc)
        if along < side:
            x, y = -half, side - along
        elif along < side + arc:
            angle = math.pi * (along - side) / arc
            x, y = -half * math.cos(angle), -back_radius * math.sin(angle)
        else:
            x, y = half, along - side - arc
        grow = 1 + flare * lift
        return x * grow, y * grow - lean * lift * (1.0 if y < 0 else 0.4) + shift

    def hoop_height(s):
        return arm + (crown - arm) * (0.5 - 0.5 * math.cos(2 * math.pi * s)) ** 1.6

    steps = [i / stations for i in range(stations + 1)]
    hoop = [(*shell(s, 1), hoop_height(s)) for s in steps]
    seat_rail = [(*shell(s, 0), rail) for s in steps]
    stretcher = [(x * 0.96, (y - shift) * 0.96 + shift, 0.12) for x, y, _ in seat_rail]
    frame = [(hoop, False), (seat_rail, True)]
    for end in (0, -1):                                  # front legs run on from the arms to the floor
        frame.append((parts.rod_to_floor(hoop[end], (seat_rail[end][0], seat_rail[end][1], 0.0), rod), False))
    for s in (0.36, 0.64):                               # rear legs, raked a little
        x, y = shell(s, 0)
        frame.append((parts.rod_to_floor((x, y, rail), (x * 1.05, (y - shift) * 1.08 - 0.014 + shift, 0.0), rod), False))
    weave = [([(*shell(i / stations, 0), rail), (*shell(i / stations, 0.5), (rail + hoop_height(i / stations)) / 2),
               (*shell(i / stations, 1), hoop_height(i / stations))], False) for i in range(2, stations, 2)]
    weave += [([(*shell(s, band), rail + band * (hoop_height(s) - rail)) for s in steps], False) for band in (0.25, 0.5, 0.75)]
    parts.tubes(root, "frame", frame, rod, finishes["frame"], resolution=6)
    parts.tubes(root, "stretcher", [(stretcher, True)], 0.011, finishes["frame"])
    parts.tubes(root, "cane", weave, cane, finishes["weave"], resolution=2)

    inside = [shell(s, 0) for s in steps][4:-4]
    outline = [(x * 0.90, (y - shift) * 0.90 + 0.01 + shift) for x, y in inside]
    outline += [(half * 0.90, side + overhang + shift), (-half * 0.90, side + overhang + shift)]
    parts.slab(root, "seat", outline, rail + 0.012, rail + 0.135, finishes["cushions"], bevel=0.03)
    cushion_w, cushion_t = half * 0.25 / 0.33, 0.11
    back = parts.slab(root, "back", [(-cushion_w, -cushion_t / 2), (cushion_w, -cushion_t / 2), (cushion_w, cushion_t / 2), (-cushion_w, cushion_t / 2)],
                      0, crown - 0.03 - (rail + 0.13), finishes["cushions"], bevel=0.03)
    back.rotation_euler = (math.radians(8), 0, 0)        # resting against the leaning shell
    back.location = (0, -back_radius + 0.135 + shift, rail + 0.13)


def sofa_three_seat(root, size, finishes, seat_height_mm, arm_height_mm):
    """A three-seat upholstered sofa with low plinth, wide arms, three seat cushions and three back cushions."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    seat, arm = seat_height_mm / 1000, arm_height_mm / 1000
    foot_h = 0.12
    base_top = seat - 0.14
    if not (0.18 <= base_top and seat < arm < height - 0.05):
        raise ValueError("Use a seat at least 320 mm high, below the arms, and arms at least 50 mm below the back")
    cover, cushion, feet = finishes["upholstery"], finishes["cushions"], finishes["feet"]
    arm_w = min(0.22, width * 0.10)
    back_d = min(0.22, depth * 0.22)
    parts.box(root, "base", -half_w, -half_d, foot_h, half_w, half_d, base_top, cover,
              bevel=parts.safe_bevel(0.015, width, depth, base_top - foot_h))
    parts.box(root, "back", -half_w, -half_d, base_top, half_w, -half_d + back_d, height, cover,
              bevel=parts.safe_bevel(0.025, width, back_d, height - base_top))
    parts.box(root, "arm, left", -half_w, -half_d + back_d, base_top, -half_w + arm_w, half_d, arm, cover,
              bevel=parts.safe_bevel(0.025, arm_w, depth - back_d, arm - base_top))
    parts.box(root, "arm, right", half_w - arm_w, -half_d + back_d, base_top, half_w, half_d, arm, cover,
              bevel=parts.safe_bevel(0.025, arm_w, depth - back_d, arm - base_top))
    inner_w = width - 2 * arm_w
    deck_top = base_top + 0.03
    parts.box(root, "seat", -half_w + arm_w, -half_d + back_d, base_top, half_w - arm_w, half_d - 0.015, deck_top, cover,
              bevel=parts.safe_bevel(0.006, inner_w, depth - back_d - 0.015, 0.03))
    gap = 0.008
    cush_w = (inner_w - 2 * gap) / 3
    back_cush_d = min(0.14, (depth - back_d) * 0.24)
    for index in range(3):
        x0 = -half_w + arm_w + index * (cush_w + gap)
        x1 = x0 + cush_w
        parts.box(root, f"seat cushion {index + 1}", x0, -half_d + back_d, deck_top, x1, half_d - 0.015, seat, cushion,
                  bevel=parts.safe_bevel(0.025, cush_w, depth - back_d - 0.015, seat - deck_top))
        parts.box(root, f"back cushion {index + 1}", x0 + 0.004, -half_d + back_d, seat, x1 - 0.004,
                  -half_d + back_d + back_cush_d, height - 0.025, cushion,
                  bevel=parts.safe_bevel(0.025, cush_w - 0.008, back_cush_d, height - 0.025 - seat))
    foot = 0.045
    for index, (x, y) in enumerate([(-half_w + 0.06, -half_d + 0.05), (half_w - 0.06 - foot, -half_d + 0.05),
                                    (-half_w + 0.06, half_d - 0.05 - foot), (half_w - 0.06 - foot, half_d - 0.05 - foot)]):
        parts.box(root, f"foot {index + 1}", x, y, 0, x + foot, y + foot, foot_h, feet)


def sofa_two_seat(root, size, finishes, seat_height_mm, arm_height_mm):
    """A two-seat upholstered sofa with low plinth, arms, two seat cushions and two back cushions."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    seat, arm = seat_height_mm / 1000, arm_height_mm / 1000
    foot_h = 0.12
    base_top = seat - 0.14
    if not (0.18 <= base_top and seat < arm < height - 0.05):
        raise ValueError("Use a seat at least 320 mm high, below the arms, and arms at least 50 mm below the back")
    cover, cushion, feet = finishes["upholstery"], finishes["cushions"], finishes["feet"]
    arm_w = min(0.20, width * 0.12)
    back_d = min(0.22, depth * 0.22)
    parts.box(root, "base", -half_w, -half_d, foot_h, half_w, half_d, base_top, cover,
              bevel=parts.safe_bevel(0.015, width, depth, base_top - foot_h))
    parts.box(root, "back", -half_w, -half_d, base_top, half_w, -half_d + back_d, height, cover,
              bevel=parts.safe_bevel(0.025, width, back_d, height - base_top))
    parts.box(root, "arm, left", -half_w, -half_d + back_d, base_top, -half_w + arm_w, half_d, arm, cover,
              bevel=parts.safe_bevel(0.025, arm_w, depth - back_d, arm - base_top))
    parts.box(root, "arm, right", half_w - arm_w, -half_d + back_d, base_top, half_w, half_d, arm, cover,
              bevel=parts.safe_bevel(0.025, arm_w, depth - back_d, arm - base_top))
    inner_w = width - 2 * arm_w
    deck_top = base_top + 0.03
    parts.box(root, "seat", -half_w + arm_w, -half_d + back_d, base_top, half_w - arm_w, half_d - 0.015, deck_top, cover,
              bevel=parts.safe_bevel(0.006, inner_w, depth - back_d - 0.015, 0.03))
    gap = 0.008
    cush_w = (inner_w - gap) / 2
    back_cush_d = min(0.14, (depth - back_d) * 0.24)
    for index in range(2):
        x0 = -half_w + arm_w + index * (cush_w + gap)
        x1 = x0 + cush_w
        parts.box(root, f"seat cushion {index + 1}", x0, -half_d + back_d, deck_top, x1, half_d - 0.015, seat, cushion,
                  bevel=parts.safe_bevel(0.025, cush_w, depth - back_d - 0.015, seat - deck_top))
        parts.box(root, f"back cushion {index + 1}", x0 + 0.004, -half_d + back_d, seat, x1 - 0.004,
                  -half_d + back_d + back_cush_d, height - 0.025, cushion,
                  bevel=parts.safe_bevel(0.025, cush_w - 0.008, back_cush_d, height - 0.025 - seat))
    foot = 0.045
    for index, (x, y) in enumerate([(-half_w + 0.05, -half_d + 0.05), (half_w - 0.05 - foot, -half_d + 0.05),
                                    (-half_w + 0.05, half_d - 0.05 - foot), (half_w - 0.05 - foot, half_d - 0.05 - foot)]):
        parts.box(root, f"foot {index + 1}", x, y, 0, x + foot, y + foot, foot_h, feet)


def corner_sofa(root, size, finishes, seat_height_mm, arm_height_mm, chaise_width_mm):
    """An L-shaped corner sofa with a main run along the back and a chaise return projecting forward."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    seat, arm, chaise_w = seat_height_mm / 1000, arm_height_mm / 1000, chaise_width_mm / 1000
    foot_h = 0.10
    base_top = seat - 0.14
    if not (0.16 <= base_top and seat < arm < height - 0.05):
        raise ValueError("Use a seat at least 300 mm high, below the arms, and arms at least 50 mm below the back")
    if not (0.55 <= chaise_w <= width - 0.85):
        raise ValueError("The chaise width needs to leave at least 850 mm for the main seats")
    cover, cushion, feet = finishes["upholstery"], finishes["cushions"], finishes["feet"]
    main_d = min(0.95, depth * 0.56)
    arm_w = min(0.18, width * 0.075)
    back_d = min(0.22, main_d * 0.24)
    deck_top = base_top + 0.03
    parts.box(root, "base", -half_w, -half_d, foot_h, half_w, -half_d + main_d, base_top, cover,
              bevel=parts.safe_bevel(0.015, width, main_d, base_top - foot_h))
    parts.box(root, "chaise base", half_w - chaise_w, -half_d + main_d, foot_h, half_w, half_d, base_top, cover,
              bevel=parts.safe_bevel(0.015, chaise_w, depth - main_d, base_top - foot_h))
    parts.box(root, "back", -half_w, -half_d, base_top, half_w, -half_d + back_d, height, cover,
              bevel=parts.safe_bevel(0.025, width, back_d, height - base_top))
    parts.box(root, "arm, left", -half_w, -half_d + back_d, base_top, -half_w + arm_w, -half_d + main_d, arm, cover,
              bevel=parts.safe_bevel(0.025, arm_w, main_d - back_d, arm - base_top))
    parts.box(root, "arm, right", half_w - arm_w, -half_d + back_d, base_top, half_w, -half_d + main_d, arm, cover,
              bevel=parts.safe_bevel(0.025, arm_w, main_d - back_d, arm - base_top))
    parts.box(root, "seat", -half_w + arm_w, -half_d + back_d, base_top, half_w - arm_w, -half_d + main_d - 0.015,
              deck_top, cover, bevel=parts.safe_bevel(0.006, width - 2 * arm_w, main_d - back_d - 0.015, 0.03))
    gap = 0.008
    main_span = (half_w - chaise_w) - (-half_w + arm_w)
    cush_w = (main_span - gap) / 2
    for index in range(2):
        x0 = -half_w + arm_w + index * (cush_w + gap)
        parts.box(root, f"seat cushion {index + 1}", x0, -half_d + back_d, deck_top, x0 + cush_w,
                  -half_d + main_d - 0.015, seat, cushion,
                  bevel=parts.safe_bevel(0.025, cush_w, main_d - back_d - 0.015, seat - deck_top))
    x_in, x_arm, x_out = half_w - chaise_w + gap, half_w - arm_w - 0.004, half_w - 0.012
    y_back, y_arm_end, y_front = -half_d + back_d, -half_d + main_d + 0.004, half_d - 0.012
    chaise_outline = [(x_in, y_back), (x_arm, y_back), (x_arm, y_arm_end),
                      (x_out, y_arm_end), (x_out, y_front), (x_in, y_front)]
    parts.slab(root, "chaise cushion", chaise_outline, deck_top, seat, cushion,
               bevel=parts.safe_bevel(0.022, x_arm - x_in, x_out - x_arm, y_front - y_arm_end, seat - deck_top))
    inner_w = width - 2 * arm_w
    back_w = (inner_w - 2 * gap) / 3
    back_cush_d = min(0.14, (main_d - back_d) * 0.25)
    for index in range(3):
        x0 = -half_w + arm_w + index * (back_w + gap)
        parts.box(root, f"back cushion {index + 1}", x0 + 0.004, -half_d + back_d, seat, x0 + back_w - 0.004,
                  -half_d + back_d + back_cush_d, height - 0.025, cushion,
                  bevel=parts.safe_bevel(0.025, back_w - 0.008, back_cush_d, height - 0.025 - seat))
    foot = 0.045
    foot_xy = [
        (-half_w + 0.05, -half_d + 0.05),
        (half_w - 0.05 - foot, -half_d + 0.05),
        (-half_w + 0.05, -half_d + main_d - 0.05 - foot),
        (half_w - chaise_w + 0.05, -half_d + main_d - 0.05 - foot),
        (half_w - chaise_w + 0.05, half_d - 0.05 - foot),
        (half_w - 0.05 - foot, half_d - 0.05 - foot),
    ]
    for index, (x, y) in enumerate(foot_xy):
        parts.box(root, f"foot {index + 1}", x, y, 0, x + foot, y + foot, foot_h, feet)


def ottoman(root, size, finishes, foot_height_mm):
    """An upholstered footstool or ottoman with a softened seat cushion on a low base and four feet."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    foot_h = foot_height_mm / 1000
    if not (0.03 <= foot_h <= height - 0.14):
        raise ValueError("Leave at least 140 mm of upholstered body above the feet")
    cover, feet = finishes["upholstery"], finishes["feet"]
    split = foot_h + (height - foot_h) * 0.45
    parts.box(root, "base", -half_w, -half_d, foot_h, half_w, half_d, split, cover,
              bevel=parts.safe_bevel(0.012, width, depth, split - foot_h))
    parts.box(root, "seat", -half_w, -half_d, split, half_w, half_d, height, cover,
              bevel=parts.safe_bevel(0.03, width, depth, height - split))
    foot = 0.04
    inset = min(0.05, width * 0.12, depth * 0.12)
    for index, (x, y) in enumerate([(-half_w + inset, -half_d + inset), (half_w - inset - foot, -half_d + inset),
                                    (-half_w + inset, half_d - inset - foot), (half_w - inset - foot, half_d - inset - foot)]):
        parts.box(root, f"foot {index + 1}", x, y, 0, x + foot, y + foot, foot_h, feet)


def bar_stool(root, size, finishes, seat_height_mm):
    """A counter or bar stool with padded seat, low backrest, four slim legs and perimeter footrest."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    seat_top = seat_height_mm / 1000
    seat_t = 0.045
    seat_under = seat_top - seat_t
    if not (0.45 <= seat_under and seat_top + 0.06 <= height):
        raise ValueError("Keep the stool seat between 495 mm and 60 mm below the top of the backrest")
    frame, seat_finish = finishes["frame"], finishes["seat"]
    parts.box(root, "seat", -half_w, -half_d, seat_under, half_w, half_d, seat_top, seat_finish,
              bevel=parts.safe_bevel(0.01, width, depth, seat_t))
    back_z0 = max(seat_top + 0.02, height - 0.14)
    back_d = 0.035
    parts.box(root, "back", -half_w + 0.01, -half_d, back_z0, half_w - 0.01, -half_d + back_d, height, seat_finish,
              bevel=parts.safe_bevel(0.008, width - 0.02, back_d, height - back_z0))
    for index, x in enumerate([-half_w + 0.04, half_w - 0.064]):
        parts.box(root, f"back upright {index + 1}", x, -half_d + 0.006, seat_top, x + 0.024, -half_d + 0.030, back_z0, frame)
    leg = 0.028
    inset = 0.02
    corners = [(-half_w + inset, -half_d + inset), (half_w - inset - leg, -half_d + inset),
               (-half_w + inset, half_d - inset - leg), (half_w - inset - leg, half_d - inset - leg)]
    for index, (x, y) in enumerate(corners):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, seat_under, frame)
    rest_z = seat_under * 0.36
    rest_t = 0.022
    parts.box(root, "footrest 1", -half_w + inset + leg, -half_d + inset + 0.004, rest_z,
              half_w - inset - leg, -half_d + inset + leg - 0.004, rest_z + rest_t, frame)
    parts.box(root, "footrest 2", -half_w + inset + leg, half_d - inset - leg + 0.004, rest_z,
              half_w - inset - leg, half_d - inset - 0.004, rest_z + rest_t, frame)
    parts.box(root, "footrest 3", -half_w + inset + 0.004, -half_d + inset + leg, rest_z,
              -half_w + inset + leg - 0.004, half_d - inset - leg, rest_z + rest_t, frame)
    parts.box(root, "footrest 4", half_w - inset - leg + 0.004, -half_d + inset + leg, rest_z,
              half_w - inset - 0.004, half_d - inset - leg, rest_z + rest_t, frame)


def bench(root, size, finishes, top_thickness_mm):
    """A timber dining or hallway bench with solid seat top, four square legs and lower stretchers."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    top = top_thickness_mm / 1000
    if not (0.015 <= top <= height - 0.20):
        raise ValueError("Keep the bench top between 15 mm and 200 mm below the floor")
    top_finish, leg_finish = finishes["top"], finishes["legs"]
    parts.box(root, "seat", -half_w, -half_d, height - top, half_w, half_d, height, top_finish,
              bevel=parts.safe_bevel(0.004, width, depth, top))
    leg = 0.045
    inset_x = min(0.07, width * 0.10)
    inset_y = min(0.03, depth * 0.12)
    for index, (x, y) in enumerate([(-half_w + inset_x, -half_d + inset_y), (half_w - inset_x - leg, -half_d + inset_y),
                                    (-half_w + inset_x, half_d - inset_y - leg), (half_w - inset_x - leg, half_d - inset_y - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, height - top, leg_finish)
    rail_z0, rail_z1 = 0.12, 0.16
    for index, x in enumerate([-half_w + inset_x + 0.006, half_w - inset_x - leg + 0.006]):
        parts.box(root, f"end rail {index + 1}", x, -half_d + inset_y + leg, rail_z0,
                  x + leg - 0.012, half_d - inset_y - leg, rail_z1, leg_finish)
    parts.box(root, "stretcher", -half_w + inset_x + leg, -0.016, rail_z0,
              half_w - inset_x - leg, 0.016, rail_z1, leg_finish)


def office_chair(root, size, finishes, seat_height_mm, arm_height_mm):
    """A task office chair with five-star wheeled base, gas column, cushioned seat, armrests and backrest."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    seat_top, arm_top = seat_height_mm / 1000, arm_height_mm / 1000
    seat_t = 0.065
    if not (0.34 <= seat_top <= arm_top - 0.08 and arm_top <= height - 0.12):
        raise ValueError("Keep the seat below the armrests and the armrests at least 120 mm below the back")
    cover, frame = finishes["upholstery"], finishes["frame"]
    arm_w = 0.055
    back_d = 0.07
    parts.box(root, "seat", -half_w + arm_w, -half_d + back_d + 0.02, seat_top - seat_t,
              half_w - arm_w, half_d, seat_top, cover,
              bevel=parts.safe_bevel(0.015, width - 2 * arm_w, depth - back_d - 0.02, seat_t))
    parts.box(root, "back", -half_w + arm_w + 0.02, -half_d, seat_top + 0.04,
              half_w - arm_w - 0.02, -half_d + back_d, height, cover,
              bevel=parts.safe_bevel(0.015, width - 2 * arm_w - 0.04, back_d, height - seat_top - 0.04))
    parts.box(root, "mechanism", -0.09, -0.09, seat_top - seat_t - 0.04, 0.09, 0.08, seat_top - seat_t, frame)
    parts.box(root, "spine", -0.032, -half_d + 0.015, seat_top - seat_t - 0.03,
              0.032, -half_d + back_d + 0.05, seat_top + 0.14, frame)
    parts.box(root, "spine lower", -0.032, -half_d + back_d + 0.02, seat_top - seat_t - 0.035,
              0.032, 0.0, seat_top - seat_t, frame)
    arm_y0, arm_y1 = -half_d + back_d + 0.05, half_d - 0.09
    parts.box(root, "arm pad, left", -half_w, arm_y0, arm_top - 0.026, -half_w + arm_w, arm_y1, arm_top, frame,
              bevel=parts.safe_bevel(0.006, arm_w, arm_y1 - arm_y0, 0.026))
    parts.box(root, "arm pad, right", half_w - arm_w, arm_y0, arm_top - 0.026, half_w, arm_y1, arm_top, frame,
              bevel=parts.safe_bevel(0.006, arm_w, arm_y1 - arm_y0, 0.026))
    arm_mid_y = (arm_y0 + arm_y1) / 2
    parts.box(root, "arm post, left", -half_w + 0.012, arm_mid_y - 0.018, seat_top - seat_t - 0.025,
              -half_w + arm_w - 0.012, arm_mid_y + 0.018, arm_top - 0.026, frame)
    parts.box(root, "arm post, right", half_w - arm_w + 0.012, arm_mid_y - 0.018, seat_top - seat_t - 0.025,
              half_w - 0.012, arm_mid_y + 0.018, arm_top - 0.026, frame)
    parts.box(root, "arm bar", -half_w + 0.012, arm_mid_y - 0.016, seat_top - seat_t - 0.03,
              half_w - 0.012, arm_mid_y + 0.016, seat_top - seat_t - 0.005, frame)
    parts.cylinder(root, "column", 0, 0, 0.06, seat_top - seat_t - 0.04, 0.028, frame, segments=16)
    parts.cylinder(root, "hub", 0, 0, 0.048, 0.088, 0.042, frame, segments=16)
    castor_r = 0.022
    spoke_r = min(half_w, half_d) * 0.78 - castor_r
    spoke_hw = 0.016
    for index in range(5):
        angle = math.pi / 2 + 2 * math.pi * index / 5
        ux, uy = math.cos(angle), math.sin(angle)
        px, py = -uy, ux
        r0 = 0.02
        outline = [
            (ux * r0 - px * spoke_hw, uy * r0 - py * spoke_hw),
            (ux * spoke_r - px * spoke_hw, uy * spoke_r - py * spoke_hw),
            (ux * spoke_r + px * spoke_hw, uy * spoke_r + py * spoke_hw),
            (ux * r0 + px * spoke_hw, uy * r0 + py * spoke_hw),
        ]
        parts.slab(root, f"spoke {index + 1}", outline, 0.048, 0.076, frame)
        parts.cylinder(root, f"castor {index + 1}", ux * spoke_r, uy * spoke_r, 0, 0.048, castor_r, frame, segments=16)
