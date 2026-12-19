"""Comprehensive tests for the declarative parametric compiler and zero-install 2D/3D engine."""

from __future__ import annotations

import ast
import base64
import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET

from room_by_room import cli, house_routes, mcp_server
from room_by_room.parametric import compile_house, parse_house_spec, run_demo

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = ROOT / "examples" / "parametric-demo"
PARAMETRIC_DIR = ROOT / "room_by_room" / "parametric"


def _load_example(name: str) -> dict:
    return json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8-sig"))


class SchemaValidationTests(unittest.TestCase):
    def test_helpful_validation_errors(self):
        cases = [
            ("not a dict", "JSON object"),
            ({"schema_version": 99, "house_name": "Test"}, "Unsupported schema_version"),
            ({"schema_version": 1, "house_name": ""}, "house_name"),
            ({"schema_version": 1, "house_name": "Test", "rooms": []}, "non-empty list"),
            (
                {
                    "house_name": "Test",
                    "rooms": [{"id": "r1", "name": "R1", "rect_mm": [1000, 0, 500, 2000]}],
                },
                "x1 > x0",
            ),
            (
                {
                    "house_name": "Test",
                    "rooms": [{"id": "r1", "name": "R1", "rect_mm": [0, 0, 3000, 3000]}],
                    "openings": [
                        {
                            "id": "d1",
                            "room": "r1",
                            "wall": "north",
                            "offset_mm": 2500,
                            "width_mm": 900,
                            "height_mm": 2000,
                        }
                    ],
                },
                "exceeds",
            ),
            (
                {
                    "house_name": "Test",
                    "rooms": [{"id": "r1", "name": "R1", "rect_mm": [0, 0, 3000, 3000], "open_edges": ["east"]}],
                    "openings": [
                        {
                            "id": "d1",
                            "room": "r1",
                            "wall": "east",
                            "offset_mm": 200,
                            "width_mm": 800,
                            "height_mm": 2000,
                        }
                    ],
                },
                "open edge",
            ),
            (
                {
                    "house_name": "Test",
                    "rooms": [{"id": "r1", "name": "R1", "rect_mm": [0, 0, 3000, 3000]}],
                    "openings": [
                        {"id": "w1", "kind": "window", "room": "r1", "wall": "north", "offset_mm": 500, "width_mm": 1200, "height_mm": 1000},
                        {"id": "w2", "kind": "window", "room": "r1", "wall": "north", "offset_mm": 1200, "width_mm": 1000, "height_mm": 1000},
                    ],
                },
                "overlap",
            ),
            (
                {
                    "house_name": "Test",
                    "rooms": [{"id": "r1", "name": "R1", "rect_mm": [0, 0, 3000, 3000]}],
                    "furniture": [
                        {"id": "f1", "name": "Table", "room": "missing_room", "centre_mm": [1500, 1500], "size_mm": [1000, 800, 750]}
                    ],
                },
                "unknown room",
            ),
            (
                {
                    "house_name": "Test",
                    "rooms": [{"id": "r1", "name": "R1", "rect_mm": [0, 0, 3000, 3000]}],
                    "journeys": [
                        {"id": "j1", "name": "Same spot", "start_mm": [500, 500], "end_mm": [500, 500], "width_mm": 750}
                    ],
                },
                "distinct",
            ),
            (
                {
                    "house_name": "Test",
                    "rooms": [{"id": "r1", "name": "R1", "rect_mm": [0, 0, 3000, 3000]}],
                    "journeys": [
                        {
                            "id": "j1",
                            "name": "Bad clearance ref",
                            "start_mm": [500, 500],
                            "end_mm": [2500, 2500],
                            "width_mm": 750,
                            "include_clearances": ["does_not_exist"],
                        }
                    ],
                },
                "unknown furniture",
            ),
        ]
        for bad_spec, pattern in cases:
            with self.subTest(pattern=pattern):
                with self.assertRaisesRegex(ValueError, pattern):
                    parse_house_spec(bad_spec)

    def test_polygon_room_l_shape_compiles(self):
        spec = {
            "schema_version": 1,
            "house_name": "L-Shaped Studio",
            "market": "US",
            "rooms": [
                {
                    "id": "studio",
                    "name": "Main Studio",
                    "polygon_mm": [[0, 0], [5000, 0], [5000, 2600], [2800, 2600], [2800, 4400], [0, 4400]],
                }
            ],
            "openings": [
                {"id": "entry", "kind": "door", "door_type": "hinged", "room": "studio", "wall": "edge_0", "offset_mm": 600, "width_mm": 900, "height_mm": 2040}
            ],
            "furniture": [
                {"id": "desk", "name": "Oak table", "asset": "dining_table", "room": "studio", "centre_mm": [1400, 3400], "size_mm": [1400, 750, 750], "price": 520}
            ],
            "journeys": [
                {"id": "walk_in", "name": "Entry to studio", "start_mm": [1000, 1400], "end_mm": [4200, 1400], "width_mm": 800}
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            res = compile_house(spec, Path(tmp))
            self.assertEqual(res["units"], "imperial")
            self.assertEqual(res["currency"], "USD")
            # L-shape area: 5.0 * 2.6 + 2.8 * 1.8 = 13.0 + 5.04 = 18.04 m2
            self.assertAlmostEqual(res["rooms"][0]["area_m2"], 18.04, places=2)
            self.assertEqual(res["route_results"]["walk_in"]["status"], "fits")


class CompileAllExamplesTests(unittest.TestCase):
    EXAMPLES = ("maple-cottage.json", "maple-cottage-fixed.json", "willow-terrace.json")

    def test_compile_all_examples_in_metric_and_imperial(self):
        expected_files = {
            "plan_svg",
            "viewer_3d_html",
            "scene_gltf",
            "model_ifc",
            "routes_json",
            "freecad_script",
            "blender_script",
            "manifest_json",
        }
        for filename in self.EXAMPLES:
            spec = _load_example(filename)
            for unit_system in ("metric", "imperial"):
                with self.subTest(spec=filename, units=unit_system):
                    with tempfile.TemporaryDirectory() as tmp:
                        out = Path(tmp)
                        result = compile_house(spec, out, units=unit_system)

                        # Required return contract
                        self.assertEqual(result["house_name"], spec["house_name"])
                        self.assertEqual(result["units"], unit_system)
                        self.assertEqual(result["market"], "UK")
                        self.assertEqual(result["currency"], "GBP")
                        self.assertEqual(result["item_count"], len(spec["furniture"]))
                        self.assertEqual(len(result["rooms"]), len(spec["rooms"]))
                        self.assertGreater(result["total_cost"], 0)
                        for room_row in result["rooms"]:
                            self.assertGreater(room_row["area_m2"], 5.0)
                        self.assertEqual(set(result["files"]), expected_files)
                        for rel_path in result["files"].values():
                            self.assertTrue((out / rel_path).is_file(), f"Missing {rel_path}")

                        # Verify manifest.json matches returned dict
                        disk_manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
                        self.assertEqual(disk_manifest["house_name"], result["house_name"])
                        self.assertEqual(disk_manifest["units"], unit_system)

                        # Verify plan.svg is valid XML with expected rooms, dimensions, key and route overlay
                        svg_text = (out / "plan.svg").read_text(encoding="utf-8")
                        self.assertNotIn("\u2014", svg_text)
                        svg_root = ET.fromstring(svg_text)
                        self.assertTrue(svg_root.tag.endswith("svg"))
                        self.assertIn("DRAWING KEY", svg_text)
                        self.assertIn("CONTINUOUS ROUTE CHECKS", svg_text)
                        self.assertIn('class="walking-routes"', svg_text)
                        self.assertIn('class="north-arrow"', svg_text)
                        self.assertIn('class="scale-bar"', svg_text)
                        for room in spec["rooms"]:
                            self.assertIn(room["name"], svg_text)
                        if unit_system == "imperial":
                            self.assertIn("IMPERIAL (ft-in)", svg_text)
                            self.assertIn("sq ft", svg_text)
                            self.assertRegex(svg_text, r"\b(2|5) ft\b")
                        else:
                            self.assertIn("METRIC (mm / m)", svg_text)
                            self.assertIn("m²", svg_text)
                        self.assertNotIn("&amp;amp;", svg_text)

                        # Verify scene.gltf is valid glTF 2.0 with decodable base64 buffers
                        gltf_text = (out / "scene.gltf").read_text(encoding="utf-8")
                        gltf = json.loads(gltf_text)
                        self.assertEqual(gltf["asset"]["version"], "2.0")
                        self.assertGreater(len(gltf["meshes"]), 0)
                        self.assertGreater(len(gltf["nodes"]), 0)
                        self.assertGreater(len(gltf["materials"]), 0)
                        self.assertEqual(len(gltf["buffers"]), 1)
                        buf = gltf["buffers"][0]
                        prefix = "data:application/octet-stream;base64,"
                        self.assertTrue(buf["uri"].startswith(prefix))
                        raw_bytes = base64.b64decode(buf["uri"][len(prefix) :])
                        self.assertEqual(len(raw_bytes), buf["byteLength"])
                        self.assertGreater(len(raw_bytes), 500)
                        for bv in gltf["bufferViews"]:
                            self.assertLessEqual(bv["byteOffset"] + bv["byteLength"], len(raw_bytes))
                        for mesh in gltf["meshes"]:
                            for prim in mesh["primitives"]:
                                pos_acc = gltf["accessors"][prim["attributes"]["POSITION"]]
                                self.assertEqual(pos_acc["type"], "VEC3")
                                self.assertEqual(len(pos_acc["min"]), 3)
                                self.assertEqual(len(pos_acc["max"]), 3)

                        # Verify viewer_3d.html is offline self-contained with all controls
                        viewer_text = (out / "viewer_3d.html").read_text(encoding="utf-8")
                        self.assertNotIn("\u2014", viewer_text)
                        self.assertNotRegex(viewer_text, r'<script[^>]+src=["\']https?://')
                        self.assertNotRegex(viewer_text, r'<link[^>]+href=["\']https?://')
                        for token in (
                            "Isometric",
                            "Top Plan",
                            "Eye-Level Entry",
                            "Seated View",
                            "Roof / Cutaway",
                            "Furniture Labels",
                            "Clearance Zones",
                            "Walking Routes",
                            "Imperial",
                            "Metric",
                        ):
                            self.assertIn(token, viewer_text)
                        match = re.search(
                            r'<script type="application/json" id="scene-data">(.*?)</script>',
                            viewer_text,
                            re.DOTALL,
                        )
                        self.assertIsNotNone(match)
                        embedded = json.loads(match.group(1).replace("<\\/", "</"))
                        self.assertEqual(embedded["house_name"], spec["house_name"])
                        self.assertGreater(len(embedded["prisms"]), 10)

                        # Verify FreeCAD and Blender scripts parse cleanly via ast.parse
                        fc_src = (out / "build_freecad.py").read_text(encoding="utf-8")
                        bl_src = (out / "build_blender.py").read_text(encoding="utf-8")
                        self.assertNotIn("\u2014", fc_src)
                        self.assertNotIn("\u2014", bl_src)
                        ast.parse(fc_src, filename="build_freecad.py")
                        ast.parse(bl_src, filename="build_blender.py")
                        self.assertIn("build_wall", fc_src)
                        self.assertIn("importIFC", fc_src)
                        self.assertIn("freecad_readback.json", fc_src)
                        self.assertIn("import room_assets", bl_src)
                        self.assertIn("Cam_Overhead_Plan", bl_src)
                        self.assertIn("Cam_EyeLevel_Entry", bl_src)
                        self.assertIn("blender_readback.json", bl_src)


class RouteClearanceAndDoorsTests(unittest.TestCase):
    def test_maple_cottage_before_is_restricted_and_after_fits_via_house_routes(self):
        before_spec = _load_example("maple-cottage.json")
        after_spec = _load_example("maple-cottage-fixed.json")
        with tempfile.TemporaryDirectory() as tmp:
            before_dir = Path(tmp) / "before"
            after_dir = Path(tmp) / "after"
            before = compile_house(before_spec, before_dir)
            after = compile_house(after_spec, after_dir)

            # Direct verification via room_by_room.house_routes.analyse on emitted .routes.json
            before_study = json.loads((before_dir / "routes.routes.json").read_text(encoding="utf-8"))
            after_study = json.loads((after_dir / "routes.routes.json").read_text(encoding="utf-8"))
            direct_before = house_routes.analyse(before_study, "baseline")
            direct_after = house_routes.analyse(after_study, "baseline")

            # Hinged open door leaf is explicitly represented as an obstacle in routes.routes.json
            self.assertIn("Hallway door (open leaf)", before_study["obstacles"])

            # Baseline hits a realistic pinch below 750 mm -> restricted
            b_shop = before["route_results"]["carry_shopping"]
            self.assertEqual(b_shop["status"], "restricted")
            self.assertLess(b_shop["tested_mm"], 750)
            self.assertEqual(b_shop["tested_mm"], direct_before["carry_shopping"]["tested_mm"])
            self.assertIsNotNone(b_shop["pinch_mm"])
            self.assertTrue(b_shop["beside"])

            # Rearranged clears above 900 mm -> fits
            a_shop = after["route_results"]["carry_shopping"]
            self.assertEqual(a_shop["status"], "fits")
            self.assertGreater(a_shop["tested_mm"], 900)
            self.assertEqual(a_shop["tested_mm"], direct_after["carry_shopping"]["tested_mm"])
            self.assertEqual(after["route_results"]["hall_to_garden"]["status"], "fits")

            # Pinch callout text appears in baseline SVG
            svg_before = (before_dir / "plan.svg").read_text(encoding="utf-8")
            self.assertIn("RESTRICTED:", svg_before)
            self.assertIn("Pinch beside", svg_before)

    def test_willow_terrace_multi_room_sliding_doors_and_route(self):
        spec = _load_example("willow-terrace.json")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            result = compile_house(spec, out)
            study = json.loads((out / "routes.routes.json").read_text(encoding="utf-8"))

            # Sliding door fixed panel & parked leaf are modelled cleanly in .routes.json
            self.assertIn("Conservatory sliding doors (fixed panel)", study["obstacles"])
            self.assertIn("Conservatory sliding doors (parked leaf)", study["obstacles"])

            # Multi-room journey crosses Kitchen -> Dining -> Conservatory through the open sliding door
            tea = result["route_results"]["kitchen_to_conservatory"]
            self.assertEqual(tea["status"], "fits")
            self.assertGreaterEqual(tea["tested_mm"], 820)
            ys = [pt[1] for pt in tea["path_mm"]]
            self.assertLess(min(ys), 3600)
            self.assertGreater(max(ys), 5000)

            hall = result["route_results"]["hall_to_dining"]
            self.assertEqual(hall["status"], "fits")


class DemoAndIntegrationTests(unittest.TestCase):
    def test_run_demo_completes_cleanly_in_temp_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "demo-out"
            result = run_demo(out, units="metric", open_browser=False)

            self.assertTrue((out / "manifest.json").is_file())
            self.assertTrue((out / "index.html").is_file())
            self.assertTrue((out / "before" / "plan.svg").is_file())
            self.assertTrue((out / "after" / "plan.svg").is_file())
            self.assertTrue((out / "willow-terrace" / "viewer_3d.html").is_file())

            comp = result["comparison"]
            self.assertEqual(comp["before_status"], "restricted")
            self.assertEqual(comp["after_status"], "fits")
            self.assertGreater(comp["carry_shopping_gain_mm"], 250)

            index_html = (out / "index.html").read_text(encoding="utf-8")
            self.assertGreater(len(index_html), 2000)
            self.assertIn("Maple Cottage", index_html)

    def test_mcp_compile_floorplan_and_cli_compile(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_mcp = Path(tmp) / "mcp-out"
            server = mcp_server.RoomByRoomMCPServer(houses_dir=Path(tmp) / "houses")
            resp = server.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {
                        "name": "compile_floorplan",
                        "arguments": {
                            "spec_path": str(EXAMPLES_DIR / "maple-cottage.json"),
                            "output_dir": str(out_mcp),
                            "units": "imperial",
                        },
                    },
                }
            )
            self.assertIsNotNone(resp)
            self.assertNotIn("error", resp)
            payload = json.loads(resp["result"]["content"][0]["text"])
            self.assertEqual(payload["units"], "imperial")
            self.assertEqual(payload["route_results"]["carry_shopping"]["status"], "restricted")
            self.assertTrue((out_mcp / "plan.svg").is_file())

            out_cli = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                cli.main(["compile", str(EXAMPLES_DIR / "maple-cottage-fixed.json"), "--output", str(out_cli)])
            self.assertTrue((out_cli / "viewer_3d.html").is_file())

    def test_no_em_dashes_in_parametric_source_or_examples(self):
        for folder in (PARAMETRIC_DIR, EXAMPLES_DIR):
            for path in sorted(folder.rglob("*")):
                if path.is_file() and path.suffix in {".py", ".json", ".md"}:
                    text = path.read_text(encoding="utf-8")
                    self.assertNotIn("\u2014", text, f"Found em dash in {path}")


if __name__ == "__main__":
    unittest.main()
