"""Unit and live headless Blender tests for the architectural isometric cutaway renderer."""

from __future__ import annotations

import ast
import copy
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

from room_by_room.parametric import render_blender
from room_by_room.parametric.schema import parse_house_spec

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "examples" / "parametric-demo"
MODULE_PATH = ROOT / "room_by_room" / "parametric" / "render_blender.py"
TEST_PATH = Path(__file__).resolve()


def _load_demo(filename: str) -> dict:
    return json.loads((DEMO_DIR / filename).read_text(encoding="utf-8"))


def _read_png_dimensions(png_path: Path) -> tuple[int, int]:
    raw = png_path.read_bytes()
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(f"{png_path} is not a valid PNG file")
    width, height = struct.unpack(">II", raw[16:24])
    return width, height


class CutawayScriptUnitTests(unittest.TestCase):
    """Fast pure-Python checks that always run even when Blender is not installed."""

    def test_no_em_dashes_in_module_or_tests(self):
        for path in (MODULE_PATH, TEST_PATH):
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("\u2014", text, f"Em dash found in {path}")

    def test_render_blender_uses_only_stdlib_and_room_by_room(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        stdlib_names = getattr(sys, "stdlib_module_names", set())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        allowed = set(stdlib_names) | {"room_by_room"}
        third_party = sorted(imported - allowed)
        self.assertEqual(third_party, [], f"Unexpected third-party imports: {third_party}")

    def test_generate_cutaway_script_parses_cleanly_for_all_angles_and_demos(self):
        for demo_file in (
            "maple-cottage-fixed.json",
            "accessible-bathroom.json",
            "willow-terrace.json",
            "brooklyn-brownstone.json",
            "studio-flat-loft.json",
        ):
            spec = _load_demo(demo_file)
            for angle in render_blender.VALID_CAMERA_ANGLES:
                with self.subTest(demo=demo_file, angle=angle):
                    script = render_blender.generate_cutaway_script(
                        spec,
                        Path("out") / f"{demo_file}_{angle}.png",
                        width=1280,
                        height=800,
                        samples=16,
                        camera_angle=angle,
                        cutaway_wall_height_mm=450,
                    )
                    ast.parse(script)
                    self.assertIn("BLENDER_EEVEE_NEXT", script)
                    self.assertIn("BLENDER_EEVEE", script)
                    self.assertIn("CYCLES", script)
                    self.assertIn('bl_rna.properties["engine"]', script)
                    self.assertIn("CUTAWAY_SUMMARY_JSON:", script)

    def test_camera_angle_and_parameter_validation(self):
        spec = _load_demo("maple-cottage-fixed.json")
        with self.assertRaisesRegex(ValueError, "Unsupported camera_angle"):
            render_blender.generate_cutaway_script(spec, "out.png", camera_angle="side_elevation")
        with self.assertRaisesRegex(ValueError, "width"):
            render_blender.generate_cutaway_script(spec, "out.png", width=32)
        with self.assertRaisesRegex(ValueError, "height"):
            render_blender.generate_cutaway_script(spec, "out.png", height=0)
        with self.assertRaisesRegex(ValueError, "samples"):
            render_blender.generate_cutaway_script(spec, "out.png", samples=0)
        with self.assertRaisesRegex(ValueError, "cutaway_wall_height_mm"):
            render_blender.generate_cutaway_script(spec, "out.png", cutaway_wall_height_mm=-50)

        # Case-insensitive normalisation should succeed cleanly.
        script = render_blender.generate_cutaway_script(spec, "out.png", camera_angle="ISO_SW")
        ast.parse(script)
        self.assertIn('"camera_angle":"iso_sw"', script)

    def test_select_cutaway_walls_single_room(self):
        house = parse_house_spec(_load_demo("maple-cottage-fixed.json"))
        # Wall_H1 = South, Wall_H2 = North, Wall_V1 = West, Wall_V2 = East
        self.assertEqual(render_blender.select_cutaway_walls(house, "iso_se"), {"Wall_H1", "Wall_V2"})
        self.assertEqual(render_blender.select_cutaway_walls(house, "iso_sw"), {"Wall_H1", "Wall_V1"})
        self.assertEqual(render_blender.select_cutaway_walls(house, "iso_ne"), {"Wall_H2", "Wall_V2"})
        self.assertEqual(render_blender.select_cutaway_walls(house, "iso_nw"), {"Wall_H2", "Wall_V1"})
        self.assertEqual(render_blender.select_cutaway_walls(house, "top_down"), set())

    def test_select_cutaway_walls_multi_room_l_shape(self):
        house = parse_house_spec(_load_demo("willow-terrace.json"))
        # Wall_H2 separates kitchen/dining from the conservatory, so it stays full height.
        self.assertEqual(
            render_blender.select_cutaway_walls(house, "iso_se"),
            {"Wall_H1", "Wall_V3", "Wall_V4"},
        )
        self.assertEqual(
            render_blender.select_cutaway_walls(house, "iso_sw"),
            {"Wall_H1", "Wall_V1", "Wall_V2"},
        )
        self.assertEqual(
            render_blender.select_cutaway_walls(house, "iso_ne"),
            {"Wall_H3", "Wall_V3", "Wall_V4"},
        )

    def test_cutaway_hides_floating_wall_fittings_only_on_cut_walls(self):
        spec = _load_demo("accessible-bathroom.json")
        house = parse_house_spec(spec)

        payload_se = render_blender._build_cutaway_payload(
            house,
            width=1280,
            height=800,
            samples=16,
            camera_angle="iso_se",
            cutaway_wall_height_mm=450.0,
            output_png=Path("se.png"),
            output_blend=None,
        )
        # Under iso_se, South is cut away (hiding towel_rail_1) while West stays full height (keeping mirror_1).
        self.assertIn("towel_rail_1", payload_se["hidden_cutaway_fittings"])
        se_ids = {item["id"] for item in payload_se["furniture"]}
        self.assertNotIn("towel_rail_1", se_ids)
        self.assertIn("mirror_1", se_ids)

        payload_nw = render_blender._build_cutaway_payload(
            house,
            width=1280,
            height=800,
            samples=16,
            camera_angle="iso_nw",
            cutaway_wall_height_mm=450.0,
            output_png=Path("nw.png"),
            output_blend=None,
        )
        # Under iso_nw, West is cut away (hiding mirror_1) while South stays full height (keeping towel_rail_1).
        self.assertIn("mirror_1", payload_nw["hidden_cutaway_fittings"])
        nw_ids = {item["id"] for item in payload_nw["furniture"]}
        self.assertIn("towel_rail_1", nw_ids)
        self.assertNotIn("mirror_1", nw_ids)

    def test_zero_cutaway_height_hides_front_wall_segments_while_preserving_plinth(self):
        house = parse_house_spec(_load_demo("maple-cottage-fixed.json"))
        payload = render_blender._build_cutaway_payload(
            house,
            width=1280,
            height=800,
            samples=16,
            camera_angle="iso_se",
            cutaway_wall_height_mm=0.0,
            output_png=Path("zero.png"),
            output_blend=None,
        )
        wall_names = [blk["name"] for blk in payload["wall_blocks"]]
        self.assertFalse(any(name.startswith("Wall_H1_") or name.startswith("Wall_V2_") for name in wall_names))
        self.assertTrue(any(name.startswith("Wall_H2_") for name in wall_names))
        self.assertTrue(any(name.startswith("Wall_V1_") for name in wall_names))
        plinth_names = [blk["name"] for blk in payload["plinth_blocks"]]
        self.assertIn("Plinth_Wall_H1", plinth_names)
        self.assertIn("Plinth_Wall_V2", plinth_names)

    def test_find_blender_executable_resolution_and_missing_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_exe = Path(tmp) / "blender.exe"
            fake_exe.write_bytes(b"stub")

            self.assertEqual(render_blender.find_blender_executable(fake_exe), fake_exe.resolve())
            self.assertIsNone(render_blender.find_blender_executable(Path(tmp) / "does_not_exist.exe"))

            with mock.patch.dict(os.environ, {"BLENDER": str(fake_exe)}, clear=False):
                self.assertEqual(render_blender.find_blender_executable(), fake_exe.resolve())

        spec = _load_demo("maple-cottage-fixed.json")
        with mock.patch.object(render_blender, "find_blender_executable", return_value=None):
            with self.assertRaisesRegex(FileNotFoundError, "BLENDER"):
                render_blender.render_cutaway(spec, "out.png")


@unittest.skipUnless(
    render_blender.find_blender_executable() is not None,
    "Blender is not installed. Set BLENDER to its executable to run live cutaway render tests.",
)
class LiveBlenderCutawayRenderTests(unittest.TestCase):
    """End-to-end headless Blender render tests (skipped gracefully when Blender is absent)."""

    def test_render_maple_cottage_iso_se_and_blend(self):
        spec_path = DEMO_DIR / "maple-cottage-fixed.json"
        with tempfile.TemporaryDirectory(prefix="rbr_test_cutaway_") as tmp:
            out_png = Path(tmp) / "maple_iso_se.png"
            out_blend = Path(tmp) / "maple_iso_se.blend"
            result = render_blender.render_cutaway(
                spec_path,
                out_png,
                width=640,
                height=400,
                samples=8,
                camera_angle="iso_se",
                cutaway_wall_height_mm=450,
                output_blend=out_blend,
            )

            self.assertTrue(out_png.is_file())
            self.assertGreater(out_png.stat().st_size, 5_000)
            self.assertEqual(_read_png_dimensions(out_png), (640, 400))
            self.assertTrue(out_blend.is_file())
            self.assertGreater(out_blend.stat().st_size, 10_000)

            self.assertEqual(result["width"], 640)
            self.assertEqual(result["height"], 400)
            self.assertEqual(result["camera_angle"], "iso_se")
            self.assertEqual(result["furniture_count"], 9)
            self.assertGreater(result["object_count"], 25)
            self.assertIn(result["render_engine"], {"BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES"})
            self.assertEqual(len(result["bounds_m"]), 6)
            self.assertTrue(result["blender_version"] and result["blender_version"] != "unknown")
            self.assertIn("caveat", result)
            self.assertTrue(result["caveat"])

    def test_render_accessible_bathroom_top_down_and_unknown_asset_fallback(self):
        spec = copy.deepcopy(_load_demo("accessible-bathroom.json"))
        spec["furniture"].append({
            "id": "custom_hamper",
            "sku": "AB-HMP-40",
            "name": "Woven linen hamper",
            "asset": "woven_hamper_custom",
            "room": "wetroom",
            "centre_mm": [2200, 350],
            "size_mm": [420, 360, 580],
            "yaw_deg": 0,
            "price": 65,
            "permission": "reposition",
            "finishes": {"body": "oatmeal"},
        })

        with tempfile.TemporaryDirectory(prefix="rbr_test_bath_") as tmp:
            out_png = Path(tmp) / "bath_top_down.png"
            result = render_blender.render_cutaway(
                spec,
                out_png,
                width=640,
                height=400,
                samples=8,
                camera_angle="top_down",
            )
            self.assertTrue(out_png.is_file())
            self.assertGreater(out_png.stat().st_size, 5_000)
            self.assertEqual(_read_png_dimensions(out_png), (640, 400))
            self.assertEqual(result["camera_angle"], "top_down")
            self.assertEqual(result["cutaway_walls"], [])
            # All 6 original items plus the unknown custom fallback asset should render.
            self.assertEqual(result["furniture_count"], 7)


if __name__ == "__main__":
    unittest.main()
