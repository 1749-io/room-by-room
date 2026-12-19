"""Bedroom furniture stand-ins."""

from . import parts


def double_bed(root, size, finishes, mattress_top_mm):
    """A double or king bed with upholstered headboard, timber base frame, mattress, duvet and two pillows."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    mat_top = mattress_top_mm / 1000
    if not (0.42 <= mat_top <= height - 0.22):
        raise ValueError("Keep the mattress top between 420 mm and 220 mm below the top of the headboard")
    leg_h, frame_t, head_d, rail_t = 0.14, 0.18, 0.09, 0.035
    parts.box(root, "headboard", -half_w, -half_d, leg_h, half_w, -half_d + head_d, height, finishes["headboard"],
              bevel=parts.safe_bevel(0.02, width, head_d, height - leg_h))
    parts.box(root, "base", -half_w, -half_d + head_d, leg_h, half_w, half_d, leg_h + frame_t, finishes["frame"],
              bevel=parts.safe_bevel(0.006, width, depth - head_d, frame_t))
    leg = 0.05
    for index, (x, y) in enumerate([(-half_w + 0.04, -half_d + 0.04), (half_w - 0.04 - leg, -half_d + 0.04),
                                    (-half_w + 0.04, half_d - 0.04 - leg), (half_w - 0.04 - leg, half_d - 0.04 - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, leg_h, finishes["frame"])
    mat_z0 = leg_h + frame_t - 0.03
    parts.box(root, "mattress", -half_w + rail_t, -half_d + head_d, mat_z0, half_w - rail_t, half_d - rail_t,
              mat_top, finishes["mattress"],
              bevel=parts.safe_bevel(0.025, width - 2 * rail_t, depth - head_d - rail_t, mat_top - mat_z0))
    duvet_y0 = -half_d + head_d + (depth - head_d) * 0.30
    duvet_z1 = min(mat_top + 0.045, height - 0.05)
    parts.box(root, "duvet", -half_w + rail_t - 0.015, duvet_y0, mat_top - 0.05,
              half_w - rail_t + 0.015, half_d - rail_t + 0.015, duvet_z1, finishes["bedding"],
              bevel=parts.safe_bevel(0.025, width - 2 * rail_t + 0.03, half_d - rail_t + 0.015 - duvet_y0,
                                     duvet_z1 - (mat_top - 0.05)))
    pillow_w = (width - 2 * rail_t - 0.14) / 2
    pillow_d = min(0.42, (depth - head_d) * 0.22)
    pillow_z1 = min(mat_top + 0.12, height - 0.06)
    for index, x0 in enumerate([-half_w + rail_t + 0.05, 0.02]):
        parts.box(root, f"pillow {index + 1}", x0, -half_d + head_d + 0.04, mat_top, x0 + pillow_w,
                  -half_d + head_d + 0.04 + pillow_d, pillow_z1, finishes["bedding"],
                  bevel=parts.safe_bevel(0.03, pillow_w, pillow_d, pillow_z1 - mat_top))


def single_bed(root, size, finishes, mattress_top_mm):
    """A single bed with headboard, timber base frame, mattress, duvet and centred pillow."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    mat_top = mattress_top_mm / 1000
    if not (0.40 <= mat_top <= height - 0.22):
        raise ValueError("Keep the mattress top between 400 mm and 220 mm below the top of the headboard")
    leg_h, frame_t, head_d, rail_t = 0.14, 0.16, 0.075, 0.032
    parts.box(root, "headboard", -half_w, -half_d, leg_h, half_w, -half_d + head_d, height, finishes["headboard"],
              bevel=parts.safe_bevel(0.015, width, head_d, height - leg_h))
    parts.box(root, "base", -half_w, -half_d + head_d, leg_h, half_w, half_d, leg_h + frame_t, finishes["frame"],
              bevel=parts.safe_bevel(0.006, width, depth - head_d, frame_t))
    leg = 0.045
    for index, (x, y) in enumerate([(-half_w + 0.035, -half_d + 0.035), (half_w - 0.035 - leg, -half_d + 0.035),
                                    (-half_w + 0.035, half_d - 0.035 - leg), (half_w - 0.035 - leg, half_d - 0.035 - leg)]):
        parts.box(root, f"leg {index + 1}", x, y, 0, x + leg, y + leg, leg_h, finishes["frame"])
    mat_z0 = leg_h + frame_t - 0.03
    parts.box(root, "mattress", -half_w + rail_t, -half_d + head_d, mat_z0, half_w - rail_t, half_d - rail_t,
              mat_top, finishes["mattress"],
              bevel=parts.safe_bevel(0.022, width - 2 * rail_t, depth - head_d - rail_t, mat_top - mat_z0))
    duvet_y0 = -half_d + head_d + (depth - head_d) * 0.30
    duvet_z1 = min(mat_top + 0.04, height - 0.05)
    parts.box(root, "duvet", -half_w + rail_t - 0.012, duvet_y0, mat_top - 0.05,
              half_w - rail_t + 0.012, half_d - rail_t + 0.012, duvet_z1, finishes["bedding"],
              bevel=parts.safe_bevel(0.022, width - 2 * rail_t + 0.024, half_d - rail_t + 0.012 - duvet_y0,
                                     duvet_z1 - (mat_top - 0.05)))
    pillow_w = width - 2 * rail_t - 0.14
    pillow_d = min(0.40, (depth - head_d) * 0.22)
    pillow_z1 = min(mat_top + 0.11, height - 0.06)
    parts.box(root, "pillow 1", -pillow_w / 2, -half_d + head_d + 0.04, mat_top, pillow_w / 2,
              -half_d + head_d + 0.04 + pillow_d, pillow_z1, finishes["bedding"],
              bevel=parts.safe_bevel(0.028, pillow_w, pillow_d, pillow_z1 - mat_top))


