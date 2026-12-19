"""Tests for Room by Room House Studio (snapshot, offline export and live server)."""

from __future__ import annotations

import base64
import csv
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

import house as house_cli
from room_by_room.studio import (
    collect_house_snapshot,
    create_server,
    export_house_studio,
    render_studio_html,
)

# Minimal valid 1x1 PNG bytes for camera/concept fixture tests.
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a8b0AAAAASUVORK5CYII="
)

BEFORE_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
    '<rect width="400" height="300" fill="#fbfaf5" stroke="#163c32" stroke-width="4"/>'
    '<rect x="180" y="90" width="140" height="90" fill="#c88a3b" opacity="0.4"/>'
    '<text x="20" y="30" font-size="14">Before Plan</text>'
    "</svg>"
)

AFTER_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
    '<rect width="400" height="300" fill="#fbfaf5" stroke="#163c32" stroke-width="4"/>'
    '<rect x="230" y="110" width="120" height="75" fill="#163c32" opacity="0.25"/>'
    '<text x="20" y="30" font-size="14">After Plan</text>'
    "</svg>"
)

VIEWER_3D_HTML = (
    "<!doctype html><html><head><meta charset='utf-8'><title>3D Viewer</title></head>"
    "<body><canvas id='scene3d'></canvas><p>Offline 3D Model</p></body></html>"
)


