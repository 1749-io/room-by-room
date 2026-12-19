"""Garden context seen through glazing. These show height and mass. They are not a planting design."""

from . import parts

# Canopy masses in units of the main mass's plan radius and of the tree's height:
# plan offset x, plan offset y, plan radius, centre height, half height.
CANOPY = [(0.0, 0.0, 1.0, 0.70, 0.30), (0.55, 0.30, 0.80, 0.52, 0.24), (-0.50, -0.35, 0.75, 0.56, 0.225)]
SPAN_X = (min(x - r for x, _, r, _, _ in CANOPY), max(x + r for x, _, r, _, _ in CANOPY))
SPAN_Y = (min(y - r for _, y, r, _, _ in CANOPY), max(y + r for _, y, r, _, _ in CANOPY))


def tree(root, size, finishes):
    """A trunk under three rounded canopy masses. The root is the foot of the trunk.

    The height is exact, for a surveyed or LiDAR height. The canopy fills the stated spread, which lies a
    little off-centre from the trunk, and the returned extent says where.
    """
    spread_x, spread_y, height = size
    unit_x = spread_x / (SPAN_X[1] - SPAN_X[0])
    unit_y = spread_y / (SPAN_Y[1] - SPAN_Y[0])
    trunk = max(0.12, height * 0.018)
    if trunk > min(unit_x, unit_y):
        raise ValueError("The canopy is too narrow to cover the trunk")
    parts.cylinder(root, "trunk", 0, 0, 0, height * 0.45, trunk, finishes["trunk"], segments=16)
    for index, (x, y, radius, centre, half) in enumerate(CANOPY):
        parts.ellipsoid(root, f"canopy {index + 1}", (x * unit_x, y * unit_y, centre * height),
                        (radius * unit_x, radius * unit_y, half * height), finishes["canopy"])
    return [SPAN_X[0] * unit_x, SPAN_Y[0] * unit_y, 0.0, SPAN_X[1] * unit_x, SPAN_Y[1] * unit_y, height]


def hedge(root, size, finishes):
    """A clipped hedge as one softened block. The length runs along X."""
    length, thickness, height = size
    parts.box(root, "hedge", -length / 2, -thickness / 2, 0, length / 2, thickness / 2, height, finishes["foliage"],
              bevel=min(0.08, thickness / 4))


def planter_pot(root, size, finishes, pot_ratio):
    """A tapered terracotta or stone planter pot filled with soil and rounded evergreen foliage."""
    width, depth, height = size
    if abs(width - depth) > 1e-6:
        raise ValueError("A round planter pot needs the same width and depth")
    if not (0.25 <= pot_ratio <= 0.75):
        raise ValueError("Keep pot_ratio between 0.25 and 0.75 of the overall height")
    radius = width / 2
    pot_h = height * pot_ratio
    pot_r = radius * 0.78
    rim_h = min(0.045, pot_h * 0.14)
    parts.frustum(root, "pot", 0, 0, 0, pot_h - rim_h, pot_r * 0.72, pot_r * 0.94, finishes["pot"], segments=32)
    parts.cylinder(root, "rim", 0, 0, pot_h - rim_h, pot_h, pot_r, finishes["pot"], segments=32)
    parts.cylinder(root, "soil", 0, 0, pot_h - rim_h, pot_h - 0.008, pot_r * 0.88, finishes["soil"], segments=24)
    crown_h = height - pot_h
    parts.ellipsoid(root, "foliage 1", (0, 0, pot_h + crown_h / 2), (radius, radius, crown_h / 2), finishes["foliage"])
    parts.ellipsoid(root, "foliage 2", (radius * 0.22, radius * 0.18, pot_h + crown_h * 0.45),
                    (radius * 0.62, radius * 0.62, crown_h * 0.32), finishes["foliage"])
    parts.ellipsoid(root, "foliage 3", (-radius * 0.22, -radius * 0.15, pot_h + crown_h * 0.58),
                    (radius * 0.58, radius * 0.58, crown_h * 0.30), finishes["foliage"])


