# Evidence boundaries

The [five synthetic cases](../examples/evidence-boundaries-v2.jsonl) separate facts and uncertainty claim by claim. They follow the discussion of recording order, elapsed time and record type in [Pouria Jamali’s forum reply](https://discuss.huggingface.co/t/can-a-model-cite-the-right-evidence-and-still-give-the-wrong-answer/193284/13).

| Case | What the supplied annotations establish |
| --- | --- |
| Both occurrence years are 2013 | The source register establishes A before B in recording order. Chronological order and a six-month gap remain unknown. |
| Exact occurrence dates | February 1 and August 1 establish chronological order and six calendar months. The original recording order remains unknown. |
| Equal-standing completion records | Both observations apply. Their conflicting values yield `UNKNOWN`, even when the answer cites only the newer record. |
| Explicit completion revision | R2 supersedes R1 for the same request and completion record type. The report retains the old completion annotation and separately scores the later failed retry. |
| Explicit snapshot clock | The rule uses the later timestamp for the named pair of snapshots. Identical timestamps leave both observations effective. |

From the source root in a POSIX shell:

```sh
PYTHONPATH=src python -B -m portfolio_evidence_eval examples/evidence-boundaries-v2.jsonl --fail-on-findings
PYTHONPATH=src python -B -m unittest discover -s tests -v
```

For PowerShell, use the [Quickstart environment setup](../README.md#quickstart-from-source) with the v2 path above. The five supplied answers have no findings. The tests change answers or rules independently to check the resulting findings. They include blanket `UNKNOWN` and overconfident temporal answers.

## Structured precedence in v2

Keep the v1 fields and set `schema` to `portfolio-evidence-eval.case/v2`. Add a `precedence` array. An empty array leaves the supplied observations at equal standing. Records referenced by a rule require a `record` object with a `scope` and `type` identifier and a positive integer `version`. Use a scope that identifies a single request and record stream. A record can also declare `observed_at` as a UTC timestamp in `YYYY-MM-DDTHH:MM:SSZ` format.

```json
{
  "id": "completion-revision",
  "kind": "supersedes",
  "target_id": "request_complete",
  "evidence_ids": ["completion-r2", "completion-r1"]
}
```

Each target accepts at most one rule covering two distinct, relevant evidence IDs of the same scope and type. `supersedes` takes the replacement first and requires its version to exceed the previous version. `latest_snapshot` accepts either ID order and requires both records to have type `snapshot` and exact timestamps. The rule compares those two timestamps and retains both on a tie. A malformed rule raises an input error. Other observations still participate in scoring, so an additional conflicting record can leave the claim unresolved.

The report preserves `relevant_evidence` for citation scoring and exposes `effective_evidence` for the conclusion. Its `precedence` trace records the rule ID, kind, decision and evidence IDs. A historical record can be relevant to a citation even after the rule excludes it from the conclusion. The same record can independently support a historical claim. A later retry alone supplies evidence about that attempt.

The caller supplies annotations and trusted rules. Date arithmetic for the examples is authored into the observations. The evaluator compares structured values and timestamps, and reads notes as display text. Rule chaining, global latest-record selection and external event verification are outside this contract. Existing v1 input and report fields remain available.
