import ast
import glob
import importlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/blender-interiors/scripts"
PACKAGE = SCRIPTS / "room_assets"
GUIDE = ROOT / "skills/blender-interiors/references/room-assets.md"
sys.path.insert(0, str(SCRIPTS))

import room_assets  # noqa: E402

WALL_OR_HANGING = {
    "pendant",
    "roller_blind",
    "kitchen_wall_unit",
    "towel_rail",
    "radiator",
    "curtain_pair",
    "wall_mirror",
    "framed_artwork",
}

SEATING_WITH_BACK = {
    "rattan_armchair",
    "block_armchair",
    "dining_chair",
    "sofa_three_seat",
    "sofa_two_seat",
    "corner_sofa",
    "bar_stool",
    "office_chair",
    "garden_bench",
}


def blender():
    """Locate Blender from BLENDER, PATH or a standard installation."""
    found = os.environ.get("BLENDER") or shutil.which("blender")
    if found:
        return found
    for pattern in (r"C:\Program Files\Blender Foundation\Blender*\blender.exe",
                    "/Applications/Blender.app/Contents/MacOS/Blender"):
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[-1]
    return None


def functions(module):
    tree = ast.parse((PACKAGE / f"{module}.py").read_text(encoding="utf-8"))
    return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}


def _palette():
    source = ast.parse((PACKAGE / "parts.py").read_text(encoding="utf-8"))
    palette, = [ast.literal_eval(node.value) for node in source.body
                if isinstance(node, ast.Assign) and node.targets[0].id == "PALETTE"]
    return palette


def _transform_point(point, location, rotation):
    x, y, z = point
    rx, ry, rz = rotation
    if rx:
        cx, sx = math.cos(rx), math.sin(rx)
        y, z = y * cx - z * sx, y * sx + z * cx
    if ry:
        cy, sy = math.cos(ry), math.sin(ry)
        x, z = x * cy + z * sy, -x * sy + z * cy
    if rz:
        cz, sz = math.cos(rz), math.sin(rz)
        x, y = x * cz - y * sz, x * sz + y * cz
    return (x + location[0], y + location[1], z + location[2])


class _RecordedPart:
    def __init__(self, name, points, finish):
        self.name = name
        self.points = list(points)
        self.finish = finish
        self.location = (0.0, 0.0, 0.0)
        self.rotation_euler = (0.0, 0.0, 0.0)

    def bounds(self):
        transformed = [_transform_point(pt, self.location, self.rotation_euler) for pt in self.points]
        low = [min(p[i] for p in transformed) for i in range(3)]
        high = [max(p[i] for p in transformed) for i in range(3)]
        return low + high


class _MockRoot:
    def __init__(self, name):
        self.name = name
        self.parts = []
        self.lights = []
        self.users_collection = [types.SimpleNamespace(objects=types.SimpleNamespace(link=lambda obj: self.lights.append(obj)))]


