"""Comprehensive unit tests for the pure-Python UK & US Consents Pre-Screener."""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

from room_by_room.consents import (
    CONSENTS_CAVEAT,
    render_consents_svg,
    screen_consents,
)

ROOT = Path(__file__).resolve().parents[1]
OWNED_FILES = (
    ROOT / "room_by_room" / "consents.py",
    ROOT / "tests" / "test_consents.py",
)
EDITORIAL_PALETTE = ("#faf7f0", "#163c32", "#205d48", "#a65a2d", "#c88a3b")

REQUIRED_TOP_LEVEL_KEYS = (
    "jurisdiction",
    "property_type",
    "planning_route",
    "planning_status_label",
    "triggers",
    "party_wall",
    "building_control",
    "statutory_lead_time_weeks",
    "recommended_professionals",
    "checklist",
    "caveat",
)


def _part_codes(report: dict) -> set[str]:
    return {p["code"] for p in report["building_control"]["parts_or_codes"]}


def _trigger_codes(report: dict) -> set[str]:
    return {t["code"] for t in report["triggers"]}


def _pw_sections(report: dict) -> set[str]:
    return {s["section"] for s in report["party_wall"]["sections"]}


def _assert_report_contract(test_case: unittest.TestCase, report: dict) -> str:
    for key in REQUIRED_TOP_LEVEL_KEYS:
        test_case.assertIn(key, report, f"Missing required key {key!r}")
    test_case.assertEqual(report["caveat"], CONSENTS_CAVEAT)

    pw = report["party_wall"]
    for k in ("triggered", "sections", "min_notice_months", "notes"):
        test_case.assertIn(k, pw)
    test_case.assertIsInstance(pw["triggered"], bool)
    test_case.assertIsInstance(pw["sections"], list)
    test_case.assertIsInstance(pw["min_notice_months"], int)
    test_case.assertIsInstance(pw["notes"], list)

    bc = report["building_control"]
    for k in ("required", "parts_or_codes"):
        test_case.assertIn(k, bc)
    test_case.assertIsInstance(bc["required"], bool)
    test_case.assertIsInstance(bc["parts_or_codes"], list)

    lt = report["statutory_lead_time_weeks"]
    test_case.assertIsInstance(lt["min"], int)
    test_case.assertIsInstance(lt["typical"], int)
    test_case.assertIsInstance(lt["max"], int)
    test_case.assertLessEqual(0, lt["min"])
    test_case.assertLessEqual(lt["min"], lt["typical"])
    test_case.assertLessEqual(lt["typical"], lt["max"])

    # JSON serialisable and zero em dashes anywhere in payload
    dumped = json.dumps(report, ensure_ascii=False)
    test_case.assertNotIn("\u2014", dumped, "Report JSON must not contain em dashes.")

    # Render and verify architectural editorial SVG (1120x680)
    svg = render_consents_svg(report)
    test_case.assertTrue(svg.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
    test_case.assertNotIn("\u2014", svg, "Rendered SVG must not contain em dashes.")
    root = ET.fromstring(svg)
    test_case.assertTrue(root.tag.endswith("svg"))
    test_case.assertEqual(root.attrib.get("width"), "1120")
    test_case.assertEqual(root.attrib.get("height"), "680")
    test_case.assertEqual(root.attrib.get("viewBox"), "0 0 1120 680")
    for hex_colour in EDITORIAL_PALETTE:
        test_case.assertIn(hex_colour, svg, f"Editorial colour {hex_colour} missing from SVG.")
    return svg


class EnglandRearExtensionTests(unittest.TestCase):
    def test_england_detached_rear_extension_thresholds(self):
        # 3.5 m detached single-storey -> standard Permitted Development
        r_pd = screen_consents(
            {
                "jurisdiction": "UK",
                "property_type": "detached",
                "works": ["rear_extension"],
                "rear_projection_m": 3.5,
                "storeys": 1,
                "max_height_m": 3.4,
                "eaves_height_m": 2.7,
            }
        )
        self.assertEqual(r_pd["jurisdiction"], "UK_ENGLAND")
        self.assertEqual(r_pd["planning_route"], "permitted_development")
        self.assertIn("UK_GPDO_CLASS_A_STANDARD_PD", _trigger_codes(r_pd))
        self.assertTrue(r_pd["building_control"]["required"])
        self.assertTrue({"Part A", "Part B", "Part F", "Part L", "Part M", "Part P"}.issubset(_part_codes(r_pd)))
        _assert_report_contract(self, r_pd)

        # 5.5 m detached single-storey (non-designated) -> Prior Approval (42-day Neighbour Consultation)
        r_pa = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "detached",
                "works": ["rear_extension"],
                "rear_projection_m": 5.5,
                "storeys": 1,
                "max_height_m": 3.6,
            }
        )
        self.assertEqual(r_pa["planning_route"], "prior_approval_required")
        self.assertIn("UK_GPDO_CLASS_A_PRIOR_APPROVAL", _trigger_codes(r_pa))
        self.assertTrue(any("42" in t["summary"] for t in r_pa["triggers"]))
        _assert_report_contract(self, r_pa)

        # 5.5 m detached single-storey in Conservation Area -> Full Planning Required
        r_ca = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "detached",
                "works": ["rear_extension"],
                "rear_projection_m": 5.5,
                "storeys": 1,
                "conservation_area": True,
            }
        )
        self.assertEqual(r_ca["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_A_DESIGNATED_NO_PA", _trigger_codes(r_ca))
        _assert_report_contract(self, r_ca)

        # 8.5 m detached single-storey -> Full Planning Required (> 8.0 m)
        r_over = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "detached",
                "works": ["rear_extension"],
                "rear_projection_m": 8.5,
                "storeys": 1,
            }
        )
        self.assertEqual(r_over["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_A_EXCEEDS_MAX", _trigger_codes(r_over))
        _assert_report_contract(self, r_over)

    def test_england_dimensional_and_policy_escalators(self):
        # Eaves > 3.0 m within 2 m of boundary -> Full Planning
        r_eaves = screen_consents(
            {
                "property_type": "detached",
                "works": ["rear_extension"],
                "rear_projection_m": 3.0,
                "within_2m_of_boundary": True,
                "eaves_height_m": 3.2,
            }
        )
        self.assertEqual(r_eaves["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_A_EAVES_BOUNDARY", _trigger_codes(r_eaves))

        # Single-storey total height > 4.0 m -> Full Planning
        r_ht = screen_consents(
            {
                "property_type": "detached",
                "works": ["rear_extension"],
                "rear_projection_m": 3.0,
                "max_height_m": 4.3,
            }
        )
        self.assertEqual(r_ht["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_A_HEIGHT", _trigger_codes(r_ht))

        # Curtilage coverage > 50% -> Full Planning
        r_curt = screen_consents(
            {
                "property_type": "detached",
                "works": ["rear_extension"],
                "rear_projection_m": 3.0,
                "curtilage_coverage_pct": 55.0,
            }
        )
        self.assertEqual(r_curt["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CURTILAGE_50PCT", _trigger_codes(r_curt))

        # 2-storey rear extension > 3.0 m -> Full Planning
        r_2s = screen_consents(
            {
                "property_type": "detached",
                "works": ["rear_extension"],
                "storeys": 2,
                "rear_projection_m": 3.5,
            }
        )
        self.assertEqual(r_2s["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_A_TWO_STOREY_PROJECTION", _trigger_codes(r_2s))

        # 2-storey rear extension on AONB / National Park -> Full Planning
        r_2s_aonb = screen_consents(
            {
                "property_type": "detached",
                "works": ["rear_extension"],
                "storeys": 2,
                "rear_projection_m": 2.8,
                "aonb_or_national_park": True,
            }
        )
        self.assertEqual(r_2s_aonb["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_A2_TWO_STOREY_DESIGNATED", _trigger_codes(r_2s_aonb))

        # Article 4 Direction -> full_planning_likely
        r_art4 = screen_consents(
            {
                "property_type": "detached",
                "works": ["rear_extension"],
                "rear_projection_m": 3.0,
                "article_4_direction": True,
            }
        )
        self.assertEqual(r_art4["planning_route"], "full_planning_likely")
        self.assertIn("UK_ARTICLE_4_DIRECTION", _trigger_codes(r_art4))
        _assert_report_contract(self, r_art4)


class EnglandTerracedListedFlatAndLoftTests(unittest.TestCase):
    def test_england_terraced_prior_approval_vs_listed_building_internal_wall(self):
        # Terraced 3.5 m single-storey rear extension -> Prior Approval (> 3.0 m, <= 6.0 m)
        r_terr = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "terraced",
                "works": ["rear_extension"],
                "rear_projection_m": 3.5,
                "storeys": 1,
                "excavation_within_3m_of_neighbour": True,
                "builds_on_boundary_line": True,
            }
        )
        self.assertEqual(r_terr["planning_route"], "prior_approval_required")
        self.assertTrue(r_terr["party_wall"]["triggered"])
        self.assertEqual(r_terr["party_wall"]["min_notice_months"], 1)
        self.assertEqual(_pw_sections(r_terr), {"Section 1", "Section 6(1)"})
        _assert_report_contract(self, r_terr)

        # Listed Building internal structural wall removal cutting into party wall:
        # Must flag Listed Building Consent + Part A Structure + Party Wall Section 2 (2 months notice)
        r_listed = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "terraced",
                "works": ["internal_structural_wall"],
                "listed_building": True,
                "cuts_into_party_wall": True,
            }
        )
        self.assertEqual(r_listed["planning_route"], "listed_building_consent_required")
        self.assertTrue(r_listed["listed_building_consent_required"])
        self.assertIn("Listed Building Consent", r_listed["planning_status_label"])
        self.assertIn("UK_LISTED_BUILDING_CONSENT", _trigger_codes(r_listed))
        self.assertTrue(r_listed["building_control"]["required"])
        self.assertIn("Part A", _part_codes(r_listed))
        self.assertTrue(r_listed["party_wall"]["triggered"])
        self.assertEqual(r_listed["party_wall"]["min_notice_months"], 2)
        self.assertIn("Section 2", _pw_sections(r_listed))
        self.assertGreaterEqual(r_listed["statutory_lead_time_weeks"]["min"], 10)
        self.assertTrue(any("Party Wall Surveyor" in p for p in r_listed["recommended_professionals"]))
        self.assertTrue(any("Conservation Architect" in p for p in r_listed["recommended_professionals"]))
        _assert_report_contract(self, r_listed)

    def test_england_flat_no_pd_and_loft_volume_limits(self):
        # Flat / maisonette has no householder Class A/B PD -> Full Planning Required
        r_flat = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "flat_or_maisonette",
                "works": ["rear_extension", "external_window_or_door"],
                "rear_projection_m": 2.5,
            }
        )
        self.assertEqual(r_flat["planning_route"], "full_planning_required")
        self.assertIn("UK_FLAT_NO_HOUSEHOLDER_PD", _trigger_codes(r_flat))
        # Must not emit misleading compliant householder PD triggers for a flat
        self.assertNotIn("UK_GPDO_CLASS_A_STANDARD_PD", _trigger_codes(r_flat))
        self.assertTrue(any("Licence to Alter" in c for c in r_flat["checklist"]))
        _assert_report_contract(self, r_flat)

        # Loft conversion 45 m3 terraced -> exceeds 40 m3 cap -> Full Planning Required
        r_loft_terr = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "terraced",
                "works": ["loft_conversion"],
                "loft_added_volume_m3": 45.0,
            }
        )
        self.assertEqual(r_loft_terr["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_B_VOLUME_EXCEEDED", _trigger_codes(r_loft_terr))
        self.assertTrue({"Part A", "Part B", "Part F", "Part L", "Part P"}.issubset(_part_codes(r_loft_terr)))
        _assert_report_contract(self, r_loft_terr)

        # Loft conversion 45 m3 semi-detached -> <= 50 m3 cap -> Permitted Development
        r_loft_semi = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "semi_detached",
                "works": ["loft_conversion"],
                "loft_added_volume_m3": 45.0,
            }
        )
        self.assertEqual(r_loft_semi["planning_route"], "permitted_development")
        self.assertIn("UK_GPDO_CLASS_B_PD", _trigger_codes(r_loft_semi))
        _assert_report_contract(self, r_loft_semi)

        # Loft conversion 35 m3 semi-detached in Conservation Area -> Full Planning Required
        r_loft_ca = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "semi_detached",
                "works": ["loft_conversion"],
                "loft_added_volume_m3": 35.0,
                "conservation_area": True,
            }
        )
        self.assertEqual(r_loft_ca["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_B_DESIGNATED", _trigger_codes(r_loft_ca))
        _assert_report_contract(self, r_loft_ca)

    def test_conservatory_upgrade_triggers_part_l_thermal_separation(self):
        r_cons = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "semi_detached",
                "works": ["conservatory_upgrade"],
                "rear_projection_m": 3.0,
            }
        )
        self.assertEqual(r_cons["planning_route"], "permitted_development")
        self.assertIn("Part L", _part_codes(r_cons))
        part_l = next(p for p in r_cons["building_control"]["parts_or_codes"] if p["code"] == "Part L")
        self.assertIn("thermal separation", part_l["reason"].lower())
        _assert_report_contract(self, r_cons)

    def test_side_extension_garden_outbuilding_and_deep_excavation_party_wall(self):
        # Side extension on Conservation Area -> Full Planning Required (Class A.2(b))
        r_side = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "detached",
                "works": ["side_extension"],
                "conservation_area": True,
                "excavation_within_6m_deep": True,
            }
        )
        self.assertEqual(r_side["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_A2_SIDE_DESIGNATED", _trigger_codes(r_side))
        self.assertTrue(r_side["party_wall"]["triggered"])
        self.assertIn("Section 6(2)", _pw_sections(r_side))
        self.assertEqual(r_side["party_wall"]["min_notice_months"], 1)
        _assert_report_contract(self, r_side)

        # Garden outbuilding within 2 m of boundary exceeding 2.5 m height -> Full Planning (Class E.1(e))
        r_out_tall = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "detached",
                "works": ["garden_outbuilding"],
                "within_2m_of_boundary": True,
                "max_height_m": 2.9,
                "eaves_height_m": 2.4,
            }
        )
        self.assertEqual(r_out_tall["planning_route"], "full_planning_required")
        self.assertIn("UK_GPDO_CLASS_E_HEIGHT", _trigger_codes(r_out_tall))
        _assert_report_contract(self, r_out_tall)

        # Garden outbuilding within Class E limits -> Permitted Development
        r_out_ok = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "detached",
                "works": ["garden_outbuilding"],
                "within_2m_of_boundary": True,
                "max_height_m": 2.5,
                "eaves_height_m": 2.3,
            }
        )
        self.assertEqual(r_out_ok["planning_route"], "permitted_development")
        self.assertIn("UK_GPDO_CLASS_E_PD", _trigger_codes(r_out_ok))
        self.assertIn("Part P", _part_codes(r_out_ok))
        _assert_report_contract(self, r_out_ok)

        # Garden outbuilding in curtilage of listed building -> Full Planning + LBC (Class E.1(g))
        r_out_listed = screen_consents(
            {
                "jurisdiction": "UK_ENGLAND",
                "property_type": "detached",
                "works": ["garden_outbuilding"],
                "listed_building": True,
                "max_height_m": 2.4,
                "eaves_height_m": 2.2,
            }
        )
        self.assertEqual(r_out_listed["planning_route"], "full_planning_required")
        self.assertTrue(r_out_listed["listed_building_consent_required"])
        self.assertIn("UK_GPDO_CLASS_E_LISTED", _trigger_codes(r_out_listed))
        _assert_report_contract(self, r_out_listed)


