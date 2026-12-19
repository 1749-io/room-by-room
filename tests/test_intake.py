"""Comprehensive unit and end-to-end tests for room_by_room.intake."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from room_by_room.ergonomics import audit_ergonomics
from room_by_room.intake import (
    INTAKE_CAVEAT,
    infer_room_type,
    parse_dimension_pair,
    parse_listing_text,
)
from room_by_room.parametric.compiler import compile_house
from room_by_room.parametric.schema import parse_house_spec

ROOT = Path(__file__).resolve().parents[1]
INTAKE_PATH = ROOT / "room_by_room" / "intake.py"
TEST_PATH = Path(__file__).resolve()
CATALOGUE_PATH = ROOT / "skills" / "blender-interiors" / "scripts" / "room_assets" / "catalogue.json"


def _load_catalogue_assets() -> dict:
    return json.loads(CATALOGUE_PATH.read_text(encoding="utf-8-sig"))["assets"]


class DimensionPairParserTests(unittest.TestCase):
    def test_metric_metres_variants(self):
        variants = [
            "4.72m x 3.40m",
            "4.72 x 3.40 m",
            "4,72 m x 3,40 m",
            "4.72m × 3.40m",
            "4.72 by 3.40m",
            "4.72 metres x 3.40 metres",
            "4.72m x 3.40",
        ]
        for raw in variants:
            with self.subTest(raw=raw):
                res = parse_dimension_pair(raw)
                self.assertIsNotNone(res)
                self.assertEqual(res["width_mm"], 4720)
                self.assertEqual(res["depth_mm"], 3400)
                self.assertEqual(res["source_system"], "metric")
                self.assertTrue(res["has_metric"])
                self.assertFalse(res["has_imperial"])
                self.assertFalse(res["discrepancy_flagged"])

    def test_metric_mm_and_cm(self):
        for raw in ("4720 x 3400 mm", "4720mm x 3400mm", "4,720 x 3,400 mm", "472 x 340 cm", "472cm × 340cm"):
            with self.subTest(raw=raw):
                res = parse_dimension_pair(raw)
                self.assertIsNotNone(res)
                self.assertEqual(res["width_mm"], 4720)
                self.assertEqual(res["depth_mm"], 3400)
                self.assertEqual(res["source_system"], "metric")

        cm_comma = parse_dimension_pair("472,5 cm × 340,0 cm")
        self.assertIsNotNone(cm_comma)
        self.assertEqual(cm_comma["width_mm"], 4725)
        self.assertEqual(cm_comma["depth_mm"], 3400)

    def test_imperial_feet_and_inches_variants(self):
        variants_15_6 = [
            "15' 6\" x 11' 2\"",
            "15'6\" x 11'2\"",
            "15ft 6in x 11ft 2in",
            "15 ft 6 in by 11 ft 2 in",
            "15′ 6″ × 11′ 2″",
            "15’ 6” x 11’ 2”",
            "15' 6 x 11' 2",
        ]
        for raw in variants_15_6:
            with self.subTest(raw=raw):
                res = parse_dimension_pair(raw)
                self.assertIsNotNone(res)
                self.assertEqual(res["width_mm"], 4724)
                self.assertEqual(res["depth_mm"], 3404)
                self.assertEqual(res["source_system"], "imperial")
                self.assertTrue(res["has_imperial"])
                self.assertFalse(res["has_metric"])

        whole_ft = parse_dimension_pair("14' x 12'")
        self.assertIsNotNone(whole_ft)
        self.assertEqual(whole_ft["width_mm"], 4267)
        self.assertEqual(whole_ft["depth_mm"], 3658)

        trailing_ft = parse_dimension_pair("14 x 12 ft")
        self.assertIsNotNone(trailing_ft)
        self.assertEqual(trailing_ft["width_mm"], 4267)
        self.assertEqual(trailing_ft["depth_mm"], 3658)

        dec_ft = parse_dimension_pair("14.5ft x 11.25ft")
        self.assertIsNotNone(dec_ft)
        self.assertEqual(dec_ft["width_mm"], 4420)
        self.assertEqual(dec_ft["depth_mm"], 3429)

        frac_in = parse_dimension_pair("15' 6 1/2\" x 11' 2\"")
        self.assertIsNotNone(frac_in)
        self.assertEqual(frac_in["width_mm"], 4737)
        self.assertEqual(frac_in["depth_mm"], 3404)

    def test_dual_listings_prefer_metric_and_flag_discrepancy(self):
        # Consistent dual listings (diff ~4 mm <= 50 mm)
        for raw in (
            "15' 6\" x 11' 2\" (4.72m x 3.40m)",
            "4.72m x 3.40m (15'6\" x 11'2\")",
            "15' 6\" (4.72m) x 11' 2\" (3.40m)",
            "4.72m (15' 6\") x 3.40m (11' 2\")",
        ):
            with self.subTest(raw=raw):
                res = parse_dimension_pair(raw)
                self.assertIsNotNone(res)
                self.assertEqual(res["width_mm"], 4720)
                self.assertEqual(res["depth_mm"], 3400)
                self.assertEqual(res["source_system"], "metric")
                self.assertTrue(res["has_metric"])
                self.assertTrue(res["has_imperial"])
                self.assertEqual(res["metric_mm"], [4720, 3400])
                self.assertEqual(res["imperial_mm"], [4724, 3404])
                self.assertLessEqual(res["discrepancy_mm"], 50)
                self.assertFalse(res["discrepancy_flagged"])

        # Discrepant dual listing (15'6" = 4724 mm vs 4.90m = 4900 mm -> 176 mm > 50 mm)
        bad = parse_dimension_pair("15' 6\" x 11' 2\" (4.90m x 3.40m)")
        self.assertIsNotNone(bad)
        self.assertEqual(bad["width_mm"], 4900)
        self.assertEqual(bad["depth_mm"], 3400)
        self.assertEqual(bad["discrepancy_mm"], 176)
        self.assertTrue(bad["discrepancy_flagged"])

    def test_qualifiers_captured(self):
        res = parse_dimension_pair("15' 6\" into bay x 11' 2\" max narrowing to 9' 4\" (4.72m into bay x 3.40m max)")
        self.assertIsNotNone(res)
        self.assertEqual(res["width_mm"], 4720)
        self.assertEqual(res["depth_mm"], 3400)
        self.assertIn("into bay", res["qualifiers"])
        self.assertIn("max", res["qualifiers"])
        self.assertIn("narrowing to", res["qualifiers"])

        res2 = parse_dimension_pair("approx. 3.80m x 2.90m (into alcove, irregular)")
        self.assertIsNotNone(res2)
        self.assertIn("approx", res2["qualifiers"])
        self.assertIn("into alcove", res2["qualifiers"])
        self.assertIn("irregular", res2["qualifiers"])

    def test_non_dimensions_return_none(self):
        for noise in (
            "",
            "   ",
            "EPC Rating: C",
            "Council Tax Band D",
            "Price: £450,000",
            "Total Floor Area: 92 sq m",
            "3 x 4 bedrooms",
        ):
            with self.subTest(noise=noise):
                self.assertIsNone(parse_dimension_pair(noise))


class RoomTypeInferenceTests(unittest.TestCase):
    def test_uk_us_eu_room_names(self):
        cases = {
            "Lounge": "living",
            "Reception Room 1": "living",
            "Living/Dining": "living",
            "Wohnzimmer": "living",
            "Séjour": "living",
            "Kitchen/Breakfast Room": "kitchen_diner",
            "Kitchen / Diner": "kitchen_diner",
            "Wohnküche": "kitchen_diner",
            "Kitchen": "kitchen",
            "Kuche": "kitchen",
            "Küche": "kitchen",
            "Cuisine": "kitchen",
            "Dining Room": "dining",
            "Primary Bedroom": "bedroom",
            "Bedroom 2": "bedroom",
            "Schlafzimmer": "bedroom",
            "Chambre Principale": "bedroom",
            "En-suite": "bathroom",
            "Shower Room": "bathroom",
            "Family Bathroom": "bathroom",
            "Badezimmer": "bathroom",
            "Salle de bains": "bathroom",
            "Downstairs WC": "wc",
            "Cloakroom": "wc",
            "Powder Room": "wc",
            "Entrance Hall": "hallway",
            "Flur": "hallway",
            "Utility Room": "utility",
            "Home Office / Study": "study",
            "Garden Conservatory": "conservatory",
            "Integral Garage": "garage",
            "Box Room": "other",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(infer_room_type(name), expected)


class ListingParserEndToEndTests(unittest.TestCase):
    UK_RIGHTMOVE_PASTE = """