def _mock_modules(palette):
    """Build lightweight stand-ins for bpy and room_assets.parts to check bounds mathematically."""

    def _record(root, part, points, finish):
        if finish not in palette:
            raise AssertionError(f"Unknown palette finish {finish!r} used by {root.name} | {part}")
        if any(existing.name == part for existing in root.parts):
            raise AssertionError(f"Duplicate part name {part!r} in {root.name}")
        recorded = _RecordedPart(part, points, finish)
        root.parts.append(recorded)
        return recorded

    def safe_bevel(desired, *spans):
        return max(0.0, min(desired, min(spans) * 0.25))

    def box(root, part, x0, y0, z0, x1, y1, z1, finish, bevel=0.0):
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        if min(dx, dy, dz) <= 0:
            raise AssertionError(f"Degenerate box {root.name} | {part}: {(x0, y0, z0, x1, y1, z1)}")
        if bevel and 2 * bevel >= min(dx, dy, dz):
            raise AssertionError(f"Bevel {bevel} collapses {root.name} | {part} ({dx:.4f}, {dy:.4f}, {dz:.4f})")
        corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        return _record(root, part, corners, finish)

    def cylinder(root, part, x, y, z0, z1, radius, finish, segments=32):
        if z1 <= z0 or radius <= 0 or segments % 4 != 0:
            raise AssertionError(f"Invalid cylinder {root.name} | {part}: z0={z0}, z1={z1}, r={radius}, seg={segments}")
        ring = [(x + radius * math.cos(2 * math.pi * i / segments), y + radius * math.sin(2 * math.pi * i / segments))
                for i in range(segments)]
        points = [(px, py, z) for px, py in ring for z in (z0, z1)]
        return _record(root, part, points, finish)

    def frustum(root, part, x, y, z0, z1, radius_bottom, radius_top, finish, segments=32):
        if z1 <= z0 or min(radius_bottom, radius_top) <= 0 or segments % 4 != 0:
            raise AssertionError(f"Invalid frustum {root.name} | {part}")
        angles = [2 * math.pi * i / segments for i in range(segments)]
        points = [(x + radius_bottom * math.cos(a), y + radius_bottom * math.sin(a), z0) for a in angles]
        points += [(x + radius_top * math.cos(a), y + radius_top * math.sin(a), z1) for a in angles]
        return _record(root, part, points, finish)

    def cylinder_x(root, part, x0, x1, y, z, radius, finish, segments=24):
        if x1 <= x0 or radius <= 0 or segments % 4 != 0:
            raise AssertionError(f"Invalid cylinder_x {root.name} | {part}")
        ring = [(y + radius * math.cos(2 * math.pi * i / segments), z + radius * math.sin(2 * math.pi * i / segments))
                for i in range(segments)]
        points = [(px, py, pz) for py, pz in ring for px in (x0, x1)]
        return _record(root, part, points, finish)

    def cylinder_y(root, part, x, y0, y1, z, radius, finish, segments=24):
        if y1 <= y0 or radius <= 0 or segments % 4 != 0:
            raise AssertionError(f"Invalid cylinder_y {root.name} | {part}")
        ring = [(x + radius * math.cos(2 * math.pi * i / segments), z + radius * math.sin(2 * math.pi * i / segments))
                for i in range(segments)]
        points = [(px, py, pz) for px, pz in ring for py in (y0, y1)]
        return _record(root, part, points, finish)

    def slab(root, part, outline, z0, z1, finish, bevel=0.0):
        if z1 <= z0 or len(outline) < 3:
            raise AssertionError(f"Invalid slab {root.name} | {part}")
        if bevel and 2 * bevel >= (z1 - z0):
            raise AssertionError(f"Bevel {bevel} collapses slab {root.name} | {part}")
        points = [(x, y, z) for x, y in outline for z in (z0, z1)]
        return _record(root, part, points, finish)

    def ellipsoid(root, part, centre, radii, finish):
        if min(radii) <= 0:
            raise AssertionError(f"Invalid ellipsoid {root.name} | {part}")
        cx, cy, cz = centre
        rx, ry, rz = radii
        points = [(cx - rx, cy, cz), (cx + rx, cy, cz), (cx, cy - ry, cz),
                  (cx, cy + ry, cz), (cx, cy, cz - rz), (cx, cy, cz + rz)]
        return _record(root, part, points, finish)

    def tubes(root, part, lines, radius, finish, resolution=3):
        if radius <= 0:
            raise AssertionError(f"Invalid tubes {root.name} | {part}")
        points = []
        for polyline, closed in lines:
            pairs = list(zip(polyline, polyline[1:]))
            if closed and len(polyline) > 1:
                pairs.append((polyline[-1], polyline[0]))
            for p0, p1 in pairs:
                length = math.dist(p0, p1)
                if length < 1e-9:
                    continue
                direction = [(p1[i] - p0[i]) / length for i in range(3)]
                pad = [radius * math.sqrt(max(0.0, 1.0 - direction[i] ** 2)) for i in range(3)]
                points.append((min(p0[0], p1[0]) - pad[0], min(p0[1], p1[1]) - pad[1], min(p0[2], p1[2]) - pad[2]))
                points.append((max(p0[0], p1[0]) + pad[0], max(p0[1], p1[1]) + pad[1], max(p0[2], p1[2]) + pad[2]))
        return _record(root, part, points, finish)

    def rod_to_floor(top, foot, radius):
        length = math.dist(top, foot)
        upright = abs(top[2] - foot[2]) / length
        return [tuple(top), (foot[0], foot[1], foot[2] + radius * math.sqrt(max(0.0, 1 - upright ** 2)))]

    fake_parts = types.ModuleType("room_assets.parts")
    fake_parts.PALETTE = palette
    for fn in (safe_bevel, box, cylinder, frustum, cylinder_x, cylinder_y, slab, ellipsoid, tubes, rod_to_floor):
        setattr(fake_parts, fn.__name__, fn)

    fake_bpy = types.ModuleType("bpy")
    fake_bpy.data = types.SimpleNamespace(
        lights=types.SimpleNamespace(new=lambda name, kind: types.SimpleNamespace(name=name, kind=kind, energy=0.0, color=(1, 1, 1))),
        objects=types.SimpleNamespace(new=lambda name, data: types.SimpleNamespace(name=name, data=data, parent=None, location=(0, 0, 0))),
    )
    fake_bmesh = types.ModuleType("bmesh")
    return fake_parts, fake_bpy, fake_bmesh


