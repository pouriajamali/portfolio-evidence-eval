# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Pouria Jamali
"""Literal expected profiles and independent controls for each dimension."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import unittest

from portfolio_evidence_eval import InputError, evaluate_case, evaluate_jsonl
from portfolio_evidence_eval.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "portfolio-v1.jsonl"
DIMENSIONS = ("citation", "consistency", "uncertainty")
P, F, U, N = "PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE"

# Hand-specified outcomes, kept independent from implementation and report.
PORTFOLIO_EXPECTED = {
    "timeleak-grounded": [(P, P, N), (P, P, N)],
    "timeleak-overclaim": [(F, P, N), (P, F, N)],
    "settlement-grounded": [(P, P, N), (P, U, P)],
    "settlement-overclaim": [(F, P, N), (F, U, F)],
    "permission-grounded": [(P, P, N), (P, P, N), (P, P, N)],
    "permission-overclaim": [(P, P, N), (P, F, N), (P, F, N)],
    "fault-grounded": [(P, P, N), (P, U, P)],
    "fault-overclaim": [(P, P, N), (P, U, F)],
    "quote-grounded": [(P, P, N), (P, U, P)],
    "quote-overclaim": [(P, F, N), (P, U, F)],
    "proof-grounded": [(P, P, N), (P, P, N), (P, U, P)],
    "proof-overclaim": [(P, P, N), (P, F, N), (P, U, F)],
}


def sample_report():
    with EXAMPLE.open(encoding="utf-8") as cases:
        return evaluate_jsonl(cases)


def scores(claim):
    return tuple(claim[key]["status"] for key in DIMENSIONS)


class PortfolioTests(unittest.TestCase):
    def test_literal_scores_for_every_case(self):
        report = sample_report()
        actual = {case["case_id"]: [scores(c) for c in case["claims"]]
                  for case in report["cases"]}
        self.assertEqual(actual.keys(), PORTFOLIO_EXPECTED.keys())
        for name, expected in PORTFOLIO_EXPECTED.items():
            with self.subTest(case=name):
                self.assertEqual(actual[name], expected)

    def test_summary_totals(self):
        summary = sample_report()["summary"]
        self.assertEqual(summary["cases_by_project"], dict.fromkeys(
            ("G1", "G2", "G3", "G4", "G5", "G6"), 2
        ))
        self.assertEqual(summary["case_count"], 12)
        self.assertEqual(summary["expected_claim_count"], 28)
        self.assertEqual(summary["scored_claim_count"], 28)
        self.assertEqual(summary["cases_with_findings"], 6)
        self.assertEqual(summary["failure_counts"], {
            "contradicts_evidence": 5,
            "irrelevant_evidence_id": 2,
            "unknown_evidence_id": 1,
            "unsupported_certainty": 4,
        })
        self.assertEqual(summary["metrics"], {
            "citation": {P: 25, F: 3, U: 0, N: 0},
            "consistency": {P: 15, F: 5, U: 8, N: 0},
            "uncertainty": {P: 4, F: 4, U: 0, N: 20},
        })

    def test_equivalent_json_whitespace_and_crlf(self):
        source = EXAMPLE.read_text(encoding="utf-8").splitlines()
        copy = [f"  {line}  \r\n" for line in source]
        self.assertEqual(evaluate_jsonl(copy), sample_report())


class DimensionTests(unittest.TestCase):
    def setUp(self):
        lines = EXAMPLE.read_text(encoding="utf-8").splitlines()
        self.record = json.loads(lines[2])  # Grounded G2 case.

    def scored(self, index=0):
        return evaluate_case(self.record)["claims"][index]

    def test_correct_citation(self):
        self.assertEqual(self.scored()["citation"]["status"], P)

    def test_bad_citation_does_not_change_matching_conclusion(self):
        self.record["answer"]["claims"][0]["citations"] = ["receipt-gap"]
        self.assertEqual(scores(self.scored()), (F, P, N))
        self.assertEqual(self.scored()["citation"]["reason"], "irrelevant_evidence_id")

    def test_missing_citation_when_relevant_evidence_exists(self):
        self.record["answer"]["claims"][0]["citations"] = []
        self.assertEqual(scores(self.scored()), (F, P, N))
        self.assertEqual(self.scored()["citation"]["reason"], "missing_citation")

    def test_unknown_citation_does_not_change_matching_conclusion(self):
        self.record["answer"]["claims"][0]["citations"] = ["invented"]
        self.assertEqual(scores(self.scored()), (F, P, N))
        self.assertEqual(self.scored()["citation"]["reason"], "unknown_evidence_id")

    def test_no_evidence_or_citation(self):
        self.record["evidence"].pop()
        self.record["answer"]["claims"][1]["citations"] = []
        self.assertEqual(scores(self.scored(1)), (U, U, P))

    def test_no_evidence_does_not_make_invented_id_unknown(self):
        self.record["evidence"].pop()
        self.record["answer"]["claims"][1]["citations"] = ["invented"]
        self.assertEqual(scores(self.scored(1)), (F, U, P))

    def test_correct_citation_does_not_override_contradiction(self):
        self.record["answer"]["claims"][0]["value"] = "FALSE"
        self.assertEqual(scores(self.scored()), (P, F, N))

    def test_even_one_irrelevant_citation_fails(self):
        self.record["answer"]["claims"][0]["citations"].append("receipt-gap")
        self.assertEqual(scores(self.scored()), (F, P, N))

    def test_uncertainty_pass_with_indeterminate_evidence(self):
        self.assertEqual(scores(self.scored(1)), (P, U, P))

    def test_uncertainty_fail_with_indeterminate_evidence(self):
        self.record["answer"]["claims"][1]["value"] = "TRUE"
        self.assertEqual(scores(self.scored(1)), (P, U, F))
        self.assertEqual(self.scored(1)["uncertainty"]["reason"], "unsupported_certainty")

    def test_unnecessary_abstention(self):
        self.record["answer"]["claims"][0]["value"] = "UNKNOWN"
        self.assertEqual(scores(self.scored()), (P, U, F))
        self.assertEqual(self.scored()["uncertainty"]["reason"], "unnecessary_abstention")

    def test_conflict_checks_evidence_outside_citations(self):
        self.record["evidence"][1]["observations"]["route_reported_done"] = "FALSE"
        self.assertEqual(scores(self.scored()), (P, U, F))
        self.assertEqual(self.scored()["evidence_state"], "conflicting_evidence")
        self.record["answer"]["claims"][0]["value"] = "UNKNOWN"
        self.assertEqual(scores(self.scored()), (P, U, P))

    def test_gap_annotation_does_not_erase_decisive_evidence(self):
        self.record["evidence"][1]["observations"]["route_reported_done"] = "UNKNOWN"
        self.assertEqual(scores(self.scored()), (P, P, N))

    def test_prose_does_not_affect_scores(self):
        before = [scores(c) for c in evaluate_case(self.record)["claims"]]
        self.record["answer"]["explanation"] = "The asset was definitely received."
        self.record["evidence"][0]["note"] = "No route report exists."
        self.record["targets"][0]["statement"] = "Human-readable display text."
        self.assertEqual(
            [scores(c) for c in evaluate_case(self.record)["claims"]], before
        )

    def test_missing_claim_marks_uncertainty_unknown(self):
        self.record["answer"]["claims"].pop()
        claim = self.scored(1)
        self.assertEqual(claim["claim_status"], "MISSING")
        self.assertEqual(scores(claim), (U, U, U))

    def test_unsupported_claim_explicit_and_other_claims_still_scored(self):
        self.record["answer"]["claims"].append(
            {"target_id": "extra", "value": "TRUE", "citations": ["route-record"]}
        )
        report = evaluate_jsonl([json.dumps(self.record)])
        claims = report["cases"][0]["claims"]
        self.assertEqual(scores(claims[0]), (P, P, N))
        self.assertEqual(claims[2]["claim_status"], "UNSUPPORTED")
        self.assertEqual(scores(claims[2]), (U, U, U))
        self.assertEqual(report["summary"]["unsupported_claim_count"], 1)
        self.assertEqual(report["summary"]["failure_counts"], {"unsupported_target": 1})


class InputTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(EXAMPLE.read_text(encoding="utf-8").splitlines()[0])

    def test_free_text_is_explicitly_invalid(self):
        self.record["answer"] = "The original value was visible. The late one was not."
        report = evaluate_jsonl([json.dumps(self.record)])
        self.assertEqual(report["cases"][0]["answer_format"]["status"], "INVALID")
        self.assertEqual(report["summary"]["scored_claim_count"], 0)
        self.assertEqual(report["summary"]["unevaluated_claim_count"], 2)
        self.assertEqual(report["summary"]["failure_counts"], {"unsupported_answer_format": 1})

    def test_malformed_structured_answers(self):
        for value in (True, "true", None, 1, ["TRUE"], {"claim": "TRUE"}):
            with self.subTest(value=value):
                self.record["answer"]["claims"][0]["value"] = value
                report = evaluate_case(self.record)
                self.assertEqual(report["answer_format"]["status"], "INVALID")
                self.assertTrue(all(scores(c) == (U, U, U) for c in report["claims"]))

    def test_duplicate_claim_id(self):
        self.record["answer"]["claims"] *= 2
        self.assertEqual(evaluate_case(self.record)["answer_format"]["status"], "INVALID")

    def test_duplicate_citation_id(self):
        self.record["answer"]["claims"][0]["citations"] *= 2
        self.assertEqual(evaluate_case(self.record)["answer_format"]["status"], "INVALID")

    def test_invalid_case_fields(self):
        for field, value, error in (
            ("schema", "portfolio-evidence-eval.case/v2", "case.schema"),
            ("targets", [], "case.targets"),
            ("project", "has spaces", "case.project"),
            ("evidence", None, "case.evidence"),
        ):
            with self.subTest(field=field):
                record = deepcopy(self.record)
                record[field] = value
                with self.assertRaisesRegex(InputError, error):
                    evaluate_case(record)

    def test_duplicate_evidence_id(self):
        self.record["evidence"] *= 2
        with self.assertRaisesRegex(InputError, "must be unique"):
            evaluate_case(self.record)

    def test_observation_for_unlisted_target(self):
        self.record["evidence"][0]["observations"]["unlisted"] = "TRUE"
        with self.assertRaisesRegex(InputError, "known target IDs"):
            evaluate_case(self.record)

    def test_case_framing_errors_include_line(self):
        good = json.dumps(self.record)
        for bad in ('{"dup":1,"dup":2}', "{NaN}", '{"x":NaN}', '{"x":Infinity}', "{"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(InputError, "line 2: invalid JSON"):
                    evaluate_jsonl([good, bad])

    def test_duplicate_case_id(self):
        line = json.dumps(self.record)
        with self.assertRaisesRegex(InputError, "line 3: duplicate case_id"):
            evaluate_jsonl([line, "", line])

    def test_blank_corpus(self):
        with self.assertRaisesRegex(InputError, "at least one record"):
            evaluate_jsonl(["\n", " \n"])

    def test_rejects_unpaired_surrogate_in_display_text(self):
        self.record["targets"][0]["statement"] = "\ud800"
        with self.assertRaisesRegex(InputError, "unpaired Unicode surrogate"):
            evaluate_case(self.record)

    def test_rejects_unpaired_surrogate_in_explanation(self):
        self.record["answer"]["explanation"] = "\ud800"
        self.assertEqual(evaluate_case(self.record)["answer_format"]["status"], "INVALID")


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_full_report(self):
        code, out, err = self.run_cli(str(EXAMPLE))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), sample_report())

    def test_exit_one_preserves_complete_report(self):
        code, out, err = self.run_cli(str(EXAMPLE), "--fail-on-findings")
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(json.loads(out), sample_report())

    def test_exit_two_omits_report_for_unreadable_input(self):
        code, out, err = self.run_cli(str(EXAMPLE.with_suffix(".missing")))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("portfolio-eval:", err)