def _create_sample_house(base_dir: Path) -> Path:
    houses_root = base_dir / "houses"
    prev = house_cli.HOUSES
    house_cli.HOUSES = houses_root
    try:
        house_dir = house_cli.initialise("Maple Cottage", None, ["Kitchen", "Lounge"])
    finally:
        house_cli.HOUSES = prev

    meta_path = house_dir / "project.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta.update({"units": "metric", "market": "UK", "currency": "GBP", "area_m2": 48.5})
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    # Populate kitchen review.csv with mixed pass, purchase hold, and pending stages.
    kitchen_review = house_dir / "rooms" / "kitchen" / "review.csv"
    with kitchen_review.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["stage", "status", "revision", "evidence", "reviewer", "finding", "hold_scope"])
        writer.writerows(
            [
                ("brief", "pass", "R1", "rooms/kitchen/README.md", "architect", "Cooking and dining brief agreed", ""),
                ("existing-cad", "pass", "R1", "views/plan.svg", "architect", "Existing walls checked against survey", ""),
                ("proposed-cad", "pass", "R1", "views/plan.svg", "architect", "Island shifted for 1050 mm route", ""),
                ("blender", "pass", "R1", "views/kitchen-camera.png", "designer", "Camera angle verified", ""),
                ("products", "hold", "R1", "shopping.csv", "buyer", "Confirm induction hob cutout before order", "purchase"),
                ("final-ai", "pending", "", "", "", "", ""),
                ("handover", "pending", "", "", "", "", ""),
            ]
        )

    # Populate kitchen layout-checks.csv with a journey check.
    layout_checks = house_dir / "rooms" / "kitchen" / "layout-checks.csv"
    with layout_checks.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["revision", "kind", "source", "expectation", "observed", "evidence", "result", "check_id"])
        writer.writerow(
            [
                "R1",
                "journey",
                "views/plan.svg",
                "Maintain at least 900 mm carrying shopping past the island",
                "Measured 1050 mm clear past island corner",
                "views/plan.svg",
                "pass",
                "route:back-door-to-larder",
            ]
        )

    # Populate kitchen finish-checks.csv with an explicit camera-vs-AI comparison pair.
    finish_checks = house_dir / "rooms" / "kitchen" / "finish-checks.csv"
    with finish_checks.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["revision", "kind", "subject", "source", "evidence", "finding", "result"])
        writer.writerow(
            [
                "R1",
                "ai-colour",
                "Kitchen north view",
                "views/kitchen-camera.png",
                "views/kitchen-concept.png",
                "Oak and sage cabinet tones match camera",
                "pass",
            ]
        )

    # Populate shopping.csv across Buy, Reuse, Shortlist, Hold + XSS url check.
    shopping_csv = house_dir / "shopping.csv"
    with shopping_csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "item_id",
                "room",
                "product_and_variant",
                "quantity",
                "status",
                "dimensions",
                "finish",
                "supplier_url",
                "unit_price_gbp",
                "price_date",
                "fit_hold",
                "scene_object",
                "reference_image",
            ]
        )
        writer.writerows(
            [
                (
                    "K01",
                    "Kitchen",
                    "Oak dining table 1800 mm",
                    "1",
                    "Buy",
                    "1800 x 900 x 750 mm",
                    "Oiled solid oak",
                    "https://example.com/table",
                    "890.00",
                    "2026-11-01",
                    "",
                    "table_01",
                    "",
                ),
                (
                    "K02",
                    "Kitchen",
                    "Induction hob 600 mm",
                    "1",
                    "Buy",
                    "590 x 520 x 55 mm",
                    "Matte black glass",
                    "javascript:alert(1)",
                    "420.00",
                    "2026-11-01",
                    "Confirm worktop cutout depth before ordering",
                    "hob_01",
                    "",
                ),
                (
                    "L01",
                    "Lounge",
                    "Existing oak armchair",
                    "2",
                    "Reuse",
                    "780 x 840 x 880 mm",
                    "Retained natural oak",
                    "",
                    "0.00",
                    "2026-11-01",
                    "",
                    "chair_01",
                    "",
                ),
                (
                    "L02",
                    "Lounge",
                    "Linen pendant shade",
                    "2",
                    "Shortlist",
                    "450 x 450 x 320 mm",
                    "Warm oatmeal",
                    "",
                    "95.00",
                    "2026-11-01",
                    "",
                    "light_01",
                    "",
                ),
            ]
        )

    # Populate budget.csv
    budget_csv = house_dir / "budget.csv"
    with budget_csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["scope", "low_gbp", "high_gbp", "basis", "date", "includes", "exclusions", "decision"])
        writer.writerow(
            [
                "Kitchen joinery and worktop",
                "4200",
                "5400",
                "Budget allowance",
                "2026-11-01",
                "Units and oak worktop",
                "Appliances",
                "Obtain two joinery quotes",
            ]
        )

    # Populate decisions.md
    (house_dir / "decisions.md").write_text(
        "# Maple Cottage decisions\n\n"
        "| Date | Decision or open question | Why it matters | Affected rooms or items | Owner and next action |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| 2026-11-02 | Should the island overhang sit on the garden side? | Affects stool clearance | Kitchen | Homeowner to confirm |\n",
        encoding="utf-8",
    )

    # Add dummy visual assets (with a script tag inside SVG to test sanitisation).
    views = house_dir / "views"
    (views / "plan.svg").write_text(
        AFTER_SVG.replace("</svg>", "<script>alert('xss')</script></svg>"),
        encoding="utf-8",
    )
    (views / "kitchen-camera.png").write_bytes(TINY_PNG)
    (views / "kitchen-concept.png").write_bytes(TINY_PNG)
    (views / "viewer_3d.html").write_text(VIEWER_3D_HTML, encoding="utf-8")

    return house_dir