class Catalogue(unittest.TestCase):
    def test_every_entry_has_a_builder_taking_its_options(self):
        for kind, entry in room_assets.ASSETS.items():
            with self.subTest(asset=kind):
                builder = functions(entry["module"]).get(kind)
                self.assertIsNotNone(builder, f"{entry['module']}.py needs a function named {kind}")
                self.assertTrue(ast.get_docstring(builder))
                self.assertEqual([arg.arg for arg in builder.args.args],
                                 ["root", "size", "finishes", *entry["options"]])

    def test_every_builder_is_catalogued(self):
        modules = {entry["module"] for entry in room_assets.ASSETS.values()}
        built = {name for module in modules for name in functions(module)}
        self.assertEqual(built, set(room_assets.ASSETS))

    def test_sizes_and_finishes_are_usable(self):
        palette = _palette()
        names = [spec[0] for spec in palette.values()]
        self.assertEqual(len(names), len(set(names)), "Palette entries must have distinct Blender material names")
        for kind, entry in room_assets.ASSETS.items():
            with self.subTest(asset=kind):
                size = entry["size"]
                for low, default, high in zip(size["min"], size["default"], size["max"]):
                    self.assertLessEqual(low, default)
                    self.assertLessEqual(default, high)
                self.assertLessEqual(set(entry["finishes"].values()), set(palette))
                for field in ("summary", "size_means", "origin"):
                    self.assertTrue(entry[field])

    def test_guide_lists_exactly_the_catalogue(self):
        rows = re.findall(r"^\| `(\w+)` \|", GUIDE.read_text(encoding="utf-8"), flags=re.M)
        self.assertEqual(rows, list(room_assets.ASSETS))

    def test_builders_take_nothing_from_chance_files_or_the_network(self):
        banned = {"random", "secrets", "time", "datetime", "urllib", "requests", "os", "pathlib", "uuid"}
        for module in sorted({entry["module"] for entry in room_assets.ASSETS.values()} | {"parts"}):
            tree = ast.parse((PACKAGE / f"{module}.py").read_text(encoding="utf-8"))
            used = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
            used |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
            self.assertFalse(used & banned, f"{module}.py imports {sorted(used & banned)}")


class Requests(unittest.TestCase):
    def test_defaults_are_filled_from_the_catalogue(self):
        size, finishes, options = room_assets.resolve("rattan_armchair")
        self.assertEqual(size, [740, 790, 820])
        self.assertEqual(finishes, {"frame": "rattan", "weave": "cane", "cushions": "oatmeal"})
        self.assertEqual(options, {"seat_height_mm": 475, "arm_height_mm": 617})
        size, finishes, options = room_assets.resolve("dining_chair", (460, 520, 880), {"pad": "rust"}, {"seat_height_mm": 470})
        self.assertEqual((size, finishes["pad"], finishes["frame"], options), ([460, 520, 880], "rust", "oak", {"seat_height_mm": 470}))

    def test_requests_outside_the_catalogue_are_refused_with_the_limits(self):
        cases = {
            "No asset named": ("chaise_longue", None, None, None),
            "outside 600 to 900 mm": ("rattan_armchair", (1200, 790, 820), None, None),
            "three sizes": ("hedge", (3000, 700), None, None),
            "no option castors": ("sideboard", None, None, {"castors": True}),
            "no finish for canopy": ("hedge", None, {"canopy": "leaf"}, None),
        }
        for message, request in cases.items():
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                room_assets.resolve(*request)

    def test_a_one_off_request_is_checked_before_blender_is_needed(self):
        cases = [("builder function itself", ("hall_bench", "bench", (1200, 380, 450))),
                 ("three positive sizes", (print, "bench", (1200, 380))),
                 ("three positive sizes", (print, "bench", (1200, 0, 450)))]
        for message, request in cases:
            with self.subTest(request=request[2]), self.assertRaisesRegex(ValueError, message):
                room_assets.build_custom(*request)


