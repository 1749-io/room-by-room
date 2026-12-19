"""Tests for units, doctor, unified CLI and the zero-dependency MCP server."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from room_by_room import cli, doctor, mcp_server, units


class UnitsTests(unittest.TestCase):
    def test_metric_and_imperial_formatting(self):
        self.assertEqual(units.format_length(850, "metric"), "850 mm")
        self.assertEqual(units.format_length(3650, "metric"), "3.65 m")
        self.assertEqual(units.format_length(3650, "metric", compact=True), "3,650 mm")
        self.assertEqual(units.format_length(508, "imperial"), "20.0 in")
        self.assertEqual(units.format_length(3048, "imperial"), "10' 0\"")
        self.assertAlmostEqual(units.feet_inches_to_mm(10, 0), 3048.0, places=3)
        self.assertEqual(units.format_area(15.0, "metric"), "15.0 m²")
        self.assertIn("sq ft", units.format_area(15.0, "imperial"))
        self.assertEqual(units.format_currency(1250, "GBP"), "£1,250")
        self.assertEqual(units.format_currency(1250.5, "USD"), "$1,250.50")

    def test_market_profiles(self):
        uk = units.market_profile("UK")
        us = units.market_profile("us")
        self.assertEqual((uk.default_units, uk.currency), ("metric", "GBP"))
        self.assertEqual((us.default_units, us.currency), ("imperial", "USD"))
        with self.assertRaises(ValueError):
            units.market_profile("ZZ")


class DoctorTests(unittest.TestCase):
    def test_diagnose_and_mcp_configs(self):
        report = doctor.diagnose(probe_ports=False)
        self.assertTrue(report["python"]["supported"])
        self.assertTrue(report["capabilities"]["room_by_room_mcp_server"])
        text = doctor.format_report(report)
        self.assertIn("Room by Room doctor", text)
        claude = doctor.mcp_config("claude")
        self.assertIn("room-by-room", claude["mcpServers"])
        codex = doctor.mcp_config("codex")
        self.assertIn("[mcp_servers.room-by-room]", codex["toml_snippet"])


class MCPServerTests(unittest.TestCase):
    def test_stdio_protocol_lifecycle_and_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            houses = Path(tmp) / "houses"
            server = mcp_server.RoomByRoomMCPServer(houses_dir=houses)
            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
                    "name": "start_house",
                    "arguments": {"name": "Maple Cottage", "rooms": ["Kitchen"], "market": "US"},
                }},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
                    "name": "house_status",
                    "arguments": {"house": "Maple Cottage"},
                }},
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {
                    "name": "list_assets",
                    "arguments": {"query": "armchair"},
                }},
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {
                    "name": "convert_units",
                    "arguments": {"mm": 900, "feet": 12, "inches": 6, "area_m2": 18.5},
                }},
                {"jsonrpc": "2.0", "id": 7, "method": "resources/list"},
                {"jsonrpc": "2.0", "id": 8, "method": "prompts/get", "params": {
                    "name": "start_renovation",
                    "arguments": {"house_name": "Maple Cottage", "goal": "swap kitchen and dining"},
                }},
            ]
            stdin = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
            stdout = io.StringIO()
            server.serve_stdio(stdin=stdin, stdout=stdout)
            responses = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
            self.assertEqual([r["id"] for r in responses], [1, 2, 3, 4, 5, 6, 7, 8])
            by_id = {r["id"]: r["result"] for r in responses}
            self.assertEqual(by_id[1]["serverInfo"]["name"], "room-by-room")
            tool_names = {t["name"] for t in by_id[2]["tools"]}
            self.assertTrue({"doctor", "start_house", "compile_floorplan", "list_assets", "export_studio"}.issubset(tool_names))
            started = json.loads(by_id[3]["content"][0]["text"])
            self.assertTrue(started["created"])
            self.assertEqual(started["house"]["currency"], "USD")
            self.assertEqual(started["house"]["units"], "imperial")
            assets = json.loads(by_id[5]["content"][0]["text"])
            self.assertGreaterEqual(assets["count"], 2)
            conv = json.loads(by_id[6]["content"][0]["text"])
            self.assertEqual(conv["metric"], "900 mm")
            self.assertAlmostEqual(conv["from_imperial_mm"], 3810.0, places=1)
            self.assertTrue(any(r["uri"].endswith("/dashboard") for r in by_id[7]["resources"]))
            self.assertIn("Maple Cottage", by_id[8]["messages"][0]["content"]["text"])

    def test_cli_doctor_and_assets(self):
        buf = io.StringIO()
        old = cli.sys.stdout
        cli.sys.stdout = buf
        try:
            cli.main(["doctor", "--json"])
            parsed = json.loads(buf.getvalue())
            self.assertIn("capabilities", parsed)
            buf.truncate(0)
            buf.seek(0)
            cli.main(["assets", "--json"])
            items = json.loads(buf.getvalue())
            self.assertGreaterEqual(len(items), 54)
            buf.truncate(0)
            buf.seek(0)
            cli.main(["physics", "beam", "--span", "2.83", "--udl", "12.0", "--section", "203x133x30 UB"])
            beam = json.loads(buf.getvalue())
            self.assertIn("delta_max_mm", beam["deflection"])
            self.assertIn("caveat", beam)
        finally:
            cli.sys.stdout = old

    def test_mcp_physics_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = mcp_server.RoomByRoomMCPServer(houses_dir=Path(tmp) / "houses")
            svg_path = Path(tmp) / "beam.svg"
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                    "name": "physics_beam",
                    "arguments": {"span_m": 2.83, "udl_kn_m": 12.0, "section": "203x133x30 UB", "svg_path": str(svg_path)},
                }},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                    "name": "physics_pv",
                    "arguments": {"lat_deg": 51.5, "pitch_deg": 35, "azimuth_deg": 180, "roof_width_m": 6.0, "roof_slope_m": 4.2},
                }},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
                    "name": "physics_thermal",
                    "arguments": {"room_spec": {"floor_area_m2": 19.4, "volume_m3": 50.0, "glazing_area_m2": 14.0, "roof_area_m2": 19.4}, "city": "london"},
                }},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
                    "name": "physics_phasing",
                    "arguments": {"tasks": [
                        {"id": "b1", "name": "Bath 1", "duration_days": 5, "outages": ["wc", "shower"]},
                        {"id": "b2", "name": "Bath 2", "duration_days": 4, "depends_on": ["b1"], "outages": ["wc", "shower"]},
                    ]},
                }},
            ]
            stdin = io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n")
            stdout = io.StringIO()
            server.serve_stdio(stdin=stdin, stdout=stdout)
            resps = {r["id"]: json.loads(r["result"]["content"][0]["text"]) for r in map(json.loads, stdout.getvalue().splitlines())}
            self.assertTrue(svg_path.is_file())
            self.assertIn("delta_max_mm", resps[1]["deflection"])
            self.assertGreater(resps[2]["yield"]["annual_ac_kwh"], 1000)
            self.assertIn("scenarios", resps[3])
            self.assertEqual(resps[4]["total_duration_days"], 9)

    def test_mcp_and_cli_ergonomics_and_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = mcp_server.RoomByRoomMCPServer(houses_dir=Path(tmp) / "houses")
            spec_path = Path(__file__).resolve().parents[1] / "examples/parametric-demo/accessible-bathroom.json"
            aud_svg = Path(tmp) / "audit.svg"
            bud_svg = Path(tmp) / "budget.svg"
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                    "name": "audit_ergonomics",
                    "arguments": {"spec_path": str(spec_path), "svg_path": str(aud_svg)},
                }},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                    "name": "estimate_renovation_budget",
                    "arguments": {
                        "scope": {"market": "US", "tier": "mid_range", "packages": {"kitchen_refit": {"area_m2": 18.0}}},
                        "svg_path": str(bud_svg),
                    },
                }},
            ]
            stdin = io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n")
            stdout = io.StringIO()
            server.serve_stdio(stdin=stdin, stdout=stdout)
            resps = {r["id"]: json.loads(r["result"]["content"][0]["text"]) for r in map(json.loads, stdout.getvalue().splitlines())}
            self.assertEqual(resps[1]["livability_score"], 100)
            self.assertTrue(aud_svg.is_file())
            self.assertEqual(resps[2]["currency"], "USD")
            self.assertTrue(bud_svg.is_file())
            buf = io.StringIO()
            old = cli.sys.stdout
            cli.sys.stdout = buf
            try:
                cli.main(["audit", str(spec_path)])
                self.assertEqual(json.loads(buf.getvalue())["livability_score"], 100)
                buf.truncate(0)
                buf.seek(0)
                cli.main(["budget", "--market", "UK", "--kitchen-m2", "16", "--beam-span-m", "2.83"])
                self.assertEqual(json.loads(buf.getvalue())["currency"], "GBP")
            finally:
                cli.sys.stdout = old

    def test_mcp_and_cli_mep_and_optimiser(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = mcp_server.RoomByRoomMCPServer(houses_dir=Path(tmp) / "houses")
            maple_path = Path(__file__).resolve().parents[1] / "examples/parametric-demo/maple-cottage.json"
            bath_path = Path(__file__).resolve().parents[1] / "examples/parametric-demo/accessible-bathroom.json"
            mep_svg = Path(tmp) / "mep.svg"
            opt_svg = Path(tmp) / "opt.svg"
            opt_spec = Path(tmp) / "best.json"
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                    "name": "analyse_mep",
                    "arguments": {"spec_path": str(bath_path), "svg_path": str(mep_svg)},
                }},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
                    "name": "optimise_layout",
                    "arguments": {
                        "spec_path": str(maple_path),
                        "output_spec_path": str(opt_spec),
                        "svg_path": str(opt_svg),
                    },
                }},
            ]
            stdin = io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n")
            stdout = io.StringIO()
            server.serve_stdio(stdin=stdin, stdout=stdout)
            raw_resps = {r["id"]: r["result"] for r in map(json.loads, stdout.getvalue().splitlines())}
            self.assertEqual(len(raw_resps[1]["tools"]), 24)
            mep_res = json.loads(raw_resps[2]["content"][0]["text"])
            opt_res = json.loads(raw_resps[3]["content"][0]["text"])
            self.assertTrue(mep_svg.is_file())
            self.assertIn("caveat", mep_res)
            self.assertTrue(opt_svg.is_file())
            self.assertTrue(opt_spec.is_file())
            self.assertGreater(opt_res["route_gain_mm"], 200)
            buf = io.StringIO()
            old = cli.sys.stdout
            cli.sys.stdout = buf
            try:
                cli.main(["mep", str(bath_path)])
                self.assertIn("caveat", json.loads(buf.getvalue()))
                buf.truncate(0)
                buf.seek(0)
                cli.main(["optimise", str(maple_path)])
                self.assertGreater(json.loads(buf.getvalue())["route_gain_mm"], 200)
            finally:
                cli.sys.stdout = old

    def test_mcp_and_cli_ifc4_listing_and_cutaway(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = mcp_server.RoomByRoomMCPServer(houses_dir=Path(tmp) / "houses")
            maple_path = Path(__file__).resolve().parents[1] / "examples/parametric-demo/maple-cottage-fixed.json"
            ifc_path = Path(tmp) / "maple.ifc"
            parsed_spec = Path(tmp) / "parsed.json"
            png_path = Path(tmp) / "cutaway.png"
            listing_text = (
                "Kitchen/Diner 15' 6\" x 11' 2\" (4.72m x 3.40m)\n"
                "Living Room 14' 3\" x 12' 0\" into bay\n"
                "Bathroom 2.40m x 1.95m\n"
            )
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                    "name": "export_ifc4",
                    "arguments": {"spec_path": str(maple_path), "output_path": str(ifc_path)},
                }},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                    "name": "parse_listing_dimensions",
                    "arguments": {"text": listing_text, "house_name": "Oak Terrace", "market": "UK", "output_spec_path": str(parsed_spec)},
                }},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
                    "name": "render_blender_cutaway",
                    "arguments": {"spec_path": str(maple_path), "output_png": str(png_path), "script_only": True},
                }},
            ]
            stdin = io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n")
            stdout = io.StringIO()
            server.serve_stdio(stdin=stdin, stdout=stdout)
            resps = {r["id"]: json.loads(r["result"]["content"][0]["text"]) for r in map(json.loads, stdout.getvalue().splitlines())}
            self.assertTrue(ifc_path.is_file())
            self.assertTrue(resps[1]["valid"])
            self.assertEqual(resps[1]["schema"], "IFC4")
            self.assertTrue(parsed_spec.is_file())
            self.assertEqual(resps[2]["rooms_parsed"], 3)
            self.assertTrue(resps[3]["script_only"])
            self.assertIn("bpy", resps[3]["script"])
            buf = io.StringIO()
            old = cli.sys.stdout
            cli.sys.stdout = buf
            try:
                cli.main(["ifc", str(maple_path), "--output", str(Path(tmp) / "cli.ifc")])
                self.assertTrue(json.loads(buf.getvalue())["valid"])
                buf.truncate(0)
                buf.seek(0)
                cli.main(["parse-listing", "--text", listing_text, "--market", "UK"])
                self.assertEqual(json.loads(buf.getvalue())["rooms_parsed"], 3)
            finally:
                cli.sys.stdout = old

    def test_mcp_and_cli_diff_and_consents(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = mcp_server.RoomByRoomMCPServer(houses_dir=Path(tmp) / "houses")
            before_path = Path(__file__).resolve().parents[1] / "examples/parametric-demo/maple-cottage.json"
            after_path = Path(__file__).resolve().parents[1] / "examples/parametric-demo/maple-cottage-fixed.json"
            diff_svg = Path(tmp) / "diff.svg"
            con_svg = Path(tmp) / "consents.svg"
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                    "name": "diff_floorplans",
                    "arguments": {
                        "before_spec_path": str(before_path),
                        "after_spec_path": str(after_path),
                        "svg_path": str(diff_svg),
                    },
                }},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                    "name": "screen_planning_consents",
                    "arguments": {
                        "params": {
                            "jurisdiction": "UK_ENGLAND",
                            "property_type": "semi_detached",
                            "works": ["rear_extension", "internal_structural_wall"],
                            "rear_projection_m": 4.5,
                            "cuts_into_party_wall": True,
                        },
                        "svg_path": str(con_svg),
                    },
                }},
            ]
            stdin = io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n")
            stdout = io.StringIO()
            server.serve_stdio(stdin=stdin, stdout=stdout)
            resps = {r["id"]: json.loads(r["result"]["content"][0]["text"]) for r in map(json.loads, stdout.getvalue().splitlines())}
            self.assertTrue(diff_svg.is_file())
            self.assertTrue(resps[1]["respects_fixed_items"])
            self.assertGreater(resps[1]["metrics_delta"]["change_counts"]["furniture_moved"], 0)
            self.assertTrue(con_svg.is_file())
            self.assertEqual(resps[2]["planning_route"], "prior_approval_required")
            self.assertTrue(resps[2]["party_wall"]["triggered"])
            buf = io.StringIO()
            old = cli.sys.stdout
            cli.sys.stdout = buf
            try:
                cli.main(["diff", str(before_path), str(after_path)])
                self.assertTrue(json.loads(buf.getvalue())["respects_fixed_items"])
                buf.truncate(0)
                buf.seek(0)
                cli.main(["consents", "--jurisdiction", "US", "--works", "internal_structural_wall", "--hoa"])
                self.assertIn("caveat", json.loads(buf.getvalue()))
            finally:
                cli.sys.stdout = old


if __name__ == "__main__":
    unittest.main()