def _create_sample_parametric_dir(base_dir: Path) -> Path:
    demo_dir = base_dir / "demo-kitchen"
    before_dir = demo_dir / "before"
    after_dir = demo_dir / "after"
    before_dir.mkdir(parents=True)
    after_dir.mkdir(parents=True)

    before_manifest = {
        "name": "Victorian Terrace Kitchen",
        "id": "victorian-terrace-kitchen",
        "units": "metric",
        "market": "UK",
        "currency": "GBP",
        "summary": "Comparing the cramped peninsula layout against the widened garden-side island.",
        "rooms": [
            {"name": "Kitchen Diner", "dimensions_mm": [4800, 3600, 2650], "area_m2": 17.3},
        ],
        "routes": [
            {
                "id": "garden-carry",
                "name": "Back door to larder",
                "room": "Kitchen Diner",
                "required_mm": 900,
                "tested_mm": 680,
                "status": "restricted",
                "beside": "Peninsula corner",
                "finding": "Pinch below 900 mm target when carrying shopping.",
            }
        ],
    }
    after_manifest = {
        "name": "Victorian Terrace Kitchen",
        "id": "victorian-terrace-kitchen",
        "units": "metric",
        "market": "UK",
        "currency": "GBP",
        "summary": "Comparing the cramped peninsula layout against the widened garden-side island.",
        "rooms": [
            {"name": "Kitchen Diner", "dimensions_mm": [4800, 3600, 2650], "area_m2": 17.3},
        ],
        "routes": [
            {
                "id": "garden-carry",
                "name": "Back door to larder",
                "room": "Kitchen Diner",
                "required_mm": 900,
                "tested_mm": 1080,
                "status": "fits",
                "beside": "Dining bench",
                "finding": "Clears the 900 mm household target by 180 mm.",
            }
        ],
        "shopping": [
            {
                "item_id": "P01",
                "room": "Kitchen Diner",
                "name": "Slatted oak island",
                "quantity": 1,
                "status": "Buy",
                "dimensions_mm": [1800, 850, 900],
                "unit_price_gbp": 1450,
            },
            {
                "item_id": "P02",
                "room": "Kitchen Diner",
                "name": "Counter stool",
                "quantity": 3,
                "status": "Shortlist",
                "dimensions_mm": [420, 420, 660],
                "unit_price_gbp": 140,
                "fit_hold": "Verify under-counter knee depth",
            },
        ],
        "totals": {"budget_low": 1800, "budget_high": 2200},
    }

    (before_dir / "manifest.json").write_text(json.dumps(before_manifest, indent=2), encoding="utf-8")
    (after_dir / "manifest.json").write_text(json.dumps(after_manifest, indent=2), encoding="utf-8")
    (before_dir / "plan.svg").write_text(BEFORE_SVG, encoding="utf-8")
    (after_dir / "plan.svg").write_text(AFTER_SVG, encoding="utf-8")
    (before_dir / "viewer_3d.html").write_text(VIEWER_3D_HTML, encoding="utf-8")
    (after_dir / "viewer_3d.html").write_text(VIEWER_3D_HTML, encoding="utf-8")
    return demo_dir


