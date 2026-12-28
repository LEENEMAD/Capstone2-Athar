# ATHAR — Phase 3 → Phase 4 hand-off

> **Update (October 2026): the final model is now a blend.** It replaces the single R-GCN for Phase 4 and the web app.
>
> | | Single R-GCN (v1) | **Final blend (v2)** |
> | --- | --- | --- |
> | Model | R-GCN, seed 42 | R-GCN ×3 seeds (0.5) + DistMult ×5 seeds (0.3) + "similar diseases" rule (0.05) |
> | Test MRR / Hits@10 | 0.144 / 28.6% | **0.231 / 39.3%** |
> | Phase 4 inputs | `experiments/runs/rgcn_score_005_s42_20260930-161436/rankings/` | **`experiments/blends/rankings/`** |
> | Selected diseases | 50 (A 28, B 12, C 10) | **100** (A 52, B 28, C 20), same selection rules |
>
> - The ranking CSVs keep exactly the same columns (`rank, rank_all, drug_id, drug_name, score, training_indications, known_indication, in_training_graph`), and `selected_diseases.csv` keeps the same columns.
> - `score` is now a blend score: a weighted sum of standardised scores. It can be negative and is only comparable within one disease.
> - Germ cell tumor (EFO_0000514) top 3 is now pembrolizumab, docetaxel anhydrous, doxorubicin hydrochloride.
> - Rank any disease: `python -m src.models.blend rank --disease "<name or id>"`.
> - The test set was used twice (v1, then v2), both disclosed; do not run `blend test` again.
> - The v1 files stay in place unchanged, so nothing that reads them breaks.
>
> The rest of this document describes v1.

Everything Phase 4 (Explainability & Validation, Gantt tasks 17–20) needs from Phase 3: what was built, how to get in sync, which files to use, and the rules that keep the results valid.

**Phase 3 in one line:** the locked prediction model is **R-GCN** (graph neural network, 100 epochs, `score_005` graph, seed 42). It scores validation MRR **0.151 ± 0.001** over 3 seeds and test MRR **0.144** (test set used once). Phase 4 starts from its ranked candidate drugs for **50 diseases**.

The full write-up with charts is [`docs/reports/Phase3_Model_Results.docx`](reports/Phase3_Model_Results.docx).

---

## 1. Get in sync (Windows)

Run from the repository root.

```bat
git checkout main
git pull
.venv\Scripts\activate
python tests\test_phase3_smoke.py
```

- Before PR #1 is merged, use `git fetch` then `git checkout phase3-models` instead of `main`.
- **No new packages.** Phase 3 only uses `torch`, `polars` and `numpy`, already pinned in `requirements.txt`.
- The smoke test runs on synthetic data in about 5 seconds and must print `PASS - Phase 3 pipeline runs end to end.`

### Phase 2 outputs must stay as they are

Phase 3 was trained on your Phase 2 outputs. **Do not rebuild them.** If you ever regenerate them, the split hashes must still be:

| Split | SHA-256 |
| --- | --- |
| Train | `70b70d1fa88a6572b2492993980426e27efa03c928a0eabd1029ede5b6939385` |
| Validation | `ef2259a156984fc51e379bb9156fa30c6bd21975f3049f8b74e62eba2143160e` |
| Test | `0022e447d4c2cc2d0cf286fd8bb85d867045c0cac1d1d5c51d35bfca5eb3eae8` |

If the model graph changes, the model refuses to load (`Entity vocabulary differs from the one used in training`).

### Check that you match

```bat
python -m src.models.rank_candidates --run rgcn_score_005_s42_20260930-161436 --disease EFO_0000514
```

The top 3 for germ cell tumor must be **cabozantinib S-malate, doxorubicin, temsirolimus**, the same as the committed `EFO_0000514.csv`. It runs on CPU in seconds; no GPU is needed.

---

## 2. The locked model

Folder: `experiments/runs/rgcn_score_005_s42_20260930-161436/`

| File | What it is |
| --- | --- |
| `model.pt` | Trained R-GCN weights (29 MB). Committed on purpose; other checkpoints stay git-ignored. |
| `config.json` | Every training setting |
| `history.csv` | Loss and validation scores per epoch |
| `metrics.json` | Best validation result (epoch 85) |
| `test_metrics.json` | The one-time test result. **Do not regenerate.** |
| `rankings/` | Phase 4 inputs (section 3) |
| `failure_analysis/` | Where the model ranks badly (section 5) |

Training settings: embedding size 200, 2 R-GCN layers, 4 bases, 50,000 sampled edges per step, 500 steps per epoch, batch 4,096, learning rate 0.001, 32 negatives per positive, indication facts oversampled 10×, validation every 5 epochs, early stopping after 3 checks without improvement.

### Results

| Model | Validation MRR | Hits@1 | Hits@10 | Median rank |
| --- | --- | --- | --- | --- |
| **R-GCN, 100 epochs (3 seeds)** | **0.151 ± 0.001** | **8.0%** | 29.0% | **40** |
| DistMult (3 seeds) | 0.141 ± 0.001 | 6.9% | 28.6% | 43 |
| ComplEx | 0.140 | 7.2% | 27.6% | 44.5 |
| TransE (margin 1) | 0.073 | 3.3% | 14.0% | 100.5 |
| Popularity rule (no learning) | 0.042 | 1.5% | 8.6% | 248 |

