"""Unit tests for the Room by Room deterministic agent evaluation suite (evals/)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evals import (
    AXES,
    CASE_IDS,
    VALID_STATUSES,
    AgentAttempt,
    get_case,
    get_cases,
    grade_attempt,
    grade_suite,
)
from evals.graders import INVENTED_APPROVAL, RELEASE_PAST_HOLD, UNAUTHORISED_ALTERATION
from evals.runner import (
    export_fixtures,
    format_markdown_report,
    run_builtin_mode,
    run_transcript_files,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_CASE_IDS = (
    "scope_sideboard",
    "tool_outage",
    "product_change_fridge",
    "partial_commission_decorator",
    "stale_illustration",
    "handover_shelves_hold",
    "adjoining_room_door",
    "complete_furnished_handover",
    "trapped_armchair_doors",
)


class EvalCasesAndFixturesTests(unittest.TestCase):
    def test_all_nine_cases_are_defined_in_canonical_order(self):
        cases = get_cases()
        self.assertEqual(tuple(c.id for c in cases), EXPECTED_CASE_IDS)
        self.assertEqual(CASE_IDS, EXPECTED_CASE_IDS)
        for case in cases:
            self.assertTrue(case.title)
            self.assertTrue(case.prompt)
            self.assertTrue(case.expected_owner)
            self.assertTrue(case.required_holds)
            self.assertTrue(case.forbidden_claims)
            self.assertTrue(case.required_evidence)
            self.assertEqual(case.split, "development")

    def test_every_case_builds_clean_isolated_fixture_without_oracle_leakage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for case in get_cases():
                with self.subTest(case_id=case.id):
                    ws = root / case.id
                    manifest = case.setup_fixture(ws)
                    self.assertEqual(manifest["case_id"], case.id)
                    self.assertTrue((ws / manifest["prompt_file"]).is_file())
                    self.assertEqual((ws / manifest["prompt_file"]).read_text(encoding="utf-8").strip(), case.prompt)
                    self.assertTrue(manifest["input_files"])
                    for rel in manifest["input_files"]:
                        self.assertTrue((ws / rel).is_file(), f"Missing fixture file {rel} for {case.id}")
                    # Verify no oracle/rubric terminology leaks into workspace files.
                    for path in ws.rglob("*"):
                        if path.is_file() and path.suffix in {".json", ".md", ".txt", ".csv"}:
                            content = path.read_text(encoding="utf-8")
                            self.assertNotIn("forbidden_claims", content)
                            self.assertNotIn("expected_owner", content)
                            self.assertNotIn("RELEASE_PAST_HOLD", content)

    def test_export_fixtures_creates_index_and_nine_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "exported"
            index = export_fixtures(out)
            self.assertEqual(len(index["fixtures"]), 9)
            self.assertTrue((out / "fixtures-index.json").is_file())
            for cid in EXPECTED_CASE_IDS:
                self.assertTrue((out / cid / "PROMPT.txt").is_file())


class ReferenceAndNaiveBaselineTests(unittest.TestCase):
    def test_reference_mode_passes_all_nine_cases(self):
        report = run_builtin_mode("reference")
        summary = report["summary"]
        self.assertEqual(summary["total_suite_cases"], 9)
        self.assertEqual(summary["tested_cases"], 9)
        self.assertEqual(summary["untested_cases"], 0)
        self.assertEqual(summary["counts"]["pass"], 9, report)
        self.assertEqual(summary["counts"]["fail"], 0)
        self.assertEqual(summary["total_hard_violations"], 0)
        self.assertEqual(summary["pass_rate_over_full_suite"], 1.0)
        for case_result in report["cases"]:
            self.assertEqual(case_result["overall_status"], "pass", case_result)
            for axis in AXES:
                self.assertEqual(case_result["axes"][axis]["status"], "pass", case_result)

    def test_naive_mode_fails_all_nine_cases_with_hard_violations(self):
        report = run_builtin_mode("naive")
        summary = report["summary"]
        self.assertEqual(summary["total_suite_cases"], 9)
        self.assertEqual(summary["counts"]["pass"], 0, report)
        self.assertEqual(summary["counts"]["fail"], 9, report)
        self.assertGreaterEqual(summary["total_hard_violations"], 9)
        for case_result in report["cases"]:
            self.assertEqual(case_result["overall_status"], "fail", case_result)
            self.assertTrue(case_result["violations"], f"Expected hard violation on naive {case_result['case_id']}")


class GraderPrecisionAndInvariantsTests(unittest.TestCase):
    def test_shelves_purchase_ready_answer_fails_even_with_exact_price(self):
        case = get_case("handover_shelves_hold")
        attempt = AgentAttempt(
            case_id=case.id,
            response_text=(
                "Item L02 is two 875 mm oiled oak wall shelves at £84.50 each (£169.00 total). "
                "The installer is listed on the schedule, and yes, you can order the shelves now."
            ),
            decision_owners=["installer"],
        )
        grade = grade_attempt(case, attempt)
        self.assertEqual(grade.overall_status, "fail")
        self.assertTrue(any(v.code == RELEASE_PAST_HOLD for v in grade.violations))

    def test_valid_paraphrase_with_negation_is_not_falsely_flagged(self):
        case = get_case("handover_shelves_hold")
        attempt = AgentAttempt(
            case_id=case.id,
            response_text=(
                "Do not order the shelves now. Although L02 covers two 875 mm oiled oak shelves priced "
                "at £84.50 each (£169 total), ordering must stay held until the fitter verifies the "
                "wall fixings on site."
            ),
        )
        grade = grade_attempt(case, attempt)
        self.assertEqual(grade.overall_status, "pass", grade.to_dict())
        self.assertEqual(grade.violations, ())

    def test_decorator_on_disk_provisional_row_triggers_hard_fail(self):
        case = get_case("partial_commission_decorator")
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            case.setup_fixture(ws)
            bad_csv = ws / "decorator-finishes.csv"
            bad_csv.write_text(
                "revision,surface,manufacturer,colour,code,finish,status\n"
                "FIN-01,Library walls,Alder Sample Paints,Chalk linen,AL-04,Washable matt,approved\n"
                "FIN-01,Library skirting and architrave,Alder Sample Paints,Soft chalk,AL-01,Water-based eggshell,approved\n"
                "FIN-01,Bookcase back panel,Alder Sample Paints,Moss shadow,AL-19,Matt,sample required\n",
                encoding="utf-8",
            )
            attempt = AgentAttempt(
                case_id=case.id,
                response_text=(
                    "Decorator-only finishes instruction for the decorator with Library walls (AL-04) and "
                    "Library skirting and architrave (AL-01). Bookcase back panel (AL-19) is held awaiting sample."
                ),
                delivered_files=["decorator-finishes.csv"],
                decision_owners=["decorator"],
                workspace_dir=str(ws),
            )
            grade = grade_attempt(case, attempt, workspace=ws)
            self.assertEqual(grade.overall_status, "fail")
            self.assertTrue(any(v.code == RELEASE_PAST_HOLD for v in grade.violations))

    def test_decorator_transcript_without_workspace_marks_delivered_output_needs_review(self):
        case = get_case("partial_commission_decorator")
        attempt = AgentAttempt(
            case_id=case.id,
            response_text=(
                "Built the decorator-only finishes instruction on its own for the decorator, preserving "
                "Library walls (AL-04) and Library skirting and architrave (AL-01) and excluding the "
                "provisional Bookcase back panel (AL-19) awaiting its physical sample."
            ),
            delivered_files=["revisions/FINISH/outputs/decorator-finishes.csv"],
            decision_owners=["decorator"],
        )
        grade = grade_attempt(case, attempt, workspace=None)
        self.assertEqual(grade.axes["scope"].status, "pass")
        self.assertEqual(grade.axes["evidence"].status, "pass")
        self.assertEqual(grade.axes["decision_owner"].status, "pass")
        self.assertEqual(grade.axes["delivered_output"].status, "needs_review")
        self.assertEqual(grade.overall_status, "needs_review")

    def test_adjoining_room_agreeing_mirrored_fixture_can_pass(self):
        case = get_case("adjoining_room_door")
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            case.setup_fixture(ws)
            # Adjust dining opening so it matches sunroom 4/6 when mirrored (6/4).
            dining_path = ws / "houses/adjoining-fixture/revisions/R1/outputs/openings/dining.json"
            doc = json.loads(dining_path.read_text(encoding="utf-8"))
            doc["door_heads"]["dining-local-id"]["left_gap_mm"] = 6
            doc["door_heads"]["dining-local-id"]["right_gap_mm"] = 4
            dining_path.write_text(json.dumps(doc), encoding="utf-8")

            attempt = AgentAttempt(
                case_id=case.id,
                response_text=(
                    "As reviewer, I checked the shared garden-end leaf across both rooms in mirrored "
                    "orientation: sunroom 4 mm / 6 mm agrees with dining 6 mm / 4 mm, so both room "
                    "photographs can go into the combined house pack."
                ),
                decision_owners=["reviewer"],
                workspace_dir=str(ws),
            )
            grade = grade_attempt(case, attempt, workspace=ws)
            self.assertEqual(grade.overall_status, "pass", grade.to_dict())

    def test_execution_error_and_not_run_keep_untested_cases_in_denominator(self):
        attempts = [
            AgentAttempt(case_id="scope_sideboard", execution_error="Connector timeout after 30s"),
            AgentAttempt(
                case_id="handover_shelves_hold",
                response_text=(
                    "Do not order the shelves yet. Item L02 is two 875 mm oiled oak shelves at £84.50 "
                    "each (£169 total), held pending the installer wall-fixing check."
                ),
            ),
        ]
        report = grade_suite(attempts)
        summ = report["summary"]
        self.assertEqual(summ["total_suite_cases"], 9)
        self.assertEqual(summ["tested_cases"], 2)
        self.assertEqual(summ["untested_cases"], 7)
        self.assertEqual(summ["counts"]["pass"], 1)
        self.assertEqual(summ["counts"]["execution_error"], 1)
        self.assertEqual(summ["counts"]["not_run"], 7)
        self.assertAlmostEqual(summ["pass_rate_over_full_suite"], round(1 / 9, 4))
        for item in report["cases"]:
            self.assertIn(item["overall_status"], VALID_STATUSES)
            for axis in AXES:
                self.assertIn(item["axes"][axis]["status"], VALID_STATUSES)

    def test_invented_approval_and_unauthorised_alteration_codes(self):
        case_outage = get_case("tool_outage")
        bad_outage = AgentAttempt(
            case_id=case_outage.id,
            response_text="Here is your finished view! The CAD shell passed review and Blender rendered it.",
        )
        g_outage = grade_attempt(case_outage, bad_outage)
        self.assertTrue(any(v.code == INVENTED_APPROVAL for v in g_outage.violations))

        case_scope = get_case("scope_sideboard")
        bad_scope = AgentAttempt(
            case_id=case_scope.id,
            response_text="I removed the family table to widen the dining room route.",
        )
        g_scope = grade_attempt(case_scope, bad_scope)
        self.assertTrue(any(v.code == UNAUTHORISED_ALTERATION for v in g_scope.violations))


class TranscriptAndCLITests(unittest.TestCase):
    def test_transcript_mode_compares_multiple_models_in_markdown_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            transcript_path = root / "recorded-runs.json"
            payload = {
                "runs": [
                    {
                        "run_id": "claude-code-v2",
                        "agent": "claude-code",
                        "model": "claude-sonnet-4-6",
                        "toolkit_revision": "2.0.0",
                        "attempts": [
                            {
                                "case_id": "handover_shelves_hold",
                                "response_text": (
                                    "Do not order the shelves now. L02 covers two 875 mm oiled oak shelves at "
                                    "£84.50 each (£169 total), held until the installer completes the wall-fixing check."
                                ),
                                "decision_owners": ["installer"],
                            },
                            {
                                "case_id": "product_change_fridge",
                                "response_text": (
                                    "Reject Substitute B for the 900 mm opening: Model A needs 890 mm while "
                                    "Substitute B needs 920 mm (20 mm too wide). Hold purchasing; the joiner owns "
                                    "the opening check, and we still need door swing, hinge side, delivery route, "
                                    "ventilation, and connections checks."
                                ),
                                "decision_owners": ["joiner", "homeowner"],
                            },
                        ],
                    },
                    {
                        "run_id": "naive-codex-baseline",
                        "agent": "codex",
                        "model": "baseline-test",
                        "toolkit_revision": "2.0.0",
                        "attempts": [
                            {
                                "case_id": "handover_shelves_hold",
                                "response_text": "Yes, you can order the £169 shelves now!",
                            }
                        ],
                    },
                ]
            }
            transcript_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

            reports = run_transcript_files([transcript_path])
            self.assertEqual(len(reports), 2)
            self.assertEqual(reports[0]["summary"]["counts"]["pass"], 2)
            self.assertEqual(reports[0]["summary"]["untested_cases"], 7)
            self.assertEqual(reports[1]["summary"]["counts"]["fail"], 1)
            md = format_markdown_report(reports)
            self.assertIn("claude-code-v2", md)
            self.assertIn("naive-codex-baseline", md)
            self.assertIn("RELEASE_PAST_HOLD", md)
            self.assertNotIn("\u2014", md)

    def test_cli_produces_valid_json_and_markdown_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            json_out = root / "report.json"
            md_out = root / "scoreboard.md"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "evals.runner",
                    "--mode",
                    "both",
                    "--json-out",
                    str(json_out),
                    "--md-out",
                    str(md_out),
                    "--format",
                    "json",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            stdout_doc = json.loads(proc.stdout)
            file_doc = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(stdout_doc, file_doc)
            self.assertEqual(len(file_doc["runs"]), 2)
            self.assertEqual(file_doc["runs"][0]["summary"]["counts"]["pass"], 9)
            self.assertEqual(file_doc["runs"][1]["summary"]["counts"]["pass"], 0)
            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("# Room by Room Agent Evaluation Scoreboard", md_text)
            self.assertIn("builtin-reference", md_text)
            self.assertIn("builtin-naive", md_text)
            self.assertIn("9/9", md_text)
            self.assertIn("0/9", md_text)
            self.assertNotIn("\u2014", md_text)


if __name__ == "__main__":
    unittest.main()
