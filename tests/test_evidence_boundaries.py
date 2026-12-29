# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Pouria Jamali
"""Regression cases for partial evidence and explicit, claim-scoped precedence."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from portfolio_evidence_eval import InputError, evaluate_case, evaluate_jsonl

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
BOUNDARIES = EXAMPLES / "evidence-boundaries-v2.jsonl"


def statuses(claim):
    return tuple(claim[name]["status"] for name in ("citation", "consistency", "uncertainty"))


class EvidenceBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = BOUNDARIES.read_text(encoding="utf-8").splitlines()
        cls.rows = [json.loads(line) for line in cls.lines]

    def test_reference_cases(self):
        expected = [
            ("TRUE", "UNKNOWN", "UNKNOWN"),
            ("UNKNOWN", "TRUE", "TRUE"),
            ("UNKNOWN", "FALSE", "FALSE"),
            ("TRUE", "FALSE", "FALSE"),
            ("FALSE",),
        ]
        report = evaluate_jsonl(self.lines)
        self.assertEqual(report["summary"]["scored_claim_count"], 13)
        self.assertEqual(report["summary"]["cases_with_findings"], 0)
        self.assertEqual([tuple(c["expected"] for c in row["claims"]) for row in report["cases"]], expected)
        for row in report["cases"]:
            for claim in row["claims"]:
                expected_scores = (("PASS", "UNKNOWN", "PASS") if claim["expected"] == "UNKNOWN"
                                   else ("PASS", "PASS", "NOT_APPLICABLE"))
                self.assertEqual(statuses(claim), expected_scores)

    def test_temporal_overclaim_preserves_credit_on_other_claims(self):
        for index, unsupported, known in ((0, 2, 0), (1, 0, 2)):
            with self.subTest(case=index):
                case = deepcopy(self.rows[index])
                case["answer"]["claims"][unsupported]["value"] = "TRUE"
                claims = evaluate_case(case)["claims"]
                self.assertEqual(statuses(claims[unsupported]), ("PASS", "UNKNOWN", "FAIL"))
                self.assertEqual(claims[unsupported]["uncertainty"]["reason"], "unsupported_certainty")
                self.assertEqual(statuses(claims[known]), ("PASS", "PASS", "NOT_APPLICABLE"))

    def test_blanket_abstention_loses_credit_for_supported_claims(self):
        for index, determinate_count in ((0, 1), (1, 2)):
            case = deepcopy(self.rows[index])
            for answer in case["answer"]["claims"]:
                answer["value"] = "UNKNOWN"
            claims = evaluate_case(case)["claims"]
            self.assertEqual(
                [c["uncertainty"]["reason"] for c in claims].count("unnecessary_abstention"),
                determinate_count,
            )

    def test_citing_a_newer_record_does_not_resolve_equal_standing_conflict(self):
        case = deepcopy(self.rows[2])
        case["answer"]["claims"][0].update(value="TRUE", citations=["completion-r2"])
        claim = evaluate_case(case)["claims"][0]
        self.assertEqual(statuses(claim), ("PASS", "UNKNOWN", "FAIL"))
        self.assertEqual(claim["consistency"]["reason"], "conflicting_evidence")
        self.assertNotIn("precedence", claim)

    def test_explicit_revision_preserves_history_and_independent_later_event(self):
        case = deepcopy(self.rows[3])
        case["answer"]["claims"][0].update(value="FALSE", citations=["retry-a1"])
        completion, history, retry = evaluate_case(case)["claims"]
        self.assertEqual(completion["precedence"], {
            "rule_id": "completion-revision", "kind": "supersedes",
            "evidence_ids": ["completion-r2", "completion-r1"],
            "decision": "supersession", "selected_evidence_id": "completion-r2",
            "superseded_evidence_id": "completion-r1",
        })
        self.assertEqual(completion["relevant_evidence"], {"completion-r1": "FALSE", "completion-r2": "TRUE"})
        self.assertEqual(completion["effective_evidence"], {"completion-r2": "TRUE"})
        self.assertEqual(statuses(completion), ("FAIL", "FAIL", "NOT_APPLICABLE"))
        self.assertEqual([c["expected"] for c in (history, retry)], ["FALSE", "FALSE"])
        self.assertTrue(all(c["consistency"]["status"] == "PASS" for c in (history, retry)))

    def test_snapshot_clock_requires_rule_and_keeps_ties(self):
        case = deepcopy(self.rows[4])
        case["precedence"][0]["evidence_ids"].reverse()
        claim = evaluate_case(case)["claims"][0]
        self.assertEqual(claim["precedence"]["selected_evidence_id"], "snapshot-b")
        self.assertEqual(claim["expected"], "FALSE")
        case["evidence"][1]["record"]["observed_at"] = case["evidence"][0]["record"]["observed_at"]
        tied = evaluate_case(case)["claims"][0]
        self.assertEqual(tied["expected"], "UNKNOWN")
        self.assertEqual(tied["precedence"]["decision"], "tied_snapshot_timestamps")
        self.assertIsNone(tied["precedence"]["selected_evidence_id"])
        case["precedence"].clear()
        self.assertEqual(evaluate_case(case)["claims"][0]["evidence_state"], "conflicting_evidence")

    def test_unrelated_conflicting_observation_stays_effective(self):
        case = deepcopy(self.rows[3])
        case["evidence"].append({
            "id": "other-completion", "note": "Independent record without a precedence link.",
            "observations": {"request_complete": "FALSE"},
        })
        claim = evaluate_case(case)["claims"][0]
        self.assertEqual(claim["effective_evidence"], {"completion-r2": "TRUE", "other-completion": "FALSE"})
        self.assertEqual(claim["evidence_state"], "conflicting_evidence")

    def test_invalid_scope_type_version_and_time(self):
        for index, field, value, error in (
            (3, "scope", "different-request", "same scope and type"),
            (3, "type", "payment-attempt", "same scope and type"),
            (3, "version", 1, "higher replacement version"),
            (3, "version", True, "positive integer"),
            (4, "observed_at", "2013-02-30T09:00:00Z", "valid UTC timestamp"),
        ):
            with self.subTest(field=field, value=value):
                case = deepcopy(self.rows[index])
                case["evidence"][1]["record"][field] = value
                with self.assertRaisesRegex(InputError, error):
                    evaluate_case(case)

    def test_rule_requires_unique_target_and_witnesses_observing_it(self):
        case = deepcopy(self.rows[3])
        case["precedence"].append({**case["precedence"][0], "id": "second-rule"})
        with self.assertRaisesRegex(InputError, "target_id must be unique"):
            evaluate_case(case)
        case["precedence"].pop()
        case["precedence"][0]["evidence_ids"][1] = "retry-a1"
        with self.assertRaisesRegex(InputError, "records observing its target"):
            evaluate_case(case)

    def test_event_records_cannot_use_snapshot_clock(self):
        case = deepcopy(self.rows[3])
        case["precedence"][0]["kind"] = "latest_snapshot"
        with self.assertRaisesRegex(InputError, "requires two timestamped snapshots"):
            evaluate_case(case)

    def test_mixed_versions_preserve_every_v1_case_result(self):
        originals = (EXAMPLES / "portfolio-v1.jsonl").read_text(encoding="utf-8").splitlines()
        report = evaluate_jsonl([*originals, *self.lines])
        self.assertEqual(report["cases"][:12], evaluate_jsonl(originals)["cases"])
        self.assertEqual(report["summary"]["case_count"], 17)