class DevolvedUkNationsTests(unittest.TestCase):
    def test_scotland_building_warrant_and_party_wall_act_inapplicability(self):
        r_scot = screen_consents(
            {
                "jurisdiction": "UK_SCOTLAND",
                "property_type": "terraced",
                "works": ["internal_structural_wall", "rear_extension"],
                "rear_projection_m": 3.5,
                "cuts_into_party_wall": True,
                "excavation_within_3m_of_neighbour": True,
            }
        )
        self.assertEqual(r_scot["jurisdiction"], "UK_SCOTLAND")
        self.assertIn("UK_SCOTLAND_FRAMEWORK", _trigger_codes(r_scot))

        # Scottish Building Warrant MUST be required before work starts
        self.assertTrue(r_scot["building_control"]["required"])
        self.assertTrue(r_scot["building_control"]["approval_before_start_required"])
        self.assertIn("Warrant", _part_codes(r_scot))
        self.assertIn("BEFORE", r_scot["building_control"]["regime"])
        self.assertTrue(any("Building Warrant" in c and "BEFORE" in c for c in r_scot["checklist"]))

        # Party Wall etc. Act 1996 does NOT apply in Scotland
        self.assertFalse(r_scot["party_wall"]["triggered"])
        self.assertFalse(r_scot["party_wall"]["applicable"])
        self.assertEqual(r_scot["party_wall"]["sections"], [])
        self.assertEqual(r_scot["party_wall"]["min_notice_months"], 0)
        joined_notes = " ".join(r_scot["party_wall"]["notes"]).lower()
        self.assertIn("does not apply in scotland", joined_notes)
        self.assertIn("common law", joined_notes)
        svg = _assert_report_contract(self, r_scot)
        self.assertIn("UK / SCOTLAND", svg)
        self.assertIn("WARRANT BEFORE START", svg)

    def test_wales_and_northern_ireland_frameworks(self):
        # Wales: Welsh GPDO differences AND Party Wall Act 1996 DOES apply
        r_wales = screen_consents(
            {
                "jurisdiction": "UK_WALES",
                "property_type": "semi_detached",
                "works": ["rear_extension"],
                "rear_projection_m": 4.0,
                "cuts_into_party_wall": True,
            }
        )
        self.assertEqual(r_wales["jurisdiction"], "UK_WALES")
        self.assertIn("UK_WALES_FRAMEWORK", _trigger_codes(r_wales))
        self.assertTrue(r_wales["party_wall"]["applicable"])
        self.assertTrue(r_wales["party_wall"]["triggered"])
        self.assertEqual(r_wales["party_wall"]["min_notice_months"], 2)
        _assert_report_contract(self, r_wales)

        # Northern Ireland: NI Planning Act + District Council BC + Party Wall Act does NOT apply
        r_ni = screen_consents(
            {
                "jurisdiction": "UK_NI",
                "property_type": "detached",
                "works": ["rear_extension", "mep_rewire_or_bathroom"],
                "rear_projection_m": 3.5,
                "excavation_within_6m_deep": True,
            }
        )
        self.assertEqual(r_ni["jurisdiction"], "UK_NI")
        self.assertIn("UK_NI_FRAMEWORK", _trigger_codes(r_ni))
        self.assertFalse(r_ni["party_wall"]["triggered"])
        self.assertFalse(r_ni["party_wall"]["applicable"])
        self.assertIn("Part D", _part_codes(r_ni))
        self.assertIn("District Council", r_ni["building_control"]["regime"])
        _assert_report_contract(self, r_ni)


