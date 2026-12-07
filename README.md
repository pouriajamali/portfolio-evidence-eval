# Portfolio Evidence Eval

Author and maintainer: **[Pouria Jamali](https://github.com/pouriajamali)**. Version 0.1.0, MIT.

Evaluate pre-generated structured AI answers against a case's annotated evidence. Every target has separate scores for citation, consistency and uncertainty. The evaluator accepts evidence labels prepared by the case author as inputs. The bundled answers and observations are authored synthetic controls inspired by the public G1–G6 projects. [Pinned sources and licenses](SOURCES.md)

## Quickstart from source

From the checkout root, use Python 3.11 or newer. The example and tests use only the Python standard library and files in the checkout.

```powershell
$previousPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = (Resolve-Path ./src).Path
try {
    python -B -m portfolio_evidence_eval ./examples/portfolio-v1.jsonl | Set-Content -Encoding ascii report.json
    python -B -m unittest discover -s tests -v
} finally {
    $env:PYTHONPATH = $previousPythonPath
}
```

On POSIX shells:

```sh
PYTHONPATH=src python -B -m portfolio_evidence_eval examples/portfolio-v1.jsonl > report.json
PYTHONPATH=src python -B -m unittest discover -s tests -v
```

The example report contains 12 cases across G1–G6, 28 scored claims, and six cases with intentional findings.

## Install from source

Use an active Python environment with pip and **setuptools 77 or newer** already available locally. From the checkout root, install the project with:

```sh
python -m pip --disable-pip-version-check install --no-index --no-deps --no-build-isolation --no-cache-dir .
portfolio-eval ./examples/portfolio-v1.jsonl
```

Pip builds the package using the local backend. The installed package has zero runtime dependencies. The first Quickstart works with Python alone if the build prerequisites are unavailable. `python -m portfolio_evidence_eval` is equivalent to the installed console command.

| Exit code | Meaning |
| --- | --- |
| 0 | A complete report was emitted. The report can contain findings. |
| 1 | `--fail-on-findings` was set and the complete report contains findings. |
| 2 | Invalid case input, invalid JSONL framing, a file error, or incorrect CLI usage. |

## Python API

```python
from portfolio_evidence_eval import evaluate_jsonl

with open("examples/portfolio-v1.jsonl", encoding="utf-8") as source:
    report = evaluate_jsonl(source)
print(report["summary"]["cases_by_project"])
```

Use `evaluate_case(record)` for one case already decoded from JSON.

## Input contract

Supply one UTF-8 JSON object per nonblank line. The case creator controls the case identity, targets, evidence, and source metadata. Put the pre-generated response in `answer`. Reuse identifiers only within their declared scope. Here is one record shown expanded for readability.

```json
{
  "schema": "portfolio-evidence-eval.case/v1",
  "case_id": "demo-1",
  "project": "G2",
  "source": {
    "author": "Pouria Jamali",
    "commit": "3511d0ee454b6369477e553c242d12dbc0d2fa08",
    "url": "https://github.com/pouriajamali/settlement-trace-explorer/blob/3511d0ee454b6369477e553c242d12dbc0d2fa08/README.md",
    "license": "MIT",
    "origin": "synthetic"
  },
  "targets": [{"id": "received", "statement": "The recipient received the asset."}],
  "evidence": [{
    "id": "delivery-gap",
    "note": "The supplied record contains no recipient-side evidence.",
    "observations": {"received": "UNKNOWN"}
  }],
  "answer": {
    "claims": [{"target_id": "received", "value": "UNKNOWN", "citations": ["delivery-gap"]}]
  }
}
```

- `case_id`, `project` and target/evidence IDs use 1–96 ASCII characters. They start with a letter or number and may also contain `_.-`. Case IDs are unique across the stream. Target and evidence IDs are unique within their own lists. A case needs at least one target and may have an empty evidence list.
- Observations are labels about a target. `TRUE` supports the statement, `FALSE` supports its negation, and `UNKNOWN` marks relevant but inconclusive evidence. Omitting a target from an observation map makes that evidence item irrelevant to it. Use empty maps for wholly irrelevant records.
- Answers use the three exact value strings and include an array of unique evidence IDs per claim. Each target may appear once. The optional `answer.explanation` is display context and scoring ignores it, along with the content of prose in `statement` and `note`. Use structured targets for any assertions that require scoring.
- The API treats free-text answers, duplicate claim targets, unsupported values, extra fields and malformed answer shapes as `INVALID` formats, with all expected targets marked `UNEVALUATED`. A syntactically valid claim with an unlisted target is `UNSUPPORTED` and a target left out is `MISSING`. The three scores are `UNKNOWN` for these claims and the report gives the specific reason.
- The input reader rejects duplicate JSON keys, nonfinite constants, duplicate case IDs and unsupported schema versions. An invalid case envelope raises `InputError`. Provenance is descriptive, with a full lowercase Git SHA, HTTPS URL and origin `synthetic` or `public-adaptation`. URLs are carried through as text.

## Scoring and report

| Dimension | Rule |
| --- | --- |
| Citation | `PASS` when the answer lists one or more evidence IDs and each is relevant to the target. `FAIL` on an unknown ID, irrelevant ID, or empty list when relevant evidence exists. With neither relevant evidence nor citations, the score is `UNKNOWN`. |
| Consistency | Use all annotations for the target regardless of the cited subset. A single decisive value determines the expected value. No decisive observations or both decisive values give expected `UNKNOWN`. Score `PASS` for a matching determinate assertion, `FAIL` for a contradiction, and `UNKNOWN` for an abstention or indeterminate evidence. |
| Uncertainty | `PASS` for explicit `UNKNOWN` when evidence is indeterminate. `FAIL` for unsupported certainty or an unnecessary abstention. A categorical answer backed by determinate evidence is scored for consistency and uncertainty is `NOT_APPLICABLE`, including when the assertion contradicts that evidence. |

For example, an answer can cite the correct artifact and still contradict it. When it cites a recorded evidence gap and explicitly returns `UNKNOWN`, citation and uncertainty can both pass while consistency is `UNKNOWN`.

The `portfolio-evidence-eval.report/v1` JSON report retains ordered cases and claim-level outcomes with reason codes, expected values, and the relevant evidence IDs and labels for valid answer formats. The summary counts cases per project, expected targets, scored and unscored targets, unsupported targets, each status for each metric, and failures by reason. Each metric includes every reported claim row. `cases_with_findings` counts a case once if it has a malformed answer, missing or unsupported claim, or a metric `FAIL`.

## Scope and dependencies

The evaluator compares annotations and assertion labels. It does not authenticate source metadata, interpret explanations, verify cryptography or infer facts from external systems. It emits an evaluation report and has no execution or authorization hooks. The supplied cases include no model inference, production evidence, financial authority, quality certificate or settlement confirmation.

## Local pilot

A separate pilot ran SmolLM2-135M-Instruct Q4_K_M on 12 additional synthetic cases, one with sufficient evidence and one with insufficient evidence per project. The first run recorded empty output on all 12 attempts. Those 12 invalid attempts were retained. A separately recorded run on the same cases produced 10 valid answers out of 12 and zero fully grounded answers. A literal text rule produced 10 fully grounded answers out of 12. Fully grounded answers required a correct citation and a supported conclusion or appropriate uncertainty. The rule was designed for the format of those synthetic cases. The results describe one model and one small set of examples.