class StudioSnapshotAndExportTests(unittest.TestCase):
    def test_standard_house_snapshot_and_offline_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            house_dir = _create_sample_house(Path(tmp))
            snap = collect_house_snapshot(house_dir)

            self.assertEqual(snap["kind"], "house")
            self.assertEqual(snap["project"]["name"], "Maple Cottage")
            self.assertEqual(snap["project"]["currency"], "GBP")
            self.assertEqual(snap["project"]["units"], "metric")
            self.assertEqual(snap["kpis"]["rooms_count"], 2)
            # Kitchen has 4 passes + 1 purchase-only hold (counted passed), Lounge has 0.
            self.assertEqual(snap["kpis"]["stages_passed"], 5)
            self.assertEqual(snap["kpis"]["stages_total"], 14)
            self.assertEqual(snap["kpis"]["routes_total"], 1)
            self.assertEqual(snap["kpis"]["routes_passing"], 1)
            # Shopping total excludes Reuse (L01): 890 + 420 + 2*95 = 1500
            self.assertAlmostEqual(snap["kpis"]["shopping_total"], 1500.0, places=2)
            self.assertAlmostEqual(snap["kpis"]["budget_low"], 4200.0, places=2)
            self.assertAlmostEqual(snap["kpis"]["budget_high"], 5400.0, places=2)

            # Visuals: sanitised SVG plan, camera-vs-AI comparison pair, and 3D viewer.
            self.assertEqual(len(snap["visuals"]["plans"]), 1)
            self.assertNotIn("<script", snap["visuals"]["plans"][0]["svg"].lower())
            self.assertGreaterEqual(len(snap["visuals"]["comparisons"]), 1)
            self.assertEqual(snap["visuals"]["comparisons"][0]["kind"], "image")
            self.assertTrue(snap["visuals"]["viewer_3d"]["available"])
            self.assertEqual(snap["decisions"]["open_count"], 1)

            # Export offline HTML
            out_html = Path(tmp) / "exports" / "maple-studio.html"
            receipt = export_house_studio(house_dir, out_html)
            self.assertTrue(receipt["exported"])
            self.assertTrue(out_html.is_file())
            self.assertEqual(receipt["house_name"], "Maple Cottage")

            content = out_html.read_text(encoding="utf-8")
            self.assertIn("Maple Cottage", content)
            self.assertIn("#163c32", content)
            self.assertIn("data-set-units=\"imperial\"", content)
            self.assertIn("data-mm=", content)
            self.assertIn("data-dims-mm=", content)
            self.assertIn("data:image/png;base64,", content)
            self.assertIn("srcdoc=", content)
            self.assertIn("Copy reply for your AI agent", content)
            self.assertNotIn("javascript:alert(1)", content)
            self.assertNotIn("<script>alert('xss')</script>", content)
            self.assertNotIn("https://cdn.", content)
            self.assertNotIn("fonts.googleapis.com", content)
            self.assertNotIn("\u2014", content)
            # Ergonomics section and nav link stay hidden cleanly when no spec/audit is present.
            self.assertIsNone(snap["ergonomics"])
            self.assertNotIn('id="ergonomics"', content)
            self.assertNotIn('href="#ergonomics"', content)
            self.assertNotIn('id="kpi-ergonomics"', content)

    def test_parametric_before_after_snapshot_and_imperial_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            demo_dir = _create_sample_parametric_dir(Path(tmp))
            snap = collect_house_snapshot(demo_dir, units="imperial")

            self.assertEqual(snap["kind"], "parametric")
            self.assertEqual(snap["project"]["name"], "Victorian Terrace Kitchen")
            self.assertEqual(snap["project"]["units"], "imperial")
            self.assertEqual(len(snap["visuals"]["plans"]), 2)
            # Automatically paired Before vs After SVG comparison.
            svg_comp = [c for c in snap["visuals"]["comparisons"] if c["kind"] == "svg"]
            self.assertEqual(len(svg_comp), 1)
            self.assertEqual(svg_comp[0]["title"], "Before vs After Floor Plan")
            # Both before and after 3D viewer variants discovered.
            self.assertTrue(snap["visuals"]["viewer_3d"]["available"])
            self.assertEqual(len(snap["visuals"]["viewer_3d"]["variants"]), 2)
            # Routes collected from both before and after; KPI tracks primary 'after' passing.
            self.assertEqual(len(snap["routes"]), 2)
            self.assertEqual(snap["kpis"]["routes_total"], 1)
            self.assertEqual(snap["kpis"]["routes_passing"], 1)
            self.assertTrue(any(r["beside"] == "Peninsula corner" and not r["passes"] for r in snap["routes"]))
            self.assertTrue(any(r["beside"] == "Dining bench" and r["passes"] for r in snap["routes"]))
            # Shopping total: 1450 + 3*140 = 1870
            self.assertAlmostEqual(snap["kpis"]["shopping_total"], 1870.0, places=2)

            out_html = Path(tmp) / "demo-studio.html"
            export_house_studio(demo_dir, out_html, units="imperial")
            rendered = out_html.read_text(encoding="utf-8")
            self.assertIn('data-units="imperial"', rendered)
            self.assertIn("Before vs After Floor Plan", rendered)
            self.assertIn("Peninsula corner", rendered)
            self.assertIn("sq ft", rendered)
            self.assertNotIn("\u2014", rendered)

    def test_parametric_dict_routes_and_room_id_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            comp_dir = Path(tmp) / "compiled"
            comp_dir.mkdir()
            manifest = {
                "house_name": "Cedar Studio",
                "units": "metric",
                "market": "US",
                "currency": "USD",
                "rooms": [
                    {"id": "living_room", "name": "Living Room", "area_m2": 22.4},
                ],
                "routes": {
                    "door_to_sofa": {
                        "id": "door_to_sofa",
                        "name": "Entry to seating",
                        "status": "fits",
                        "required_mm": 900,
                        "tested_mm": 1120,
                        "beside": "Coffee table",
                        "finding": "Clears target",
                    }
                },
                "furniture": [
                    {
                        "id": "sofa_1",
                        "sku": "SF-01",
                        "name": "Linen three-seat sofa",
                        "room_id": "living_room",
                        "size_mm": [2100, 920, 840],
                        "price": 1850,
                        "permission": "reposition",
                        "finishes": {"fabric": "oatmeal linen", "legs": "white oak"},
                    }
                ],
            }
            # Include a raw .routes.json input file (without tested_mm/status) alongside manifest.json.
            raw_study = {
                "revision": "R1",
                "floor": {"type": "Polygon", "coordinates": [[[0, 0], [4000, 0], [4000, 4000], [0, 4000], [0, 0]]]},
                "obstacles": {},
                "journeys": {"door_to_sofa": {"start": [500, 500], "end": [3500, 3500], "width_mm": 900, "uncertainty_mm": 20}},
            }
            (comp_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            (comp_dir / "cedar.routes.json").write_text(json.dumps(raw_study, indent=2), encoding="utf-8")
            (comp_dir / "plan.svg").write_text(AFTER_SVG, encoding="utf-8")
            (comp_dir / "single-render.png").write_bytes(TINY_PNG)

            snap = collect_house_snapshot(comp_dir)
            self.assertEqual(snap["project"]["currency"], "USD")
            self.assertEqual(len(snap["routes"]), 1)
            self.assertEqual(snap["routes"][0]["tested_mm"], 1120.0)
            self.assertEqual(snap["shopping"][0]["room"], "Living Room")
            self.assertEqual(snap["shopping"][0]["finish"], "fabric: oatmeal linen, legs: white oak")
            # No comparison pair -> gallery fallback renders cleanly.
            self.assertEqual(len(snap["visuals"]["comparisons"]), 0)
            self.assertEqual(len(snap["visuals"]["gallery"]), 1)
            rendered = render_studio_html(snap, live=False)
            self.assertIn("Single-view visual gallery", rendered)
            self.assertIn("oatmeal linen", rendered)
            self.assertIn("$1,850", rendered)

    def test_saved_revision_answer_and_cli_mcp_export(self):
        from room_by_room import cli, mcp_server

        with tempfile.TemporaryDirectory() as tmp:
            house_dir = _create_sample_house(Path(tmp))
            # Create a minimal saved revision record with an open question.
            rev_dir = house_dir / "revisions" / "R1"
            (rev_dir / "inputs").mkdir(parents=True)
            (rev_dir / "outputs").mkdir(parents=True)
            record = {
                "version": 1,
                "decision_format": 1,
                "house": "maple-cottage",
                "revision": "R1",
                "parent": None,
                "saved": "2026-11-05T10:00:00+00:00",
                "author": "designer",
                "change": "Proposed island layout",
                "why": "Improve back-door clearance",
                "affects": "Kitchen",
                "next_step": "Confirm worktop timber",
                "question": "Would you prefer oiled oak or pale quartz for the island top?",
                "question_kind": "budget",
                "question_purpose": "study",
                "inputs": {},
                "outputs": {},
            }
            (rev_dir / "record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")

            snap = collect_house_snapshot(house_dir)
            self.assertEqual(len(snap["revisions"]), 1)
            self.assertEqual(snap["decisions"]["active_revision"], "R1")
            self.assertTrue(snap["decisions"]["can_record_revision_answer"])
            self.assertIn("oiled oak", snap["decisions"]["next_choice"])

            # Verify live POST /api/answer records both decisions.md and handover-answers/R1.json
            server = create_server(house_dir, port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                payload = json.dumps({"reply": "Choose oiled oak for the island top.", "revision": "R1"}).encode("utf-8")
                conn.request(
                    "POST",
                    "/api/answer",
                    body=payload,
                    headers={"Content-Type": "application/json", "Content-Length": str(len(payload))},
                )
                res = conn.getresponse()
                body = json.loads(res.read().decode("utf-8"))
                self.assertEqual(res.status, 200)
                self.assertEqual(body["revision_answer_file"], "handover-answers/R1.json")
                self.assertTrue((house_dir / "handover-answers" / "R1.json").is_file())
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

            # Verify unified CLI export and MCP export_studio tool work cleanly.
            import io
            from contextlib import redirect_stdout

            cli_out = Path(tmp) / "cli-studio.html"
            cli_buf = io.StringIO()
            with redirect_stdout(cli_buf):
                cli.main(["studio", str(house_dir), "--export", str(cli_out)])
            self.assertTrue(cli_out.is_file())
            self.assertTrue(json.loads(cli_buf.getvalue())["exported"])

            mcp_out = Path(tmp) / "mcp-studio.html"
            mcp = mcp_server.RoomByRoomMCPServer(houses_dir=house_dir.parent)
            resp = mcp.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 99,
                    "method": "tools/call",
                    "params": {
                        "name": "export_studio",
                        "arguments": {"house": "Maple Cottage", "output_html": str(mcp_out), "units": "imperial"},
                    },
                }
            )
            self.assertIsNotNone(resp)
            tool_out = json.loads(resp["result"]["content"][0]["text"])
            self.assertTrue(tool_out["exported"])
            self.assertEqual(tool_out["units"], "imperial")
            self.assertTrue(mcp_out.is_file())

    def test_invalid_directory_raises_value_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty"
            empty.mkdir()
            with self.assertRaises(ValueError):
                collect_house_snapshot(empty)
            with self.assertRaises(ValueError):
                collect_house_snapshot(Path(tmp) / "missing")

    def test_parametric_demo_snapshot_computes_live_ergonomics_scorecard(self):
        repo_root = Path(__file__).resolve().parents[1]
        before_spec = (repo_root / "examples" / "parametric-demo" / "maple-cottage.json").read_text(encoding="utf-8")
        after_spec = (repo_root / "examples" / "parametric-demo" / "maple-cottage-fixed.json").read_text(encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            demo_dir = _create_sample_parametric_dir(Path(tmp))
            # Save real house_spec JSONs into before/ and after/ so Studio audits the primary 'after' variant.
            (demo_dir / "before" / "house_spec.json").write_text(before_spec, encoding="utf-8")
            (demo_dir / "after" / "house_spec.json").write_text(after_spec, encoding="utf-8")

            snap = collect_house_snapshot(demo_dir)
            erg = snap["ergonomics"]
            self.assertIsNotNone(erg)
            self.assertEqual(erg["livability_score"], 80)
            self.assertEqual(erg["grade"], "Good")
            self.assertEqual(erg["summary_counts"], {"pass": 3, "advisory": 1, "fail": 1, "not_applicable": 5})
            self.assertEqual(len(erg["checks"]), 10)
            self.assertIn("Advisory ergonomic pre-check", erg["caveat"])
            self.assertEqual(erg["source"], "after/house_spec.json")
            self.assertEqual(snap["kpis"]["livability_score"], 80)

            out_html = Path(tmp) / "erg-demo-studio.html"
            receipt = export_house_studio(demo_dir, out_html)
            self.assertEqual(receipt["livability_score"], 80)
            rendered = out_html.read_text(encoding="utf-8")
            self.assertIn('href="#ergonomics"', rendered)
            self.assertIn('id="ergonomics"', rendered)
            self.assertIn('id="kpi-ergonomics"', rendered)
            self.assertIn("Ergonomics &amp; Livability Audit", rendered)
            self.assertIn("80 / 100", rendered)
            self.assertIn("Good", rendered)
            self.assertIn("838 mm", rendered)
            self.assertIn("370 mm", rendered)
            self.assertIn("412 mm", rendered)
            self.assertIn("Advisory pre-check", rendered)
            self.assertNotIn("https://cdn.", rendered)
            self.assertNotIn("\u2014", rendered)

    def test_house_project_with_spec_and_precomputed_manifest_ergonomics(self):
        repo_root = Path(__file__).resolve().parents[1]
        bath_spec = (repo_root / "examples" / "parametric-demo" / "accessible-bathroom.json").read_text(encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            # 1. Type A house directory with an embedded house_spec JSON
            house_dir = _create_sample_house(Path(tmp) / "type_a")
            (house_dir / "rooms" / "wetroom").mkdir(parents=True, exist_ok=True)
            (house_dir / "rooms" / "wetroom" / "house_spec.json").write_text(bath_spec, encoding="utf-8")

            snap_a = collect_house_snapshot(house_dir)
            erg_a = snap_a["ergonomics"]
            self.assertIsNotNone(erg_a)
            self.assertEqual(erg_a["livability_score"], 100)
            self.assertEqual(erg_a["grade"], "Excellent")
            self.assertEqual(erg_a["summary_counts"]["pass"], 5)
            self.assertEqual(erg_a["summary_counts"]["fail"], 0)
            html_a = render_studio_html(snap_a, live=False)
            self.assertIn("100 / 100", html_a)
            self.assertIn("Excellent", html_a)
            self.assertIn("1,961 mm", html_a)
            self.assertNotIn("\u2014", html_a)

            # 2. Type B manifest with precomputed ergonomics block (no separate spec file)
            pre_dir = Path(tmp) / "precomputed"
            pre_dir.mkdir()
            pre_manifest = {
                "house_name": "Oak Studio",
                "units": "metric",
                "market": "UK",
                "currency": "GBP",
                "rooms": [{"id": "studio", "name": "Main Studio", "area_m2": 24.0}],
                "ergonomics": {
                    "livability_score": 92,
                    "grade": "Excellent",
                    "summary_counts": {"pass": 2, "advisory": 0, "fail": 0, "not_applicable": 0},
                    "checks": [
                        {
                            "id": "door_clear_width",
                            "title": "Door clear opening width",
                            "status": "pass",
                            "measured_mm": 900.0,
                            "measured_formatted": "900 mm",
                            "target": ">= 850 mm accessible",
                            "finding": "Door clears 900 mm against 850 mm accessible target.",
                            "recommendation": "No action required.",
                        },
                        {
                            "id": "furniture_overlaps",
                            "title": "Floor-standing furniture collisions",
                            "status": "pass",
                            "measured_mm": 0.0,
                            "measured_formatted": "0 collisions",
                            "target": "0 collisions",
                            "finding": "All floor-standing items are clear.",
                            "recommendation": "No clash to resolve.",
                        },
                    ],
                    "caveat": "Advisory pre-check only.",
                },
            }
            (pre_dir / "manifest.json").write_text(json.dumps(pre_manifest, indent=2), encoding="utf-8")
            snap_pre = collect_house_snapshot(pre_dir)
            self.assertIsNotNone(snap_pre["ergonomics"])
            self.assertEqual(snap_pre["ergonomics"]["livability_score"], 92)
            self.assertEqual(snap_pre["ergonomics"]["source"], "manifest.json")
            html_pre = render_studio_html(snap_pre, live=False)
            self.assertIn("92 / 100", html_pre)
            self.assertIn("900 mm", html_pre)

            # 3. Malformed spec JSON degrades cleanly without crashing snapshot collection
            bad_dir = _create_sample_parametric_dir(Path(tmp) / "malformed")
            (bad_dir / "after" / "house_spec.json").write_text(
                json.dumps({"rooms": [{"rect_mm": [0, 0, -5, -5]}], "furniture": "invalid"}),
                encoding="utf-8",
            )
            snap_bad = collect_house_snapshot(bad_dir)
            self.assertIsNone(snap_bad["ergonomics"])


class StudioLiveServerTests(unittest.TestCase):
    def test_live_http_endpoints_and_path_traversal_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            house_dir = _create_sample_house(Path(tmp))
            server = create_server(house_dir, port=0)
            self.assertEqual(server.server_address[0], "127.0.0.1")
            port = server.server_port
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # 1. GET /
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/")
                res = conn.getresponse()
                html_body = res.read().decode("utf-8")
                self.assertEqual(res.status, 200)
                self.assertIn("text/html", res.getheader("Content-Type", ""))
                self.assertIn("Live synced", html_body)
                self.assertIn("/files/views/kitchen-camera.png", html_body)
                self.assertIn("/files/views/viewer_3d.html", html_body)
                self.assertNotIn("\u2014", html_body)
                conn.close()

                # 2. GET /api/snapshot
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/api/snapshot")
                res = conn.getresponse()
                snap_before = json.loads(res.read().decode("utf-8"))
                self.assertEqual(res.status, 200)
                self.assertEqual(snap_before["project"]["name"], "Maple Cottage")
                conn.close()

                # 3. Valid /files/... fetch
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/files/views/plan.svg")
                res = conn.getresponse()
                svg_bytes = res.read().decode("utf-8")
                self.assertEqual(res.status, 200)
                self.assertIn("image/svg+xml", res.getheader("Content-Type", ""))
                self.assertIn("<svg", svg_bytes)
                conn.close()

                # 4. Missing file under valid path -> 404
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/files/views/does-not-exist.png")
                res = conn.getresponse()
                res.read()
                self.assertEqual(res.status, 404)
                conn.close()

                # 5. Path traversal attempts -> strict 403 rejection
                traversal_paths = [
                    "/files/../../etc/passwd",
                    "/files/..%2F..%2Fetc%2Fpasswd",
                    r"/files/..\house.py",
                    "/files/..%5Chouse.py",
                    "/files//etc/passwd",
                    "/files/C:/Windows/win.ini",
                ]
                for bad_path in traversal_paths:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", bad_path)
                    res = conn.getresponse()
                    res.read()
                    self.assertIn(
                        res.status,
                        (403, 404),
                        f"Expected 403 or 404 for traversal path {bad_path!r}, got {res.status}",
                    )
                    self.assertEqual(res.status, 403, f"Expected 403 specifically for {bad_path!r}")
                    conn.close()

                # 6. POST /api/answer rejects invalid/empty body with 400
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                bad_payload = json.dumps({"reply": "   "}).encode("utf-8")
                conn.request(
                    "POST",
                    "/api/answer",
                    body=bad_payload,
                    headers={"Content-Type": "application/json", "Content-Length": str(len(bad_payload))},
                )
                res = conn.getresponse()
                res.read()
                self.assertEqual(res.status, 400)
                conn.close()

                # 7. POST /api/answer records dated reply into decisions.md and updates snapshot hash
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                good_payload = json.dumps(
                    {"reply": "Keep the island overhang on the garden side.", "topic": "Kitchen island"}
                ).encode("utf-8")
                conn.request(
                    "POST",
                    "/api/answer",
                    body=good_payload,
                    headers={"Content-Type": "application/json", "Content-Length": str(len(good_payload))},
                )
                res = conn.getresponse()
                reply_result = json.loads(res.read().decode("utf-8"))
                self.assertEqual(res.status, 200)
                self.assertTrue(reply_result["ok"])
                self.assertNotEqual(reply_result["snapshot"]["snapshot_hash"], snap_before["snapshot_hash"])
                decisions_text = (house_dir / "decisions.md").read_text(encoding="utf-8")
                self.assertIn("Keep the island overhang on the garden side.", decisions_text)
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


class StudioHygieneTests(unittest.TestCase):
    def test_no_em_dashes_in_studio_sources(self):
        root = Path(__file__).resolve().parents[1]
        targets = [
            root / "room_by_room" / "studio" / "__init__.py",
            root / "room_by_room" / "studio" / "snapshot.py",
            root / "room_by_room" / "studio" / "render.py",
            root / "room_by_room" / "studio" / "server.py",
            root / "tests" / "test_studio.py",
        ]
        for path in targets:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Unexpected em dash found in {path}")


if __name__ == "__main__":
    unittest.main()
