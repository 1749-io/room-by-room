"""Tests for the global parametric examples and parametric-floorplan agent skill."""

from __future__ import annotations

import ast
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET

from shapely.geometry import Point, Polygon, shape
from shapely.ops import unary_union

from room_by_room import house_routes
from room_by_room.parametric import compile_house, parse_house_spec
from tools import check_docs

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = ROOT / "examples" / "parametric-demo"
CATALOGUE_PATH = ROOT / "skills" / "blender-interiors" / "scripts" / "room_assets" / "catalogue.json"
PARTS_PATH = ROOT / "skills" / "blender-interiors" / "scripts" / "room_assets" / "parts.py"
SKILL_DIR = ROOT / "skills" / "parametric-floorplan"
SKILL_MD = SKILL_DIR / "SKILL.md"
SKILL_YAML = SKILL_DIR / "agents" / "openai.yaml"
EXAMPLES_README = EXAMPLES_DIR / "README.md"

NEW_EXAMPLES = (
    "brooklyn-brownstone.json",
    "studio-flat-loft.json",
    "accessible-bathroom.json",
)


def _load_spec(filename: str) -> dict:
    return json.loads((EXAMPLES_DIR / filename).read_text(encoding="utf-8-sig"))


def _load_catalogue() -> dict:
    return json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["assets"]