def bunk_bed(root, size, finishes, lower_mattress_mm, upper_mattress_mm):
    """A twin-tier bunk bed with four full-height corner posts, two mattresses, guard rails and a side ladder."""
    width, depth, height = size
    half_w, half_d = width / 2, depth / 2
    lower_z, upper_z = lower_mattress_mm / 1000, upper_mattress_mm / 1000
    if not (0.34 <= lower_z <= upper_z - 0.72 and upper_z <= height - 0.18):
        raise ValueError("Leave at least 720 mm between mattresses and 180 mm above the upper mattress for guard rails")
    frame, mattress, bedding = finishes["frame"], finishes["mattress"], finishes["bedding"]
    post = 0.055
    for index, (x, y) in enumerate([(-half_w, -half_d), (half_w - post, -half_d),
                                    (-half_w, half_d - post), (half_w - post, half_d - post)]):
        parts.box(root, f"post {index + 1}", x, y, 0, x + post, y + post, height, frame,
                  bevel=parts.safe_bevel(0.004, post, post, height))
    mat_t = 0.15
    for label, mz in (("lower", lower_z), ("upper", upper_z)):
        rail_z0, rail_z1 = mz - mat_t - 0.04, mz - mat_t + 0.06
        parts.box(root, f"{label} rail left", -half_w + 0.01, -half_d + post, rail_z0,
                  -half_w + post - 0.01, half_d - post, rail_z1, frame)
        parts.box(root, f"{label} rail right", half_w - post + 0.01, -half_d + post, rail_z0,
                  half_w - 0.01, half_d - post, rail_z1, frame)
        parts.box(root, f"{label} rail head", -half_w + post, -half_d + 0.01, rail_z0,
                  half_w - post, -half_d + post - 0.01, rail_z1, frame)
        parts.box(root, f"{label} rail foot", -half_w + post, half_d - post + 0.01, rail_z0,
                  half_w - post, half_d - 0.01, rail_z1, frame)
        parts.box(root, f"{label} mattress", -half_w + post, -half_d + post, mz - mat_t,
                  half_w - post, half_d - post, mz, mattress,
                  bevel=parts.safe_bevel(0.02, width - 2 * post, depth - 2 * post, mat_t))
        duvet_y0 = -half_d + post + (depth - 2 * post) * 0.32
        parts.box(root, f"{label} duvet", -half_w + post + 0.01, duvet_y0, mz - 0.02,
                  half_w - post - 0.01, half_d - post - 0.01, mz + 0.035, bedding,
                  bevel=parts.safe_bevel(0.018, width - 2 * post - 0.02, half_d - post - 0.01 - duvet_y0, 0.055))
        pw = width - 2 * post - 0.12
        parts.box(root, f"{label} pillow", -pw / 2, -half_d + post + 0.04, mz, pw / 2,
                  -half_d + post + 0.38, mz + 0.095, bedding,
                  bevel=parts.safe_bevel(0.025, pw, 0.34, 0.095))
    guard_z0, guard_z1 = height - 0.09, height - 0.03
    ladder_y0 = half_d - post - 0.40
    parts.box(root, "guard left", -half_w + 0.012, -half_d + post, guard_z0,
              -half_w + post - 0.012, half_d - post, guard_z1, frame)
    parts.box(root, "guard right", half_w - post + 0.012, -half_d + post, guard_z0,
              half_w - 0.012, ladder_y0, guard_z1, frame)
    parts.box(root, "guard head", -half_w + post, -half_d + 0.012, guard_z0,
              half_w - post, -half_d + post - 0.012, guard_z1, frame)
    parts.box(root, "guard foot", -half_w + post, half_d - post + 0.012, guard_z0,
              half_w - post, half_d - 0.012, guard_z1, frame)
    stile_t = 0.032
    parts.box(root, "ladder stile 1", half_w - 0.04, ladder_y0, 0, half_w, ladder_y0 + stile_t, upper_z, frame)
    parts.box(root, "ladder stile 2", half_w - 0.04, half_d - post - stile_t, 0, half_w, half_d - post, upper_z, frame)
    for index in range(4):
        rz = 0.26 + index * (upper_z - 0.36) / 3
        parts.box(root, f"ladder rung {index + 1}", half_w - 0.036, ladder_y0 + stile_t, rz,
                  half_w - 0.004, half_d - post - stile_t, rz + 0.028, frame)
