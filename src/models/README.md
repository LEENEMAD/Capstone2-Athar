# Phase 3 — Prediction Model Development

Everything here reads the frozen Phase 2 outputs and never changes them:

| Phase 2 output | Used for |
|---|---|
| `data/processed/optimuskg/model_graphs/<variant>/edges.parquet`, `nodes.parquet` | training graph (train INDICATION only, leakage-checked) |
| `data/processed/optimuskg/evaluation/transductive/candidate_drugs.parquet` | the 3,700 drugs ranked for every disease |
| `.../validation_queries.parquet` | model + hyperparameter selection |
| `.../test_queries.parquet` | **one** final evaluation of the locked model |
| `.../known_indications.parquet` | filtered ranking |
| `src/evaluation/ranking_metrics.py` | MRR, Hits@1/3/10, mean/median rank |

## Gantt tasks → scripts

| Task | Script |
|---|---|
| 13 Baseline models | `baselines.py` (random, popularity, degree) and `train.py --model transe/distmult/complex` |
| 14 Graph / GNN model | `train.py --model rgcn` (`rgcn.py`, plain PyTorch, runs on Apple MPS) |
| 15 Candidate ranking | `rank_candidates.py` → CSV hand-off to Phase 4 |
| 16 Model evaluation & comparison | `compare_results.py` (validation leaderboard) then `final_test.py` once |

## Setup

Run all commands from the repository root with the project's virtual environment active.

```bash
pip install -r requirements.txt
python tests/test_phase3_smoke.py      # synthetic data, ~1 min, should print PASS
```

The raw OptimusKG files must be in `data/raw/optimuskg/`, then regenerate Phase 2 outputs with the script list in the main README (the split hashes must match).

## Experiment order

```bash
# 1. Baselines — any learned model must beat these
python -m src.models.baselines --variant score_005

# 2. KGE baselines on the smallest variant first (fast iteration)
python -m src.models.train --model transe   --variant score_005
python -m src.models.train --model distmult --variant score_005
python -m src.models.train --model complex  --variant score_005

# 3. R-GCN (each step re-encodes a sampled subgraph, so cap the epoch)
python -m src.models.train --model rgcn --variant score_005 --steps-per-epoch 500

# 4. Leaderboard (validation only)
python -m src.models.compare_results

# 5. Re-train the best 1–2 models on score_001 and full, compare again

# 6. Lock the configuration, then evaluate on test ONCE
python -m src.models.final_test --run <best-run-name> --confirm-locked

# 7. Candidate rankings for Phase 4
python -m src.models.rank_candidates --run <best-run-name> --disease "alzheimer"

# 8. Where the model ranks badly (validation only)
python -m src.models.analyze_failures --run <best-run-name>

# 9. Choose Phase 4 diseases with a validation track record, then rank each
python -m src.models.select_diseases --run <best-run-name>

# 10. Blend trained models (weights cross-validated on validation)
python -m src.models.ensemble --runs <rgcn-run> <distmult-run>

# 11. Final blend (replaces the single R-GCN for Phase 4)
python -m src.models.blend fit                       # weights on validation, locked
python -m src.models.blend test --confirm-locked     # already run once; refuses again
python -m src.models.blend validation-ranks
python -m src.models.select_diseases --ranks-file experiments/blends/final_blend_validation_ranks.parquet --output-dir experiments/blends/rankings
python -m src.models.blend rank --diseases-file experiments/blends/rankings/selected_diseases.csv
```

Each run writes `experiments/runs/<run-name>/` with `config.json`, `history.csv`, `metrics.json`, `validation_ranks.parquet` and `model.pt` (best validation checkpoint). Checkpoints and rank files are git-ignored; configs and metrics can be committed as the experiment record.

## Hyperparameters worth tuning (validation MRR)

| Flag | Default | Notes |
|---|---|---|
| `--dim` | 200 | 100–400; ComplEx uses dim/2 complex numbers |
| `--lr` | 1e-3 | try 3e-3 and 1e-2 for DistMult/ComplEx |
| `--negatives` | 32 | type-constrained: a drug is only replaced by another drug |
| `--target-oversample` | 10 | INDICATION is <1% of triples; this is likely the most important knob |
| `--adversarial-temperature` | 1.0 | self-adversarial negative weighting; 0 = uniform |
| `--reg-weight` | 0 | try 1e-5–1e-3 for DistMult/ComplEx if they overfit |
| `--margin` | 12 | TransE only |
| `--rgcn-layers / --rgcn-bases / --rgcn-graph-edges` | 2 / 4 / 50,000 | R-GCN only |

Measured on an M1 Pro (MPS) at `score_005` scale: about 30–50 s per KGE epoch with the defaults. `full` is about three times larger.

## Rules (from the Phase 2 hand-off)

- Select everything on validation. `final_test.py` refuses to run without `--confirm-locked` and refuses a second run on the same folder.
- Record variant, seed, hyperparameters and validation metrics — `config.json` + `metrics.json` do this automatically.
- For the report, repeat the final configuration with 2–3 seeds (`--seed`) and report mean ± std.
