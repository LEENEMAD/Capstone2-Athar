# ATHAR

**ATHAR** is an AI co-scientist for identifying potential new medical uses for approved drugs using biomedical knowledge graphs, graph-based link prediction, and explainable evidence paths.

> **Research use only.** ATHAR is a university capstone project and is not intended to provide medical advice, diagnosis, or treatment recommendations.

---

## Project Goal

ATHAR aims to rank approved drugs for a given disease by predicting missing:

```text
Drug --[INDICATION]--> Disease
```

relationships in a biomedical knowledge graph.

The current pipeline uses **OptimusKG** as the main knowledge graph. The project originally used Hetionet for feasibility and integrity testing, but OptimusKG was selected for the main modelling stage because it provides much richer drug-disease supervision and useful drug metadata such as approval and withdrawal status.

---

## Current Status

### Completed

- **T2.1 Environment Setup** ✅
- **T2.2 Knowledge Graph Setup / Loading** ✅
- **T2.3 Graph Integrity and Data Quality Checks** ✅
- **T2.4 Train / Validation / Test Split** ✅
- **T2.5 Evaluation Harness** ✅
- **Web Interface and API (ATHAR-web)** ✅


### Next

The next teammate should start the **model development / experiments stage**:

1. Run simple Random and Popularity baselines.
2. Train **TransE**.
3. Train **DistMult**.
4. Train **ComplEx**.
5. Train **R-GCN**.
6. Compare all models using the same frozen validation protocol.
7. Select the best graph variant and model using validation metrics only.
8. Run the final test evaluation only after model selection is complete.

---

# Main Dataset: OptimusKG

The raw OptimusKG files are intentionally **not stored in GitHub** because they are large.

Place them manually in:

```text
data/raw/optimuskg/
├── nodes/
│   ├── drug.parquet
│   ├── disease.parquet
│   ├── gene.parquet
│   └── pathway.parquet
└── edges/
    ├── drug_disease.parquet
    ├── drug_gene.parquet
    ├── disease_gene.parquet
    └── pathway_gene.parquet
```

## Raw OptimusKG Statistics

| Data | Count |
|---|---:|
| Drugs | 18,640 |
| Diseases | 36,753 |
| Genes | 61,306 |
| Pathways | 2,805 |
| Drug-Disease edges | 70,380 |
| Drug-Gene edges | 36,611 |
| Disease-Gene edges | 9,734,774 |
| Pathway-Gene edges | 46,977 |

Drug-Disease relations:

| Relation | Count |
|---|---:|
| INDICATION | 58,174 |
| CONTRAINDICATION | 11,379 |
| OFF_LABEL_USE | 827 |

---

# ATHAR Target Dataset

ATHAR currently restricts drug candidates to:

```text
is_approved == True
AND
has_been_withdrawn == False or null
```

Drug-disease edges marked with a relation conflict are excluded from the primary target dataset.

After filtering:

| Relation | Clean Count |
|---|---:|
| INDICATION | 39,196 |
| CONTRAINDICATION | 9,311 |
| OFF_LABEL_USE | 679 |

Primary INDICATION coverage:

- **3,366 drugs**
- **2,191 diseases**
- **39,196 clean indication edges**

`INDICATION` is the main supervised prediction target.

`CONTRAINDICATION` is kept as a separate safety relation.

`OFF_LABEL_USE` is excluded from the training graph and reserved for later repurposing-oriented evaluation.

---

# Disease-Gene Evidence Analysis

The raw Disease-Gene table contains:

```text
9,734,774 relationships
21,923 diseases
30,476 genes
```

Evidence score distribution:

| Filter | Disease-Gene Edges |
|---|---:|
| All | 9,734,774 |
| evidence_score >= 0.01 | 6,020,786 |
| evidence_score >= 0.05 | 3,086,065 |
| evidence_score >= 0.10 | 1,842,190 |

For ATHAR's 2,191 target diseases:

| Variant | Disease-Gene Edges | Disease Coverage |
|---|---:|---:|
| FULL | 3,982,321 | 99.09% |
| SCORE >= 0.01 | 2,241,024 | 97.85% |
| SCORE >= 0.05 | 1,198,417 | 93.61% |

