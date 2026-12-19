"""Comprehensive tests for the pure-Python MEP pre-check engine (`room_by_room.mep`)."""

from __future__ import annotations

import ast
import copy
import json
import math
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

from room_by_room.mep import (
    MEP_CAVEAT,
    analyse_mep,
    render_mep_svg,
)

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "examples" / "parametric-demo"
DEMO_FILES = [
    "maple-cottage.json",
    "maple-cottage-fixed.json",
    "willow-terrace.json",
    "brooklyn-brownstone.json",
    "studio-flat-loft.json",
    "accessible-bathroom.json",
]

OWNED_FILES = [
    ROOT / "room_by_room" / "mep.py",
    ROOT / "tests" / "test_mep.py",
]

BRAND_COLOURS = ("#f6f3eb", "#163c32", "#1f332c", "#205d48", "#c88a3b", "#a6462b")


def _load_demo(filename: str) -> dict:
    return json.loads((DEMO_DIR / filename).read_text(encoding="utf-8"))


def _assert_valid_mep_svg(test_case: unittest.TestCase, svg_text: str, house_name: str) -> ET.Element:
    test_case.assertTrue(svg_text.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
    test_case.assertNotIn("\u2014", svg_text, "SVG must not contain em dashes.")
    root = ET.fromstring(svg_text)
    test_case.assertTrue(root.tag.endswith("svg"))
    test_case.assertIn(house_name, svg_text)
    for colour in BRAND_COLOURS:
        test_case.assertIn(colour, svg_text, f"Brand colour {colour} missing from MEP SVG.")
    return root


class DemoSpecsMepTests(unittest.TestCase):
    def test_all_six_demo_specs_analyse_and_render_valid_svgs(self):
        reports: dict[str, dict] = {}
        for filename in DEMO_FILES:
            spec = _load_demo(filename)
            rep_a = analyse_mep(spec)
            rep_b = analyse_mep(spec)
            self.assertEqual(rep_a, rep_b, f"Non-deterministic MEP report for {filename}")
            reports[filename] = rep_a

            # Verify top-level contract and caveat
            self.assertEqual(rep_a["house_name"], spec["house_name"])
            self.assertEqual(rep_a["caveat"], MEP_CAVEAT)
            self.assertIn("electrician", rep_a["caveat"].lower())
            self.assertIn("plumber", rep_a["caveat"].lower())
            self.assertIn("never replace", rep_a["caveat"].lower())
            for section in ("summary", "lighting", "electrical", "plumbing", "ventilation", "advisories", "plan_geometry"):
                self.assertIn(section, rep_a)

            # Verify zero em dashes in JSON payload
            self.assertNotIn("\u2014", json.dumps(rep_a, ensure_ascii=False))

            # Every room achieves at least its ambient target illuminance
            for lr in rep_a["lighting"]["rooms"]:
                self.assertGreaterEqual(lr["delivered_lumens"], lr["required_lumens"])
                self.assertGreaterEqual(lr["achieved_lux"], lr["target_ambient_lux"])
                self.assertGreater(lr["ambient_load_w"], 0.0)

            # Render and validate XML SVG
            svg = render_mep_svg(rep_a)
            _assert_valid_mep_svg(self, svg, spec["house_name"])

        # --- Specific checks: accessible-bathroom.json ---
        acc = reports["accessible-bathroom.json"]
        self.assertEqual(len(acc["lighting"]["rooms"]), 1)
        acc_light = acc["lighting"]["rooms"][0]
        self.assertEqual(acc_light["target_ambient_lux"], 200)
        self.assertEqual(acc_light["kelvin"], "3000K")
        self.assertEqual(acc_light["ip_rating"], "IP44+")
        expected_lm = int(math.ceil((9.52 * 200.0) / (0.65 * 0.80)))
        self.assertEqual(acc_light["required_lumens"], expected_lm)

        # Wet zones: Zone 0, Zone 1, Zone 2 + 3.0 m socket prohibition
        self.assertEqual(len(acc["electrical"]["wet_zones"]), 1)
        acc_wz = acc["electrical"]["wet_zones"][0]
        self.assertTrue(acc_wz["standard_13a_sockets_prohibited"])
        self.assertLess(acc_wz["max_distance_from_zone1_mm"], 3000.0)
        self.assertEqual(acc_wz["shaver_supply_standard"], "BS EN 61558-2-5")
        self.assertIn("BS EN 61558-2-5", acc_wz["socket_rule_summary"])
        wz_assets = {fz["asset"] for fz in acc_wz["fixtures"]}
        self.assertEqual(wz_assets, {"walk_in_shower", "bathtub"})
        for fz in acc_wz["fixtures"]:
            self.assertEqual(fz["zone_0"]["min_ip"], "IPX7")
            self.assertEqual(fz["zone_1"]["min_ip"], "IPX4")
            self.assertEqual(fz["zone_1"]["height_mm"], 2250.0)
            self.assertEqual(fz["zone_2"]["min_ip"], "IPX4")
            self.assertEqual(fz["zone_2"]["offset_mm"], 600.0)
            self.assertGreaterEqual(len(fz["zone_2"]["polygon_mm"]), 3)

        # Bathroom sockets = 0, shaver unit = 1, heated towel rail FCU detected
        self.assertEqual(acc["electrical"]["total_double_sockets"], 0)
        self.assertEqual(acc["electrical"]["total_shaver_units"], 1)
        acc_ckts = acc["electrical"]["dedicated_circuits"]
        self.assertTrue(any(c["asset"] == "towel_rail" and c["kind"] == "fcu_spur" for c in acc_ckts))

        # Plumbing: WC (110 mm) + shower + bath + vanity (40 mm)
        acc_plumb = {f["asset"]: f for f in acc["plumbing"]["fixtures"]}
        self.assertEqual(set(acc_plumb.keys()), {"walk_in_shower", "bathtub", "vanity_unit", "toilet"})
        self.assertEqual(acc_plumb["toilet"]["pipe_diameter_mm"], 110)
        self.assertEqual(acc_plumb["toilet"]["min_fall_ratio"], "1:40 to 1:80")
        self.assertEqual(acc_plumb["walk_in_shower"]["pipe_diameter_mm"], 40)
        self.assertEqual(acc_plumb["walk_in_shower"]["min_fall_ratio"], "1:40")
        self.assertEqual(acc_plumb["vanity_unit"]["pipe_diameter_mm"], 40)
        self.assertEqual(acc["plumbing"]["warning_count"], 0)

        # Ventilation: 15 l/s (32 CFM) intermittent or 8 l/s continuous
        acc_vent = acc["ventilation"]["rooms"][0]
        self.assertEqual(acc_vent["ventilation_role"], "bathroom")
        self.assertEqual(acc_vent["intermittent_extract_ls"], 15.0)
        self.assertEqual(acc_vent["intermittent_extract_cfm"], 32)
        self.assertEqual(acc_vent["continuous_extract_ls"], 8.0)

        # Verify accessible-bathroom SVG shows wet-zone callout
        acc_svg = render_mep_svg(acc)
        self.assertIn("Z0/Z1 IPX4+", acc_svg)
        self.assertIn("BS EN 61558-2-5", acc_svg)

        # --- Specific checks: brooklyn-brownstone.json ---
        bk = reports["brooklyn-brownstone.json"]
        bk_lights = {r["room_id"]: r for r in bk["lighting"]["rooms"]}
        self.assertEqual(bk_lights["living"]["target_ambient_lux"], 150)
        self.assertEqual(bk_lights["living"]["kelvin"], "2700K")
        self.assertEqual(bk_lights["dining"]["target_ambient_lux"], 150)
        self.assertEqual(bk_lights["dining"]["pendant_count"], 1)
        self.assertEqual(bk_lights["kitchen"]["target_ambient_lux"], 300)
        self.assertEqual(bk_lights["kitchen"]["target_task_lux"], 500)
        self.assertEqual(bk_lights["kitchen"]["kelvin"], "3000K-4000K")
        self.assertEqual(bk_lights["kitchen"]["pendant_count"], 2)
        expected_bk_kitchen_lm = int(math.ceil((17.76 * 300.0) / (0.65 * 0.80)))
        self.assertEqual(bk_lights["kitchen"]["required_lumens"], expected_bk_kitchen_lm)

        # Electrical: range_cooker dedicated circuit, oven circuit, fridge FCU
        bk_ckts = bk["electrical"]["dedicated_circuits"]
        self.assertTrue(any(c["asset"] == "range_cooker" and c["kind"] == "dedicated_circuit" for c in bk_ckts))
        self.assertTrue(any(c["asset"] == "kitchen_tall_unit" and c["kind"] == "dedicated_circuit" for c in bk_ckts))
        self.assertTrue(any(c["asset"] == "fridge_freezer" and c["kind"] == "fcu_spur" for c in bk_ckts))
        self.assertGreaterEqual(bk["electrical"]["total_double_sockets"], 14)

        # Plumbing: kitchen_sink_unit
        self.assertEqual(len(bk["plumbing"]["fixtures"]), 1)
        self.assertEqual(bk["plumbing"]["fixtures"][0]["asset"], "kitchen_sink_unit")
        self.assertEqual(bk["plumbing"]["fixtures"][0]["pipe_diameter_mm"], 40)

        # Ventilation: kitchen 30 l/s (64 CFM) at hob / 60 l/s (127 CFM) elsewhere
        bk_vent = {r["room_id"]: r for r in bk["ventilation"]["rooms"]}
        self.assertEqual(bk_vent["kitchen"]["intermittent_extract_ls"], 30.0)
        self.assertEqual(bk_vent["kitchen"]["intermittent_extract_cfm"], 64)
        self.assertEqual(bk_vent["kitchen"]["intermittent_alt_extract_ls"], 60.0)
        self.assertEqual(bk_vent["kitchen"]["intermittent_alt_extract_cfm"], 127)

        # --- Specific checks: maple-cottage, willow-terrace, studio-flat-loft ---
        mc = reports["maple-cottage.json"]
        self.assertEqual(mc["lighting"]["rooms"][0]["target_ambient_lux"], 300)
        self.assertEqual(mc["lighting"]["rooms"][0]["pendant_count"], 1)
        self.assertEqual(mc["ventilation"]["rooms"][0]["intermittent_extract_ls"], 30.0)
        self.assertTrue(any(c["asset"] == "fridge" and c["kind"] == "fcu_spur" for c in mc["electrical"]["dedicated_circuits"]))
        self.assertTrue(any(c["asset"] == "kitchen_run" and c["kind"] == "dedicated_circuit" for c in mc["electrical"]["dedicated_circuits"]))

        wt = reports["willow-terrace.json"]
        self.assertEqual(len(wt["lighting"]["rooms"]), 3)
        self.assertEqual(wt["plumbing"]["fixtures"][0]["asset"], "kitchen_run")
        self.assertAlmostEqual(wt["plumbing"]["fixtures"][0]["straight_line_mm"], 325.0, delta=2.0)

        st = reports["studio-flat-loft.json"]
        self.assertEqual(st["ventilation"]["rooms"][0]["ventilation_role"], "kitchen")
        self.assertEqual(st["ventilation"]["rooms"][0]["intermittent_extract_ls"], 30.0)
        self.assertTrue(any("desk" in n.lower() for n in st["lighting"]["rooms"][0]["task_notes"]))
        self.assertTrue(any(c["asset"] == "kitchen_base_unit" and c["kind"] == "dedicated_circuit" for c in st["electrical"]["dedicated_circuits"]))


class SyntheticEngineeringEdgeCaseTests(unittest.TestCase):
    def test_long_waste_run_over_4m_triggers_plumbing_warning_and_invert_drop(self):
        # Kitchen sink placed far from declared soil_stack_mm -> > 4.0 m run
        spec = copy.deepcopy(_load_demo("brooklyn-brownstone.json"))
        spec["soil_stack_mm"] = [4800, 6000]  # kitchen_sink_1 is at [1150, 9290]
        # Straight-line = hypot(3650, -3290) = 4,913.9 mm; orthogonal = 3650 + 3290 = 6,940.0 mm
        rep = analyse_mep(spec)

        self.assertTrue(rep["plumbing"]["soil_stack_declared"])
        self.assertEqual(rep["plumbing"]["soil_stack_mm"], [4800.0, 6000.0])
        self.assertEqual(rep["plumbing"]["warning_count"], 1)
        self.assertEqual(rep["summary"]["overall_status"], "warning")

        sink_pf = rep["plumbing"]["fixtures"][0]
        self.assertEqual(sink_pf["fixture_id"], "kitchen_sink_1")
        self.assertEqual(sink_pf["target_source"], "declared_soil_stack")
        self.assertAlmostEqual(sink_pf["straight_line_mm"], math.hypot(3650.0, 3290.0), delta=1.0)
        self.assertAlmostEqual(sink_pf["orthogonal_run_mm"], 6940.0, delta=1.0)
        self.assertGreater(sink_pf["design_run_m"], 4.0)
        self.assertTrue(sink_pf["long_run_flag"])
        self.assertEqual(sink_pf["status"], "warning")
        # 6.94 m * 25 mm/m (1:40) = 173.5 mm required invert drop
        self.assertAlmostEqual(sink_pf["required_invert_drop_mm"], 173.5, delta=0.5)
        self.assertIn("anti-syphon", sink_pf["advisory"].lower())
        self.assertIn("50 mm", sink_pf["advisory"].lower())

        # SVG renders SVP marker and LONG RUN warning cleanly
        svg = render_mep_svg(rep)
        _assert_valid_mep_svg(self, svg, spec["house_name"])
        self.assertIn("SVP", svg)
        self.assertIn("LONG RUN", svg)

    def test_long_wc_soil_run_over_6m_and_central_island_without_soil_stack(self):
        spec = {
            "schema_version": 1,
            "house_name": "Deep Plan Loft",
            "market": "UK",
            "units": "metric",
            "soil_stack_mm": [0, 0],
            "rooms": [
                {"id": "hall", "name": "Hallway", "category": "hallway", "rect_mm": [0, 0, 2000, 4000]},
                {"id": "bath", "name": "Rear Bathroom", "category": "bathroom", "rect_mm": [2000, 0, 7500, 4000]},
            ],
            "furniture": [
                {
                    "id": "wc_far",
                    "name": "Far wall WC",
                    "asset": "toilet",
                    "room": "bath",
                    "centre_mm": [7100, 3500],
                    "size_mm": [400, 680, 800],
                    "yaw_deg": 90,
                },
                {
                    "id": "dw_1",
                    "name": "Integrated dishwasher",
                    "asset": "dishwasher",
                    "room": "bath",
                    "centre_mm": [4500, 2000],
                    "size_mm": [600, 600, 850],
                    "yaw_deg": 0,
                },
            ],
        }
        rep = analyse_mep(spec)
        by_id = {f["fixture_id"]: f for f in rep["plumbing"]["fixtures"]}
        wc = by_id["wc_far"]
        # Orthogonal = 7100 + 3500 = 10,600 mm = 10.6 m > 6.0 m
        self.assertTrue(wc["long_run_flag"])
        self.assertEqual(wc["pipe_diameter_mm"], 110)
        self.assertAlmostEqual(wc["required_invert_drop_min_mm"], 10.6 * 12.5, delta=0.5)
        self.assertAlmostEqual(wc["required_invert_drop_mm"], 10.6 * 25.0, delta=0.5)
        self.assertTrue(by_id["dw_1"]["long_run_flag"])
        self.assertTrue(any(c["asset"] == "dishwasher" and c["kind"] == "fcu_spur" for c in rep["electrical"]["dedicated_circuits"]))

    def test_bathroom_socket_exclusion_prohibited_vs_large_bathroom_permitted(self):
        # 1. Compact bathroom (< 3.0 m from shower edge) -> sockets strictly prohibited
        compact = {
            "schema_version": 1,
            "house_name": "Compact En-Suite",
            "market": "UK",
            "ceiling_mm": 2150,
            "rooms": [
                {"id": "ensuite", "name": "En-Suite", "category": "bathroom", "rect_mm": [0, 0, 2400, 2000]}
            ],
            "furniture": [
                {
                    "id": "shw_1",
                    "name": "Corner shower",
                    "asset": "walk_in_shower",
                    "room": "ensuite",
                    "centre_mm": [500, 1550],
                    "size_mm": [1000, 900, 2050],
                    "yaw_deg": 180,
                }
            ],
        }
        rep_c = analyse_mep(compact)
        wz_c = rep_c["electrical"]["wet_zones"][0]
        self.assertTrue(wz_c["standard_13a_sockets_prohibited"])
        self.assertIn("PROHIBITED", wz_c["socket_rule_summary"])
        self.assertIn("BS EN 61558-2-5", wz_c["socket_rule_summary"])
        self.assertEqual(rep_c["electrical"]["total_double_sockets"], 0)
        self.assertEqual(rep_c["electrical"]["total_shaver_units"], 1)
        # Low ceiling (2,150 mm <= 2,250 mm) triggers Zone 1 IP65 advisory and windowless extract advisory
        self.assertTrue(any(a["discipline"] == "lighting" for a in rep_c["advisories"]))
        self.assertTrue(any(a["discipline"] == "ventilation" for a in rep_c["advisories"]))
        self.assertTrue(any(a["discipline"] == "electrical" for a in rep_c["advisories"]))

        # 2. Large 5.5 m x 4.0 m luxury bathroom -> corner > 3.0 m from Zone 1 edge
        large = {
            "schema_version": 1,
            "house_name": "Principal Bathroom Suite",
            "market": "UK",
            "rooms": [
                {"id": "master_bath", "name": "Master Bathroom", "category": "bathroom", "rect_mm": [0, 0, 5500, 4000]}
            ],
            "furniture": [
                {
                    "id": "shw_1",
                    "name": "Walk-in shower",
                    "asset": "walk_in_shower",
                    "room": "master_bath",
                    "centre_mm": [600, 3550],
                    "size_mm": [1200, 900, 2050],
                    "yaw_deg": 180,
                }
            ],
        }
        rep_l = analyse_mep(large)
        wz_l = rep_l["electrical"]["wet_zones"][0]
        self.assertFalse(wz_l["standard_13a_sockets_prohibited"])
        self.assertGreaterEqual(wz_l["max_distance_from_zone1_mm"], 3000.0)
        self.assertEqual(rep_l["summary"]["bathroom_sockets_prohibited_rooms"], [])

    def test_all_room_category_benchmarks_and_utility_ventilation(self):
        spec = {
            "schema_version": 1,
            "house_name": "Multi-Category Test Home",
            "market": "UK",
            "rooms": [
                {"id": "bed", "name": "Main Bedroom", "category": "bedroom", "rect_mm": [0, 0, 4000, 3500]},
                {"id": "study", "name": "Home Study", "category": "study", "rect_mm": [4000, 0, 7000, 3500]},
                {"id": "hall", "name": "Hallway", "category": "hallway", "rect_mm": [0, 3500, 4000, 5000]},
                {"id": "util", "name": "Utility Room", "category": "utility", "rect_mm": [4000, 3500, 7000, 5000]},
            ],
            "furniture": [
                {
                    "id": "study_desk",
                    "name": "Study desk",
                    "asset": "desk",
                    "room": "study",
                    "centre_mm": [5500, 1750],
                    "size_mm": [1400, 700, 740],
                    "yaw_deg": 0,
                },
                {
                    "id": "bed_1",
                    "name": "Double bed",
                    "asset": "double_bed",
                    "room": "bed",
                    "centre_mm": [2000, 1750],
                    "size_mm": [1600, 2000, 1080],
                    "yaw_deg": 0,
                },
            ],
        }
        rep = analyse_mep(spec)
        lmap = {r["room_id"]: r for r in rep["lighting"]["rooms"]}
        self.assertEqual(lmap["bed"]["target_ambient_lux"], 100)
        self.assertEqual(lmap["bed"]["kelvin"], "2700K")
        self.assertEqual(lmap["study"]["target_ambient_lux"], 400)
        self.assertEqual(lmap["study"]["kelvin"], "3500K-4000K")
        self.assertEqual(lmap["hall"]["target_ambient_lux"], 100)
        self.assertEqual(lmap["hall"]["kelvin"], "2700K")
        self.assertEqual(lmap["util"]["target_ambient_lux"], 200)

        vmap = {r["room_id"]: r for r in rep["ventilation"]["rooms"]}
        self.assertEqual(vmap["util"]["ventilation_role"], "utility")
        self.assertEqual(vmap["util"]["intermittent_extract_ls"], 30.0)
        self.assertEqual(vmap["bed"]["ventilation_role"], "habitable")

        svg = render_mep_svg(rep)
        _assert_valid_mep_svg(self, svg, spec["house_name"])

    def test_validation_errors(self):
        spec = copy.deepcopy(_load_demo("accessible-bathroom.json"))
        spec["soil_stack_mm"] = [100]
        with self.assertRaises(ValueError):
            analyse_mep(spec)

        spec["soil_stack_mm"] = [100, float("nan")]
        with self.assertRaises(ValueError):
            analyse_mep(spec)

        with self.assertRaises(ValueError):
            render_mep_svg({})


class HygieneAndZeroDependencyTests(unittest.TestCase):
    def test_zero_third_party_imports_anywhere_in_mep_ast(self):
        stdlib_names = set(sys.stdlib_module_names)
        allowed = stdlib_names | {"room_by_room"}
        mep_path = ROOT / "room_by_room" / "mep.py"
        tree = ast.parse(mep_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, allowed, f"Third-party import {top!r} forbidden in {mep_path}")
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(top, allowed, f"Third-party import {top!r} forbidden in {mep_path}")

    def test_zero_em_dashes_in_all_owned_files(self):
        for path in OWNED_FILES:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Forbidden em dash found in {path}")


if __name__ == "__main__":
    unittest.main()
