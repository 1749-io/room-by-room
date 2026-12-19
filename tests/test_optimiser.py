"""Comprehensive tests for the deterministic geometric spatial layout optimiser."""

from __future__ import annotations

import ast
import copy
import json
import math
from pathlib import Path
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

from room_by_room.ergonomics import audit_ergonomics
from room_by_room.optimiser import (
    OPTIMISER_CAVEAT,
    optimise_layout,
    render_optimisation_svg,
)
from room_by_room.parametric import compile_house, parse_house_spec

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "examples" / "parametric-demo"
OWNED_FILES = (
    ROOT / "room_by_room" / "optimiser.py",
    ROOT / "tests" / "test_optimiser.py",
)

BRAND_COLOURS = ("#f6f3eb", "#163c32", "#205d48", "#a6462b", "#c88a3b")


def _load_demo(filename: str) -> dict:
    return json.loads((DEMO_DIR / filename).read_text(encoding="utf-8"))


def _check_map(report: dict) -> dict[str, dict]:
    return {chk["id"]: chk for chk in report["checks"]}


def _furniture_by_id(spec: dict) -> dict[str, dict]:
    return {item["id"]: item for item in spec["furniture"]}


def _assert_valid_comparison_svg(test_case: unittest.TestCase, svg_text: str) -> ET.Element:
    test_case.assertTrue(svg_text.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
    test_case.assertNotIn("\u2014", svg_text, "SVG output must never contain em dashes.")
    root = ET.fromstring(svg_text)
    test_case.assertTrue(root.tag.endswith("svg"))
    for colour in BRAND_COLOURS:
        test_case.assertIn(colour, svg_text, f"Brand colour {colour} missing from SVG.")
    return root


class MapleCottageBenchmarkTests(unittest.TestCase):
    def test_maple_cottage_fixes_pinch_preserves_fixed_and_compiles(self):
        spec = _load_demo("maple-cottage.json")
        original_snapshot = copy.deepcopy(spec)

        # Warm up once if needed, then verify fast deterministic optimisation (< 3 seconds)
        result_warm = optimise_layout(spec)
        t0 = time.perf_counter()
        result = optimise_layout(spec)
        elapsed_s = time.perf_counter() - t0

        self.assertLess(elapsed_s, 3.0, f"Optimisation took {elapsed_s:.2f}s (expected < 3.0s)")
        self.assertEqual(spec, original_snapshot, "Input spec dictionary must never be mutated.")

        # 1. Baseline started pinched at 617 mm restricted
        self.assertEqual(result["baseline"]["routes"]["carry_shopping"]["status"], "restricted")
        self.assertEqual(result["baseline"]["routes"]["carry_shopping"]["tested_mm"], 617)
        self.assertTrue(result["improved"])
        self.assertEqual(result["status"], "optimised")
        self.assertEqual(result["caveat"], OPTIMISER_CAVEAT)

        # 2. Strictly preserve fixed fridge_1 and kitchen_run_1 at 0.0 mm shift
        base_furn = _furniture_by_id(original_snapshot)
        best_furn = _furniture_by_id(result["best_spec"])
        moved_ids = {m["id"] for m in result["moved_items"]}

        for fixed_id in ("fridge_1", "kitchen_run_1"):
            self.assertNotIn(fixed_id, moved_ids, f"Fixed item {fixed_id} must never appear in moved_items")
            dx = best_furn[fixed_id]["centre_mm"][0] - base_furn[fixed_id]["centre_mm"][0]
            dy = best_furn[fixed_id]["centre_mm"][1] - base_furn[fixed_id]["centre_mm"][1]
            self.assertEqual(math.hypot(dx, dy), 0.0, f"Fixed item {fixed_id} shifted!")
            self.assertEqual(best_furn[fixed_id]["yaw_deg"], base_furn[fixed_id]["yaw_deg"])

            # Verify every option in top_options also preserves fixed items strictly
            for opt in result["top_options"]:
                opt_furn = _furniture_by_id(opt["spec"])
                self.assertEqual(opt_furn[fixed_id]["centre_mm"], base_furn[fixed_id]["centre_mm"])
                self.assertEqual(opt_furn[fixed_id]["yaw_deg"], base_furn[fixed_id]["yaw_deg"])

        # 3. Upgraded routes: carry_shopping and hall_to_garden both FITS (>= 850 mm, zero clashes)
        opt_shop = result["optimised"]["routes"]["carry_shopping"]
        opt_garden = result["optimised"]["routes"]["hall_to_garden"]
        self.assertEqual(opt_shop["status"], "fits")
        self.assertGreaterEqual(opt_shop["tested_mm"], 850)
        self.assertEqual(opt_garden["status"], "fits")
        self.assertGreaterEqual(opt_garden["tested_mm"], 850)
        self.assertGreater(result["route_gain_mm"], 230.0)
        self.assertGreaterEqual(result["livability_gain"], 0)

        # 4. Zero furniture overlaps and zero door-swing clashes via independent ergonomics audit
        best_ergo = audit_ergonomics(result["best_spec"])
        checks = _check_map(best_ergo)
        self.assertEqual(checks["furniture_overlaps"]["status"], "pass")
        self.assertEqual(checks["door_swing_clearance"]["status"], "pass")

        # 5. Cohesive dining cluster stays rigidly aligned around dining_table_1
        base_tbl = base_furn["dining_table_1"]["centre_mm"]
        best_tbl = best_furn["dining_table_1"]["centre_mm"]
        for chair_id in ("chair_s1", "chair_s2", "chair_n1", "chair_n2"):
            base_dist = math.hypot(
                base_furn[chair_id]["centre_mm"][0] - base_tbl[0],
                base_furn[chair_id]["centre_mm"][1] - base_tbl[1],
            )
            best_dist = math.hypot(
                best_furn[chair_id]["centre_mm"][0] - best_tbl[0],
                best_furn[chair_id]["centre_mm"][1] - best_tbl[1],
            )
            self.assertAlmostEqual(
                base_dist,
                best_dist,
                delta=0.5,
                msg=f"Dining chair {chair_id} drifted from its rigid dining cluster",
            )

        # 6. Top Pareto options (1 to 3 distinct valid options)
        self.assertGreaterEqual(len(result["top_options"]), 2)
        self.assertLessEqual(len(result["top_options"]), 3)
        self.assertEqual([o["rank"] for o in result["top_options"]], list(range(1, len(result["top_options"]) + 1)))

        # 7. Exact moved_items schema & determinism parity
        self.assertEqual(
            json.dumps(result_warm, sort_keys=True),
            json.dumps(result, sort_keys=True),
            "Repeated runs must produce byte-identical JSON.",
        )
        for mv in result["moved_items"]:
            for key in ("id", "name", "before_mm", "after_mm", "yaw_before", "yaw_after", "shift_mm"):
                self.assertIn(key, mv)

        # 8. best_spec compiles cleanly through room_by_room.parametric.compile_house
        with tempfile.TemporaryDirectory() as tmp:
            manifest = compile_house(result["best_spec"], Path(tmp))
            self.assertEqual(manifest["house_name"], "Maple Cottage")
            self.assertEqual(manifest["route_results"]["carry_shopping"]["status"], "fits")
            self.assertGreaterEqual(manifest["route_results"]["carry_shopping"]["tested_mm"], 850)
            self.assertTrue((Path(tmp) / "plan.svg").is_file())
            self.assertTrue((Path(tmp) / "scene.gltf").is_file())

        # 9. Comparison SVG is valid XML, branded, deterministic, and em-dash free
        svg_a = render_optimisation_svg(result)
        svg_b = render_optimisation_svg(result_warm)
        self.assertEqual(svg_a, svg_b)
        _assert_valid_comparison_svg(self, svg_a)
        self.assertIn("BEFORE: BASELINE LAYOUT", svg_a)
        self.assertIn("AFTER: OPTIMISED LAYOUT", svg_a)
        self.assertIn("617 mm", svg_a)
        self.assertIn("RESTRICTED", svg_a)
        self.assertIn("FITS", svg_a)
        self.assertIn("move-arrow-head", svg_a)
        self.assertNotIn("\u2014", json.dumps(result, ensure_ascii=False))


class PermissionAndEdgeCaseTests(unittest.TestCase):
    def test_fully_fixed_room_returns_gracefully_with_zero_moves(self):
        spec = _load_demo("maple-cottage.json")
        for item in spec["furniture"]:
            item["permission"] = "fixed"

        result = optimise_layout(spec)
        self.assertEqual(result["status"], "unchanged")
        self.assertFalse(result["improved"])
        self.assertEqual(result["moved_items"], [])
        self.assertEqual(result["route_gain_mm"], 0.0)
        self.assertEqual(result["livability_gain"], 0)
        self.assertEqual(len(result["top_options"]), 1)
        self.assertEqual(result["stats"]["candidates_evaluated"], 0)
        self.assertIn("fixed", result["note"].lower())

        # Every item remains at exact baseline coordinates
        base_furn = _furniture_by_id(spec)
        best_furn = _furniture_by_id(result["best_spec"])
        for fid, item in base_furn.items():
            self.assertEqual(best_furn[fid]["centre_mm"], item["centre_mm"])
            self.assertEqual(best_furn[fid]["yaw_deg"], item["yaw_deg"])

        # Comparison SVG renders cleanly even with zero moves
        svg = render_optimisation_svg(result)
        _assert_valid_comparison_svg(self, svg)
        self.assertIn("BASELINE RETAINED", svg)

    def test_movable_and_optional_permission_tags_supported_and_compile(self):
        spec = _load_demo("maple-cottage.json")
        for item in spec["furniture"]:
            if item["id"] == "sideboard_1":
                item["permission"] = "movable"
            elif item["id"] == "dining_table_1":
                item["permission"] = "optional"

        result = optimise_layout(spec, max_candidates=24)
        self.assertTrue(result["improved"])
        self.assertEqual(result["optimised"]["routes"]["carry_shopping"]["status"], "fits")
        self.assertLessEqual(result["stats"]["candidates_evaluated"], 24)
        # Resulting best_spec must be strictly valid for parse_house_spec & compile_house
        parsed = parse_house_spec(result["best_spec"])
        self.assertEqual(parsed.house_name, "Maple Cottage")

    def test_no_journeys_spec_optimises_ergonomics_and_renders_svg(self):
        spec = _load_demo("maple-cottage.json")
        spec["journeys"] = []
        result = optimise_layout(spec, max_candidates=20)
        self.assertIsNone(result["baseline"]["min_tested_mm"])
        self.assertEqual(result["route_gain_mm"], 0.0)
        self.assertGreaterEqual(result["optimised"]["livability_score"], result["baseline"]["livability_score"])
        svg = render_optimisation_svg(result)
        _assert_valid_comparison_svg(self, svg)

    def test_polygon_l_shape_room_keeps_items_inside_non_convex_bounds(self):
        l_spec = {
            "schema_version": 1,
            "house_name": "L-Shape Study",
            "market": "UK",
            "rooms": [
                {
                    "id": "study",
                    "name": "L-Shape Study",
                    "category": "study",
                    "polygon_mm": [
                        [0, 0],
                        [4600, 0],
                        [4600, 2400],
                        [2400, 2400],
                        [2400, 4200],
                        [0, 4200],
                    ],
                }
            ],
            "openings": [
                {
                    "id": "entry",
                    "name": "Entry door",
                    "kind": "door",
                    "door_type": "hinged",
                    "room": "study",
                    "wall": "edge_0",
                    "offset_mm": 300,
                    "width_mm": 838,
                    "height_mm": 2040,
                    "hinge": "start",
                    "swing": "inward",
                }
            ],
            "furniture": [
                {
                    "id": "bookcase_1",
                    "name": "Oak bookcase",
                    "asset": "bookcase",
                    "room": "study",
                    "centre_mm": [2200, 1400],
                    "size_mm": [1200, 400, 1800],
                    "yaw_deg": 0,
                    "permission": "reposition",
                }
            ],
            "journeys": [
                {
                    "id": "walk_study",
                    "name": "Entry to desk nook",
                    "start_mm": [1400, 900],
                    "end_mm": [3600, 1200],
                    "width_mm": 800,
                    "uncertainty_mm": 20,
                }
            ],
        }
        result = optimise_layout(l_spec, max_candidates=20)
        self.assertEqual(result["optimised"]["routes"]["walk_study"]["status"], "fits")
        # Confirm bookcase footprint corners remain strictly inside the L-polygon
        opt_house = parse_house_spec(result["best_spec"])
        room = opt_house.rooms[0]
        from room_by_room.parametric import geometry as geom

        for item in opt_house.furniture:
            for pt in item.footprint_mm:
                self.assertTrue(
                    geom.point_in_polygon(pt, room.polygon_mm),
                    f"Corner {pt} of {item.id} escaped the L-shaped room polygon",
                )

    def test_already_optimal_accessible_bathroom_stays_clean(self):
        spec = _load_demo("accessible-bathroom.json")
        result = optimise_layout(spec, max_candidates=16)
        self.assertEqual(result["optimised"]["livability_score"], 100)
        self.assertTrue(result["optimised"]["all_journeys_fit"])
        # Fixed fixtures untouched
        base_furn = _furniture_by_id(spec)
        best_furn = _furniture_by_id(result["best_spec"])
        for fid in ("shower_1", "bath_1", "wc_1"):
            self.assertEqual(best_furn[fid]["centre_mm"], base_furn[fid]["centre_mm"])

    def test_invalid_arguments_raise_value_error(self):
        spec = _load_demo("maple-cottage.json")
        with self.assertRaises(ValueError):
            optimise_layout(spec, max_candidates=0)
        with self.assertRaises(ValueError):
            optimise_layout("not a dict")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            render_optimisation_svg({"invalid": True})


class HygieneAndDeterminismSourceTests(unittest.TestCase):
    def test_zero_em_dashes_in_owned_files(self):
        for path in OWNED_FILES:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Forbidden em dash found in {path}")

    def test_no_random_import_and_clean_top_level_imports(self):
        stdlib_names = set(sys.stdlib_module_names)
        opt_path = ROOT / "room_by_room" / "optimiser.py"
        tree = ast.parse(opt_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotEqual(alias.name.split(".")[0], "random", "Optimiser must be 100% deterministic")
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotEqual(node.module.split(".")[0], "random", "Optimiser must be 100% deterministic")

        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, stdlib_names | {"room_by_room"})
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertIn(top, stdlib_names | {"room_by_room"})


if __name__ == "__main__":
    unittest.main()