Three graph variants were therefore created and will be compared experimentally instead of choosing an evidence threshold arbitrarily.

---

# Frozen Transductive Split

The primary benchmark uses an **entity-safe transductive split**.

| Split | Edges | Percentage |
|---|---:|---:|
| Train | 35,276 | 90% |
| Validation | 1,960 | 5% |
| Test | 1,960 | 5% |
| Total | 39,196 | 100% |

Important constraints:

- Every one of the **2,191 diseases** remains represented in training.
- Validation/test INDICATION edges are absent from the training graph.
- Every held-out drug remains connected elsewhere in the training graph through another INDICATION, Drug-Gene relation, or CONTRAINDICATION.
- Split overlap is zero.
- Duplicate target edges are zero.
- Random seed is **42**.

## Frozen Split Hashes

Do **not regenerate or modify the split** unless the evaluation design is intentionally changed.

```text
Train SHA256:
70b70d1fa88a6572b2492993980426e27efa03c928a0eabd1029ede5b6939385

Validation SHA256:
ef2259a156984fc51e379bb9156fa30c6bd21975f3049f8b74e62eba2143160e

Test SHA256:
0022e447d4c2cc2d0cf286fd8bb85d867045c0cac1d1d5c51d35bfca5eb3eae8
```

---

# Model Graph Variants

All graph variants use the **same frozen target split**.

They all contain:

- Training INDICATION edges only
- Clean CONTRAINDICATION edges
- Clean Drug-Gene edges
- Pathway-Gene edges
- Disease-Gene edges according to the graph variant

They exclude:

- Validation INDICATION edges
- Test INDICATION edges
- OFF_LABEL_USE edges
- Conflicted drug-disease edges

## Variant Statistics

| Variant | Nodes | Edges | Relations | Disease-Gene Edges |
|---|---:|---:|---:|---:|
| `full` | 45,239 | 4,110,494 | 37 | 3,982,321 |
| `score_001` | 40,606 | 2,369,197 | 37 | 2,241,024 |
| `score_005` | 35,581 | 1,326,590 | 37 | 1,198,417 |

All three variants passed:

- duplicate node checks
- entity type collision checks
- dangling edge checks
- duplicate triple checks
- validation leakage checks
- test leakage checks
- held-out entity coverage checks

Final graph validation result:

```text
PASS - All model graph variants are valid and leakage-free.
```

---

# Evaluation Harness

The primary task is filtered drug ranking:

```text
Given:
Disease D

Predict:
(?drug, INDICATION, Disease D)

Candidates:
approved + non-withdrawn drugs present in every graph variant
```

Final candidate set:

```text
3,700 drugs
```

Evaluation queries:

```text
Validation: 1,960
Test:       1,960
```

All held-out target drugs are present in the candidate set.

## Primary Metrics

- MRR
- Hits@1
- Hits@3
- Hits@10
- Mean Rank
- Median Rank

The evaluator uses **filtered ranking**. Other known correct INDICATION drugs for the same disease are removed from the competing candidate list while evaluating the current target.

Tie handling uses **average rank**.

The ranking metric self-test passed successfully.

> Use the **validation set** for model and hyperparameter selection. Keep the **test set untouched** until the final model and graph variant have been selected.

---

# Recommended Experiment Order

Use the exact same split, candidate set, and evaluator for every experiment.

```text
Random baseline
        ↓
Popularity baseline
        ↓
TransE
        ↓
DistMult
        ↓
ComplEx
        ↓
R-GCN
        ↓
Compare validation MRR / Hits@K
        ↓
Select best graph variant + model
        ↓
Lock configuration
        ↓
Run final test evaluation
```

Do not select models using test-set performance.

---

# Important Files

Main data preparation scripts:

```text
src/data/analyze_optimuskg_targets.py
src/data/prepare_optimuskg_targets.py
src/data/analyze_disease_gene_quality.py
src/data/compare_disease_gene_filters.py
src/data/analyze_indication_distribution.py
src/data/create_indication_splits.py
src/data/validate_indication_splits.py
src/data/check_heldout_drug_connectivity.py
src/data/build_model_graphs.py
src/data/validate_model_graphs.py
```

Graph inspection:

```text
src/graph/inspect_optimuskg.py
```

