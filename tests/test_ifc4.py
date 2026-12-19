"""Comprehensive tests for the zero-dependency IFC4 STEP BIM exporter."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import re
import sys
import tempfile
import unittest

from room_by_room.parametric.ifc4 import (
    IFC4_CAVEAT,
    IFC_GUID_ALPHABET,
    deterministic_ifc_guid,
    escape_ifc_string,
    export_ifc4,
    is_valid_ifc_guid,
    validate_ifc_step,
)
from room_by_room.parametric.schema import parse_house_spec

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = ROOT / "examples" / "parametric-demo"
IFC4_MODULE_PATH = ROOT / "room_by_room" / "parametric" / "ifc4.py"
TEST_MODULE_PATH = Path(__file__).resolve()

ALL_SIX_EXAMPLES = (
    "accessible-bathroom.json",
    "brooklyn-brownstone.json",
    "maple-cottage-fixed.json",
    "maple-cottage.json",
    "studio-flat-loft.json",
    "willow-terrace.json",
)


def _load_example(filename: str) -> dict:
    return json.loads((EXAMPLES_DIR / filename).read_text(encoding="utf-8-sig"))


class Ifc4GuidAndEscapingTests(unittest.TestCase):
    def test_deterministic_guid_format_and_stability(self):
        g1 = deterministic_ifc_guid("Maple Cottage|R1", "wall:Wall_H1")
        g2 = deterministic_ifc_guid("Maple Cottage|R1", "wall:Wall_H1")
        g3 = deterministic_ifc_guid("Maple Cottage|R1", "wall:Wall_H2")
        g4 = deterministic_ifc_guid("Willow Terrace|R1", "wall:Wall_H1")

        self.assertEqual(g1, g2)
        self.assertNotEqual(g1, g3)
        self.assertNotEqual(g1, g4)
        for guid in (g1, g3, g4):
            self.assertEqual(len(guid), 22)
            self.assertIn(guid[0], "0123")
            self.assertTrue(all(ch in IFC_GUID_ALPHABET for ch in guid))
            self.assertTrue(is_valid_ifc_guid(guid))

    def test_is_valid_ifc_guid_rejects_bad_values(self):
        self.assertFalse(is_valid_ifc_guid(""))
        self.assertFalse(is_valid_ifc_guid("short"))
        self.assertFalse(is_valid_ifc_guid("0" * 21))
        self.assertFalse(is_valid_ifc_guid("0" * 23))
        # First character must be 0..3 for a 128-bit UUID.
        self.assertFalse(is_valid_ifc_guid("4" + "0" * 21))
        self.assertFalse(is_valid_ifc_guid("Z" + "0" * 21))
        # Characters outside the buildingSMART 64-char alphabet.
        self.assertFalse(is_valid_ifc_guid("0" + "!" * 21))
        self.assertFalse(is_valid_ifc_guid("0" + "-" * 21))

    def test_escape_ifc_string_quotes_backslashes_and_unicode(self):
        self.assertEqual(escape_ifc_string("O'Connor's Kitchen"), "'O''Connor''s Kitchen'")
        self.assertEqual(escape_ifc_string(r"A\B"), r"'A\\B'")
        self.assertEqual(escape_ifc_string("Line 1\nLine 2\tEnd"), "'Line 1 Line 2 End'")
        # Non-ASCII BMP characters encoded via \X2\....\X0\.
        self.assertEqual(escape_ifc_string("Café 33 m² (£500)"), r"'Caf\X2\00E9\X0\ 33 m\X2\00B2\X0\ (\X2\00A3\X0\500)'")
        # Consecutive BMP characters grouped into one \X2\...\X0\ sequence.
        self.assertEqual(escape_ifc_string("£€"), r"'\X2\00A320AC\X0\'")
        # Supplementary plane character encoded via \X4\........\X0\.
        self.assertEqual(escape_ifc_string("\U0001F3E0"), r"'\X4\0001F3E0\X0\'")

    def test_step_strings_with_quotes_hashes_parens_and_unicode_validate_cleanly(self):
        spec = {
            "schema_version": 1,
            "house_name": "O'Neill's Café Flat #4 (Ground)",
            "option_name": "Phase #2 (20 m²)",
            "rooms": [
                {
                    "id": "cafe_room",
                    "name": "Front Café (#1)",
                    "rect_mm": [0, 0, 4000, 3000],
                }
            ],
            "furniture": [
                {
                    "id": "table_1",
                    "name": "Chef's Table #99 (Oak & £450)",
                    "asset": "dining_table",
                    "room": "cafe_room",
                    "centre_mm": [2000, 1500],
                    "size_mm": [1200, 800, 750],
                    "notes": "Retain 'as-is' near wall #42 (east).",
                }
            ],
        }
        res = export_ifc4(spec, timestamp="2026-01-01T00:00:00")
        val = validate_ifc_step(res["ifc_text"])
        self.assertTrue(val["valid"], f"Unexpected validation errors: {val['errors']}")
        self.assertEqual(val["dangling_references"], [])
        self.assertIn("O''Neill''s Caf\\X2\\00E9\\X0\\ Flat #4 (Ground)", res["ifc_text"])


class Ifc4AllExamplesExportTests(unittest.TestCase):
    def test_all_six_parametric_demo_examples_export_and_validate(self):
        discovered = sorted(p.name for p in EXAMPLES_DIR.glob("*.json"))
        self.assertEqual(tuple(discovered), ALL_SIX_EXAMPLES)

        for filename in ALL_SIX_EXAMPLES:
            with self.subTest(example=filename):
                path = EXAMPLES_DIR / filename
                spec = _load_example(filename)
                house = parse_house_spec(spec)
                expected_doors = sum(1 for op in house.openings if op.kind == "door")
                expected_windows = sum(1 for op in house.openings if op.kind == "window")

                with tempfile.TemporaryDirectory() as tmp:
                    out_ifc = Path(tmp) / f"{path.stem}.ifc"
                    res = export_ifc4(path, output_path=out_ifc, timestamp="2026-06-01T12:00:00")

                    # Return dict contract.
                    self.assertEqual(res["schema"], "IFC4")
                    self.assertEqual(res["project_name"], house.house_name)
                    self.assertEqual(res["output_path"], str(out_ifc))
                    self.assertEqual(res["caveat"], IFC4_CAVEAT)
                    self.assertTrue(out_ifc.is_file())
                    disk_text = out_ifc.read_text(encoding="utf-8")
                    self.assertEqual(disk_text, res["ifc_text"])
                    self.assertNotIn("\u2014", disk_text)

                    # Exact counts against compiled house_spec.
                    counts = res["counts"]
                    self.assertEqual(counts["spaces"], len(house.rooms))
                    self.assertEqual(counts["walls"], len(house.walls))
                    self.assertEqual(counts["openings"], len(house.openings))
                    self.assertEqual(counts["doors"], expected_doors)
                    self.assertEqual(counts["windows"], expected_windows)
                    self.assertEqual(counts["furniture"], len(house.furniture))
                    self.assertGreater(counts["entities"], 50)

                    # Structural STEP validation.
                    val = validate_ifc_step(disk_text)
                    self.assertTrue(val["valid"], f"{filename} failed validation: {val['errors']}")
                    self.assertEqual(val["schema"], "IFC4")
                    self.assertEqual(val["dangling_references"], [])
                    self.assertEqual(val["duplicate_ids"], [])
                    self.assertEqual(val["invalid_global_ids"], [])
                    self.assertEqual(val["duplicate_global_ids"], [])
                    self.assertEqual(val["counts"], counts)

                    # Required IFC4 header, units, contexts, hierarchy and property sets.
                    self.assertIn("FILE_DESCRIPTION(('ViewDefinition [ReferenceView_V1.2]'),'2;1');", disk_text)
                    self.assertIn("FILE_SCHEMA(('IFC4'));", disk_text)
                    self.assertIn("IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.)", disk_text)
                    self.assertIn("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)", disk_text)
                    self.assertIn("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)", disk_text)
                    self.assertIn("IFCSIUNIT(*,.PLANEANGLEUNIT.,$,.RADIAN.)", disk_text)
                    self.assertIn("IFCGEOMETRICREPRESENTATIONCONTEXT(", disk_text)
                    self.assertIn("IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Body','Model'", disk_text)
                    self.assertIn("IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Axis','Model'", disk_text)
                    self.assertEqual(val["entity_counts"]["IFCPROJECT"], 1)
                    self.assertEqual(val["entity_counts"]["IFCSITE"], 1)
                    self.assertEqual(val["entity_counts"]["IFCBUILDING"], 1)
                    self.assertEqual(val["entity_counts"]["IFCBUILDINGSTOREY"], 1)
                    self.assertEqual(val["entity_counts"]["IFCRELAGGREGATES"], 4)
                    self.assertEqual(val["entity_counts"]["IFCRELVOIDSELEMENT"], len(house.openings))
                    self.assertEqual(val["entity_counts"]["IFCRELFILLSELEMENT"], expected_doors + expected_windows)
                    self.assertEqual(val["entity_counts"]["IFCRELCONTAINEDINSPATIALSTRUCTURE"], 1)
                    self.assertIn("'Qto_SpaceBaseQuantities'", disk_text)
                    self.assertIn("'NetFloorArea'", disk_text)
                    self.assertIn("'GrossVolume'", disk_text)
                    self.assertIn("'Pset_DoorCommon'", disk_text)
                    self.assertIn("'Pset_WindowCommon'", disk_text)
                    self.assertIn("'Pset_RoomByRoomItem'", disk_text)

                    # Also verify in-memory export without output_path returns output_path=None.
                    mem_res = export_ifc4(spec, timestamp="2026-06-01T12:00:00")
                    self.assertIsNone(mem_res["output_path"])
                    self.assertEqual(mem_res["counts"], counts)


class Ifc4GeometryAndEdgeCasesTests(unittest.TestCase):
    def test_l_shape_polygon_room_partition_wall_archway_and_custom_status(self):
        spec = {
            "schema_version": 1,
            "house_name": "L-Shape Studio Annex",
            "option_name": "Proposed studio",
            "revision": "R3",
            "north_deg": 30,
            "wall_thickness_mm": 200,
            "internal_wall_thickness_mm": 110,
            "ceiling_mm": 2600,
            "rooms": [
                {
                    "id": "studio",
                    "name": "L-Shape Studio",
                    "category": "living",
                    "floor_finish": "oak",
                    "ceiling_mm": 2600,
                    "polygon_mm": [
                        [0, 0],
                        [5000, 0],
                        [5000, 2600],
                        [2800, 2600],
                        [2800, 4400],
                        [0, 4400],
                    ],
                }
            ],
            "walls": [
                {
                    "id": "study_partition",
                    "name": "Study screen wall",
                    "start_mm": [2800, 1200],
                    "end_mm": [2800, 2600],
                    "thickness_mm": 110,
                    "height_mm": 2400,
                    "kind": "interior",
                }
            ],
            "openings": [
                {
                    "id": "front_door",
                    "name": "Studio entry door",
                    "kind": "door",
                    "door_type": "hinged",
                    "room": "studio",
                    "wall": "edge_0",
                    "offset_mm": 600,
                    "width_mm": 900,
                    "height_mm": 2050,
                    "hinge": "start",
                    "swing": "inward",
                },
                {
                    "id": "garden_sliders",
                    "name": "Garden sliding doors",
                    "kind": "door",
                    "door_type": "sliding",
                    "room": "studio",
                    "wall": "edge_1",
                    "offset_mm": 300,
                    "width_mm": 1800,
                    "height_mm": 2100,
                    "panels": 2,
                    "slide_to": "end",
                },
                {
                    "id": "nook_arch",
                    "name": "Alcove archway",
                    "kind": "archway",
                    "room": "studio",
                    "wall": "edge_2",
                    "offset_mm": 400,
                    "width_mm": 1200,
                    "height_mm": 2150,
                },
                {
                    "id": "west_win",
                    "name": "West clerestory window",
                    "kind": "window",
                    "room": "studio",
                    "wall": "edge_5",
                    "offset_mm": 900,
                    "width_mm": 1600,
                    "sill_mm": 1100,
                    "height_mm": 1100,
                },
            ],
            "furniture": [
                {
                    "id": "desk_1",
                    "name": "Corner oak desk",
                    "asset": "desk",
                    "room": "studio",
                    "centre_mm": [1200, 3500],
                    "size_mm": [1400, 700, 740],
                    "yaw_deg": 45,
                    "permission": "reposition",
                    "status": "new_purchase",
                },
                {
                    "id": "pendant_1",
                    "name": "Over-desk pendant",
                    "asset": "pendant",
                    "room": "studio",
                    "centre_mm": [1200, 3500],
                    "size_mm": [320, 320, 180],
                    "elevation_mm": 1850,
                    "yaw_deg": 0,
                    "permission": "optional",
                    "status": "retained",
                },
            ],
        }

        res = export_ifc4(spec, timestamp="2026-01-15T09:30:00")
        ifc = res["ifc_text"]
        val = validate_ifc_step(ifc)
        self.assertTrue(val["valid"], f"Validation errors: {val['errors']}")

        # 6 polygon perimeter walls + 1 explicit partition wall = 7 walls.
        self.assertEqual(res["counts"]["spaces"], 1)
        self.assertEqual(res["counts"]["walls"], 7)
        self.assertEqual(res["counts"]["openings"], 4)
        self.assertEqual(res["counts"]["doors"], 2)
        self.assertEqual(res["counts"]["windows"], 1)
        self.assertEqual(res["counts"]["furniture"], 2)

        # Archway creates an opening + void without a door or window fill.
        self.assertEqual(val["entity_counts"]["IFCOPENINGELEMENT"], 4)
        self.assertEqual(val["entity_counts"]["IFCRELVOIDSELEMENT"], 4)
        self.assertEqual(val["entity_counts"]["IFCRELFILLSELEMENT"], 3)

        # L-shape area: 5.0 * 2.6 + 2.8 * 1.8 = 18.04 m2; volume = 18.04 * 2.6 = 46.904 m3.
        self.assertIn("IFCQUANTITYAREA('NetFloorArea',$,$,18.04,$);", ifc)
        self.assertIn("IFCQUANTITYVOLUME('GrossVolume',$,$,46.904,$);", ifc)
        self.assertIn("IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'studio_profile'", ifc)

        # Verify closed 7-vertex polyline for the 6-vertex L-shape polygon.
        poly_match = re.search(r"IFCARBITRARYCLOSEDPROFILEDEF\(\.AREA\.,'studio_profile',#(\d+)\);", ifc)
        self.assertIsNotNone(poly_match)
        poly_id = poly_match.group(1)
        polyline_match = re.search(rf"#{poly_id}=IFCPOLYLINE\(\(([^)]+)\)\);", ifc)
        self.assertIsNotNone(polyline_match)
        pts = polyline_match.group(1).split(",")
        self.assertEqual(len(pts), 7)
        self.assertEqual(pts[0], pts[-1])

        # Verify exact Z elevation (1850 mm) and 45 deg rotation direction on furniture.
        self.assertIn("IFCCARTESIANPOINT((1200.0,3500.0,1850.0));", ifc)
        cos45 = f"{math.cos(math.radians(45)):.6f}"
        self.assertIn(f"IFCDIRECTION(({cos45},{cos45},0.0));", ifc)

        # Verify custom furniture status and Pset_RoomByRoomItem properties.
        self.assertIn("IFCPROPERTYSINGLEVALUE('Status',$,IFCLABEL('new_purchase'),$);", ifc)
        self.assertIn("IFCPROPERTYSINGLEVALUE('Status',$,IFCLABEL('retained'),$);", ifc)
        self.assertIn("IFCPROPERTYSINGLEVALUE('Asset',$,IFCLABEL('desk'),$);", ifc)
        self.assertIn("IFCPROPERTYSINGLEVALUE('Permission',$,IFCLABEL('reposition'),$);", ifc)

        # Verify partition wall uses PARTITIONING PredefinedType and TrueNorth reflects north_deg=30.
        self.assertIn(".PARTITIONING.);", ifc)
        self.assertIn("IFCDIRECTION((0.5,0.866025));", ifc)

    def test_compiled_house_input_and_invalid_inputs(self):
        house = parse_house_spec(_load_example("maple-cottage-fixed.json"))
        res = export_ifc4(house, timestamp="2026-01-01T00:00:00")
        self.assertEqual(res["project_name"], "Maple Cottage")
        self.assertTrue(validate_ifc_step(res["ifc_text"])["valid"])

        with self.assertRaises(TypeError):
            export_ifc4(12345)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            export_ifc4({"schema_version": 1, "house_name": "Bad"}, timestamp="not-a-date")


class Ifc4DeterminismTests(unittest.TestCase):
    def test_byte_identical_with_fixed_timestamp(self):
        spec = _load_example("willow-terrace.json")
        r1 = export_ifc4(spec, timestamp="2026-03-15T10:20:30")
        r2 = export_ifc4(spec, timestamp="2026-03-15T10:20:30")
        self.assertEqual(r1["ifc_text"], r2["ifc_text"])
        self.assertEqual(r1["counts"], r2["counts"])

    def test_different_timestamps_preserve_all_guids_and_geometry(self):
        spec = _load_example("maple-cottage-fixed.json")
        r1 = export_ifc4(spec, timestamp="2026-01-01T00:00:00")
        r2 = export_ifc4(spec, timestamp="2026-12-31T23:59:59")
        self.assertNotEqual(r1["ifc_text"], r2["ifc_text"])

        lines1 = r1["ifc_text"].splitlines()
        lines2 = r2["ifc_text"].splitlines()
        self.assertEqual(len(lines1), len(lines2))
        diffs = [(i, a, b) for i, (a, b) in enumerate(zip(lines1, lines2)) if a != b]
        # Only FILE_NAME (timestamp) and IFCOWNERHISTORY (CreationDate) may differ.
        self.assertEqual(len(diffs), 2)
        self.assertTrue(diffs[0][1].startswith("FILE_NAME("))
        self.assertIn("IFCOWNERHISTORY(", diffs[1][1])


class Ifc4ValidatorNegativeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.valid_ifc = export_ifc4(
            _load_example("accessible-bathroom.json"),
            timestamp="2026-01-01T00:00:00",
        )["ifc_text"]

    def test_rejects_empty_and_missing_envelope(self):
        self.assertFalse(validate_ifc_step("")["valid"])
        no_header = self.valid_ifc.replace("ISO-10303-21;\n", "", 1)
        self.assertFalse(validate_ifc_step(no_header)["valid"])
        no_footer = self.valid_ifc.replace("END-ISO-10303-21;\n", "", 1)
        self.assertFalse(validate_ifc_step(no_footer)["valid"])

    def test_rejects_wrong_schema(self):
        ifc2x3 = self.valid_ifc.replace("FILE_SCHEMA(('IFC4'));", "FILE_SCHEMA(('IFC2X3'));", 1)
        res = validate_ifc_step(ifc2x3)
        self.assertFalse(res["valid"])
        self.assertEqual(res["schema"], "IFC2X3")

    def test_rejects_dangling_reference(self):
        broken = self.valid_ifc.replace("IFCRELVOIDSELEMENT(", "IFCRELVOIDSELEMENT(#999999,", 1)
        res = validate_ifc_step(broken)
        self.assertFalse(res["valid"])
        self.assertIn(999999, res["dangling_references"])

    def test_rejects_duplicate_entity_id(self):
        broken = self.valid_ifc.replace("#2=", "#1=", 1)
        res = validate_ifc_step(broken)
        self.assertFalse(res["valid"])
        self.assertIn(1, res["duplicate_ids"])

    def test_rejects_unbalanced_quotes_and_parens(self):
        bad_quote = self.valid_ifc.replace("'Ground Floor'", "'Ground Floor", 1)
        self.assertFalse(validate_ifc_step(bad_quote)["valid"])
        bad_paren = self.valid_ifc.replace("IFCPROJECT(", "IFCPROJECT((", 1)
        self.assertFalse(validate_ifc_step(bad_paren)["valid"])

    def test_rejects_invalid_and_duplicate_global_ids(self):
        bad_guid = re.sub(r"IFCPROJECT\('[^']+'", "IFCPROJECT('BAD_GUID'", self.valid_ifc, count=1)
        res_bad = validate_ifc_step(bad_guid)
        self.assertFalse(res_bad["valid"])
        self.assertEqual(len(res_bad["invalid_global_ids"]), 1)

        proj_guid = re.search(r"IFCPROJECT\('([^']+)'", self.valid_ifc).group(1)  # type: ignore[union-attr]
        dup_guid = re.sub(
            r"IFCSITE\('[^']+'",
            f"IFCSITE('{proj_guid}'",
            self.valid_ifc,
            count=1,
        )
        res_dup = validate_ifc_step(dup_guid)
        self.assertFalse(res_dup["valid"])
        self.assertIn(proj_guid, res_dup["duplicate_global_ids"])


class Ifc4HygieneAndZeroDependencyTests(unittest.TestCase):
    def test_zero_third_party_imports_in_ifc4_module(self):
        source = IFC4_MODULE_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(IFC4_MODULE_PATH))
        stdlib = set(sys.stdlib_module_names)
        imported_roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_roots.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_roots.add(node.module.split(".")[0])

        disallowed = sorted(mod for mod in imported_roots if mod not in stdlib and mod != "room_by_room")
        self.assertEqual(disallowed, [], f"Found disallowed non-stdlib imports: {disallowed}")

    def test_no_em_dashes_in_ifc4_or_tests(self):
        for path in (IFC4_MODULE_PATH, TEST_MODULE_PATH):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Found em dash in {path}")


if __name__ == "__main__":
    unittest.main()
