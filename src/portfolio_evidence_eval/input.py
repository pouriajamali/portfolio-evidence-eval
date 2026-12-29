# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Pouria Jamali
"""Strict validation at the case and answer boundary."""

from datetime import datetime
import json
import re

CASE_SCHEMA = "portfolio-evidence-eval.case/v1"
PRECEDENCE_CASE_SCHEMA = "portfolio-evidence-eval.case/v2"
VALUES = ("TRUE", "FALSE", "UNKNOWN")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
_COMMIT = re.compile(r"[a-f0-9]{40}")
_UTC_SECOND = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


class InputError(ValueError):
    """The trusted input record or JSONL framing is invalid."""


def _fields(value, required, path, optional=()):
    if not isinstance(value, dict):
        raise InputError(f"{path} must be an object")
    for key in sorted(set(required) - value.keys()):
        raise InputError(f"{path}.{key} is required")
    if value.keys() - set(required) - set(optional):
        raise InputError(f"{path} contains unsupported fields")


def _text(value, path):
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{path} must be a nonblank string")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise InputError(f"{path} contains an unpaired Unicode surrogate") from exc


def _identifier(value, path):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise InputError(f"{path} must be an ASCII identifier (1-96 characters)")


def _items(value, path, *, nonempty=False):
    if not isinstance(value, list) or (nonempty and not value):
        qualifier = "a nonempty" if nonempty else "an"
        raise InputError(f"{path} must be {qualifier} array")
    return enumerate(value)


def _once(value, seen, path):
    if value in seen:
        raise InputError(f"{path} must be unique")
    seen.add(value)


def validate_case(record):
    has_precedence = isinstance(record, dict) and record.get("schema") == PRECEDENCE_CASE_SCHEMA
    required = ("schema", "case_id", "project", "source", "targets", "evidence", "answer")
    if has_precedence:
        required += ("precedence",)
    _fields(record, required, "case")
    if record["schema"] not in (CASE_SCHEMA, PRECEDENCE_CASE_SCHEMA):
        raise InputError(f"case.schema must be {CASE_SCHEMA} or {PRECEDENCE_CASE_SCHEMA}")
    for key in ("case_id", "project"):
        _identifier(record[key], f"case.{key}")

    source = record["source"]
    source_keys = ("author", "commit", "url", "license", "origin")
    _fields(source, source_keys, "case.source")
    for key in source_keys:
        _text(source[key], f"case.source.{key}")
    if not _COMMIT.fullmatch(source["commit"]):
        raise InputError("case.source.commit must be a 40-digit lowercase Git SHA")
    if not source["url"].startswith("https://"):
        raise InputError("case.source.url must start with https://")
    if source["origin"] not in ("synthetic", "public-adaptation"):
        raise InputError("case.source.origin must be synthetic or public-adaptation")

    target_ids = set()
    for i, target in _items(record["targets"], "case.targets", nonempty=True):
        path = f"case.targets[{i}]"
        _fields(target, ("id", "statement"), path)
        _identifier(target["id"], f"{path}.id")
        _once(target["id"], target_ids, f"{path}.id")
        _text(target["statement"], f"{path}.statement")

    evidence_ids = set()
    evidence = {}
    for i, item in _items(record["evidence"], "case.evidence"):
        path = f"case.evidence[{i}]"
        _fields(item, ("id", "note", "observations"), path, ("record",) if has_precedence else ())
        _identifier(item["id"], f"{path}.id")
        _once(item["id"], evidence_ids, f"{path}.id")
        _text(item["note"], f"{path}.note")
        observations = item["observations"]
        if not isinstance(observations, dict) or observations.keys() - target_ids:
            raise InputError(f"{path}.observations must map known target IDs to values")
        if any(value not in VALUES for value in observations.values()):
            raise InputError(f"{path}.observations has an unsupported value")
        if "record" in item:
            _validate_record(item["record"], f"{path}.record")
        evidence[item["id"]] = item

    if has_precedence:
        _validate_precedence(record["precedence"], target_ids, evidence)


def _validate_record(record, path):
    _fields(record, ("scope", "type", "version"), path, ("observed_at",))
    for key in ("scope", "type"):
        _identifier(record[key], f"{path}.{key}")
    if type(record["version"]) is not int or record["version"] < 1:
        raise InputError(f"{path}.version must be a positive integer")
    if "observed_at" in record:
        timestamp = record["observed_at"]
        if not isinstance(timestamp, str) or not _UTC_SECOND.fullmatch(timestamp):
            raise InputError(f"{path}.observed_at must be a UTC timestamp to the second")
        try:
            datetime.fromisoformat(timestamp)
        except ValueError as exc:
            raise InputError(f"{path}.observed_at is not a valid UTC timestamp") from exc


def _validate_precedence(rules, target_ids, evidence):
    rule_ids, governed_targets = set(), set()
    for i, rule in _items(rules, "case.precedence"):
        path = f"case.precedence[{i}]"
        _fields(rule, ("id", "kind", "target_id", "evidence_ids"), path)
        _identifier(rule["id"], f"{path}.id")
        _once(rule["id"], rule_ids, f"{path}.id")
        target = rule["target_id"]
        _identifier(target, f"{path}.target_id")
        if target not in target_ids:
            raise InputError(f"{path}.target_id must reference a target")
        _once(target, governed_targets, f"{path}.target_id")
        if rule["kind"] not in ("supersedes", "latest_snapshot"):
            raise InputError(f"{path}.kind must be supersedes or latest_snapshot")
        pair = rule["evidence_ids"]
        if not isinstance(pair, list) or len(pair) != 2:
            raise InputError(f"{path}.evidence_ids must contain two evidence IDs")
        records = []
        for j, item_id in enumerate(pair):
            _identifier(item_id, f"{path}.evidence_ids[{j}]")
            item = evidence.get(item_id)
            if item is None or "record" not in item or target not in item["observations"]:
                raise InputError(f"{path} requires two records observing its target")
            records.append(item["record"])
        first, second = records
        if pair[0] == pair[1] or any(first[key] != second[key] for key in ("scope", "type")):
            raise InputError(f"{path} requires distinct records of the same scope and type")
        if rule["kind"] == "supersedes" and first["version"] <= second["version"]:
            raise InputError(f"{path} requires a higher replacement version")
        if rule["kind"] == "latest_snapshot" and (
            first["type"] != "snapshot" or any("observed_at" not in item for item in records)
        ):
            raise InputError(f"{path} requires two timestamped snapshots")


def validate_answer(answer):
    _fields(answer, ("claims",), "answer", optional=("explanation",))
    if "explanation" in answer:
        _text(answer["explanation"], "answer.explanation")
    claim_ids = set()
    for i, claim in _items(answer["claims"], "answer.claims"):
        path = f"answer.claims[{i}]"
        _fields(claim, ("target_id", "value", "citations"), path)
        _identifier(claim["target_id"], f"{path}.target_id")
        _once(claim["target_id"], claim_ids, f"{path}.target_id")
        if claim["value"] not in VALUES:
            raise InputError(f"{path}.value must be TRUE, FALSE or UNKNOWN")
        citation_ids = set()
        for j, citation in _items(claim["citations"], f"{path}.citations"):
            citation_path = f"{path}.citations[{j}]"
            _identifier(citation, citation_path)
            _once(citation, citation_ids, citation_path)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_constant(_value):
    raise InputError("nonfinite numbers are invalid JSON")


def decode_line(line):
    try:
        return json.loads(line, object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise InputError(f"invalid JSON: {exc}") from exc