class UsPermitsAndZoningTests(unittest.TestCase):
    def test_us_structural_wall_adu_hoa_and_historic_district(self):
        r_us = screen_consents(
            {
                "jurisdiction": "US",
                "property_type": "detached",
                "works": ["internal_structural_wall", "adu_or_conversion", "mep_rewire_or_bathroom"],
                "curtilage_coverage_pct": 45.0,
                "us_hoa": True,
                "us_historic_district": True,
                "project_name": "Oak & Elm ADU <Draft>",
            }
        )
        self.assertEqual(r_us["jurisdiction"], "US")
        self.assertEqual(r_us["planning_route"], "historic_and_permit_required")
        t_codes = _trigger_codes(r_us)
        self.assertTrue(
            {
                "US_IRC_BUILDING_PERMIT",
                "US_STRUCTURAL_PE_STAMP",
                "US_ZONING_SETBACK_LOT_COVERAGE",
                "US_ADU_ZONING_UTILITIES",
                "US_TRADE_AND_ENERGY_CODES",
                "US_HOA_ARC",
                "US_HISTORIC_PRESERVATION",
            }.issubset(t_codes)
        )
        self.assertTrue(r_us["building_control"]["required"])
        p_codes = _part_codes(r_us)
        self.assertTrue({"IRC", "PE Stamp", "NEC", "IPC", "IMC", "IECC"}.issubset(p_codes))
        self.assertFalse(r_us["party_wall"]["triggered"])
        self.assertFalse(r_us["party_wall"]["applicable"])
        self.assertTrue(any("Structural Engineer (PE)" in p for p in r_us["recommended_professionals"]))
        self.assertTrue(any("Historic Preservation" in p for p in r_us["recommended_professionals"]))
        self.assertTrue(any("HOA" in c for c in r_us["checklist"]))
        self.assertTrue(any("Certificate of Appropriateness" in c for c in r_us["checklist"]))
        svg = _assert_report_contract(self, r_us)
        self.assertIn("UNITED STATES", svg)
        # Verify XML special characters in project_name were safely escaped
        self.assertIn("Oak &amp; Elm ADU &lt;Draft&gt;", svg)


