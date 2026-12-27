# Phase 5 manual claim audit

Two audits have been run. Each draws a random sample of claims the verifier
marked `supported` and asks a reviewer whether the claim holds against the
evidence the system itself cited.

| | first audit | second audit |
| --- | --- | --- |
| Files | `*_v1.*` | `audit_sample.csv`, `audit_evidence.txt`, `audit_result.json` |
| Reviewer's answers | — | `ATHAR_Review.xlsx` |
| Sampled | 60 | 60 |
| Counted | 60 | 55 |
| Wrongly accepted | 14 | 10 |
| False-acceptance rate | 23.3% (95% CI 14.4–35.4%) | **18.2% (95% CI 10.2–30.3%)** |

## The two rates are not comparable

They were not measured the same way, so the fall from 23.3% to 18.2% is **not**
evidence that the verifier improved. Do not present it as one.

- The first audit asked for `correct` or `incorrect`. Nine of its sixty labels
  were assigned by a model rather than settled by a reviewer.
- The second asked a clinician for one of four verdicts, and every label is
  theirs. No label in it came from a model; `ai_suggested_label` and
  `ai_reason` are empty by design.

## How the second audit is counted

The clinician's four verdicts map onto the scorer's two labels like this:

| Clinician's verdict | Count | Scored as |
| --- | --- | --- |
| Supported | 17 | `correct` |
| Partially supported | 28 | `correct` |
| Not supported | 10 | `incorrect` |
| Cannot assess | 5 | blank — dropped from the denominator |

**A claim counts as wrongly accepted only where the clinician judged it plainly
unsupported.** This is the lenient reading and it is a deliberate choice. Under
the strict reading — where anything short of fully supported is a false
acceptance, since the system published all of these as supported — the rate is
38/55, or 69.1% (95% CI 56.0–79.7%).

Whichever figure is quoted, name the rule beside it. The `notes` column keeps
every verdict verbatim, so the strict rate can be recomputed from the data.

## By claim type

Under the lenient rule:

| Type | Counted | Wrongly accepted |
| --- | --- | --- |
| drug_gene | 16 | 7 |
| literature | 22 | 2 |
| gene_disease | 12 | 1 |
| hypothesis | 3 | 0 |
| mechanism | 2 | 0 |

`drug_gene` claims are the weak point: seven of sixteen state the pharmacology
wrongly, most often by reversing a relationship — calling a drug a transporter
or an enzyme when it is the substrate — or by naming the wrong receptor subunit.
No deterministic check looks for this.

The five unassessable claims are all `gene_disease` claims resting on a graph
edge with no literature cited at all.

## What the deterministic checks caught

Six of the sixty had already been downgraded by the four deterministic checks
after the sample was drawn, once the rechecks ran against the full PubMed cache.
The clinician independently faulted four of those six, so the checks do fire on
real problems. But the clinician faulted thirty-eight claims in total under the
strict reading, so the checks reach roughly one in ten of what expert review
finds. They narrow the problem; they do not replace the reviewer.

## Reproducing

```sh
python -m src.phase5.audit score        # reads audit_sample.csv, writes audit_result.json
```

The sample itself was drawn with `python -m src.phase5.audit export --n 60`.
Re-drawing it would discard the clinician's labels, so do not.
