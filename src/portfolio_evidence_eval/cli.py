# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Pouria Jamali
"""Offline JSONL to JSON command."""

import argparse
import json
from pathlib import Path
import sys

from . import InputError, evaluate_jsonl


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Evaluate structured answers against annotated evidence."
    )
    parser.add_argument("cases", type=Path, help="UTF-8 JSONL case file")
    parser.add_argument(
        "--fail-on-findings", action="store_true",
        help="return exit 1 if the complete report contains findings",
    )
    args = parser.parse_args(argv)
    try:
        with args.cases.open(encoding="utf-8") as source:
            report = evaluate_jsonl(source)
    except (InputError, OSError, UnicodeError) as exc:
        print(f"portfolio-eval: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False))
    return int(args.fail_on_findings and bool(report["summary"]["cases_with_findings"]))
