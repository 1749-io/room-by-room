"""Comprehensive tests for Room by Room ergonomics auditor and renovation pricing."""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

from room_by_room.ergonomics import (
    ERGONOMICS_CAVEAT,
    audit_ergonomics,
    render_ergonomics_svg,
)
from room_by_room.pricing import (
    PRICING_DATE,
    estimate_renovation_budget,
    render_budget_svg,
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

EXPECTED_CHECK_IDS = [
    "furniture_overlaps",
    "door_clear_width",
    "door_swing_clearance",
    "kitchen_work_triangle",
    "kitchen_aisle_clearance",
    "dining_chair_pullback",
    "living_coffee_table_reach",
    "bedroom_bed_access",
    "bathroom_clearances",
    "glazing_ratio_and_overheating",
]

OWNED_FILES = [
    ROOT / "room_by_room" / "ergonomics.py",
    ROOT / "room_by_room" / "pricing.py",
    ROOT / "tests" / "test_ergonomics_and_pricing.py",
]


def _load_demo(filename: str) -> dict:
    return json.loads((DEMO_DIR / filename).read_text(encoding="utf-8"))


def _check_map(report: dict) -> dict[str, dict]:
    return {c["id"]: c for c in report["checks"]}


def _assert_valid_svg(test_case: unittest.TestCase, svg_text: str) -> ET.Element:
    test_case.assertTrue(svg_text.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
    test_case.assertNotIn("\u2014", svg_text, "SVG output must not contain em dashes.")
    root = ET.fromstring(svg_text)
    test_case.assertTrue(root.tag.endswith("svg"))
    for colour in ("#f6f3eb", "#163c32", "#1f332c", "#205d48", "#c88a3b", "#a6462b"):
        test_case.assertIn(colour, svg_text, f"Brand colour {colour} missing from SVG.")
    return root


class ErgonomicsAuditTests(unittest.TestCase):
    def test_all_six_demo_specs_audit_and_render_deterministically(self):
        reports: dict[str, dict] = {}
        for filename in DEMO_FILES:
            spec = _load_demo(filename)
            report_a = audit_ergonomics(spec)
            report_b = audit_ergonomics(spec)
            self.assertEqual(report_a, report_b, f"Non-deterministic report for {filename}")
            reports[filename] = report_a

            # Verify top-level contract
            self.assertEqual(report_a["house_name"], spec["house_name"])
            self.assertGreaterEqual(report_a["livability_score"], 0)
            self.assertLessEqual(report_a["livability_score"], 100)
            self.assertEqual(report_a["caveat"], ERGONOMICS_CAVEAT)
            self.assertEqual([c["id"] for c in report_a["checks"]], EXPECTED_CHECK_IDS)

            counts = report_a["summary_counts"]
            self.assertEqual(sum(counts.values()), len(EXPECTED_CHECK_IDS))
            for chk in report_a["checks"]:
                self.assertIn(chk["status"], {"pass", "advisory", "fail", "not_applicable"})
                for key in ("id", "title", "status", "measured_mm", "target", "finding", "recommendation"):
                    self.assertIn(key, chk)

            # Verify zero em dashes in JSON payload
            self.assertNotIn("\u2014", json.dumps(report_a, ensure_ascii=False))

            # Verify SVG scorecard
            svg = render_ergonomics_svg(report_a)
            _assert_valid_svg(self, svg)
            self.assertIn(spec["house_name"], svg)

            # Verify Shapely vs pure-Python fallback parity
            report_pure = audit_ergonomics(spec, use_shapely=False)
            self.assertEqual(
                report_a["livability_score"],
                report_pure["livability_score"],
                f"Shapely vs pure-Python score mismatch for {filename}",
            )
            for cs, cp in zip(report_a["checks"], report_pure["checks"]):
                self.assertEqual(cs["status"], cp["status"], f"Engine mismatch on {filename}:{cs['id']}")
                if cs["measured_mm"] is not None and cp["measured_mm"] is not None:
                    self.assertAlmostEqual(
                        cs["measured_mm"],
                        cp["measured_mm"],
                        delta=20.0,
                        msg=f"Measured mm drift on {filename}:{cs['id']}",
                    )

        # Domain-specific assertions across the 6 real demo specs
        acc = _check_map(reports["accessible-bathroom.json"])
        self.assertEqual(reports["accessible-bathroom.json"]["livability_score"], 100)
        self.assertEqual(acc["door_clear_width"]["status"], "pass")
        self.assertTrue(acc["door_clear_width"]["details"]["meets_accessible_width"])
        self.assertEqual(acc["bathroom_clearances"]["status"], "pass")
        self.assertGreaterEqual(acc["bathroom_clearances"]["measured_mm"], 1500.0)
        self.assertEqual(acc["furniture_overlaps"]["status"], "pass")

        willow = _check_map(reports["willow-terrace.json"])
        self.assertEqual(willow["kitchen_aisle_clearance"]["status"], "pass")
        self.assertAlmostEqual(willow["kitchen_aisle_clearance"]["measured_mm"], 1200.0, delta=2.0)
        self.assertEqual(willow["dining_chair_pullback"]["status"], "pass")
        self.assertEqual(willow["glazing_ratio_and_overheating"]["status"], "advisory")
        self.assertTrue(willow["glazing_ratio_and_overheating"]["details"]["triggers_thermal_review"])

        brooklyn = _check_map(reports["brooklyn-brownstone.json"])
        self.assertEqual(brooklyn["door_clear_width"]["status"], "pass")
        self.assertEqual(brooklyn["living_coffee_table_reach"]["status"], "pass")
        self.assertAlmostEqual(brooklyn["living_coffee_table_reach"]["measured_mm"], 470.0, delta=2.0)
        self.assertNotEqual(brooklyn["kitchen_work_triangle"]["status"], "not_applicable")
        self.assertGreater(brooklyn["kitchen_work_triangle"]["measured_mm"], 3500.0)

        studio = _check_map(reports["studio-flat-loft.json"])
        self.assertEqual(studio["bedroom_bed_access"]["status"], "pass")
        self.assertGreaterEqual(studio["bedroom_bed_access"]["measured_mm"], 600.0)
        self.assertEqual(studio["living_coffee_table_reach"]["status"], "pass")
        self.assertAlmostEqual(studio["living_coffee_table_reach"]["measured_mm"], 430.0, delta=2.0)

        # Maple Cottage Before vs After rearrangement improves ergonomic score and cuts failing chairs
        self.assertGreater(
            reports["maple-cottage-fixed.json"]["livability_score"],
            reports["maple-cottage.json"]["livability_score"],
        )
        mc_before_chairs = _check_map(reports["maple-cottage.json"])["dining_chair_pullback"]["details"]["failing_count"]
        mc_after_chairs = _check_map(reports["maple-cottage-fixed.json"])["dining_chair_pullback"]["details"]["failing_count"]
        self.assertGreater(mc_before_chairs, mc_after_chairs)

    def test_synthetic_overlapping_furniture_failure_and_overhead_exclusion(self):
        spec = _load_demo("studio-flat-loft.json")
        # Rug and pendant already overlap floor-standing items in studio-flat-loft -> must pass cleanly
        base_report = audit_ergonomics(spec)
        self.assertEqual(_check_map(base_report)["furniture_overlaps"]["status"], "pass")

        # Now move coffee table directly on top of the sofa
        broken = copy.deepcopy(spec)
        for item in broken["furniture"]:
            if item["id"] == "studio_coffee_table":
                item["centre_mm"] = [3500, 700]
        report = audit_ergonomics(broken)
        chk = _check_map(report)["furniture_overlaps"]
        self.assertEqual(chk["status"], "fail")
        self.assertGreaterEqual(len(chk["details"]["collisions"]), 1)

        # Verify pure-Python engine detects the same collision
        report_pure = audit_ergonomics(broken, use_shapely=False)
        self.assertEqual(_check_map(report_pure)["furniture_overlaps"]["status"], "fail")

    def test_synthetic_narrow_650mm_door_failure(self):
        spec = _load_demo("accessible-bathroom.json")
        spec["openings"][0]["width_mm"] = 650
        report = audit_ergonomics(spec)
        chk = _check_map(report)["door_clear_width"]
        self.assertEqual(chk["status"], "fail")
        self.assertEqual(chk["measured_mm"], 650.0)
        self.assertFalse(chk["details"]["meets_accessible_width"])

    def test_synthetic_blocked_door_swing_failure(self):
        spec = _load_demo("maple-cottage.json")
        # Hallway door swings inward from west wall x=0..838, y=320..1158; drop sideboard inside sweep
        for item in spec["furniture"]:
            if item["id"] == "sideboard_1":
                item["centre_mm"] = [500, 750]
                item["yaw_deg"] = 0
        report = audit_ergonomics(spec)
        chk = _check_map(report)["door_swing_clearance"]
        self.assertEqual(chk["status"], "fail")
        self.assertEqual(chk["measured_mm"], 0.0)
        self.assertTrue(any(h["item_id"] == "sideboard_1" for h in chk["details"]["blocked_swings"]))

        # Pure-Python fallback must agree
        report_pure = audit_ergonomics(spec, use_shapely=False)
        self.assertEqual(_check_map(report_pure)["door_swing_clearance"]["status"], "fail")

    def test_synthetic_cramped_kitchen_island_aisle_failure(self):
        spec = _load_demo("willow-terrace.json")
        # Kitchen run is at y in [3750, 4400]; move island (depth 900) to y=2500 -> top at 2950 -> 800 mm aisle
        for item in spec["furniture"]:
            if item["id"] == "kitchen_island_1":
                item["centre_mm"] = [1950, 2500]
        report = audit_ergonomics(spec)
        chk = _check_map(report)["kitchen_aisle_clearance"]
        self.assertEqual(chk["status"], "fail")
        self.assertAlmostEqual(chk["measured_mm"], 800.0, delta=2.0)

        # Single-cook advisory band (1,100 mm)
        for item in spec["furniture"]:
            if item["id"] == "kitchen_island_1":
                item["centre_mm"] = [1950, 2200]  # top at 2650 -> 1100 mm aisle
        report_adv = audit_ergonomics(spec)
        chk_adv = _check_map(report_adv)["kitchen_aisle_clearance"]
        self.assertEqual(chk_adv["status"], "advisory")
        self.assertAlmostEqual(chk_adv["measured_mm"], 1100.0, delta=2.0)

    def test_synthetic_bathroom_wc_failure_and_compact_inward_advisory(self):
        # Compact 2.0 m x 1.8 m bathroom with inward door and small turning circle -> advisory
        compact_spec = {
            "schema_version": 1,
            "house_name": "Compact En-Suite",
            "market": "UK",
            "rooms": [
                {"id": "ensuite", "name": "En-Suite", "category": "bathroom", "rect_mm": [0, 0, 2000, 1800]}
            ],
            "openings": [
                {
                    "id": "ensuite_door",
                    "name": "En-suite door",
                    "kind": "door",
                    "door_type": "hinged",
                    "room": "ensuite",
                    "wall": "south",
                    "offset_mm": 100,
                    "width_mm": 762,
                    "swing": "inward",
                },
                {
                    "id": "tiny_win",
                    "name": "Small window",
                    "kind": "window",
                    "room": "ensuite",
                    "wall": "north",
                    "offset_mm": 700,
                    "width_mm": 400,
                    "height_mm": 500,
                    "sill_mm": 1300,
                },
            ],
            "furniture": [
                {
                    "id": "wc_1",
                    "name": "Close-coupled WC",
                    "asset": "toilet",
                    "room": "ensuite",
                    "centre_mm": [1620, 1100],
                    "size_mm": [400, 680, 800],
                    "yaw_deg": 90,
                }
            ],
        }
        rep = audit_ergonomics(compact_spec)
        cmap = _check_map(rep)
        self.assertEqual(cmap["bathroom_clearances"]["status"], "advisory")
        self.assertLess(cmap["bathroom_clearances"]["measured_mm"], 1500.0)
        # 0.2 m2 window / 3.6 m2 floor = 5.6% -> low daylight advisory
        self.assertEqual(cmap["glazing_ratio_and_overheating"]["status"], "advisory")
        self.assertFalse(cmap["glazing_ratio_and_overheating"]["details"]["triggers_thermal_review"])

        # Push WC within 100 mm of north wall -> side clearance < 200 mm -> fail
        cramped_wc = copy.deepcopy(compact_spec)
        cramped_wc["furniture"][0]["centre_mm"] = [1620, 1520]  # north edge at 1720 -> 80 mm side gap
        rep_fail = audit_ergonomics(cramped_wc)
        self.assertEqual(_check_map(rep_fail)["bathroom_clearances"]["status"], "fail")

    def test_synthetic_ideal_work_triangle_and_tight_bed_and_sofa(self):
        spec = {
            "schema_version": 1,
            "house_name": "Ergonomic Test Loft",
            "market": "UK",
            "rooms": [
                {"id": "main", "name": "Main Space", "category": "living", "rect_mm": [0, 0, 6000, 5000]}
            ],
            "openings": [
                {
                    "id": "main_door",
                    "name": "Main door",
                    "kind": "door",
                    "door_type": "hinged",
                    "room": "main",
                    "wall": "west",
                    "offset_mm": 200,
                    "width_mm": 900,
                    "swing": "outward",
                },
                {
                    "id": "win_1",
                    "name": "Main window",
                    "kind": "window",
                    "room": "main",
                    "wall": "south",
                    "offset_mm": 1200,
                    "width_mm": 3000,
                    "height_mm": 1500,
                    "sill_mm": 800,
                },
            ],
            "furniture": [
                {
                    "id": "sink_1",
                    "name": "Kitchen sink",
                    "asset": "kitchen_sink_unit",
                    "room": "main",
                    "centre_mm": [1500, 4680],
                    "size_mm": [1000, 620, 900],
                    "yaw_deg": 180,
                },
                {
                    "id": "cooker_1",
                    "name": "Range cooker",
                    "asset": "range_cooker",
                    "room": "main",
                    "centre_mm": [3300, 4680],
                    "size_mm": [900, 620, 920],
                    "yaw_deg": 180,
                },
                {
                    "id": "fridge_1",
                    "name": "Fridge freezer",
                    "asset": "fridge_freezer",
                    "room": "main",
                    "centre_mm": [2400, 2800],
                    "size_mm": [650, 650, 1950],
                    "yaw_deg": 0,
                },
                {
                    "id": "bed_1",
                    "name": "Double bed",
                    "asset": "double_bed",
                    "room": "main",
                    "centre_mm": [5000, 1250],
                    "size_mm": [1500, 2000, 1050],
                    "yaw_deg": 90,
                },
                {
                    "id": "sofa_1",
                    "name": "Sofa",
                    "asset": "sofa_two_seat",
                    "room": "main",
                    "centre_mm": [1500, 600],
                    "size_mm": [1600, 840, 820],
                    "yaw_deg": 0,
                },
                {
                    "id": "coffee_1",
                    "name": "Coffee table",
                    "asset": "coffee_table",
                    "room": "main",
                    "centre_mm": [1500, 1400],
                    "size_mm": [1000, 500, 420],
                    "yaw_deg": 0,
                },
            ],
        }
        rep = audit_ergonomics(spec)
        cmap = _check_map(rep)
        self.assertEqual(cmap["kitchen_work_triangle"]["status"], "pass")
        # Bed south side has y_min = 1250 - 750 = 500 mm < 600 mm -> fail
        self.assertEqual(cmap["bedroom_bed_access"]["status"], "fail")
        # Sofa front at y=1020, coffee table south edge at y=1150 -> 130 mm < 250 mm -> fail
        self.assertEqual(cmap["living_coffee_table_reach"]["status"], "fail")


class RenovationPricingTests(unittest.TestCase):
    def _sample_packages(self, demo_spec: dict | None = None) -> list[dict]:
        pkgs: list[dict] = [
            {"type": "kitchen_refit", "area_m2": 16.0, "include_island": True, "include_appliances": True},
            {"type": "bathroom_refit", "area_m2": 7.5, "accessible_wetroom": True},
            {"type": "structural_opening", "span_m": 3.0, "load_bearing": True},
            {
                "type": "conservatory_upgrade",
                "area_m2": 13.0,
                "insulated_roof": True,
                "low_g_glazing": True,
                "external_screens": True,
                "heating_cooling": True,
            },
            {"type": "rewire_and_lighting", "area_m2": 45.0},
            {"type": "plaster_and_decorate", "area_m2": 45.0},
            {"type": "flooring", "area_m2": 32.0, "material": "engineered_oak"},
        ]
        if demo_spec is not None:
            pkgs.append({"type": "furnishing_allowance", "house_spec": demo_spec})
        else:
            pkgs.append({"type": "furnishing_allowance", "area_m2": 30.0})
        return pkgs

    def test_markets_currency_and_exact_vat_and_contingency_math(self):
        willow_spec = _load_demo("willow-terrace.json")
        expected_markets = {
            "UK": ("GBP", "£", 20.0, "all"),
            "US": ("USD", "$", 8.0, "materials"),
            "EU": ("EUR", "€", 20.0, "all"),
            "CA": ("CAD", "CA$", 13.0, "all"),
            "AU": ("AUD", "A$", 10.0, "all"),
        }

        for market, (currency, symbol, tax_pct, tax_basis) in expected_markets.items():
            report = estimate_renovation_budget(
                {
                    "project_name": f"Willow Terrace ({market})",
                    "market": market,
                    "tier": "mid_range",
                    "packages": self._sample_packages(willow_spec),
                }
            )
            self.assertEqual(report["pricing_date"], PRICING_DATE)
            self.assertEqual(report["market"], market)
            self.assertEqual(report["currency"], currency)
            self.assertEqual(report["currency_symbol"], symbol)
            self.assertEqual(report["contingency_pct"], 15.0)
            self.assertEqual(report["tax"]["tax_pct"], tax_pct)
            self.assertEqual(report["tax"]["tax_basis"], tax_basis)
            self.assertIn("never a builder quote", report["caveat"].lower())
            self.assertTrue(any("asbestos" in e.lower() for e in report["exclusions"]))
            self.assertTrue(any("underpinning" in e.lower() for e in report["exclusions"]))
            self.assertTrue(any("party wall" in e.lower() for e in report["exclusions"]))
            self.assertTrue(any("temporary accommodation" in e.lower() for e in report["exclusions"]))
            self.assertTrue(report["grand_total"]["formatted_mid"].startswith(symbol))

            # Verify exact identity equations across low, mid, high
            for bound in ("low", "mid", "high"):
                pkg_sum = round(sum(p[bound] for p in report["packages"]), 2)
                self.assertAlmostEqual(report["works_subtotal"][bound], pkg_sum, places=2)

                pre_cont = round(report["works_subtotal"][bound] + report["professional_fees"][bound], 2)
                self.assertAlmostEqual(report["pre_contingency_subtotal"][bound], pre_cont, places=2)

                expected_cont = round(pre_cont * 0.15, 2)
                self.assertAlmostEqual(report["contingency"][bound], expected_cont, places=2)

                expected_net = round(pre_cont + expected_cont, 2)
                self.assertAlmostEqual(report["net_total"][bound], expected_net, places=2)

                taxable = report["tax"]["taxable_base"][bound]
                if tax_basis == "all":
                    self.assertAlmostEqual(taxable, expected_net, places=2)
                else:
                    expected_taxable = round(
                        report["construction_subtotal"][bound] * report["tax"]["materials_tax_share"]
                        + report["furnishing_subtotal"][bound],
                        2,
                    )
                    self.assertAlmostEqual(taxable, expected_taxable, places=2)

                expected_tax = round(taxable * (tax_pct / 100.0), 2)
                self.assertAlmostEqual(report["tax"][bound], expected_tax, places=2)

                expected_grand = round(expected_net + expected_tax, 2)
                self.assertAlmostEqual(report["grand_total"][bound], expected_grand, places=2)

            # Verify low < mid < high strictly
            self.assertLess(report["grand_total"]["low"], report["grand_total"]["mid"])
            self.assertLess(report["grand_total"]["mid"], report["grand_total"]["high"])

            # Verify JSON has zero em dashes and SVG is valid
            self.assertNotIn("\u2014", json.dumps(report, ensure_ascii=False))
            svg = render_budget_svg(report)
            _assert_valid_svg(self, svg)
            self.assertIn(report["grand_total"]["formatted_mid"], svg)
            self.assertIn("2026-12", svg)

    def test_tier_monotonicity_across_markets(self):
        for market in ("UK", "US", "EU"):
            totals = {}
            for tier in ("economy", "mid_range", "bespoke"):
                rep = estimate_renovation_budget(
                    {
                        "market": market,
                        "tier": tier,
                        "packages": self._sample_packages(),
                    }
                )
                totals[tier] = rep["grand_total"]
            for bound in ("low", "mid", "high"):
                self.assertLess(
                    totals["economy"][bound],
                    totals["mid_range"][bound],
                    f"{market} {bound}: economy must be < mid_range",
                )
                self.assertLess(
                    totals["mid_range"][bound],
                    totals["bespoke"][bound],
                    f"{market} {bound}: mid_range must be < bespoke",
                )

    def test_flooring_materials_fee_toggles_and_house_spec_inference(self):
        # All 4 flooring materials supported and priced sensibly
        mat_mids = {}
        for mat in ("carpet", "lvt", "porcelain_tile", "engineered_oak"):
            rep = estimate_renovation_budget(
                {
                    "market": "UK",
                    "include_professional_fees": False,
                    "contingency_pct": 10.0,
                    "packages": [{"type": "flooring", "area_m2": 20.0, "material": mat}],
                }
            )
            self.assertEqual(rep["professional_fees"]["mid"], 0.0)
            self.assertFalse(rep["professional_fees"]["included"])
            self.assertAlmostEqual(rep["contingency"]["mid"], round(rep["works_subtotal"]["mid"] * 0.10, 2), places=2)
            mat_mids[mat] = rep["works_subtotal"]["mid"]
        self.assertLess(mat_mids["carpet"], mat_mids["lvt"])
        self.assertLess(mat_mids["lvt"], mat_mids["porcelain_tile"])
        self.assertLess(mat_mids["porcelain_tile"], mat_mids["engineered_oak"])

        # Dict-style packages with explicit furnishing override
        dict_rep = estimate_renovation_budget(
            {
                "market": "UK",
                "tier": "mid_range",
                "packages": {
                    "kitchen_refit": {"area_m2": 14.0, "include_island": False, "include_appliances": True},
                    "furnishing_allowance": {"amount": 5000.0},
                },
            }
        )
        self.assertEqual(dict_rep["furnishing_subtotal"]["mid"], 5000.0)
        self.assertEqual(len(dict_rep["packages"]), 2)
        _assert_valid_svg(self, render_budget_svg(dict_rep))

        # Room-list inference and house_spec inference
        rooms_rep = estimate_renovation_budget(
            {
                "market": "EU",
                "rooms": [
                    {"name": "Kitchen", "category": "kitchen", "area_m2": 15.0, "floor_finish": "tile"},
                    {"name": "Conservatory", "category": "conservatory", "area_m2": 12.0, "floor_finish": "terracotta"},
                ],
            }
        )
        rooms_types = {p["type"] for p in rooms_rep["packages"]}
        self.assertTrue({"kitchen_refit", "conservatory_upgrade", "rewire_and_lighting", "plaster_and_decorate", "flooring"}.issubset(rooms_types))

        acc_spec = _load_demo("accessible-bathroom.json")
        inferred = estimate_renovation_budget({"market": "UK", "house_spec": acc_spec})
        pkg_types = {p["type"] for p in inferred["packages"]}
        self.assertIn("bathroom_refit", pkg_types)
        self.assertIn("furnishing_allowance", pkg_types)
        self.assertGreater(inferred["grand_total"]["mid"], 0.0)

        # Validation errors for invalid inputs
        with self.assertRaises(ValueError):
            estimate_renovation_budget({"market": "JP", "packages": [{"type": "flooring", "area_m2": 10}]})
        with self.assertRaises(ValueError):
            estimate_renovation_budget({"market": "UK", "tier": "ultra", "packages": [{"type": "flooring", "area_m2": 10}]})
        with self.assertRaises(ValueError):
            estimate_renovation_budget({"market": "UK", "packages": [{"type": "flooring", "area_m2": 10, "material": "bamboo"}]})


class HygieneAndZeroDependencyTests(unittest.TestCase):
    def test_zero_em_dashes_in_all_owned_source_files(self):
        for path in OWNED_FILES:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Found forbidden em dash in {path}")

    def test_only_stdlib_and_room_by_room_top_level_imports(self):
        stdlib_names = set(sys.stdlib_module_names)
        for path in (ROOT / "room_by_room" / "ergonomics.py", ROOT / "room_by_room" / "pricing.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, stdlib_names | {"room_by_room"}, f"Unexpected top-level import {top} in {path}")
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        top = node.module.split(".")[0]
                        self.assertIn(top, stdlib_names | {"room_by_room"}, f"Unexpected top-level import {top} in {path}")


if __name__ == "__main__":
    unittest.main()