Guide Price: £485,000
EPC Rating: C
Council Tax Band D
Tenure: Freehold
Total Floor Area: 92 sq m (990 sq ft)

Ground Floor
Entrance Hall: 12' 0" x 6' 2" (3.66m x 1.88m)
Living Room: 15' 6" into bay x 11' 2" (4.72m into bay x 3.40m)
Kitchen/Breakfast Room: 17' 4" max x 10' 8" narrowing to 8' 6" (5.28m max x 3.25m narrowing to 2.59m)
Downstairs WC: 5' 3" x 3' 0" (1.60m x 0.91m)

First Floor
Bedroom 1
14' 2" x 11' 0" (4.50m x 3.35m)
Double glazed window to front aspect, fitted wardrobes.

Bedroom 2: 11' 6" x 10' 2" (3.51m x 3.10m)
Family Bathroom: 8' 2" x 7' 0" (2.49m x 2.13m)
Rear Garden: 40' 0" x 18' 0" (12.19m x 5.49m)
"""

    US_ZILLOW_PASTE = """
Price: $695,000
HOA: $145/mo
Total Living Area: 1,420 sq ft

- Living/Dining: 21' 6" x 13' 4"
- Kitchen: 14ft 6in x 11ft 0in
- Primary Bedroom: 15' 6" x 12' 2"
- Primary En-suite: 9' 6" x 7' 6"
- Bedroom 2: 12 ft 0 in by 10 ft 6 in
- Study: 10.5ft x 9.25ft
"""

    EU_GERMAN_PASTE = """
