# Phase 5 manual claim audit

Two audits have been run. Each draws a random sample of claims the verifier
marked `supported` and asks a reviewer whether the claim holds against the
evidence the system itself cited.

The second audit was graded twice, by two clinicians working independently on
the same sixty claims.

| | first audit | second audit |
| --- | --- | --- |
| Files | `*_v1.*` | `audit_sample.csv`, `audit_evidence.txt`, `audit_result.json` |
| Reviewers' answers | — | `ATHAR_Review_reviewer1.xlsx`, `ATHAR_Review_reviewer2.xlsx` |
| Sampled | 60 | 60 |
| Reviewers | 1 | 2 |
| False-acceptance rate | 23.3% (95% CI 14.4–35.4%) | **13.3% – 18.2%** |

## The headline figure

Counting only claims a reviewer judged plainly unsupported:

| | Claims | Rate | 95% CI |
| --- | --- | --- | --- |
| Reviewer 1 | 10 of 55 | 18.2% | 10.2–30.3% |
| Reviewer 2 | 8 of 60 | 13.3% | 6.9–24.2% |
| Both reviewers call it unsupported | 6 of 55 | 10.9% | 5.1–21.8% |
| At least one reviewer does | 12 of 55 | 21.8% | 12.9–34.4% |

**Report the range, 13% to 18%, not a single number.** The firmest statement the
data supports is the pair at the foot of that table: about one accepted claim in
ten is wrong in a way both reviewers recognise, and no more than about one in
five is wrong in a way either recognises.

## How it is counted

The reviewers' four verdicts map onto the scorer's two labels like this:

| Verdict | Reviewer 1 | Reviewer 2 | Scored as |
| --- | --- | --- | --- |
| Supported | 17 | 40 | `correct` |
| Partially supported | 28 | 12 | `correct` |
| Not supported | 10 | 8 | `incorrect` |
| Cannot assess | 5 | 0 | blank — dropped from the denominator |

**A claim counts as wrongly accepted only where a reviewer judged it plainly
unsupported.** This is the lenient reading and it is a deliberate choice. Under
the strict reading — where anything short of fully supported is a false
acceptance, since the system published all of these as supported — Reviewer 1
gives 69.1% and Reviewer 2 gives 33.3%.

Name the rule wherever the figure appears. Both reviewers' verdicts are kept
verbatim in `verdict` / `verdict_2`, so the strict rate stays recomputable.

## How far the two reviewers agree

Measured on the reviewers' own four-point verdicts, not the derived label:

- exact agreement on **34 of the 55** claims both judged, **61.8%**
- Cohen's kappa **0.43** — moderate

Reviewer 1 kept "supported" for claims they regarded as fully established and
placed most of the sample in the middle of the scale. Reviewer 2 was readier to
accept a claim as written, and judged all sixty, including the five Reviewer 1
set aside as unanswerable. No claim Reviewer 1 accepted was rejected by Reviewer
2; three claims Reviewer 1 rejected were accepted by Reviewer 2.

That two rules and two reviewers span 13% to 69% is itself a finding: a single
accuracy number for a system of this kind means little without saying who
judged it and against what standard.

## The two audits are not comparable

The fall from 23.3% to this range is **not** evidence that the verifier
improved.

- The first audit asked for `correct` or `incorrect`, and nine of its sixty
  labels were assigned by a model rather than settled by a reviewer.
- The second asked each clinician for one of four verdicts, and every label in
  it is a clinician's own. `ai_suggested_label` and `ai_reason` are empty by
  design.

## By claim type

Under the lenient rule:

| Type | Reviewer 1 | Reviewer 2 |
| --- | --- | --- |
| drug_gene | 7 of 16 | 5 of 16 |
| literature | 2 of 22 | 3 of 22 |
| gene_disease | 1 of 12 | 0 of 17 |
| hypothesis | 0 of 3 | 0 of 3 |
| mechanism | 0 of 2 | 0 of 2 |

Both reviewers put most of the errors in one place. `drug_gene` claims state the
pharmacology wrongly, most often by reversing a relationship — calling a drug a
transporter or an enzyme when it is the substrate — or by naming the wrong
receptor subunit. No deterministic check looks for this, and it is the most
worthwhile next piece of work on the verifier.

The denominators differ because Reviewer 2 also judged the five `gene_disease`
claims Reviewer 1 could not assess. All five rest on a graph edge with no
literature cited at all.

## Guideline alignment

Reviewer 2 additionally recorded, for every candidate, whether the drug has a
place in current clinical guidance for that disease (NCCN, ASCO, NHS/NICE,
BNF). It is kept in `notes_2` after the marker `[Guideline alignment: ...]`.

Four of the sixty name a drug that is already standard care for that disease:
cytarabine in Burkitt lymphoma, etoposide in diffuse large B-cell lymphoma,
cisplatin in neuroendocrine carcinoma, and cyclosporine in graft-versus-host
disease. The rest are off-label or investigational for the disease named, which
is what a repurposing system should be producing; the four are a useful control,
because they show the model rediscovering treatments known to work.

## What the deterministic checks caught

Six of the sixty had already been downgraded by the four deterministic checks
after the sample was drawn, once the rechecks ran against the full PubMed cache.
Both reviewers independently faulted the same four of those six, so the checks
do fire on real problems. But under the strict rule Reviewer 1 faulted
thirty-eight claims and Reviewer 2 twenty, and the checks had reached four.
They narrow the problem; they do not replace the reviewer.

## Reproducing

```sh
python -m src.phase5.audit score        # reads audit_sample.csv, writes audit_result.json
```

The scorer reads `human_label`, then `human_label_2`, `human_label_3` and so on,
and reports each reviewer separately. With exactly two it also reports
agreement. Every figure quoted above and in Chapter 2 comes from that command.

The sample was drawn with `python -m src.phase5.audit export --n 60`. Re-drawing
it would discard both reviewers' labels, so do not.