class Guide(unittest.TestCase):
    def test_starting_examples_cover_every_builder_and_name_real_helpers(self):
        guide = GUIDE.read_text(encoding="utf-8")
        table = guide.split("## Choose an example to start from")[1].split("## Build a one-off piece")[0]
        linked = re.findall(r"\[([^\]]+)\]\(\.\./scripts/room_assets/(\w+)\.py\)", table)
        named = {}
        for label, module in linked:
            for raw in label.split(","):
                name = raw.strip()
                self.assertRegex(name, r"^[a-z][a-z0-9_]*$", f"Unexpected builder label {label!r}")
                named[name] = module
        self.assertEqual(named, {kind: entry["module"] for kind, entry in room_assets.ASSETS.items()})
        helpers = set(functions("parts"))
        used = set(re.findall(r"`(\w+)`", table))
        self.assertTrue(used)
        self.assertLessEqual(used, helpers)

    def test_one_off_example_is_valid_python_using_the_public_names(self):
        guide = GUIDE.read_text(encoding="utf-8")
        section = guide.split("## Build a one-off piece for one house")[1]
        code = re.search(r"```python\n(.*?)```", section, flags=re.S)[1]
        tree = ast.parse(code)
        imported = {alias.name for node in tree.body if isinstance(node, ast.ImportFrom) for alias in node.names}
        public = set(functions("__init__")) | {"parts"}
        self.assertLessEqual(imported, public)
        builder, = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
        self.assertEqual([arg.arg for arg in builder.args.args][:3], ["root", "size", "finishes"])


class MathematicalGeometry(unittest.TestCase):
    """Pure-Python bounding-box and seating-facing checks without requiring Blender."""

    def test_every_asset_matches_its_stated_extent_at_min_default_and_max(self):
        palette = _palette()
        fake_parts, fake_bpy, fake_bmesh = _mock_modules(palette)
        asset_modules = sorted({entry["module"] for entry in room_assets.ASSETS.values()})
        saved_modules = {name: sys.modules.get(name) for name in ("bpy", "bmesh", "room_assets.parts")
                         + tuple(f"room_assets.{m}" for m in asset_modules)}
        try:
            sys.modules["bpy"] = fake_bpy
            sys.modules["bmesh"] = fake_bmesh
            sys.modules["room_assets.parts"] = fake_parts
            loaded = {}
            for mod_name in asset_modules:
                full = f"room_assets.{mod_name}"
                sys.modules.pop(full, None)
                loaded[mod_name] = importlib.import_module(full)

            for kind, entry in room_assets.ASSETS.items():
                builder = getattr(loaded[entry["module"]], kind)
                for label in ("min", "default", "max"):
                    with self.subTest(asset=kind, size=label):
                        size_mm, finishes, options = room_assets.resolve(kind, entry["size"][label])
                        width, depth, height = (v / 1000 for v in size_mm)
                        root = _MockRoot(f"{kind} {label}")
                        extent = builder(root, (width, depth, height), finishes, **options)
                        expected = extent or [-width / 2, -depth / 2, 0.0, width / 2, depth / 2, height]
                        self.assertTrue(root.parts, f"{kind} produced no geometry parts")
                        all_bounds = [part.bounds() for part in root.parts]
                        measured = [min(b[i] for b in all_bounds) for i in range(3)] + [
                            max(b[i + 3] for b in all_bounds) for i in range(3)
                        ]
                        worst_mm = max(abs(a - b) * 1000 for a, b in zip(expected, measured))
                        self.assertLessEqual(
                            worst_mm, 0.5,
                            f"{kind} ({label}) off by {worst_mm:.2f} mm: expected {[round(v * 1000, 2) for v in expected]}, "
                            f"got {[round(v * 1000, 2) for v in measured]}",
                        )
                        if kind in SEATING_WITH_BACK:
                            by_name = {part.name: part.bounds() for part in root.parts}
                            self.assertIn("seat", by_name)
                            self.assertIn("back", by_name)
                            seat_b, back_b = by_name["seat"], by_name["back"]
                            seat_cy = (seat_b[1] + seat_b[4]) / 2
                            back_cy = (back_b[1] + back_b[4]) / 2
                            self.assertGreater(seat_cy, back_cy, f"{kind} seat must sit forward (+Y) of back")
        finally:
            for name, previous in saved_modules.items():
                if previous is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = previous
            if hasattr(room_assets, "parts"):
                delattr(room_assets, "parts")


