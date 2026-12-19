"""Comprehensive tests for the zero-dependency architectural revision diff engine."""

from __future__ import annotations

import ast
import copy
import json
import math
from pathlib import Path
import sys
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

from room_by_room.parametric.diff import (
    DEMOLISHED_RED,
    DIFF_CAVEAT,
    MOTION_BRASS,
    NEW_GREEN,
    PAPER,
    RETAINED_GREY,
    diff_house_specs,
    render_diff_svg,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = ROOT / "examples" / "parametric-demo"
DIFF_MODULE_PATH = ROOT / "room_by_room" / "parametric" / "diff.py"
TEST_MODULE_PATH = Path(__file__).resolve()

SVG_NS = "{http://www.w3.org/2000/svg}"


def _load_demo(filename: str) -> dict:
    return json.loads((EXAMPLES_DIR / filename).read_text(encoding="utf-8-sig"))


def _assert_valid_diff_svg(tc: unittest.TestCase, svg_text: str) -> ET.Element:
    tc.assertTrue(svg_text.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
    tc.assertNotIn("\u2014", svg_text, "Generated SVG must not contain em dashes.")
    root = ET.fromstring(svg_text)
    tc.assertTrue(root.tag.endswith("svg"))
    tc.assertEqual(root.attrib.get("width"), "1280")
    tc.assertEqual(root.attrib.get("height"), "900")
    tc.assertEqual(root.attrib.get("viewBox"), "0 0 1280 900")
    tc.assertIn(PAPER, svg_text)
    tc.assertIn(RETAINED_GREY, svg_text)
    tc.assertIn(DEMOLISHED_RED, svg_text)
    tc.assertIn(NEW_GREEN, svg_text)
    tc.assertIn(MOTION_BRASS, svg_text)
    tc.assertIn("DRAWING KEY", svg_text)
    tc.assertIn("Retained", svg_text)
    tc.assertIn("Demolished / Removed", svg_text)
    tc.assertIn("New / Added", svg_text)
    tc.assertIn("Relocated + Arrow", svg_text)
    tc.assertIn(DIFF_CAVEAT, svg_text)
    return root


class MapleCottageDiffTests(unittest.TestCase):
    def setUp(self) -> None:
        self.before_path = EXAMPLES_DIR / "maple-cottage.json"
        self.after_path = EXAMPLES_DIR / "maple-cottage-fixed.json"
        self.before_spec = _load_demo("maple-cottage.json")
        self.after_spec = _load_demo("maple-cottage-fixed.json")

    def test_maple_cottage_before_vs_after_diff_and_svg(self):
        report = diff_house_specs(self.before_path, self.after_path)
        report_from_dicts = diff_house_specs(self.before_spec, self.after_spec)
        report_from_strs = diff_house_specs(str(self.before_path), json.dumps(self.after_spec))

        # Deterministic across Path, dict, path str, and JSON str inputs
        self.assertEqual(report, report_from_dicts)
        self.assertEqual(report, report_from_strs)

        # Must be 100% JSON-serialisable with zero em dashes
        serialised = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("\u2014", serialised)
        roundtrip = json.loads(serialised)
        self.assertEqual(roundtrip["house_name"], "Maple Cottage")
        self.assertEqual(roundtrip["caveat"], DIFF_CAVEAT)
        self.assertTrue(roundtrip["has_changes"])

        # Governance guard: fixed fridge and kitchen run were untouched
        self.assertTrue(report["respects_fixed_items"])
        self.assertEqual(report["fixed_item_violations"], [])

        # Rooms, walls, openings unchanged structurally
        counts = report["metrics_delta"]["change_counts"]
        self.assertEqual(counts["rooms_added"], 0)
        self.assertEqual(counts["rooms_removed"], 0)
        self.assertEqual(counts["rooms_resized"], 0)
        self.assertEqual(counts["rooms_retained"], 1)
        self.assertEqual(counts["walls_demolished"], 0)
        self.assertEqual(counts["walls_added"], 0)
        self.assertEqual(counts["walls_retained"], 4)
        self.assertEqual(counts["openings_added"], 0)
        self.assertEqual(counts["openings_removed"], 0)
        self.assertEqual(counts["openings_modified"], 0)
        self.assertEqual(counts["openings_retained"], 4)

        # Furniture: sideboard + dining table + 4 chairs + pendant moved; 2 fixed retained
        self.assertEqual(counts["furniture_added"], 0)
        self.assertEqual(counts["furniture_removed"], 0)
        self.assertEqual(counts["furniture_moved"], 7)
        self.assertEqual(counts["furniture_retained"], 2)

        moved_by_id = {m["id"]: m for m in report["furniture"]["moved"]}
        self.assertIn("sideboard_1", moved_by_id)
        sb = moved_by_id["sideboard_1"]
        expected_dist = round(math.hypot(225.0 - 2350.0, 2320.0 - 225.0), 1)
        self.assertEqual(sb["dx_mm"], -2125.0)
        self.assertEqual(sb["dy_mm"], 2095.0)
        self.assertAlmostEqual(sb["distance_mm"], expected_dist, places=1)
        self.assertEqual(sb["yaw_delta_deg"], -90.0)
        self.assertFalse(sb["size_changed"])

        dt = moved_by_id["dining_table_1"]
        self.assertEqual(dt["dx_mm"], 220.0)
        self.assertEqual(dt["dy_mm"], 0.0)
        self.assertEqual(dt["distance_mm"], 220.0)
        self.assertEqual(dt["yaw_delta_deg"], 0.0)

        # Metrics delta: area unchanged, cost unchanged, +447 mm routes, livability improved
        metrics = report["metrics_delta"]
        self.assertEqual(metrics["area_delta_m2"], 0.0)
        self.assertEqual(metrics["cost_delta"], 0.0)
        self.assertEqual(metrics["currency"], "GBP")
        self.assertGreater(metrics["livability_after"], metrics["livability_before"])
        self.assertEqual(
            metrics["livability_delta"],
            metrics["livability_after"] - metrics["livability_before"],
        )

        route_deltas = metrics["route_deltas"]
        self.assertIn("carry_shopping", route_deltas)
        self.assertIn("hall_to_garden", route_deltas)
        for jid in ("carry_shopping", "hall_to_garden"):
            rd = route_deltas[jid]
            self.assertEqual(rd["before_mm"], 617)
            self.assertEqual(rd["after_mm"], 1064)
            self.assertEqual(rd["delta_mm"], 447)
            self.assertEqual(rd["before_status"], "restricted")
            self.assertEqual(rd["after_status"], "fits")
            self.assertTrue(rd["improved"])

        # Summary mentions key findings cleanly in British English
        self.assertIn("7 relocated", report["summary"])
        self.assertIn("+447 mm", report["summary"])
        self.assertIn("All fixed items respected", report["summary"])

        # Single-argument SVG render using embedded _render_geometry
        svg = render_diff_svg(report)
        root = _assert_valid_diff_svg(self, svg)
        self.assertIn("Maple Cottage", svg)
        self.assertIn("+447 mm route", svg)
        self.assertIn("2,984 mm", svg)
        self.assertIn('marker-end="url(#motion-arrow)"', svg)
        self.assertIn('stroke-dasharray="8 5"', svg)

        vectors = [
            el for el in root.iter(f"{SVG_NS}g") if el.attrib.get("class") == "motion-vector"
        ]
        self.assertEqual(len(vectors), 7)
        self.assertTrue(any(v.attrib.get("data-id") == "sideboard_1" for v in vectors))

    def test_render_diff_svg_reconstructs_geometry_when_stripped(self):
        report = diff_house_specs(self.before_spec, self.after_spec)
        stripped = {k: v for k, v in report.items() if k != "_render_geometry"}

        with self.assertRaises(ValueError):
            render_diff_svg(stripped)

        svg_rebuilt = render_diff_svg(stripped, self.before_spec, self.after_spec)
        svg_embedded = render_diff_svg(report)
        self.assertEqual(svg_rebuilt, svg_embedded)

    def test_imperial_units_override_formats_feet_and_inches(self):
        before = copy.deepcopy(self.before_spec)
        after = copy.deepcopy(self.before_spec)
        # Shift sideboard by exactly 1550 mm east (5 ft 1 in)
        for item in after["furniture"]:
            if item["id"] == "sideboard_1":
                item["centre_mm"] = [item["centre_mm"][0] + 1550, item["centre_mm"][1]]

        report = diff_house_specs(before, after, units="imperial")
        self.assertEqual(report["units"], "imperial")
        sb = report["furniture"]["moved"][0]
        self.assertEqual(sb["distance_mm"], 1550.0)
        self.assertEqual(sb["distance_formatted"], "5 ft 1 in")

        svg = render_diff_svg(report)
        _assert_valid_diff_svg(self, svg)
        self.assertIn("5 ft 1 in", svg)
        self.assertIn("IMPERIAL (ft-in)", svg)


class StructuralAlterationAndFixedGuardTests(unittest.TestCase):
    def _make_two_room_baseline(self) -> dict:
        return {
            "schema_version": 1,
            "house_name": "Cedar Terrace",
            "option_name": "Existing Ground Floor",
            "revision": "R1",
            "market": "UK",
            "units": "metric",
            "currency": "GBP",
            "wall_thickness_mm": 180,
            "internal_wall_thickness_mm": 120,
            "ceiling_mm": 2450,
            "rooms": [
                {
                    "id": "kitchen",
                    "name": "Kitchen",
                    "category": "kitchen",
                    "rect_mm": [0, 0, 4000, 3800],
                },
                {
                    "id": "dining",
                    "name": "Dining Room",
                    "category": "dining",
                    "rect_mm": [4000, 0, 7600, 3800],
                },
            ],
            "openings": [
                {
                    "id": "internal_door",
                    "name": "Kitchen-dining door",
                    "kind": "door",
                    "door_type": "hinged",
                    "room": "kitchen",
                    "wall": "east",
                    "offset_mm": 1400,
                    "width_mm": 838,
                    "height_mm": 2040,
                    "hinge": "start",
                    "swing": "inward",
                },
                {
                    "id": "front_window",
                    "name": "Front kitchen window",
                    "kind": "window",
                    "room": "kitchen",
                    "wall": "south",
                    "offset_mm": 1000,
                    "width_mm": 1200,
                    "sill_mm": 900,
                    "height_mm": 1200,
                },
                {
                    "id": "rear_window",
                    "name": "Rear dining window",
                    "kind": "window",
                    "room": "dining",
                    "wall": "north",
                    "offset_mm": 900,
                    "width_mm": 1400,
                    "sill_mm": 900,
                    "height_mm": 1200,
                },
            ],
            "furniture": [
                {
                    "id": "fixed_fridge",
                    "sku": "AP-FRG-60",
                    "name": "Fixed fridge freezer",
                    "asset": "fridge",
                    "room": "kitchen",
                    "centre_mm": [420, 3450],
                    "size_mm": [600, 620, 1950],
                    "yaw_deg": 180,
                    "price": 0,
                    "permission": "fixed",
                },
                {
                    "id": "fixed_run",
                    "sku": "KT-RUN-240",
                    "name": "North kitchen run",
                    "asset": "kitchen_run",
                    "room": "kitchen",
                    "centre_mm": [2200, 3500],
                    "size_mm": [2400, 600, 900],
                    "yaw_deg": 180,
                    "price": 0,
                    "permission": "fixed",
                },
                {
                    "id": "old_dining_table",
                    "sku": "DT-OLD-140",
                    "name": "Existing dining table",
                    "asset": "dining_table",
                    "room": "dining",
                    "centre_mm": [5800, 1900],
                    "size_mm": [1400, 800, 750],
                    "yaw_deg": 0,
                    "price": 450,
                    "permission": "reposition",
                },
            ],
        }

    def test_structural_wall_removal_new_sliding_door_and_fixed_fridge_violation(self):
        before = self._make_two_room_baseline()
        after = copy.deepcopy(before)
        after["option_name"] = "Open-plan Knock-through"
        after["revision"] = "R2"

        # 1. Demolish internal partition wall between kitchen and dining
        after["rooms"][0]["open_edges"] = ["east"]
        after["rooms"][1]["open_edges"] = ["west"]
        # Also add a new stub partition wall inside the dining corner
        after["walls"] = [
            {
                "id": "Wall_Lobby_Screen",
                "name": "Lobby screen wall",
                "start_mm": [6400, 0],
                "end_mm": [6400, 1100],
                "thickness_mm": 120,
                "kind": "interior",
            }
        ]

        # 2. Remove internal door, widen front window, add new sliding patio door
        after["openings"] = [
            {
                "id": "front_window",
                "name": "Front kitchen window",
                "kind": "window",
                "room": "kitchen",
                "wall": "south",
                "offset_mm": 900,
                "width_mm": 1600,
                "sill_mm": 900,
                "height_mm": 1200,
            },
            {
                "id": "rear_window",
                "name": "Rear dining window",
                "kind": "window",
                "room": "dining",
                "wall": "north",
                "offset_mm": 900,
                "width_mm": 1400,
                "sill_mm": 900,
                "height_mm": 1200,
            },
            {
                "id": "patio_slider",
                "name": "Garden sliding door",
                "kind": "door",
                "door_type": "sliding",
                "room": "dining",
                "wall": "south",
                "offset_mm": 400,
                "width_mm": 2200,
                "height_mm": 2100,
                "panels": 2,
                "slide_to": "end",
                "open_fraction": 0.9,
            },
        ]

        # 3. Intentionally move fixed fridge (even if permission altered), remove old table, add island
        after["furniture"] = [
            {
                "id": "fixed_fridge",
                "sku": "AP-FRG-60",
                "name": "Fixed fridge freezer",
                "asset": "fridge",
                "room": "kitchen",
                "centre_mm": [540, 3450],  # +120 mm move -> fixed violation!
                "size_mm": [600, 620, 1950],
                "yaw_deg": 180,
                "price": 0,
                "permission": "reposition",  # changing permission in after must not bypass guard
            },
            {
                "id": "fixed_run",
                "sku": "KT-RUN-240",
                "name": "North kitchen run",
                "asset": "kitchen_run",
                "room": "kitchen",
                "centre_mm": [2200, 3500],
                "size_mm": [2400, 600, 900],
                "yaw_deg": 180,
                "price": 0,
                "permission": "fixed",
            },
            {
                "id": "new_island",
                "sku": "KT-ISL-180",
                "name": "Oak kitchen island",
                "asset": "kitchen_island",
                "room": "kitchen",
                "centre_mm": [3600, 1900],
                "size_mm": [1800, 900, 900],
                "yaw_deg": 0,
                "price": 2400,
                "permission": "reposition",
            },
        ]

        report = diff_house_specs(before, after)
        counts = report["metrics_delta"]["change_counts"]

        # Structural walls: 1 demolished (3800 mm partition), 1 new_build (1100 mm stub), 4 retained perimeter
        self.assertEqual(counts["walls_demolished"], 1)
        self.assertEqual(counts["walls_added"], 1)
        self.assertEqual(counts["walls_retained"], 4)
        self.assertAlmostEqual(report["walls"]["demolished"][0]["length_mm"], 3800.0, delta=1.0)
        self.assertAlmostEqual(report["walls"]["new_build"][0]["length_mm"], 1100.0, delta=1.0)

        # Openings: 1 removed, 1 added, 1 modified, 1 retained
        self.assertEqual([o["id"] for o in report["openings"]["removed"]], ["internal_door"])
        self.assertEqual([o["id"] for o in report["openings"]["added"]], ["patio_slider"])
        self.assertEqual([o["id"] for o in report["openings"]["modified"]], ["front_window"])
        self.assertEqual([o["id"] for o in report["openings"]["retained"]], ["rear_window"])
        mod = report["openings"]["modified"][0]
        self.assertEqual(mod["width_delta_mm"], 400.0)
        self.assertIn("width_mm", mod["changed_fields"])
        self.assertIn("offset_mm", mod["changed_fields"])

        # Furniture: old table removed, island added, fixed fridge moved, fixed run retained
        self.assertEqual([f["id"] for f in report["furniture"]["removed"]], ["old_dining_table"])
        self.assertEqual([f["id"] for f in report["furniture"]["added"]], ["new_island"])
        self.assertEqual([f["id"] for f in report["furniture"]["moved"]], ["fixed_fridge"])
        self.assertEqual([f["id"] for f in report["furniture"]["retained"]], ["fixed_run"])
        self.assertEqual(report["metrics_delta"]["cost_delta"], 1950.0)

        # Fixed-item governance guard catches the moved fridge
        self.assertFalse(report["respects_fixed_items"])
        self.assertEqual(len(report["fixed_item_violations"]), 1)
        viol = report["fixed_item_violations"][0]
        self.assertEqual(viol["id"], "fixed_fridge")
        self.assertEqual(viol["violation_types"], ["moved"])
        self.assertEqual(viol["distance_mm"], 120.0)

        # SVG includes demolished walls, new walls, sliding door, and fixed violation badge
        svg = render_diff_svg(report)
        root = _assert_valid_diff_svg(self, svg)
        self.assertIn("1 VIOLATION(S)", svg)
        self.assertIn("FIXED VIOLATION", svg)
        self.assertIn("120 mm", svg)
        self.assertIn('class="walls-demolished"', svg)
        self.assertIn('class="walls-new-build"', svg)
        self.assertIn('data-id="patio_slider"', svg)
        self.assertIn('data-id="internal_door"', svg)
        self.assertIn('data-id="old_dining_table"', svg)
        self.assertIn('data-id="new_island"', svg)
        self.assertIsNotNone(root)

    def test_fixed_item_guard_catches_subtle_move_rotation_resize_and_removal(self):
        before = self._make_two_room_baseline()
        # Add two more fixed items to test all four violation modes simultaneously
        before["furniture"].extend(
            [
                {
                    "id": "fixed_boiler",
                    "name": "Fixed boiler cupboard",
                    "asset": "custom_block",
                    "room": "kitchen",
                    "centre_mm": [420, 1200],
                    "size_mm": [500, 400, 900],
                    "yaw_deg": 0,
                    "permission": "fixed",
                },
                {
                    "id": "fixed_sink",
                    "name": "Fixed sink unit",
                    "asset": "kitchen_sink_unit",
                    "room": "kitchen",
                    "centre_mm": [1500, 3500],
                    "size_mm": [800, 600, 900],
                    "yaw_deg": 180,
                    "permission": "fixed",
                },
            ]
        )

        after = copy.deepcopy(before)
        # 1. Move fixed_fridge by 2.5 mm (> 1 mm fixed tol, even though < 5 mm move_threshold_mm!)
        after["furniture"][0]["centre_mm"] = [422.5, 3450]
        # 2. Rotate fixed_run by 2.0 deg (> 0.5 deg)
        after["furniture"][1]["yaw_deg"] = 182.0
        # 3. Resize fixed_boiler width by +40 mm
        after["furniture"][3]["size_mm"] = [540, 400, 900]
        # 4. Remove fixed_sink completely
        after["furniture"] = [f for f in after["furniture"] if f["id"] != "fixed_sink"]

        report = diff_house_specs(before, after, move_threshold_mm=5.0)
        self.assertFalse(report["respects_fixed_items"])
        by_id = {v["id"]: v for v in report["fixed_item_violations"]}
        self.assertEqual(set(by_id.keys()), {"fixed_fridge", "fixed_run", "fixed_boiler", "fixed_sink"})
        self.assertEqual(by_id["fixed_fridge"]["violation_types"], ["moved"])
        self.assertEqual(by_id["fixed_run"]["violation_types"], ["rotated"])
        self.assertEqual(by_id["fixed_boiler"]["violation_types"], ["resized"])
        self.assertEqual(by_id["fixed_sink"]["violation_types"], ["removed"])

    def test_room_extension_addition_and_removal_deltas(self):
        before = {
            "schema_version": 1,
            "house_name": "Extension House",
            "option_name": "Before Extension",
            "revision": "R1",
            "rooms": [
                {"id": "living", "name": "Living Room", "category": "living", "rect_mm": [0, 0, 4000, 3500]},
                {"id": "old_porch", "name": "Old Porch", "category": "hallway", "rect_mm": [0, -1200, 2000, 0]},
            ],
            "furniture": [],
        }
        after = {
            "schema_version": 1,
            "house_name": "Extension House",
            "option_name": "With Rear Extension",
            "revision": "R2",
            "rooms": [
                # Living room extended east by 1500 mm (+5.25 m2)
                {"id": "living", "name": "Living Room", "category": "living", "rect_mm": [0, 0, 5500, 3500]},
                # Old porch removed (-2.4 m2), new study added (+6.0 m2)
                {"id": "study", "name": "Garden Study", "category": "study", "rect_mm": [5500, 0, 7500, 3000]},
            ],
            "furniture": [],
        }

        report = diff_house_specs(before, after)
        self.assertEqual([r["id"] for r in report["rooms"]["added"]], ["study"])
        self.assertEqual([r["id"] for r in report["rooms"]["removed"]], ["old_porch"])
        self.assertEqual([r["id"] for r in report["rooms"]["resized"]], ["living"])
        self.assertAlmostEqual(report["rooms"]["resized"][0]["area_delta_m2"], 5.25, places=2)
        # Total before = 14.0 + 2.4 = 16.4; after = 19.25 + 6.0 = 25.25 -> delta = +8.85 m2
        self.assertAlmostEqual(report["metrics_delta"]["area_delta_m2"], 8.85, places=2)
        self.assertGreater(len(report["walls"]["demolished"]), 0)
        self.assertGreater(len(report["walls"]["new_build"]), 0)
        self.assertGreater(len(report["walls"]["retained"]), 0)

        svg = render_diff_svg(report)
        _assert_valid_diff_svg(self, svg)
        self.assertIn("NEW ROOM", svg)
        self.assertIn("REMOVED", svg)

    def test_opening_swing_kind_changes_and_wall_5mm_tolerance(self):
        before = {
            "schema_version": 1,
            "house_name": "Tolerance Test Cottage",
            "option_name": "Rev A",
            "revision": "R1",
            "rooms": [{"id": "main", "name": "Main Room", "rect_mm": [0, 0, 4000, 3000]}],
            "walls": [
                {
                    "id": "Stub_1",
                    "name": "Stub partition",
                    "start_mm": [2000, 0],
                    "end_mm": [2000, 1200],
                    "thickness_mm": 120,
                    "kind": "interior",
                }
            ],
            "openings": [
                {
                    "id": "entry_door",
                    "name": "Entry door",
                    "kind": "door",
                    "door_type": "hinged",
                    "room": "main",
                    "wall": "west",
                    "offset_mm": 500,
                    "width_mm": 838,
                    "hinge": "start",
                    "swing": "inward",
                },
                {
                    "id": "south_opening",
                    "name": "South opening",
                    "kind": "window",
                    "room": "main",
                    "wall": "south",
                    "offset_mm": 1000,
                    "width_mm": 1000,
                    "sill_mm": 900,
                    "height_mm": 1100,
                },
            ],
            "furniture": [],
        }
        after = copy.deepcopy(before)
        # Shift stub partition endpoint by 3 mm (within 5 mm retained tolerance)
        after["walls"][0]["end_mm"] = [2000, 1203]
        # Flip door swing inward -> outward
        after["openings"][0]["swing"] = "outward"
        # Convert window to archway
        after["openings"][1]["kind"] = "archway"
        after["openings"][1]["door_type"] = "archway"
        after["openings"][1]["sill_mm"] = 0
        after["openings"][1]["height_mm"] = 2100

        report = diff_house_specs(before, after)
        self.assertEqual(report["walls"]["demolished"], [])
        self.assertEqual(report["walls"]["new_build"], [])
        self.assertEqual(len(report["walls"]["retained"]), 5)

        mod_by_id = {m["id"]: m for m in report["openings"]["modified"]}
        self.assertEqual(set(mod_by_id.keys()), {"entry_door", "south_opening"})
        self.assertIn("swing", mod_by_id["entry_door"]["changed_fields"])
        self.assertIn("kind", mod_by_id["south_opening"]["changed_fields"])

        svg = render_diff_svg(report)
        _assert_valid_diff_svg(self, svg)


class IdenticalSpecsAndFallbackTests(unittest.TestCase):
    def test_identical_specs_produce_zero_changes_and_clean_svg(self):
        for demo_file in ("maple-cottage.json", "willow-terrace.json"):
            with self.subTest(demo=demo_file):
                spec = _load_demo(demo_file)
                report = diff_house_specs(spec, copy.deepcopy(spec))
                self.assertFalse(report["has_changes"])
                self.assertTrue(report["respects_fixed_items"])
                self.assertEqual(report["fixed_item_violations"], [])

                counts = report["metrics_delta"]["change_counts"]
                for zero_key in (
                    "rooms_added",
                    "rooms_removed",
                    "rooms_resized",
                    "walls_demolished",
                    "walls_added",
                    "openings_added",
                    "openings_removed",
                    "openings_modified",
                    "furniture_added",
                    "furniture_removed",
                    "furniture_moved",
                ):
                    self.assertEqual(counts[zero_key], 0, f"Expected 0 for {zero_key} on {demo_file}")

                self.assertEqual(report["metrics_delta"]["area_delta_m2"], 0.0)
                self.assertEqual(report["metrics_delta"]["cost_delta"], 0.0)
                self.assertEqual(report["metrics_delta"]["livability_delta"], 0)
                for rd in report["metrics_delta"]["route_deltas"].values():
                    if rd["delta_mm"] is not None:
                        self.assertEqual(rd["delta_mm"], 0)
                    self.assertFalse(rd["improved"])

                self.assertIn("No geometric, opening, or furniture changes detected", report["summary"])

                svg = render_diff_svg(report)
                root = _assert_valid_diff_svg(self, svg)
                vectors = [
                    el for el in root.iter(f"{SVG_NS}g") if el.attrib.get("class") == "motion-vector"
                ]
                self.assertEqual(vectors, [])

    def test_graceful_fallback_when_routes_unavailable_without_shapely(self):
        before = _load_demo("maple-cottage.json")
        after = _load_demo("maple-cottage-fixed.json")
        with mock.patch("room_by_room.parametric.diff.evaluate_routes", side_effect=ImportError("no shapely")):
            report = diff_house_specs(before, after)

        self.assertEqual(report["metrics_delta"]["route_deltas"], {})
        self.assertGreater(
            report["metrics_delta"]["livability_after"],
            report["metrics_delta"]["livability_before"],
        )
        self.assertTrue(report["respects_fixed_items"])
        svg = render_diff_svg(report)
        _assert_valid_diff_svg(self, svg)
        self.assertIn("No routes", svg)

    def test_invalid_arguments_raise_clear_errors(self):
        spec = _load_demo("maple-cottage.json")
        with self.assertRaises(ValueError):
            diff_house_specs(spec, spec, move_threshold_mm=-1.0)
        with self.assertRaises(ValueError):
            diff_house_specs(spec, spec, move_threshold_mm=float("nan"))
        with self.assertRaises(TypeError):
            diff_house_specs(123, spec)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            render_diff_svg({})


class DiffHygieneAndZeroDependencyTests(unittest.TestCase):
    def test_zero_third_party_imports_in_diff_module(self):
        source = DIFF_MODULE_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(DIFF_MODULE_PATH))
        stdlib = set(sys.stdlib_module_names)
        imported_roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_roots.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_roots.add(node.module.split(".")[0])

        disallowed = sorted(mod for mod in imported_roots if mod not in stdlib and mod != "room_by_room")
        self.assertEqual(disallowed, [], f"Found disallowed third-party imports: {disallowed}")

    def test_zero_em_dashes_in_diff_module_and_tests(self):
        for path in (DIFF_MODULE_PATH, TEST_MODULE_PATH):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Found em dash in {path}")


if __name__ == "__main__":
    unittest.main()
