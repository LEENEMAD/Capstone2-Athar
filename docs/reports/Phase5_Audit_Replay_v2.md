# ATHAR Phase 5 — updated offline audit replay and scientific triage

**Scope:** replay of saved Phase 5 judgments and quotations against the existing deterministic safeguards. It is **not** a fresh LLM evaluation, biological verification or a new false-acceptance rate.

## Corrected diagnostic counts

| Measure | Previous replay | Corrected replay |
|---|---:|---:|
| Incorrect audited claims downgraded | 3 | 5 |
| Incorrect audited claims still `supported` | 11 | 9 |
| Correct audited claims downgraded | 4 | 9 |

Of the 60 original accepted claims, 14 were labelled incorrect, 46 correct, and 9 labels were provisional AI assignments. The corrected script includes the lexical candidate-drug/quote check present in `verify.validate_claims()`, which the earlier replay missed. Of the seven claims affected by that additional check, two were labelled incorrect and five correct. The check is conservative and may wrongly reject claims when the quoted text uses anaphora or study-regimen names.

## Remaining nine labelled-incorrect, still-supported claims

| Type | Drug / disease or gene | Core evidence gap |
|---|---|---|
| Gene–disease | SLC22A2 / squamous cell lung carcinoma | Graph association recorded, external relevance not demonstrated |
| Gene–disease | CACNA1S / osteoarthritis | Graph association recorded, external relevance not demonstrated |
| Gene–disease | PIK3CG / Hodgkin lymphoma | Graph association recorded, external relevance not demonstrated |
| Gene–disease | CYP2C8 / chronic lymphocytic leukemia | Graph association recorded, external relevance not demonstrated |
| Gene–disease | RET / follicular thyroid carcinoma | Relation may be weak/rare or subtype-sensitive; expert review needed |
| Literature | Ketorolac / osteoarthritis | Quoted potency does not itself establish osteoarthritis clinical efficacy |
| Literature | Ixabepilone / ovarian cancer | Combination comparison confounded with individual-drug outcome |
| Hypothesis | Sildenafil / atherosclerosis | Exercise-trained mouse findings cannot directly establish disease-treatment benefit; audit label provisional |
| Hypothesis | Propofol / breast cancer | Cell/mouse results and observational associations do not prove patient prognosis benefit |

These are **reviewer/audit annotations, not independently proven scientific verdicts**. Do not use the individual claim texts or annotations as hard-coded blacklist rules. In particular, the five graph cases are a failure of the evidence standard, not evidence that the graph edges must be deleted.

## Next engineering priorities

1. **Separate graph-recorded relationships from externally corroborated scientific claims.** A graph edge should be shown as a graph fact, not necessarily as confirmed biological relevance. Use independent provenance and entity/disease-context evidence. Avoid simple evidence-score thresholds learned from 60 claims.
2. **Check contextual semantic entailment beyond quotation membership.** In addition to an exact copied quote, evaluate drug identity, combination status, disease, study population, intervention, endpoint and outcome direction in the source abstract. Report the evidence type.
3. **Revisit over-conservative lexical rejects.** Five correct-labelled claims were rejected by the present exact drug-name-in-quote check. Support verified coreference/combination attribution rather than automatically approving any pronoun.
4. **Adjudicate the nine provisional AI labels**, and retain a separate held-out evaluation set.

## Research-output safety

The 59 passing tests and Step 48 preview validate the changed software behavior only; they are not clinical validation. The saved website export remains unchanged. The offline replay only writes a new output folder.

## Reproduce

Extract the package into ATHAR root; run:

```cmd
python -m pytest test_audit_replay_v2.py -q
python tools\audit_replay\athar_audit_replay_v2.py --audit experiments\audit_replay\input_first_audit\audit_sample.csv
```

If the audit resides under `experiments\phase5\audit`, change `--audit` accordingly. Results will be written to a fresh `audit_replay_output` directory.