class DefaultsDeterminismAndHygieneTests(unittest.TestCase):
    def test_empty_partial_params_and_determinism(self):
        raw_input = {
            "property_type": "semi_detached",
            "works": ["mep_rewire_or_bathroom"],
        }
        snapshot = copy.deepcopy(raw_input)
        rep_a = screen_consents(raw_input)
        rep_b = screen_consents(raw_input)
        self.assertEqual(raw_input, snapshot, "screen_consents must not mutate caller params.")
        self.assertEqual(rep_a, rep_b, "screen_consents must be deterministic.")
        self.assertEqual(render_consents_svg(rep_a), render_consents_svg(rep_b))
        self.assertEqual(rep_a["planning_route"], "no_planning_required")
        self.assertTrue({"Part F", "Part P"}.issubset(_part_codes(rep_a)))
        _assert_report_contract(self, rep_a)

        # Empty dict and None both work cleanly
        r_empty = screen_consents({})
        r_none = screen_consents(None)
        self.assertEqual(r_empty, r_none)
        self.assertEqual(r_empty["jurisdiction"], "UK_ENGLAND")
        self.assertEqual(r_empty["planning_route"], "no_planning_required")
        self.assertFalse(r_empty["building_control"]["required"])
        _assert_report_contract(self, r_empty)

    def test_validation_errors(self):
        with self.assertRaises(ValueError):
            screen_consents({"jurisdiction": "MARS"})
        with self.assertRaises(ValueError):
            screen_consents({"property_type": "castle"})
        with self.assertRaises(ValueError):
            screen_consents({"works": ["helipad"]})
        with self.assertRaises(ValueError):
            screen_consents({"rear_projection_m": -1.0})
        with self.assertRaises(ValueError):
            screen_consents({"curtilage_coverage_pct": 120.0})
        with self.assertRaises(ValueError):
            screen_consents({"storeys": 0})
        with self.assertRaises(ValueError):
            render_consents_svg({})

    def test_zero_third_party_imports_in_consents_ast(self):
        stdlib_names = set(sys.stdlib_module_names)
        consents_path = ROOT / "room_by_room" / "consents.py"
        tree = ast.parse(consents_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, stdlib_names, f"Non-stdlib import {top!r} forbidden in {consents_path}")
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(top, stdlib_names, f"Non-stdlib import {top!r} forbidden in {consents_path}")

    def test_zero_em_dashes_in_owned_files(self):
        for path in OWNED_FILES:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, f"Forbidden em dash found in {path}")


if __name__ == "__main__":
    unittest.main()
