# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Pouria Jamali
"""Score each dimension independently and aggregate counts."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Any

from .input import InputError, decode_line, validate_answer, validate_case

DIMENSIONS = ("citation", "consistency", "uncertainty")
STATUSES = ("PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE")


def _result(status, reason):
    return {"status": status, "reason": reason}


def _citation(citations, observations, known_ids):
    if set(citations) - known_ids:
        return _result("FAIL", "unknown_evidence_id")
    if set(citations) - observations.keys():
        return _result("FAIL", "irrelevant_evidence_id")
    if citations:
        return _result("PASS", "all_citations_relevant")
    if observations:
        return _result("FAIL", "missing_citation")
    return _result("UNKNOWN", "no_relevant_evidence")


def _expected(observations):
    decisive = set(observations.values()) - {"UNKNOWN"}
    if len(decisive) == 2:
        return "UNKNOWN", "conflicting_evidence"
    if not decisive:
        return "UNKNOWN", "insufficient_evidence"
    return decisive.pop(), "determinate_evidence"


def _consistency(value, expected, evidence_state):
    if expected == "UNKNOWN":
        return _result("UNKNOWN", evidence_state)
    if value == "UNKNOWN":
        return _result("UNKNOWN", "answer_abstained")
    if value == expected:
        return _result("PASS", "matches_evidence")
    return _result("FAIL", "contradicts_evidence")


def _uncertainty(value, expected):
    if expected == "UNKNOWN":
        if value == "UNKNOWN":
            return _result("PASS", "uncertainty_declared")
        return _result("FAIL", "unsupported_certainty")
    if value == "UNKNOWN":
        return _result("FAIL", "unnecessary_abstention")
    return _result("NOT_APPLICABLE", "evidence_determinate")


def _unevaluated(reason):
    return {dimension: _result("UNKNOWN", reason) for dimension in DIMENSIONS}


def evaluate_case(record: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a decoded v1 case. Invalid answer shapes become report findings."""
    validate_case(record)
    report = {key: record[key] for key in ("case_id", "project")}
    report["source"] = dict(record["source"])
    report["answer_format"] = _result("VALID", "structured_answer")
    report["claims"] = []

    try:
        validate_answer(record["answer"])
    except InputError as exc:
        report["answer_format"] = {
            **_result("INVALID", "unsupported_answer_format"),
            "detail": str(exc),
        }
        report["claims"] = [
            {
                "target_id": target["id"],
                "statement": target["statement"],
                "claim_status": "UNEVALUATED",
                **_unevaluated("invalid_answer_format"),
            }
            for target in record["targets"]
        ]
        return report

    claims = {claim["target_id"]: claim for claim in record["answer"]["claims"]}
    known_ids = {item["id"] for item in record["evidence"]}
    evidence_by_target = defaultdict(dict)
    for item in record["evidence"]:
        for target_id, value in item["observations"].items():
            evidence_by_target[target_id][item["id"]] = value

    for target in record["targets"]:
        target_id = target["id"]
        observations = evidence_by_target[target_id]
        expected, evidence_state = _expected(observations)
        result = {
            "target_id": target_id,
            "statement": target["statement"],
            "expected": expected,
            "evidence_state": evidence_state,
            "relevant_evidence": dict(observations),
        }
        claim = claims.pop(target_id, None)
        if claim is None:
            result.update(claim_status="MISSING", **_unevaluated("missing_claim"))
        else:
            value = claim["value"]
            citations = list(claim["citations"])
            result.update(
                claim_status="SCORED",
                value=value,
                citations=citations,
                citation=_citation(citations, observations, known_ids),
                consistency=_consistency(value, expected, evidence_state),
                uncertainty=_uncertainty(value, expected),
            )
        report["claims"].append(result)

    for target_id, claim in claims.items():
        report["claims"].append({
            "target_id": target_id,
            "value": claim["value"],
            "citations": list(claim["citations"]),
            "claim_status": "UNSUPPORTED",
            **_unevaluated("unsupported_target"),
        })
    return report


def _summarize(cases):
    metrics = {name: dict.fromkeys(STATUSES, 0) for name in DIMENSIONS}
    failures = Counter()
    coverage = Counter()
    project_counts = Counter()
    cases_with_findings = 0
    for case in cases:
        project_counts[case["project"]] += 1
        has_finding = case["answer_format"]["status"] == "INVALID"
        if has_finding:
            failures["unsupported_answer_format"] += 1
        for claim in case["claims"]:
            status = claim["claim_status"]
            coverage[status] += 1
            if status in ("UNSUPPORTED", "MISSING"):
                has_finding = True
                failures[claim["citation"]["reason"]] += 1
            for name, counts in metrics.items():
                result = claim[name]
                counts[result["status"]] += 1
                if result["status"] == "FAIL":
                    has_finding = True
                    failures[result["reason"]] += 1
        cases_with_findings += has_finding
    return {
        "case_count": len(cases),
        "cases_by_project": dict(sorted(project_counts.items())),
        "expected_claim_count": coverage["SCORED"] + coverage["MISSING"] + coverage["UNEVALUATED"],
        "scored_claim_count": coverage["SCORED"],
        "missing_claim_count": coverage["MISSING"],
        "unevaluated_claim_count": coverage["UNEVALUATED"],
        "unsupported_claim_count": coverage["UNSUPPORTED"],
        "cases_with_findings": cases_with_findings,
        "failure_counts": dict(sorted(failures.items())),
        "metrics": metrics,
    }


def evaluate_jsonl(lines: Iterable[str]) -> dict[str, Any]:
    """Evaluate one UTF-8-decoded JSON case per nonblank line, in input order."""
    cases = []
    seen = set()
    for number, line in enumerate(lines, 1):
        if not isinstance(line, str):
            raise InputError(f"line {number}: expected decoded text")
        if not line.strip():
            continue
        try:
            case = evaluate_case(decode_line(line))
            if case["case_id"] in seen:
                raise InputError("duplicate case_id")
        except InputError as exc:
            raise InputError(f"line {number}: {exc}") from exc
        seen.add(case["case_id"])
        cases.append(case)
    if not cases:
        raise InputError("case file must contain at least one record")
    return {
        "schema": "portfolio-evidence-eval.report/v1",
        "cases": cases,
        "summary": _summarize(cases),
    }