**Test set (locked model, run once):** MRR 0.144, Hits@1 7.2%, Hits@3 14.8%, Hits@10 28.6%, median rank 39, mean rank 210, over 1,960 queries.

Every model ranks all **3,700** approved, non-withdrawn drugs for a disease. Other known treatments are filtered out before scoring, using your harness in `src/evaluation/ranking_metrics.py`.

---

## 3. Phase 4 inputs

Folder: `experiments/runs/rgcn_score_005_s42_20260930-161436/rankings/`

### `selected_diseases.csv` — the index

50 diseases where the model has a track record on **validation** (the test set was never used to choose them). The same bar applied to every disease:

- at least 3 hidden validation drugs to judge it on
- validation MRR of at least 0.15
- at least 50 disease–gene links, so there is biology to explain with
- not a near-duplicate of a disease already kept

| Column | Meaning |
| --- | --- |
| `disease_id`, `disease_name` | Disease (EFO or MONDO id); the id is the ranking file's name |
| `validation_queries` | Hidden drugs this disease was judged on |
| `validation_MRR`, `median_rank`, `in_top10` | How well the model ranked them |
| `disease_genes` | Disease–gene links in the graph |
| `confidence_tier` | A, B or C (below) |

| Tier | Count | Meaning on validation | How to use it |
| --- | --- | --- | --- |
| **A** | 28 | Typical hidden drug in the top 20, at least half in the top 10 | **Start here** |
| **B** | 12 | Typical hidden drug in the top 60 | Good |
| **C** | 10 | Passes on one or two strong hits; typical hidden drug below 60 | Use with caution |

Regenerate with `python -m src.models.select_diseases --run rgcn_score_005_s42_20260930-161436`.

### `<disease_id>.csv` — one ranked list per disease

Top 25 candidate drugs, **with known treatments already removed**, so every row is a repurposing candidate.

| Column | Meaning |
| --- | --- |
| `rank` | Position among candidates (1 = strongest) |
| `rank_all` | Position if known treatments had not been removed |
| `drug_id`, `drug_name` | ChEMBL id and name |
| `score` | Model score; higher is stronger. Compare only within one list. |
| `training_indications` | How many diseases this drug already treats in the graph. Low values mean less reliable (section 5). |
| `known_indication`, `in_training_graph` | Always `false` here, because known treatments are excluded |

### A disease outside the 50

```bat
python -m src.models.rank_candidates --run rgcn_score_005_s42_20260930-161436 --disease "<name or id>" --top-k 25
```

A name that matches several diseases prints the matching ids; pass one of them. Check its validation evidence first: the model is weak on some well-known diseases, such as Alzheimer disease (MRR 0.009), asthma (0.025) and psoriasis (0.002).

---

## 4. Graph for path extraction (task 18)

Use the **same graph the model was trained on**, so explanations match what the model saw:

```
data/processed/optimuskg/model_graphs/score_005/nodes.parquet
data/processed/optimuskg/model_graphs/score_005/edges.parquet
```

- 35,581 entities (drug, disease, gene, pathway), 1,326,590 edges, 37 relation types.
- Entity ids look like `DRUG::CHEMBL1201182`, `DISEASE::EFO_0000514`, `GENE::ENSG00000138592`.
- Edge directions: drug → disease, drug → gene, disease → gene, pathway → gene.
- It holds training indications only. Validation and test indications are not in it, so explanations cannot lean on held-out facts.

---

## 5. Known limitations to handle in Phase 4

1. **Drugs with few known uses rank badly.** On validation, drugs treating 30+ diseases get median rank 14; drugs treating 1–2 get median rank 394. Treat candidates with low `training_indications` as weaker, and consider saying so in the explanation.
2. **Broad diseases are harder.** Diseases with 30+ known drugs (often cancers) score lower than narrow ones.
3. **Salt-form duplicates.** The same drug can appear twice, e.g. amantadine and amantadine hydrochloride. Merge them before explaining.
4. **Diagnostic agents stored as treatments.** Some imaging agents (e.g. fluorodopa) are labelled `INDICATION` in the source data. Worth filtering on the data side.
5. **Hypotheses, not recommendations.** The lists are candidates for Phase 4 to explain and Phase 5 to check against the literature.

Details: `failure_analysis/*.csv`, regenerated with `python -m src.models.analyze_failures --run rgcn_score_005_s42_20260930-161436`.

---

## 6. Rules that keep the results valid

1. **Never run `final_test.py` again.** The test set was used once; the result is in `test_metrics.json`. The script refuses a second run unless forced. Don't force it.
2. **Never tune or choose anything using test results.** Use validation only.
3. **Don't change `src/models/`** or the files in the locked run folder without agreeing first, so Phase 3 stays reproducible.
4. **Don't retrain the model** to replace `model.pt`. Retraining takes 5–6 hours per run on a GPU, much longer on CPU, and gives slightly different numbers.

---

## 7. Where everything is

| What | Where |
| --- | --- |
| Model code | `src/models/` (see `src/models/README.md` for the run order) |
| Smoke test | `tests/test_phase3_smoke.py` |
| All experiment runs | `experiments/runs/*/` (config, history, metrics) |
| Validation leaderboard | `experiments/leaderboard.csv` and `.md` |
| Locked model and Phase 4 inputs | `experiments/runs/rgcn_score_005_s42_20260930-161436/` |
| Full report with charts | `ATHAR Phase 3 Model Results.docx` |
| Review | PR #1, branch `phase3-models` |