Evaluation:

```text
src/evaluation/prepare_evaluation_harness.py
src/evaluation/ranking_metrics.py
```

The next optional baseline script is:

```text
src/evaluation/run_simple_baselines.py
```

If it is not yet present in the repository, create/run it before starting TransE.

---

# Project Structure

```text
ATHAR/
├── data/
│   ├── raw/                 # ignored by Git
│   │   ├── optimuskg/
│   │   └── Hetionet files
│   └── processed/           # ignored by Git
│
├── notebooks/
│
├── src/
│   ├── data/
│   ├── evaluation/
│   ├── explanation/
│   ├── graph/
│   ├── models/
│   └── validation/
│
├── tests/
├── .gitignore
├── README.md
├── requirements.txt
└── test_setup.py
```

---

# Setup for a New Teammate

## 1. Clone the repository

```bash
git clone https://github.com/sama-arr/ATHAR.git
cd ATHAR
```

## 2. Create a virtual environment

Windows:

```cmd
python -m venv .venv
.venv\Scripts\activate
```

## 3. Install requirements

```cmd
pip install -r requirements.txt
```

## 4. Download the OptimusKG Parquet files manually

Place the eight files in the exact structure shown in the **Main Dataset: OptimusKG** section above.

## 5. Reproduce the processed target data

Run the scripts in this order:

```cmd
python src\graph\inspect_optimuskg.py
python src\data\analyze_optimuskg_targets.py
python src\data\prepare_optimuskg_targets.py
python src\data\analyze_disease_gene_quality.py
python src\data\compare_disease_gene_filters.py
python src\data\analyze_indication_distribution.py
python src\data\create_indication_splits.py
python src\data\validate_indication_splits.py
python src\data\check_heldout_drug_connectivity.py
python src\data\build_model_graphs.py
python src\data\validate_model_graphs.py
python src\evaluation\prepare_evaluation_harness.py
python src\evaluation\ranking_metrics.py
```

The final validation scripts should return `PASS`.

The split hashes should match the frozen hashes documented above.

---

# Earlier Hetionet Work

Hetionet was used during the initial feasibility stage.

Completed Hetionet checks included:

- 47,031 nodes
- 2,250,197 relationships
- 0 duplicate nodes
- 0 duplicate relationships
- 0 invalid source references
- 0 invalid target references
- 0 invalid relationship types
- 0 self loops
- 1,873 orphan nodes
- 755 `Compound treats Disease` edges

This work should be kept as part of the project history and dataset-selection justification, but **OptimusKG is the main graph for the current modelling stage**.

---


# Phase 5: Explanations and Claim Validation

Code in `src/phase5/`, full guide in `src/phase5/README.md`.

For each Phase 4 candidate, a language model writes the explanation as short
claims that cite graph facts and PubMed abstracts. Every claim is then checked
against the knowledge graph (deterministic) and the literature (a judge whose
quotes are verified in code), and marked supported, partially supported or
unsupported. Only supported and partially supported claims form the explanation
shown to the user; a High/Medium/Low confidence indicator summarises the evidence.
Prompt-injection defenses and the two security experiments from Section 1.5.4
(injection attack success rate, false-acceptance audit) are included.

```bash
python -m src.phase5.run --disease EFO_0000514 --limit 3   # pilot
python -m src.phase5.run --all
python -m pytest tests/test_phase5.py -q
```

Output: `experiments/phase5/athar_phase5.json` (copy to `ATHAR-web/backend/data/`).

# Web Interface and API (ATHAR-web)

Built by Rama Al-Shomali. Lives in `ATHAR-web/`.

A React + FastAPI application that lets a researcher choose one of the 100
explained diseases, review the top 10 ranked candidates from the locked final-blend
model, and inspect the shared-gene evidence for each drug.

## What it uses

| Source | File |
| --- | --- |
| Phase 3 | `experiments/blends/rankings/selected_diseases.csv` |
| Phase 4 | `experiments/explanations/athar_explanations.json` |

Copies of both are kept in `ATHAR-web/backend/data/` so the app runs on its own.
After updating Phase 3 or 4, copy the new files there, or set `ATHAR_ROOT` to the
repository root to read them directly. The app only reads these files; it never
runs or retrains the model.

