# ATHAR — Held-out-by-disease ranking *validation* experiment

## What this changes

Adds `src/models/evidence_validation.py` and a dedicated test file. **No existing files are replaced or modified.**

The experiment combines ATHAR's existing *locked* R-GCN / DistMult / similarity blend with a new **mechanism-weighted gene overlap** score computed entirely from `score_005` training graph edges. It evaluates *all candidate drugs* against the 1,960 validation labels (not only the 1,000 top-10 website records). A group-by-disease cross-validation chooses the **additional weight** and compares filtered MRR, Hits@1 and Hits@10 with the original locked model.

**Do not confuse this with the previous Phase 4 priority heuristic.** That method uses enriched graph evidence available for only the top-10 drugs. This experiment uses a simpler but fully computable training graph feature to test whether graph overlap helps *predict held-out indications*.

## Files

- `src/models/evidence_validation.py` — training-graph signal, grouped selection, baseline comparison, read-only experiment
- `tests/test_evidence_validation.py` — 15 regression and leakage-safety-related tests

## Install

Extract the archive **preserving folders** into the ATHAR project root. It contains two **new** files and will not overwrite existing project files.

Open CMD in `C:\Users\Admin\Desktop\ATHAR`, activate `.venv`, then:

```cmd
python -m pytest tests\test_evidence_validation.py -q
python -m src.models.evidence_validation --device cpu
```

The second command evaluates *validation only*. It may need the existing training graph, model checkpoints, and PyTorch / NumPy / SciPy / Polars installed. It performs inference for 3 R-GCN and 5 DistMult saved checkpoints but does **not** train them. Use `--device auto` only if your machine has a compatible acceleration backend.

Outputs (new folder):

```text
experiments/prioritization/validation_evidence_v1/
    comparison.json
    validation_query_comparison.csv
    REPORT.md
```

## Important research caveats

- The original ensemble weights were selected on the *same* validation dataset (as documented in `experiments/blends/final_blend.json`). Therefore this is NOT a fully independent evaluation of the entire model. It does prevent the **added evidence weight** from being selected on the fold used to assess it.
- The script checks that validation INDICATION labels are absent from the graph's training INDICATION edges. This cannot independently audit external data provenance or raw graph evidence.
- Higher graph overlap does not imply drug efficacy; molecular interaction *direction* does not imply therapeutic benefit.
- Original model scores, official rankings, Phase 4 and 5 data, and the web application stay unchanged.
- Neither rerun nor tune using the previously examined final test set. Prefer a genuinely independent external/prospective validation set before claiming overall predictive improvement.
- Original `blend.py` resolves checkpoints from the default project `experiments/` path; the script checks for that and refuses nondefault experiments roots.

## How to read outputs

Compare `baseline_recomputed` with `candidate_grouped_cv`. A positive difference in MRR *with consistent improvement in Hits@10* is promising, but due to the baseline's prior validation-based selection it remains a development signal. If results are flat or worse, **do not replace the original model**.
