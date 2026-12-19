"""Comprehensive tests for Room by Room's pure-Python physics pre-check engines."""

from __future__ import annotations

import ast
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
import unittest
import xml.etree.ElementTree as ET

from room_by_room.physics import (
    CITY_PROFILES,
    UK_UB_SECTIONS,
    US_W_SECTIONS,
    analyse_beam,
    analyse_programme,
    analyse_shading,
    estimate_rooftop_pv,
    generate_climate_8760,
    list_sections,
    load_climate_csv,
    render_beam_svg,
    render_gantt_svg,
    render_sun_path_svg,
    render_thermal_svg,
    simulate_room_year,
    solar_position,
)

ROOT = Path(__file__).resolve().parents[1]
PHYSICS_DIR = ROOT / "room_by_room" / "physics"
STRUCTURAL_CASE = ROOT / "examples" / "structural-opening" / "case.json"
STRUCTURAL_RESULTS = ROOT / "examples" / "structural-opening" / "reference" / "results.json"
GARDEN_SAMPLES = ROOT / "examples" / "garden-sun" / "samples.csv"
CONSERVATORY_HOURLY = ROOT / "examples" / "conservatory" / "reference" / "hourly.csv"
CONSERVATORY_SURVEY = ROOT / "examples" / "conservatory" / "survey.json"