## Screens

1. **Disease selection**: the 100 diseases grouped by confidence tier (A/B/C), with search.
2. **Ranked candidates**: top 10 drugs with model score, known uses, shared genes and review flags.
3. **Candidate details**: each shared gene shown as Drug → Gene ← Disease, with
   evidence score, supporting records, mechanism of action, sources and limitations.
4. **Sign in**: every page needs an account. There is no sign-up page.
5. **Profile**: change your own username and password.
6. **Accounts** (admin only): create accounts with a temporary password, set roles,
   disable, unlock or reset accounts.
7. **Activity log** (admin only): sign-ins, failures, lockouts and account changes.

When `athar_phase5.json` is present, the candidate page also shows the written
explanation, every claim with its validation status and evidence quote, the
literature, and the overall confidence indicator.

## API

| Method | Path |
| --- | --- |
| GET | `/api/health` |
| GET | `/api/diseases?search=` |
| POST | `/api/predictions` |
| GET | `/api/candidates/{disease_id}__{drug_id}` |
| POST | `/api/auth/login`, `/api/auth/logout`, `/api/auth/change-password`, `/api/auth/change-username` |
| GET | `/api/auth/me` |
| GET, POST, PATCH | `/api/admin/users`, `/api/admin/users/{id}`, `/api/admin/users/{id}/reset-password` (admin) |
| GET | `/api/admin/audit` (admin) |

## Roles

| | User | Admin |
| --- | --- | --- |
| Diseases, rankings, explanations, claims, literature | ✓ | ✓ |
| Change own username and password | ✓ | ✓ |
| Manage accounts | | ✓ |
| Read the activity log | | ✓ |

Drugs and diseases cannot be added from the website: they come from the model
and the knowledge graph, and the website only reads those results.

## Security

- Strict input validation (EFO/MONDO ID format, limit 1–10, candidate ID patterns).
- Passwords hashed with Argon2id; each hash has its own random salt.
- New and reset accounts must replace their temporary password at first sign-in.
- Sessions: random token in an HttpOnly, Secure, SameSite=Strict cookie, 8 hours;
  only its SHA-256 is stored, and sign-out deletes it on the server.
- 5 wrong passwords lock an account for 15 minutes; 20 sign-in attempts per IP per
  5 minutes; one error message for every failed sign-in.
- Roles checked by the API on every request; an admin cannot demote or disable themselves.
- Requests that change data from another origin are refused.
- Audit log of sign-ins and account changes, without passwords.
- CORS restricted to the local frontend.
- `nosniff`, `X-Frame-Options: DENY`, `no-referrer` and `Cache-Control: no-store` on every response.
- Frontend dependencies pinned to exact versions.
- Before deployment: HTTPS, and usage limits on anything that triggers Phase 5 model calls.

## Data issue found

`export_explanations.py` writes `mechanisms_of_action`, `drug_direct_sources` and
`disease_direct_sources` as printed Polars Series text, and long mechanisms are cut
off with "…". The backend cleans the format, but the cut-off text needs a fix in
the Phase 4 export.

## Run

See `ATHAR-web/README.md` for full steps.

```bash
cd ATHAR-web/backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m app.create_admin      # first time only: create the first admin
uvicorn app.main:app --reload --port 8000
```

```bash
cd ATHAR-web/frontend
npm install
npm run dev
```

Open http://localhost:5173.



# Handoff Notes

Current checkpoint:

```text
Data engineering        COMPLETE
Primary transductive split COMPLETE
Leakage checks          COMPLETE
Evaluation harness      COMPLETE



NEXT:
Simple validation baselines → TransE → DistMult → ComplEx → R-GCN
```

Do not:

- regenerate the frozen split unnecessarily
- tune using the test set
- add validation/test INDICATION edges to the training graph
- add OFF_LABEL_USE edges to the primary training graph
- treat every unknown drug-disease pair as a confirmed negative
- commit the raw or processed datasets to GitHub

Keep all experiments reproducible and record:

- graph variant
- random seed
- hyperparameters
- validation MRR
- validation Hits@1 / Hits@3 / Hits@10
- training time
- final selected configuration

---

## Team

ATHAR is a university capstone project developed by the project team under academic supervision.