def garden_bench(root, size, finishes, seat_height_mm, arm_height_mm):
    """A slatted timber garden bench with armrests, backrest, corner posts and lower stretchers."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    seat_z, arm_z = seat_height_mm / 1000, arm_height_mm / 1000
    if not (0.36 <= seat_z < arm_z <= height - 0.08):
        raise ValueError("Keep the bench seat below the arms and the arms at least 80 mm below the back")
    timber, frame = finishes["timber"], finishes["frame"]
    post = 0.055
    arm_t = 0.03
    parts.box(root, "front leg 1", -half_w, half_d - post, 0, -half_w + post, half_d, arm_z - arm_t, frame)
    parts.box(root, "front leg 2", half_w - post, half_d - post, 0, half_w, half_d, arm_z - arm_t, frame)
    parts.box(root, "rear leg 1", -half_w, -half_d, 0, -half_w + post, -half_d + post, height, frame)
    parts.box(root, "rear leg 2", half_w - post, -half_d, 0, half_w, -half_d + post, height, frame)
    parts.box(root, "arm, left", -half_w, -half_d, arm_z - arm_t, -half_w + post, half_d, arm_z, timber,
              bevel=parts.safe_bevel(0.004, post, depth, arm_t))
    parts.box(root, "arm, right", half_w - post, -half_d, arm_z - arm_t, half_w, half_d, arm_z, timber,
              bevel=parts.safe_bevel(0.004, post, depth, arm_t))
    seat_y0, seat_y1 = -half_d + post + 0.015, half_d - 0.015
    parts.box(root, "seat", -half_w + post, seat_y0, seat_z - 0.036, half_w - post, seat_y1, seat_z - 0.018, frame)
    slat_gap = 0.012
    slat_d = (seat_y1 - seat_y0 - 3 * slat_gap) / 4
    for index in range(4):
        y0 = seat_y0 + index * (slat_d + slat_gap)
        parts.box(root, f"seat slat {index + 1}", -half_w + post, y0, seat_z - 0.018, half_w - post,
                  y0 + slat_d, seat_z, timber, bevel=parts.safe_bevel(0.003, width - 2 * post, slat_d, 0.018))
    parts.box(root, "back", -half_w + post, -half_d, height - 0.065, half_w - post, -half_d + 0.032, height, timber,
              bevel=parts.safe_bevel(0.004, width - 2 * post, 0.032, 0.065))
    back_z0, back_z1 = seat_z + 0.07, height - 0.085
    back_span = back_z1 - back_z0
    back_slat_h = min(0.055, back_span / 4)
    for index in range(3):
        z0 = back_z0 + index * (back_span - back_slat_h) / 2
        parts.box(root, f"back slat {index + 1}", -half_w + post, -half_d + 0.006, z0, half_w - post,
                  -half_d + 0.028, z0 + back_slat_h, timber,
                  bevel=parts.safe_bevel(0.003, width - 2 * post, 0.022, back_slat_h))
    parts.box(root, "stretcher left", -half_w + 0.01, -half_d + post, 0.14, -half_w + post - 0.01,
              half_d - post, 0.18, frame)
    parts.box(root, "stretcher right", half_w - post + 0.01, -half_d + post, 0.14, half_w - 0.01,
              half_d - post, 0.18, frame)
    parts.box(root, "stretcher rear", -half_w + post, -half_d + 0.01, 0.14, half_w - post,
              -half_d + post - 0.01, 0.18, frame)


def patio_table(root, size, finishes, slats):
    """An outdoor slatted dining table with timber planks, central parasol collar and four-leg frame."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    count = int(slats)
    if count != slats or not (3 <= count <= 12):
        raise ValueError("Use between 3 and 12 top slats")
    top_t, gap = 0.035, 0.010
    slat_d = (depth - gap * (count - 1)) / count
    for index in range(count):
        y0 = -half_d + index * (slat_d + gap)
        parts.box(root, f"slat {index + 1}", -half_w, y0, height - top_t, half_w, y0 + slat_d, height,
                  finishes["top"], bevel=parts.safe_bevel(0.003, width, slat_d, top_t))
    frame = finishes["frame"]
    leg, inset = 0.05, 0.06
    for index, (x, y) in enumerate([(-half_w + inset, -half_d + inset), (half_w - inset - leg, -half_d + inset),
                                    (-half_w + inset, half_d - inset - leg), (half_w - inset - leg, half_d - inset - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, height - top_t, frame)
    apron_z0, apron_z1 = height - top_t - 0.05, height - top_t
    parts.box(root, "apron front", -half_w + inset + leg, half_d - inset - leg + 0.008, apron_z0,
              half_w - inset - leg, half_d - inset - 0.008, apron_z1, frame)
    parts.box(root, "apron back", -half_w + inset + leg, -half_d + inset + 0.008, apron_z0,
              half_w - inset - leg, -half_d + inset + leg - 0.008, apron_z1, frame)
    parts.box(root, "apron left", -half_w + inset + 0.008, -half_d + inset + leg, apron_z0,
              -half_w + inset + leg - 0.008, half_d - inset - leg, apron_z1, frame)
    parts.box(root, "apron right", half_w - inset - leg + 0.008, -half_d + inset + leg, apron_z0,
              half_w - inset - 0.008, half_d - inset - leg, apron_z1, frame)
    parts.cylinder(root, "parasol collar", 0, 0, height - top_t, height, 0.032, frame, segments=16)