def _assert_valid_svg(test_case: unittest.TestCase, svg_text: str) -> ET.Element:
    test_case.assertTrue(svg_text.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
    test_case.assertNotIn("\u2014", svg_text, "SVG must not contain em dashes.")
    root = ET.fromstring(svg_text)
    test_case.assertTrue(root.tag.endswith("svg"))
    # Brand palette warm paper and deep forest green must appear
    test_case.assertIn("#f6f3eb", svg_text)
    test_case.assertIn("#163c32", svg_text)
    return root


class SolarPhysicsTests(unittest.TestCase):
    def test_solar_position_matches_pvlib_reference_samples(self):
        with GARDEN_SAMPLES.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertGreaterEqual(len(rows), 5)
        for row in rows:
            pos = solar_position(52.0, -1.5, row["local_time"])
            expected_az = float(row["azimuth_deg"])
            expected_alt = float(row["apparent_elevation_deg"])
            self.assertAlmostEqual(
                pos["azimuth_deg"],
                expected_az,
                delta=0.25,
                msg=f"Azimuth mismatch at {row['local_time']}",
            )
            self.assertAlmostEqual(
                pos["altitude_deg"],
                expected_alt,
                delta=0.25,
                msg=f"Altitude mismatch at {row['local_time']}",
            )
            self.assertAlmostEqual(pos["altitude_deg"] + pos["zenith_deg"], 90.0, places=3)
            self.assertIn("trial", pos["caveat"].lower())

    def test_solar_position_solstices_london_and_sydney(self):
        # London summer solstice solar noon (~12:02 UTC): ~61.9 deg due South
        lon_summer = solar_position(51.507, -0.128, datetime(2026, 6, 21, 12, 2, tzinfo=timezone.utc))
        self.assertAlmostEqual(lon_summer["altitude_deg"], 61.9, delta=0.5)
        self.assertAlmostEqual(lon_summer["azimuth_deg"], 180.0, delta=1.5)

        # London winter solstice solar noon (~11:58 UTC): ~15.1 deg due South
        lon_winter = solar_position(51.507, -0.128, datetime(2026, 12, 21, 11, 58, tzinfo=timezone.utc))
        self.assertAlmostEqual(lon_winter["altitude_deg"], 15.1, delta=0.5)
        self.assertAlmostEqual(lon_winter["azimuth_deg"], 180.0, delta=1.5)

        # Sydney summer solstice (Dec 21) solar noon (~01:54 UTC = 11:54 AEST): high due North (~79.6 deg)
        syd_summer = solar_position(-33.868, 151.209, datetime(2026, 12, 21, 1, 54, tzinfo=timezone.utc))
        self.assertAlmostEqual(syd_summer["altitude_deg"], 79.6, delta=0.6)
        az_dist_north = min(syd_summer["azimuth_deg"], 360.0 - syd_summer["azimuth_deg"])
        self.assertLess(az_dist_north, 5.0)

    def test_shading_tree_and_hedge_intersections_and_svg(self):
        # Unobstructed baseline
        clear = analyse_shading(51.5, -0.12, (0.0, 0.0, 1.15), [])
        self.assertEqual(clear["summary"]["total_shaded_hours"], 0.0)
        self.assertGreater(clear["summary"]["total_unshaded_sun_hours"], 30.0)
        self.assertGreater(clear["summary"]["total_glare_risk_hours"], 0.0)

        # Large deciduous tree directly south plus west boundary hedge
        obstructions = [
            {
                "name": "South oak",
                "kind": "tree",
                "east_m": 0.0,
                "north_m": -6.0,
                "radius_m": 3.5,
                "base_m": 1.5,
                "height_m": 10.5,
                "summer_transmission": 0.18,
                "winter_transmission": 0.72,
            },
            {
                "name": "West boundary hedge",
                "kind": "hedge",
                "east_m": -3.0,
                "north_m": 0.0,
                "width_m": 0.6,
                "depth_m": 14.0,
                "base_m": 0.0,
                "height_m": 3.2,
                "summer_transmission": 0.05,
                "winter_transmission": 0.15,
            },
        ]
        shaded = analyse_shading(
            51.5,
            -0.12,
            (0.0, 0.0, 1.15),
            obstructions,
            gaze_azimuth_deg=210.0,
        )
        self.assertGreater(shaded["summary"]["total_shaded_hours"], 4.0)
        self.assertLess(
            shaded["summary"]["total_unshaded_sun_hours"],
            clear["summary"]["total_unshaded_sun_hours"],
        )
        # In December deciduous tree has 0.72 winter transmission (partially lit), whereas June is 0.18 (shaded)
        jun = next(d for d in shaded["dates"] if d["month"] == 6)
        self.assertGreater(jun["shaded_hours"], 2.0)

        svg = render_sun_path_svg(shaded)
        _assert_valid_svg(self, svg)
        self.assertIn("South oak", svg)
        self.assertIn("TRIAL PRE-CHECK", svg)

    def test_shading_accepts_orchard_fold_survey_trees(self):
        survey = json.loads(CONSERVATORY_SURVEY.read_text(encoding="utf-8-sig"))
        result = analyse_shading(51.15, -0.18, survey["seat_eye_m"], survey["trees"])
        self.assertGreater(result["summary"]["total_shaded_hours"], 0.0)
        self.assertEqual(len(result["dates"]), 4)

    def test_rooftop_pv_layout_yield_and_financials(self):
        south = estimate_rooftop_pv(
            lat_deg=51.5,
            pitch_deg=35.0,
            azimuth_deg=180.0,
            roof_width_m=8.0,
            roof_slope_m=4.6,
            module_w=430.0,
            shading_loss=0.08,
            tariff_import=0.25,
            tariff_export=0.12,
            self_consumption=0.45,
            currency="GBP",
        )
        layout = south["layout"]
        # Usable width = 7.4 m, usable slope = 4.0 m -> portrait 6x2=12, landscape 4x3=12
        self.assertEqual(layout["module_count"], 12)
        self.assertAlmostEqual(layout["installed_kwp"], 5.16, places=2)
        self.assertEqual(len(south["yield"]["monthly_ac_kwh"]), 12)

        # Realistic London south-facing specific yield ~750 to 1150 kWh/kWp/yr
        spec_yield = south["yield"]["specific_yield_kwh_per_kwp"]
        self.assertGreater(spec_yield, 750.0)
        self.assertLess(spec_yield, 1150.0)

        # Verify north-facing roof produces markedly less than south-facing
        north = estimate_rooftop_pv(51.5, 35.0, 0.0, 8.0, 4.6)
        self.assertLess(north["yield"]["annual_ac_kwh"], south["yield"]["annual_ac_kwh"] * 0.72)

        # Verify financial accounting
        fin = south["financials"]
        self.assertAlmostEqual(
            fin["self_consumed_savings"] + fin["export_income"],
            fin["total_annual_benefit"],
            places=2,
        )
        self.assertIn("trial", south["caveat"].lower())


class BeamPhysicsTests(unittest.TestCase):
    def test_exact_match_against_structural_opening_benchmark(self):
        case = json.loads(STRUCTURAL_CASE.read_text(encoding="utf-8-sig"))
        ref = json.loads(STRUCTURAL_RESULTS.read_text(encoding="utf-8-sig"))["hand"]

        res = analyse_beam(
            span_m=case["span_mm"] / 1000.0,
            udl_kn_m=float(case["line_load_N_per_mm"]),  # 1 N/mm == 1 kN/m
            E_gpa=case["E_MPa"] / 1000.0,
            custom_section={
                "name": "Benchmark 80x120 solid rect",
                "width_mm": case["width_mm"],
                "depth_mm": case["depth_mm"],
            },
        )
        self.assertAlmostEqual(res["reactions"]["R_A_kn"] * 1000.0, ref["reaction_each_N"], places=5)
        self.assertAlmostEqual(res["reactions"]["R_B_kn"] * 1000.0, ref["reaction_each_N"], places=5)
        self.assertAlmostEqual(res["forces"]["M_max_knm"] * 1e6, ref["mid_moment_Nmm"], places=2)
        self.assertAlmostEqual(res["stress"]["sigma_max_mpa"], ref["outer_fibre_stress_MPa"], places=5)
        # Prompt requires within 0.01 mm; exact formula matches to < 1e-5 mm
        self.assertAlmostEqual(res["deflection"]["delta_max_mm"], ref["mid_deflection_mm"], delta=0.0001)
        self.assertIn("structural engineer", res["caveat"].lower())

    def test_point_load_superposition_and_symmetry(self):
        # Single central point load: delta = P * L^3 / (48 * E * I), M_max = P * L / 4
        sec = UK_UB_SECTIONS["203x133x30 UB"]
        L = 4.0
        P = 24.0
        E = 210.0
        expected_delta_mm = (P * (L ** 3) / (48.0 * (E * sec["I_xx_cm4"] * 1e-2))) * 1000.0
        res = analyse_beam(L, 0.0, section="203x133x30 UB", point_loads=[(P, 2.0)], E_gpa=E)
        self.assertAlmostEqual(res["reactions"]["R_A_kn"], 12.0, places=5)
        self.assertAlmostEqual(res["reactions"]["R_B_kn"], 12.0, places=5)
        self.assertAlmostEqual(res["forces"]["M_max_knm"], 24.0, places=5)
        self.assertAlmostEqual(res["deflection"]["delta_max_mm"], expected_delta_mm, places=4)

        # Symmetric twin point loads produce symmetric reactions and midspan peak
        sym = analyse_beam(
            5.0,
            8.0,
            section="254x146x31 UB",
            point_loads=[{"load_kn": 15.0, "position_m": 1.25}, {"load_kn": 15.0, "position_m": 3.75}],
        )
        self.assertAlmostEqual(sym["reactions"]["R_A_kn"], sym["reactions"]["R_B_kn"], places=5)
        self.assertAlmostEqual(sym["deflection"]["delta_max_x_m"], 2.5, delta=0.01)

        # Asymmetric load shifts heavier reaction to closer support
        asym = analyse_beam(4.0, 5.0, section="203x133x30 UB", point_loads=[(20.0, 1.0)])
        self.assertAlmostEqual(asym["reactions"]["R_A_kn"], 10.0 + 15.0, places=4)
        self.assertAlmostEqual(asym["reactions"]["R_B_kn"], 10.0 + 5.0, places=4)
        self.assertLess(asym["deflection"]["delta_max_x_m"], 2.0)

    def test_uk_and_us_catalogues_and_lightest_auto_selection(self):
        self.assertEqual(len(UK_UB_SECTIONS), 9)
        self.assertEqual(len(US_W_SECTIONS), 8)
        self.assertEqual(len(list_sections("UK")), 9)
        self.assertEqual(len(list_sections("US")), 8)

        # Heavy opening where 152x89x16 UB fails deflection, but a heavier UK UB passes
        uk_res = analyse_beam(4.2, 18.0, section="152x89x16 UB")
        self.assertFalse(uk_res["deflection"]["passes_l360"])
        self.assertFalse(uk_res["overall_pass"])
        rec_uk = uk_res["lightest_passing_section"]
        self.assertIsNotNone(rec_uk)
        self.assertEqual(rec_uk["standard"], "UK")
        self.assertTrue(rec_uk["overall_pass"])
        self.assertGreater(rec_uk["mass_kg_m"], 16.0)

        # US W-shape auto-selection
        us_res = analyse_beam(4.5, 16.0, section="W6x15", fy_mpa=345.0, E_gpa=200.0)
        self.assertEqual(us_res["inputs"]["standard"], "US")
        rec_us = us_res["lightest_passing_section"]
        self.assertIsNotNone(rec_us)
        self.assertEqual(rec_us["standard"], "US")
        self.assertTrue(rec_us["overall_pass"])

        svg = render_beam_svg(uk_res)
        _assert_valid_svg(self, svg)
        self.assertIn("TRIAL PRE-CHECK FOR STRUCTURAL ENGINEER", svg)
        self.assertIn("BENDING MOMENT DIAGRAM", svg)
        self.assertIn("ELASTIC DEFLECTION CURVE", svg)


class ThermalPhysicsTests(unittest.TestCase):
    def test_synthetic_climate_all_ten_cities_and_hemisphere_phase(self):
        expected_cities = {
            "london", "manchester", "edinburgh", "new_york", "chicago",
            "austin", "seattle", "san_francisco", "berlin", "sydney",
        }
        self.assertTrue(expected_cities.issubset(set(CITY_PROFILES.keys())))

        climates = {}
        for city in expected_cities:
            c = generate_climate_8760(city)
            self.assertEqual(c["hours"], 8760)
            self.assertEqual(len(c["outside_c"]), 8760)
            climates[city] = c

        # Austin must be substantially warmer than Edinburgh
        mean_austin = sum(climates["austin"]["outside_c"]) / 8760.0
        mean_edinburgh = sum(climates["edinburgh"]["outside_c"]) / 8760.0
        self.assertGreater(mean_austin, mean_edinburgh + 8.0)

        # Sydney Southern Hemisphere: January mean warmer than July mean
        syd = climates["sydney"]
        jan_temps = [t for m, t in zip(syd["month"], syd["outside_c"]) if m == 1]
        jul_temps = [t for m, t in zip(syd["month"], syd["outside_c"]) if m == 7]
        self.assertGreater(sum(jan_temps) / len(jan_temps), sum(jul_temps) / len(jul_temps) + 6.0)

    def test_thermal_8760_simulation_performance_and_physics(self):
        room = {
            "name": "Orchard Fold Conservatory",
            "width_m": 5.4,
            "depth_m": 3.6,
            "height_m": 2.7,
        }
        t0 = time.perf_counter()
        comp = simulate_room_year(room, city="london")
        elapsed = time.perf_counter() - t0

        # Fast execution well under 1.0 second
        self.assertLess(elapsed, 0.8, f"8,760h simulation took too long: {elapsed:.3f}s")
        self.assertEqual(comp["hours_simulated"], 8760)
        self.assertEqual(len(comp["scenarios"]), 6)

        by_name = comp["by_name"]
        existing = by_name["Existing"]
        roof_low_g = by_name["Insulated roof + low-g glazing"]
        passive = by_name["Combined passive"]
        all_season = by_name["All-season heated"]

        # Insulated roof + low-g glazing + vents slashes summer overheating dramatically
        self.assertGreater(existing["occupied_hot_hours"], 400)
        self.assertLess(roof_low_g["occupied_hot_hours"], existing["occupied_hot_hours"] * 0.45)
        self.assertLess(passive["occupied_hot_hours"], existing["occupied_hot_hours"] * 0.15)
        self.assertGreater(passive["in_band_pct"]["Summer"], existing["in_band_pct"]["Summer"] + 30.0)

        # All-season heated eliminates/slashes winter cold hours and hits >= 95% all seasons
        self.assertLess(all_season["occupied_cold_hours"], existing["occupied_cold_hours"] * 0.15)
        self.assertGreaterEqual(all_season["in_band_pct"]["Winter"], 95.0)
        self.assertTrue(all_season["meets_target_all_seasons"])
        self.assertIn("trial", comp["caveat"].lower())

        svg = render_thermal_svg(comp)
        _assert_valid_svg(self, svg)
        self.assertIn("95% COMFORT TARGET", svg)
        self.assertIn("All-season heated", svg)

    def test_thermal_works_across_us_city_and_orchard_fold_csv(self):
        room = {"name": "Sunroom", "width_m": 4.8, "depth_m": 3.4, "height_m": 2.6}
        us_comp = simulate_room_year(room, city="chicago")
        self.assertEqual(us_comp["city"], "chicago")
        self.assertGreater(
            us_comp["by_name"]["All-season heated"]["annual_heating_kwh"],
            simulate_room_year(room, city="austin")["by_name"]["All-season heated"]["annual_heating_kwh"],
        )

        # Real CSV loader against Orchard Fold reference hourly.csv
        clim_csv = load_climate_csv(CONSERVATORY_HOURLY, latitude_deg=51.15, city_name="Sussex IWEC")
        self.assertEqual(clim_csv["hours"], 8760)
        csv_comp = simulate_room_year(room, climate=clim_csv)
        self.assertLess(
            csv_comp["by_name"]["Combined passive"]["occupied_hot_hours"],
            csv_comp["by_name"]["Existing"]["occupied_hot_hours"] * 0.2,
        )


class PhasingPhysicsTests(unittest.TestCase):
    def _sample_tasks(self) -> list[dict]:
        return [
            {
                "id": "PREP",
                "name": "Site protection and setup",
                "phase": "Prep",
                "duration_days": 1,
                "predecessors": [],
            },
            {
                "id": "BATH_UP",
                "name": "Upstairs bathroom refit",
                "phase": "Bathrooms",
                "duration_days": 4,
                "predecessors": ["PREP"],
                "outages": ["wc:upstairs", "shower:upstairs"],
            },
            {
                "id": "HALL_DEC",
                "name": "Hallway preparation",
                "phase": "Finishes",
                "duration_days": 2,
                "predecessors": ["PREP"],
            },
            {
                "id": "BATH_DN",
                "name": "Downstairs shower room refit",
                "phase": "Bathrooms",
                "duration_days": 4,
                "predecessors": ["PREP"],
                "not_before_day": 6,
                "outages": ["wc:downstairs", "shower:downstairs"],
            },
            {
                "id": "SNAG",
                "name": "Commissioning and snagging",
                "phase": "Handover",
                "duration_days": 2,
                "predecessors": ["BATH_UP", "HALL_DEC", "BATH_DN"],
            },
        ]

    def test_cpm_critical_path_float_and_clean_living_through(self):
        res = analyse_programme(self._sample_tasks())
        # PREP (0-1), BATH_UP (1-5), BATH_DN (not_before 6 -> 6-10), SNAG (10-12) -> total 12 days
        self.assertEqual(res["total_duration_days"], 12.0)
        self.assertTrue(res["living_through_ok"])
        self.assertEqual(res["conflict_count"], 0)
        self.assertIn("BATH_DN", res["critical_path"])
        self.assertIn("SNAG", res["critical_path"])

        by_id = {t["id"]: t for t in res["tasks"]}
        self.assertGreater(by_id["HALL_DEC"]["total_float"], 0.0)
        self.assertFalse(by_id["HALL_DEC"]["is_critical"])
        self.assertEqual(by_id["SNAG"]["total_float"], 0.0)
        self.assertTrue(by_id["SNAG"]["is_critical"])
        self.assertIn("trial", res["caveat"].lower())

        svg = render_gantt_svg(res)
        _assert_valid_svg(self, svg)
        self.assertIn("LIVEABLE (0 CONFLICTS)", svg)

    def test_simultaneous_bathroom_outage_and_slip_propagation(self):
        # Slip BATH_UP by +3 days: BATH_UP runs days 1..8 (working days 2..8), overlapping BATH_DN (days 7..10) on days 7 & 8!
        slipped = analyse_programme(self._sample_tasks(), slip_task="BATH_UP", slip_days=3)
        self.assertFalse(slipped["living_through_ok"])
        self.assertEqual(slipped["conflict_count"], 2)
        conflict_day_nums = [c["day"] for c in slipped["conflict_days"]]
        self.assertEqual(conflict_day_nums, [7, 8])
        self.assertIn("wc", slipped["conflict_days"][0]["missing_facilities"])
        self.assertIn("shower", slipped["conflict_days"][0]["missing_facilities"])

        sa = slipped["slip_analysis"]
        self.assertIsNotNone(sa)
        self.assertEqual(sa["new_conflict_days"], [7, 8])
        self.assertEqual(sa["baseline_conflict_count"], 0)
        self.assertEqual(sa["slipped_conflict_count"], 2)

        # Slipping a critical task extends total project duration directly
        crit_slip = analyse_programme(self._sample_tasks(), slip_task="BATH_DN", slip_days=4)
        self.assertEqual(crit_slip["total_duration_days"], 16.0)
        self.assertEqual(crit_slip["slip_analysis"]["duration_delta_days"], 4.0)

        # Explicit facility_counts check with two bathrooms overlapping vs staggered
        two_bath_overlap = analyse_programme(
            [
                {"id": "B1", "name": "Main bath", "duration_days": 4, "outages": ["wc", "shower"]},
                {"id": "B2", "name": "Ensuite", "duration_days": 4, "not_before_day": 2, "outages": ["wc", "shower"]},
            ],
            facility_counts={"wc": 2, "shower": 2, "kitchen": 1},
        )
        self.assertFalse(two_bath_overlap["living_through_ok"])
        self.assertEqual([c["day"] for c in two_bath_overlap["conflict_days"]], [3, 4])

        # Explicit facility_counts check with single kitchen outage
        kitchen_out = analyse_programme(
            [
                {"id": "K1", "name": "Kitchen strip", "duration_days": 2, "outages": ["kitchen"]},
                {"id": "K2", "name": "Kitchen fit", "duration_days": 3, "predecessors": ["K1"]},
            ]
        )
        self.assertFalse(kitchen_out["living_through_ok"])
        self.assertEqual([c["day"] for c in kitchen_out["conflict_days"]], [1, 2])

        svg = render_gantt_svg(slipped)
        _assert_valid_svg(self, svg)
        self.assertIn("2 CONFLICT NIGHT(S)", svg)

    def test_dependency_cycle_and_validation_errors(self):
        cyclic = [
            {"id": "A", "duration_days": 2, "predecessors": ["C"]},
            {"id": "B", "duration_days": 2, "predecessors": ["A"]},
            {"id": "C", "duration_days": 2, "predecessors": ["B"]},
        ]
        with self.assertRaisesRegex(ValueError, "cycle"):
            analyse_programme(cyclic)

        self_loop = [{"id": "A", "duration_days": 1, "predecessors": ["A"]}]
        with self.assertRaisesRegex(ValueError, "cycle"):
            analyse_programme(self_loop)

        bad_pred = [{"id": "A", "duration_days": 1, "predecessors": ["MISSING"]}]
        with self.assertRaisesRegex(ValueError, "unknown predecessor"):
            analyse_programme(bad_pred)


class PhysicsPackageHygieneTests(unittest.TestCase):
    def test_zero_external_dependencies_in_physics_package(self):
        stdlib_names = set(sys.stdlib_module_names)
        py_files = sorted(PHYSICS_DIR.glob("*.py"))
        self.assertEqual(
            {p.name for p in py_files},
            {"__init__.py", "solar.py", "beam.py", "thermal.py", "phasing.py"},
        )
        for path in py_files:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(
                            top,
                            stdlib_names | {"room_by_room"},
                            f"External dependency '{alias.name}' found in {path.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(
                        top,
                        stdlib_names | {"room_by_room"},
                        f"External dependency '{node.module}' found in {path.name}",
                    )

    def test_no_em_dashes_in_owned_files(self):
        owned = list(PHYSICS_DIR.glob("*.py")) + [Path(__file__).resolve()]
        for path in owned:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Forbidden em dash found in {path}")

    def test_all_engine_outputs_are_json_serialisable_and_have_caveats(self):
        s_pos = solar_position(51.5, -0.12, "2026-06-21T12:00:00Z")
        s_shade = analyse_shading(51.5, -0.12, (0.0, 0.0, 1.15), [])
        s_pv = estimate_rooftop_pv(51.5, 35.0, 180.0, 8.0, 4.6)
        b_res = analyse_beam(3.6, 12.0, section="203x133x30 UB")
        t_res = simulate_room_year({"width_m": 4.5, "depth_m": 3.2, "height_m": 2.6}, city="sydney")
        p_res = analyse_programme([{"id": "T1", "name": "Work", "duration_days": 3}])

        for payload in (s_pos, s_shade, s_pv, b_res, t_res, p_res):
            dumped = json.dumps(payload)
            self.assertNotIn("\u2014", dumped)
            self.assertTrue(payload.get("caveat"))
            self.assertIn("trial", payload["caveat"].lower())

        # Also validate Southern Hemisphere SVG rendering
        _assert_valid_svg(self, render_sun_path_svg(analyse_shading(-33.87, 151.21, (0.0, 0.0, 1.15), [])))
        _assert_valid_svg(self, render_thermal_svg(t_res))


if __name__ == "__main__":
    unittest.main()