def _load_palette() -> set[str]:
    tree = ast.parse(PARTS_PATH.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and getattr(node.targets[0], "id", None) == "PALETTE":
            return set(ast.literal_eval(node.value))
    raise AssertionError("Could not locate PALETTE in room_assets/parts.py")


def _blender_executable() -> str | None:
    exe = os.environ.get("BLENDER", "").strip()
    if exe and Path(exe).is_file():
        return exe
    return None


class GlobalExamplesCatalogueAndGeometryTests(unittest.TestCase):
    def test_all_three_specs_use_valid_catalogue_assets_sizes_finishes_and_no_overlaps(self):
        catalogue = _load_catalogue()
        palette = _load_palette()

        for filename in NEW_EXAMPLES:
            with self.subTest(spec=filename):
                spec = _load_spec(filename)
                house = parse_house_spec(spec)
                self.assertGreater(len(house.furniture), 0)

                obstacle_polys: list[tuple[str, Polygon]] = []
                for item in house.furniture:
                    self.assertIn(
                        item.asset,
                        catalogue,
                        f"{filename}: item {item.id!r} uses non-catalogue asset {item.asset!r}",
                    )
                    entry = catalogue[item.asset]
                    low = entry["size"]["min"]
                    high = entry["size"]["max"]
                    for axis, (val, lo, hi) in enumerate(zip(item.size_mm, low, high)):
                        self.assertGreaterEqual(
                            val,
                            lo,
                            f"{filename}: {item.id} ({item.asset}) axis {axis} = {val} < min {lo}",
                        )
                        self.assertLessEqual(
                            val,
                            hi,
                            f"{filename}: {item.id} ({item.asset}) axis {axis} = {val} > max {hi}",
                        )

                    for finish_role, finish_val in item.finishes.items():
                        self.assertIn(
                            finish_role,
                            entry["finishes"],
                            f"{filename}: {item.id} unknown finish role {finish_role!r} for {item.asset}",
                        )
                        self.assertIn(
                            finish_val,
                            palette,
                            f"{filename}: {item.id} unknown palette colour {finish_val!r}",
                        )

                    for opt_key in item.options:
                        self.assertIn(
                            opt_key,
                            entry["options"],
                            f"{filename}: {item.id} unknown option {opt_key!r} for {item.asset}",
                        )

                    room = house.room_by_id(item.room_id)
                    self.assertIsNotNone(room)
                    room_poly = Polygon(room.polygon_mm)
                    item_poly = Polygon(item.footprint_mm)
                    self.assertTrue(
                        room_poly.buffer(1.0).contains(item_poly),
                        f"{filename}: {item.id} extends outside room {item.room_id}",
                    )

                    if item.route_obstacle:
                        for other_id, other_poly in obstacle_polys:
                            overlap = item_poly.intersection(other_poly).area
                            self.assertLessEqual(
                                overlap,
                                1.0,
                                f"{filename}: {item.id} overlaps {other_id} by {overlap:.1f} mm2",
                            )
                        obstacle_polys.append((item.id, item_poly))

    def test_no_em_dashes_in_owned_files(self):
        targets = [
            *(EXAMPLES_DIR / f for f in NEW_EXAMPLES),
            EXAMPLES_README,
            SKILL_MD,
            SKILL_YAML,
            Path(__file__).resolve(),
        ]
        for path in targets:
            with self.subTest(path=str(path.relative_to(ROOT))):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("\u2014", text, f"Found em dash in {path}")


class GlobalExamplesCompilationAndRoutesTests(unittest.TestCase):
    def test_all_three_specs_compile_cleanly_and_emit_valid_deliverables(self):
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
        for filename in NEW_EXAMPLES:
            spec = _load_spec(filename)
            with self.subTest(spec=filename):
                with tempfile.TemporaryDirectory() as tmp:
                    out = Path(tmp)
                    manifest = compile_house(spec, out)

                    self.assertEqual(manifest["house_name"], spec["house_name"])
                    self.assertEqual(manifest["market"], spec["market"])
                    self.assertEqual(manifest["units"], spec["units"])
                    self.assertEqual(manifest["currency"], spec["currency"])
                    self.assertEqual(manifest["item_count"], len(spec["furniture"]))
                    self.assertEqual(set(manifest["files"]), expected_files)
                    for rel in manifest["files"].values():
                        self.assertTrue((out / rel).is_file(), f"Missing {rel}")

                    # Valid XML plan.svg with routes and key
                    svg_text = (out / "plan.svg").read_text(encoding="utf-8")
                    self.assertNotIn("\u2014", svg_text)
                    svg_root = ET.fromstring(svg_text)
                    self.assertTrue(svg_root.tag.endswith("svg"))
                    self.assertIn("DRAWING KEY", svg_text)
                    self.assertIn("CONTINUOUS ROUTE CHECKS", svg_text)

                    # Valid glTF 2.0 with decodable base64 buffer
                    gltf = json.loads((out / "scene.gltf").read_text(encoding="utf-8"))
                    self.assertEqual(gltf["asset"]["version"], "2.0")
                    prefix = "data:application/octet-stream;base64,"
                    uri = gltf["buffers"][0]["uri"]
                    self.assertTrue(uri.startswith(prefix))
                    raw = base64.b64decode(uri[len(prefix):])
                    self.assertEqual(len(raw), gltf["buffers"][0]["byteLength"])

                    # Offline interactive viewer_3d.html
                    viewer_html = (out / "viewer_3d.html").read_text(encoding="utf-8")
                    self.assertNotIn("\u2014", viewer_html)
                    self.assertNotRegex(viewer_html, r'<script[^>]+src=["\']https?://')
                    self.assertIn(spec["house_name"], viewer_html)

                    # Parseable FreeCAD and Blender promotion scripts
                    fc_src = (out / "build_freecad.py").read_text(encoding="utf-8")
                    bl_src = (out / "build_blender.py").read_text(encoding="utf-8")
                    self.assertNotIn("\u2014", fc_src)
                    self.assertNotIn("\u2014", bl_src)
                    ast.parse(fc_src, filename="build_freecad.py")
                    ast.parse(bl_src, filename="build_blender.py")
                    self.assertIn("build_wall", fc_src)
                    self.assertIn("import room_assets", bl_src)

                    # Direct Shapely/NetworkX house_routes.analyse verification
                    study = json.loads((out / "routes.routes.json").read_text(encoding="utf-8"))
                    direct = house_routes.analyse(study, "baseline")
                    self.assertEqual(set(direct), set(manifest["route_results"]))
                    for jid, res in manifest["route_results"].items():
                        self.assertEqual(res["status"], "fits", f"{filename} journey {jid} did not fit: {res}")
                        self.assertEqual(res["tested_mm"], direct[jid]["tested_mm"])

    def test_brooklyn_brownstone_us_imperial_and_ada_routes(self):
        spec = _load_spec("brooklyn-brownstone.json")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            manifest = compile_house(spec, out)

            self.assertEqual(manifest["market"], "US")
            self.assertEqual(manifest["units"], "imperial")
            self.assertEqual(manifest["currency"], "USD")
            self.assertAlmostEqual(manifest["total_area_m2"], 46.08, places=2)
            self.assertIn("sq ft", manifest["total_area_formatted"])
            self.assertTrue(manifest["total_cost_formatted"].startswith("$"))

            house = parse_house_spec(spec)
            for room in house.rooms:
                self.assertAlmostEqual(room.width_mm, 4800.0, places=1)

            assets = {item["asset"] for item in spec["furniture"]}
            for required in (
                "kitchen_base_unit",
                "kitchen_tall_unit",
                "fridge_freezer",
                "range_cooker",
                "kitchen_island",
                "bar_stool",
                "dining_table",
                "dining_chair",
                "sofa_three_seat",
                "coffee_table",
                "block_armchair",
                "bookcase",
                "rug",
                "pendant",
            ):
                self.assertIn(required, assets)

            for jid in ("groceries_to_island", "living_to_garden_doors"):
                route = manifest["route_results"][jid]
                self.assertEqual(route["status"], "fits")
                self.assertGreaterEqual(route["tested_mm"], 915)

            svg_text = (out / "plan.svg").read_text(encoding="utf-8")
            self.assertIn("IMPERIAL (ft-in)", svg_text)
            self.assertIn("sq ft", svg_text)

    def test_studio_flat_loft_compact_33m2_zones_and_routes(self):
        spec = _load_spec("studio-flat-loft.json")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            manifest = compile_house(spec, out)

            self.assertEqual(manifest["market"], "UK")
            self.assertEqual(manifest["units"], "metric")
            self.assertEqual(manifest["currency"], "GBP")
            self.assertAlmostEqual(manifest["total_area_m2"], 33.0, places=2)

            assets = {item["asset"] for item in spec["furniture"]}
            for required in (
                "double_bed",
                "bedside_table",
                "wardrobe",
                "desk",
                "office_chair",
                "bookcase",
                "sofa_two_seat",
                "coffee_table",
                "rug",
                "round_dining_table",
                "dining_chair",
                "kitchen_base_unit",
                "kitchen_sink_unit",
                "fridge_freezer",
            ):
                self.assertIn(required, assets)

            for jid in ("entry_to_kitchen_and_desk", "bed_to_entry_night_route"):
                route = manifest["route_results"][jid]
                self.assertEqual(route["status"], "fits")
                self.assertGreaterEqual(route["tested_mm"], 750)

    def test_accessible_bathroom_outward_door_turning_circle_and_routes(self):
        spec = _load_spec("accessible-bathroom.json")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            manifest = compile_house(spec, out)

            self.assertEqual(manifest["market"], "UK")
            self.assertEqual(manifest["units"], "metric")
            self.assertEqual(manifest["currency"], "GBP")
            self.assertAlmostEqual(manifest["total_area_m2"], 9.52, places=2)

            doors = [op for op in spec["openings"] if op["kind"] == "door"]
            self.assertEqual(len(doors), 1)
            self.assertEqual(doors[0]["swing"], "outward")
            self.assertEqual(doors[0]["width_mm"], 920)

            assets = {item["asset"] for item in spec["furniture"]}
            for required in ("walk_in_shower", "bathtub", "vanity_unit", "toilet", "towel_rail", "wall_mirror"):
                self.assertIn(required, assets)

            for jid in ("door_to_shower", "door_to_wc_and_vanity"):
                route = manifest["route_results"][jid]
                self.assertEqual(route["status"], "fits")
                self.assertGreaterEqual(route["tested_mm"], 900)

            # Verify unobstructed 1,500 mm wheelchair turning circle lies completely inside clear floor
            study = json.loads((out / "routes.routes.json").read_text(encoding="utf-8"))
            floor_poly = shape(study["floor"])
            obstacles_union = unary_union([Polygon(pts) for pts in study["obstacles"].values()])
            free_floor = floor_poly.difference(obstacles_union)
            turning_circle = Point(1620, 1080).buffer(750, quad_segs=64)
            self.assertTrue(
                free_floor.contains(turning_circle),
                "Expected an unobstructed 1,500 mm wheelchair turning circle inside the wetroom",
            )


class ParametricFloorplanSkillAndReadmeTests(unittest.TestCase):
    def test_skill_frontmatter_content_and_yaml(self):
        skill_text = SKILL_MD.read_text(encoding="utf-8")
        self.assertTrue(skill_text.startswith("---\n"))
        self.assertIn("name: parametric-floorplan", skill_text)
        for token in (
            "compile_floorplan",
            "export_studio",
            "build_freecad.py",
            "build_blender.py",
            "Rightmove",
            "Zillow",
            "house_spec",
            "all_within_tolerance",
        ):
            self.assertIn(token, skill_text)

        yaml_text = SKILL_YAML.read_text(encoding="utf-8")
        self.assertIn('display_name: "Parametric Floorplan"', yaml_text)
        self.assertIn("short_description:", yaml_text)

    def test_examples_readme_lists_all_specs_and_markdown_links_resolve(self):
        readme_text = EXAMPLES_README.read_text(encoding="utf-8")
        for filename in (
            "maple-cottage.json",
            "maple-cottage-fixed.json",
            "willow-terrace.json",
            "brooklyn-brownstone.json",
            "studio-flat-loft.json",
            "accessible-bathroom.json",
        ):
            self.assertIn(filename, readme_text)

        for page in (EXAMPLES_README, SKILL_MD):
            for line in check_docs.prose(page):
                for raw in re.findall(r"\]\((<[^>]+>|[^)]+)\)", line):
                    target = urlsplit(raw.strip("<>"))
                    if target.scheme or target.netloc:
                        continue
                    resolved = (page.parent / unquote(target.path)).resolve() if target.path else page
                    self.assertTrue(
                        resolved.is_relative_to(ROOT) and resolved.exists(),
                        f"{page.relative_to(ROOT)}: broken relative link {raw}",
                    )
                    if resolved.is_file() and resolved.suffix == ".md" and target.fragment:
                        headings = check_docs.anchors(resolved)
                        self.assertIn(
                            unquote(target.fragment),
                            headings,
                            f"{page.relative_to(ROOT)}: missing heading anchor {raw}",
                        )


@unittest.skipUnless(
    _blender_executable(),
    "Set BLENDER to a Blender executable path to run live Blender 5.3.0 read-back tests",
)
class GlobalExamplesBlenderExecutionTests(unittest.TestCase):
    def test_all_three_specs_build_in_blender_within_tolerance(self):
        blender_exe = _blender_executable()
        assert blender_exe is not None
        env = dict(os.environ)
        env["ROOM_BY_ROOM_ROOT"] = str(ROOT)

        for filename in NEW_EXAMPLES:
            spec = _load_spec(filename)
            with self.subTest(spec=filename):
                with tempfile.TemporaryDirectory() as tmp:
                    out = Path(tmp)
                    compile_house(spec, out)
                    script = out / "build_blender.py"
                    run = subprocess.run(
                        [
                            blender_exe,
                            "--background",
                            "--factory-startup",
                            "--python-exit-code",
                            "1",
                            "--python",
                            str(script),
                        ],
                        capture_output=True,
                        text=True,
                        env=env,
                        timeout=240,
                    )
                    self.assertEqual(
                        run.returncode,
                        0,
                        f"Blender failed for {filename}:\nSTDOUT:\n{run.stdout[-1500:]}\nSTDERR:\n{run.stderr[-1500:]}",
                    )
                    readback_path = out / "blender_readback.json"
                    self.assertTrue(readback_path.is_file(), f"Missing blender_readback.json for {filename}")
                    report = json.loads(readback_path.read_text(encoding="utf-8"))
                    self.assertTrue(report["all_within_tolerance"], f"{filename}: asset outside tolerance: {report}")
                    self.assertEqual(len(report["assets"]), len(spec["furniture"]))
                    for asset_row in report["assets"]:
                        self.assertFalse(
                            str(asset_row["asset"]).startswith("custom:"),
                            f"{filename}: {asset_row['name']} fell back to custom builder ({asset_row['asset']})",
                        )
                        self.assertLessEqual(asset_row["worst_difference_mm"], 1.0)


if __name__ == "__main__":
    unittest.main()