@unittest.skipUnless(blender(), "Blender is not installed. Set BLENDER to its executable to run the geometry check")
class BuiltGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "report.json"
            run = subprocess.run([blender(), "--background", "--factory-startup", "--python-exit-code", "1",
                                  "--python", str(SCRIPTS / "check_room_assets.py"), "--", str(target)],
                                 capture_output=True, text=True, timeout=600)
            if not target.exists():
                raise AssertionError(f"Blender did not write a report:\n{run.stdout[-2000:]}\n{run.stderr[-2000:]}")
            cls.report = json.loads(target.read_text(encoding="utf-8"))

    def test_every_asset_reads_back_at_each_requested_size(self):
        self.assertEqual(set(self.report["assets"]), set(room_assets.ASSETS))
        for kind, result in self.report["assets"].items():
            for case in result["cases"]:
                with self.subTest(asset=kind, size=case["case"]):
                    self.assertEqual(case["requested_size_mm"], room_assets.ASSETS[kind]["size"][case["case"]])
                    self.assertLessEqual(case["worst_difference_mm"], room_assets.TOLERANCE_MM)
                    self.assertLessEqual(case["worst_difference_when_turned_mm"], room_assets.TOLERANCE_MM)

    def test_floor_standing_assets_fill_exactly_the_stated_box(self):
        floor_standing = sorted(set(room_assets.ASSETS) - WALL_OR_HANGING - {"tree"})
        for kind in floor_standing:
            for case in self.report["assets"][kind]["cases"]:
                with self.subTest(asset=kind, size=case["case"]):
                    width, depth, height = case["requested_size_mm"]
                    self.assertEqual(case["requested_extent_mm"], [-width / 2, -depth / 2, 0, width / 2, depth / 2, height])
                    for measured, wanted in zip(case["measured_size_mm"], case["requested_size_mm"]):
                        self.assertAlmostEqual(measured, wanted, delta=room_assets.TOLERANCE_MM)

    def test_wall_and_hanging_assets_report_occupied_extent(self):
        for kind in sorted(WALL_OR_HANGING):
            for case in self.report["assets"][kind]["cases"]:
                with self.subTest(asset=kind, size=case["case"]):
                    width, depth, _ = case["requested_size_mm"]
                    extent = case["requested_extent_mm"]
                    self.assertAlmostEqual(extent[0], -width / 2, delta=0.01)
                    self.assertAlmostEqual(extent[3], width / 2, delta=0.01)
                    self.assertAlmostEqual(extent[1], -depth / 2, delta=0.01)
                    self.assertAlmostEqual(extent[4], depth / 2, delta=0.01)
                    self.assertGreaterEqual(extent[2], 0.0)
                    self.assertGreater(extent[5], extent[2])

    def test_a_tree_stands_at_its_surveyed_height_on_its_trunk(self):
        for case in self.report["assets"]["tree"]["cases"]:
            low, high = case["measured_extent_mm"][:3], case["measured_extent_mm"][3:]
            self.assertAlmostEqual(low[2], 0, delta=1)
            self.assertAlmostEqual(high[2], case["requested_size_mm"][2], delta=1)
            self.assertLess(low[0], 0)
            self.assertGreater(high[0], 0)

    def test_a_one_off_builder_gets_the_same_record_and_refusal(self):
        custom = self.report["custom"]
        self.assertEqual(custom["asset"], "custom:bench")
        self.assertEqual(custom["requested_size_mm"], [1200, 380, 450])
        self.assertLessEqual(custom["worst_difference_mm"], room_assets.TOLERANCE_MM)
        self.assertEqual(json.loads(custom["options"]), {"slats": 4})
        self.assertTrue(custom["tags_kept"])
        self.assertTrue(custom["oversize_refused"])

    def test_the_same_request_repeats_and_removal_leaves_nothing(self):
        for kind, result in self.report["assets"].items():
            self.assertTrue(result["repeats"], f"{kind} differed between two builds")
        self.assertEqual(self.report["objects_left_behind"], [])


if __name__ == "__main__":
    unittest.main()