Kaufpreis: 445.000 €
Wohnfläche: ca. 84 m²

Wohnzimmer: 4,50 m × 3,20 m
Küche: 3,60 m × 2,80 m
Schlafzimmer: 4,10 m × 3,40 m (ca.)
Badezimmer: 2,60 m × 2,20 m
Flur: 3,40 m × 1,60 m
"""

    EU_FRENCH_TABLE = """
| Pièce | Dimensions | Notes |
| --- | --- | --- |
| Salon | 5,20 m x 3,80 m | approx |
| Cuisine | 3,50 m x 2,90 m | |
| Chambre 1 | 4,00 m x 3,30 m | |
| Salle de bains | 2,50 m x 2,10 m | |
"""

    def _assert_compiles_and_audits_cleanly(self, result: dict, *, expect_furniture: bool = True) -> None:
        spec = result["spec"]
        catalogue = _load_catalogue_assets()

        # 1. Valid house_spec v1 schema
        house = parse_house_spec(spec)
        self.assertEqual(len(house.rooms), result["rooms_parsed"])

        # 2. Verify zero room overlaps
        rects = [r["rect_mm"] for r in spec["rooms"]]
        for i in range(len(rects)):
            ax0, ay0, ax1, ay1 = rects[i]
            for j in range(i + 1, len(rects)):
                bx0, by0, bx1, by1 = rects[j]
                overlap_x = min(ax1, bx1) - max(ax0, bx0)
                overlap_y = min(ay1, by1) - max(ay0, by0)
                self.assertFalse(
                    overlap_x > 1e-6 and overlap_y > 1e-6,
                    f"Rooms {i} and {j} overlap: {rects[i]} vs {rects[j]}",
                )

        # 3. Verify every starter furniture asset ID and size against catalogue.json
        if expect_furniture:
            self.assertGreater(len(spec["furniture"]), 0)
        for item in spec["furniture"]:
            asset_id = item["asset"]
            self.assertIn(asset_id, catalogue, f"Unverified asset ID: {asset_id!r}")
            mins = catalogue[asset_id]["size"]["min"]
            maxs = catalogue[asset_id]["size"]["max"]
            for axis_i in range(3):
                self.assertGreaterEqual(item["size_mm"][axis_i], mins[axis_i])
                self.assertLessEqual(item["size_mm"][axis_i], maxs[axis_i])

        # 4. End-to-end compile_house() producing SVG, glTF, HTML 3D viewer, routes, CAD scripts
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            manifest = compile_house(spec, out_dir)
            self.assertEqual(manifest["house_name"], result["house_name"])
            self.assertEqual(len(manifest["rooms"]), result["rooms_parsed"])

            svg_path = out_dir / "plan.svg"
            gltf_path = out_dir / "scene.gltf"
            viewer_path = out_dir / "viewer_3d.html"
            routes_path = out_dir / "routes.routes.json"
            self.assertTrue(svg_path.is_file())
            self.assertTrue(gltf_path.is_file())
            self.assertTrue(viewer_path.is_file())
            self.assertTrue(routes_path.is_file())
            self.assertTrue((out_dir / "build_freecad.py").is_file())
            self.assertTrue((out_dir / "build_blender.py").is_file())

            # Validate SVG XML
            svg_root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            self.assertTrue(svg_root.tag.endswith("svg"))

            # Validate glTF 2.0 JSON
            gltf = json.loads(gltf_path.read_text(encoding="utf-8"))
            self.assertEqual(gltf["asset"]["version"], "2.0")
            self.assertGreater(len(gltf["nodes"]), 0)
            self.assertTrue(gltf["buffers"][0]["uri"].startswith("data:application/octet-stream;base64,"))

            # Validate offline 3D viewer HTML
            viewer_html = viewer_path.read_text(encoding="utf-8")
            self.assertIn("<canvas", viewer_html.lower())
            self.assertIn(result["house_name"], viewer_html)

            # Validate routes JSON and live route results
            routes_doc = json.loads(routes_path.read_text(encoding="utf-8"))
            self.assertIn("floor", routes_doc)
            if result["rooms_parsed"] >= 2:
                self.assertGreater(len(manifest["route_results"]), 0)

        # 5. Ergonomic audit succeeds with zero collisions / door clashes / WC / bed failures
        audit = audit_ergonomics(spec)
        self.assertGreaterEqual(audit["livability_score"], 75)
        checks_by_id = {c["id"]: c for c in audit["checks"]}
        self.assertNotEqual(checks_by_id["furniture_overlaps"]["status"], "fail", checks_by_id["furniture_overlaps"])
        self.assertNotEqual(checks_by_id["door_swing_clearance"]["status"], "fail", checks_by_id["door_swing_clearance"])
        self.assertNotEqual(checks_by_id["bedroom_bed_access"]["status"], "fail", checks_by_id["bedroom_bed_access"])
        self.assertNotEqual(checks_by_id["bathroom_clearances"]["status"], "fail", checks_by_id["bathroom_clearances"])

    def test_uk_rightmove_listing(self):
        result = parse_listing_text(
            self.UK_RIGHTMOVE_PASTE,
            house_name="Oakfield Terrace",
            market="UK",
        )
        self.assertEqual(result["house_name"], "Oakfield Terrace")
        self.assertEqual(result["market"], "UK")
        self.assertEqual(result["unit_system"], "metric")
        # 7 indoor rooms (excludes Guide Price, EPC, Council Tax, Tenure, Total Floor Area, Rear Garden)
        self.assertEqual(result["rooms_parsed"], 7)
        self.assertEqual(result["caveat"], INTAKE_CAVEAT)

        by_name = {r["name"]: r for r in result["parsed_rooms"]}
        self.assertNotIn("Rear Garden", by_name)
        self.assertEqual(by_name["Living Room"]["room_type"], "living")
        self.assertEqual(by_name["Living Room"]["width_mm"], 4720)
        self.assertEqual(by_name["Living Room"]["depth_mm"], 3400)
        self.assertIn("into bay", by_name["Living Room"]["qualifiers"])

        self.assertEqual(by_name["Kitchen/Breakfast Room"]["room_type"], "kitchen_diner")
        self.assertIn("max", by_name["Kitchen/Breakfast Room"]["qualifiers"])
        self.assertIn("narrowing to", by_name["Kitchen/Breakfast Room"]["qualifiers"])

        # Bedroom 1 was pasted as two-line header + dimension with deliberate 182 mm discrepancy (14'2"=4318 vs 4500 mm)
        self.assertEqual(by_name["Bedroom 1"]["room_type"], "bedroom")
        self.assertEqual(by_name["Bedroom 1"]["width_mm"], 4500)
        self.assertTrue(by_name["Bedroom 1"]["discrepancy_flagged"])
        self.assertGreater(by_name["Bedroom 1"]["discrepancy_mm"], 50)

        # Verify cad_assumptions structure & coverage
        assumption_fields = {a["field"] for a in result["cad_assumptions"]}
        self.assertIn("ceiling_height_mm", assumption_fields)
        self.assertIn("wall_thickness_mm", assumption_fields)
        self.assertIn("room_adjacency_and_footprint", assumption_fields)
        self.assertIn("door_positions_and_swings", assumption_fields)
        self.assertIn("window_locations_and_glazing", assumption_fields)
        self.assertIn("storey_levels", assumption_fields)
        self.assertTrue(any(f.endswith(".dimensions") for f in assumption_fields))
        self.assertTrue(any(f.endswith(".unit_discrepancy") for f in assumption_fields))
        for item in result["cad_assumptions"]:
            for key in ("field", "assumed_value", "reason", "survey_action"):
                self.assertTrue(item.get(key), f"Missing {key} in assumption {item}")

        # Verify excluded exterior garden & discrepancy surfaced in warnings
        warnings_blob = "\n".join(result["warnings"])
        self.assertIn("Rear Garden", warnings_blob)
        self.assertIn("disagree", warnings_blob)

        self._assert_compiles_and_audits_cleanly(result)

    def test_us_zillow_redfin_listing(self):
        result = parse_listing_text(
            self.US_ZILLOW_PASTE,
            house_name="Maple Street Condo",
            market="US",
        )
        self.assertEqual(result["market"], "US")
        self.assertEqual(result["unit_system"], "imperial")
        self.assertEqual(result["spec"]["currency"], "USD")
        self.assertEqual(result["rooms_parsed"], 6)

        by_name = {r["name"]: r for r in result["parsed_rooms"]}
        self.assertEqual(by_name["Living/Dining"]["room_type"], "living")
        self.assertEqual(by_name["Primary Bedroom"]["room_type"], "bedroom")
        self.assertEqual(by_name["Primary En-suite"]["room_type"], "bathroom")
        self.assertEqual(by_name["Study"]["room_type"], "study")
        self.assertEqual(by_name["Study"]["width_mm"], 3200)
        self.assertEqual(by_name["Study"]["depth_mm"], 2819)

        self._assert_compiles_and_audits_cleanly(result)

    def test_eu_german_and_french_listings(self):
        de = parse_listing_text(
            self.EU_GERMAN_PASTE,
            house_name="Lindenstrasse Wohnung",
            market="EU",
        )
        self.assertEqual(de["market"], "EU")
        self.assertEqual(de["unit_system"], "metric")
        self.assertEqual(de["spec"]["currency"], "EUR")
        self.assertEqual(de["rooms_parsed"], 5)

        de_rooms = {r["name"]: r for r in de["parsed_rooms"]}
        self.assertEqual(de_rooms["Wohnzimmer"]["room_type"], "living")
        self.assertEqual(de_rooms["Wohnzimmer"]["width_mm"], 4500)
        self.assertEqual(de_rooms["Wohnzimmer"]["depth_mm"], 3200)
        self.assertEqual(de_rooms["Küche"]["room_type"], "kitchen")
        self.assertEqual(de_rooms["Küche"]["id"], "kuche")
        self.assertEqual(de_rooms["Schlafzimmer"]["room_type"], "bedroom")
        self.assertIn("approx", de_rooms["Schlafzimmer"]["qualifiers"])
        self.assertEqual(de_rooms["Badezimmer"]["room_type"], "bathroom")
        self.assertEqual(de_rooms["Flur"]["room_type"], "hallway")
        self._assert_compiles_and_audits_cleanly(de)

        fr = parse_listing_text(
            self.EU_FRENCH_TABLE,
            house_name="Appartement Lyon",
            market="EU",
            add_starter_furniture=False,
        )
        self.assertEqual(fr["rooms_parsed"], 4)
        self.assertEqual(len(fr["spec"]["furniture"]), 0)
        fr_rooms = {r["name"]: r for r in fr["parsed_rooms"]}
        self.assertEqual(fr_rooms["Salon"]["room_type"], "living")
        self.assertEqual(fr_rooms["Cuisine"]["room_type"], "kitchen")
        self.assertEqual(fr_rooms["Chambre 1"]["room_type"], "bedroom")
        self.assertEqual(fr_rooms["Salle de bains"]["room_type"], "bathroom")
        self._assert_compiles_and_audits_cleanly(fr, expect_furniture=False)

    def test_duplicate_names_floor_table_bare_dims_and_connectivity(self):
        # Duplicate room names receive unique IDs and connect into a spanning tree
        dupes = parse_listing_text(
            "Bedroom: 4.00m x 3.50m\nBedroom: 3.50m x 3.00m\nBathroom: 2.50m x 2.00m\nBathroom: 2.20m x 1.80m",
            house_name="Four Room Duplex",
        )
        self.assertEqual(dupes["rooms_parsed"], 4)
        ids = [r["id"] for r in dupes["parsed_rooms"]]
        self.assertEqual(len(ids), len(set(ids)))
        house = parse_house_spec(dupes["spec"])
        connecting_doors = [o for o in house.openings if o.connects_rooms]
        self.assertEqual(len(connecting_doors), 3)
        self._assert_compiles_and_audits_cleanly(dupes)

        # Markdown table with explicit Floor column
        md_floor = (
            "| Floor | Room | Imperial | Metric |\n"
            "| --- | --- | --- | --- |\n"
            "| Ground | Lounge | 15' 6\" x 11' 2\" | 4.72m x 3.40m |\n"
            "| Ground | Kitchen | 12' 0\" x 10' 0\" | 3.66m x 3.05m |\n"
            "| First | Bedroom 1 | 14' 0\" x 11' 0\" | 4.27m x 3.35m |\n"
        )
        table_res = parse_listing_text(md_floor, house_name="Table House")
        self.assertEqual(table_res["rooms_parsed"], 3)
        self.assertEqual({r["floor_level"] for r in table_res["parsed_rooms"]}, {"Ground", "First"})
        self._assert_compiles_and_audits_cleanly(table_res)

        # Bare dimensions without room labels produce warnings and still compile
        bare = parse_listing_text("4.50m x 3.20m\n3.40m x 2.80m", house_name="Bare Dimensions")
        self.assertEqual(bare["rooms_parsed"], 2)
        self.assertTrue(any("without a room name" in w for w in bare["warnings"]))
        self._assert_compiles_and_audits_cleanly(bare, expect_furniture=False)

        # Large 10-room property spanning all common room types
        large_text = "\n".join(
            [
                "Entrance Hall: 3.60m x 1.80m",
                "Living Room: 5.20m x 4.10m",
                "Dining Room: 4.00m x 3.40m",
                "Kitchen/Diner: 5.60m x 3.80m",
                "Utility Room: 2.40m x 1.90m",
                "Conservatory: 3.80m x 3.20m",
                "Study: 3.10m x 2.60m",
                "Master Bedroom: 4.60m x 3.90m",
                "Family Bathroom: 2.80m x 2.40m",
                "Integral Garage: 5.50m x 2.90m",
            ]
        )
        large = parse_listing_text(large_text, house_name="Ten Room House")
        self.assertEqual(large["rooms_parsed"], 10)
        large_house = parse_house_spec(large["spec"])
        self.assertEqual(len([o for o in large_house.openings if o.connects_rooms]), 9)
        self._assert_compiles_and_audits_cleanly(large)

    def test_single_and_two_room_listings_compile_cleanly(self):
        one = parse_listing_text("Studio Room: 5.50m x 4.20m", house_name="Studio Flat")
        self.assertEqual(one["rooms_parsed"], 1)
        self._assert_compiles_and_audits_cleanly(one)

        two = parse_listing_text(
            "Living Room: 4.50m x 3.60m\nBedroom: 3.80m x 3.20m",
            house_name="One Bed Flat",
            ceiling_height_mm=2200,
            wall_thickness_mm=180,
        )
        self.assertEqual(two["rooms_parsed"], 2)
        self.assertEqual(two["spec"]["ceiling_mm"], 2200)
        self.assertEqual(two["spec"]["wall_thickness_mm"], 180)
        self._assert_compiles_and_audits_cleanly(two)

    def test_empty_and_non_dimension_inputs_raise_value_error(self):
        for bad_text in (
            "",
            "   \n\t  ",
            "Guide Price: £450,000\nEPC Rating: C\nCouncil Tax Band D\nTotal Floor Area: 92 sq m",
            "Beautiful Victorian terrace close to schools and parks.",
        ):
            with self.subTest(bad_text=bad_text):
                with self.assertRaises(ValueError):
                    parse_listing_text(bad_text)

        with self.assertRaises(ValueError):
            parse_listing_text("Lounge: 4.5m x 3.5m", market="ZZ")
        with self.assertRaises(ValueError):
            parse_listing_text("Lounge: 4.5m x 3.5m", ceiling_height_mm=1000)
        with self.assertRaises(ValueError):
            parse_listing_text("Lounge: 4.5m x 3.5m", wall_thickness_mm=10)


class IntakeModuleHygieneTests(unittest.TestCase):
    def test_zero_third_party_imports(self):
        tree = ast.parse(INTAKE_PATH.read_text(encoding="utf-8"))
        stdlib_names = set(sys.stdlib_module_names)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertTrue(
                        top in stdlib_names or top == "room_by_room",
                        f"Disallowed third-party import in intake.py: {alias.name!r}",
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertTrue(
                    top in stdlib_names or top == "room_by_room",
                    f"Disallowed third-party import in intake.py: {node.module!r}",
                )

    def test_zero_em_dashes_in_intake_and_tests(self):
        for path in (INTAKE_PATH, TEST_PATH):
            content = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", content, f"Found forbidden em dash in {path.name}")


if __name__ == "__main__":
    unittest.main()
