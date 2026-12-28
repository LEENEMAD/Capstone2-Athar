# ATHAR Phase 5 — audit-aligned evaluation (offline replay)

**Source snapshot:** the user's `athar_phase5_evaluation.zip` (Phase 4 explanations, Phase 5 results and current `verify.py`); the earlier uploaded labelled `audit_sample(1).csv` and `audit_result.json`.

## Audit integrity and starting point

- 60/60 audit rows match exactly one claim in the saved Phase 5 results. All 60 saved claims were `supported` at the time of the audit.
- Audit labels: **46 `correct` and 14 `incorrect`**; the original reported 14/60 = **23.3%** with 95% Wilson CI **14.4–35.4%**.
- **Nine** rows include the annotation **`AI LABEL (reviewer did not settle this row)`**: seven marked correct and two marked incorrect. As a result, the 60-label metric is the team's reported result, not a cleanly adjudicated 60-row human-only result. Among the other 51 rows, 12 are marked incorrect and 39 correct. Independent review of unresolved labels is recommended before publishing the statistic.
- The saved Phase 5 export has **500 records**, covering half of the 1,000 Phase 4 candidates. These counts do not establish clinical validity.

## Method used for this report

**Saved-judgment deterministic replay, NOT a full validator rerun.** For every audited claim, the script reconstructs its Phase 4 evidence pack and reruns the current Python graph check, entity/overclaim checks and deterministic combination/study-context guards. The original LLM verdicts, PMIDs, and quotations are replayed from the saved Phase 5 results. For hypotheses with recorded per-paper findings, the script re-aggregates those saved findings after deterministic guards. It makes no model calls and does not obtain new PubMed abstracts. It does not test revised prompt performance, new retrieval, or the original quotation-to-full-abstract check. Therefore, these counts **must not** be presented as a post-fix false-acceptance rate.

## Results

| Measure | Count |
|---|---:|
| Original accepted claims sampled | 60 |
| Audited incorrect / correct | 14 / 46 |
| Incorrect claims downgraded from `supported` to `partially_supported` in offline replay | **3** |
| Correct claims also downgraded to `partially_supported` | **4** |
| Incorrect claims remaining `supported` in replay | **11** |
| Incorrect claim texts that would still be included by current pipeline (`supported` OR `partially_supported`) | **14 of 14** |
| Incorrect claim texts that would qualify under a hypothetical *supported-only* text policy | **11 of 14** |

The three incorrectly accepted claims downgraded by guards are:

1. **Paclitaxel / diffuse large B-cell lymphoma hypothesis:** combination-study evidence does not establish single-drug treatment effectiveness. **Provisional AI audit label.**
2. **Aerosolized gemcitabine / osteosarcoma:** the cited passage does not establish the stated completed human-treatment conclusion.
3. **Ifosfamide / renal cell carcinoma:** response rates came from a combination involving other agents, not proven from ifosfamide alone.

Four labelled-correct drug–gene claims were also downgraded because their graph relations were `transporter`, `binding agent`, or generic `target`. That is a distinction between recording a graph relation and establishing a specific molecular mechanism. These four are not necessarily invalid claims; their *fully supported* status simply was not retained under the more conservative graph check. See the CSV for exact rows.

## Critical finding: written explanations still include partial claims

The uploaded `src/phase5/pipeline.py` includes this selection:

```python
good = [c for c in checked if c["status"] in (SUPPORTED, PARTIAL)]
record["explanation"] = " ".join(c["text"] for c in good) or None
```

**This uses the original, unqualified text of `partially_supported` claims.** Therefore, none of the three newly downgraded incorrect claims is actually removed by these safeguards from a newly composed explanation under the current policy. All 60 audit claim texts were also present in the previously stored explanation strings.

Recommended next source change: use fully supported claims only in the *written explanation*; keep partially supported claims visible separately with clear status/reason in the Claim Validation section. This change requires tests and regenerating/re-exporting Phase 5 outputs before it appears on the site. It will not by itself solve the 11 still-supported incorrect claims.

## Remaining scientific gaps

- **Gene–disease:** five audit errors remain marked supported because a graph association exists. Additional independent evidence provenance and relevance assessment is required; an edge is not proof of disease relevance or causality.
- **Literature:** several incorrect citations remain supported because matching source text does not establish correct attribution (drug identity, study population, outcomes, disease subtype, or effect estimate). The stored quote and its semantic match must both be checked.
- **Hypotheses:** two other audit-labelled incorrect hypotheses remain supported in this replay; wording and study-level benefit/association distinctions need manual adjudication and more complete validation.
- **Study-specific labels:** nine rows are provisional AI labels; resolve them independently. Don't tune exclusively on this tiny sample or report it as a held-out final evaluation.

## Deliverables

- `athar_audit_replay.py` — safe read-only offline evaluation script for Windows CMD; uses your current `src.phase5` modules.
- `audit_replay_rows.csv` — 60-row output with original label, replay status, policy inclusion, guard flags and reasoning.
- `audit_replay_summary.json` — counts, methodological warnings and SHA-256 hashes for the exact input files.

To run locally from the ATHAR root:

```cmd
python tools\audit_replay\athar_audit_replay.py --audit experiments\audit_replay\input_first_audit\audit_sample.csv
```

If the labelled audit file is elsewhere, set `--audit` to that location. The script will read existing Phase 4/5 JSON files in `ATHAR-web\backend\data`, and write a **new** `audit_replay_output` folder. It does **not** modify the original audit labels, production copies, source code or generated explanations. For repeated runs it uses a suffixed output folder rather than overwriting results.

**Next evaluation milestone:** after implementing and testing an explanation-inclusion policy and improving evidence assessment, run the actual revised validator with its full evidence packs and local LLM. Compare to adjudicated audit labels, additionally use a held-out sample, and record any acceptance/rejection tradeoff. Do not claim a new false-acceptance rate from this offline replay alone.
