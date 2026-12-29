# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Pouria Jamali
"""Evaluate pre-generated structured answers against supplied evidence."""

from .evaluation import evaluate_case, evaluate_jsonl
from .input import CASE_SCHEMA, PRECEDENCE_CASE_SCHEMA, InputError

__all__ = ["CASE_SCHEMA", "PRECEDENCE_CASE_SCHEMA", "InputError", "evaluate_case", "evaluate_jsonl"]
