# ATHAR — An AI Co-Scientist for Drug Repurposing

**ATHAR** ranks approved drugs as candidates for new medical uses by predicting
missing `Drug --[INDICATION]--> Disease` links in a biomedical knowledge graph,
then explains each candidate with graph evidence and literature-checked claims.

> **Research use only.** ATHAR is a university capstone project. It does not provide
> medical advice, diagnosis or treatment recommendations.

---

## Team

| Member | GitHub |
| --- | --- |
| Leen Emad | [@LEENEMAD](https://github.com/LEENEMAD) |
| Sama Arrabi | [@sama-arr](https://github.com/sama-arr) |
| Rama Al-Shomali | [@ramashomali29-hub](https://github.com/ramashomali29-hub) |

Capstone 2 project, developed under academic supervision.

---

## How it works

```text
OptimusKG knowledge graph
        │
        ▼
Phase 2  Data engineering ── clean targets, frozen leakage-free split, graph variants
        │
        ▼
Phase 3  Link prediction ─── baselines → TransE / DistMult / ComplEx / R-GCN → final blend
        │
        ▼
Phase 4  Explanations ────── Drug → Gene ← Disease evidence paths for the top-10 candidates
        │
        ▼
Phase 5  Claim validation ── language-model claims checked against the graph and PubMed
        │
        ▼
ATHAR-web                    React + FastAPI interface for researchers
```

## Results at a glance

**Prediction (Phase 3).** Filtered ranking of 3,700 approved drugs per disease, 1,960 test queries.

| Model | Validation MRR | Validation Hits@10 | Test MRR | Test Hits@10 |
| --- | ---: | ---: | ---: | ---: |
| Random baseline | 0.004 | 0.5% | | |
| Popularity baseline | 0.042 | 8.6% | | |
| TransE | 0.073 | 14.0% | | |
| ComplEx | 0.140 | 27.6% | | |
| DistMult | 0.142 | 28.2% | | |
| R-GCN | 0.152 | 29.7% | 0.144 | 28.6% |
| **Final blend** (R-GCN ×3 + DistMult ×5 + similar-diseases rule) | | | **0.231** | **39.3%** |

Full leaderboard: [`experiments/leaderboard.md`](experiments/leaderboard.md).
Write-up: [`docs/reports/Phase3_Model_Results.docx`](docs/reports/Phase3_Model_Results.docx).

**Explanations (Phase 4–5).** 100 diseases × top-10 candidates = 1,000 explained
candidates; 520 have Phase 5 validated claims (release audit:
[`experiments/release_audit/athar_release_audit.md`](experiments/release_audit/athar_release_audit.md)).
Two clinicians independently graded the same 60 accepted claims: reviewer 1 found
10 of 55 wrongly accepted (18.2%), reviewer 2 found 8 of 60 (13.3%), with 61.8%
agreement (Cohen's kappa 0.43). ATHAR therefore reports a false-acceptance range of
**13–18%**; see [`experiments/phase5/audit/README.md`](experiments/phase5/audit/README.md)
for how these figures are counted. The reviewers' graded sheets are in the same folder
(`ATHAR_Review_reviewer1.xlsx`, `ATHAR_Review_reviewer2.xlsx`).

---

## Repository structure

```text
.
├── src/
│   ├── data/            Phase 2: target preparation, frozen split, model graphs, validation
│   ├── graph/           Graph loading and integrity checks (OptimusKG, Hetionet)
│   ├── evaluation/      Evaluation harness and ranking metrics
│   ├── models/          Phase 3: baselines, KGE models, R-GCN, blend, ranking
│   ├── explanation/     Phase 4: evidence path extraction and export
│   └── phase5/          Phase 5: claim generation, verification, audits, security eval
├── tests/               Unit and regression tests for the pipeline
├── ATHAR-web/
│   ├── backend/         FastAPI app (auth, roles, audit log) + its tests
│   └── frontend/        React (Vite) interface
├── experiments/         Run configs, metrics, rankings, explanations and audit results
├── tools/
│   ├── athar_release_check.py   Release consistency audit
│   └── audit_replay/            Phase 5 safeguard replay on the first claim audit
├── scripts/             Environment check, Phase 5 batch runner, smoke test
├── docs/                Reports, phase hand-off and development notes
├── data/                Raw and processed data (not committed, see below)
├── notebooks/
├── requirements.txt
└── .env.example
```

---

## Setup

### 1. Clone and install

```bash
git clone https://github.com/LEENEMAD/Capstone2-Athar.git
cd Capstone2-Athar
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python scripts/check_environment.py
```

### 2. Get the data

The raw OptimusKG files are large and are **not stored in GitHub**. Place them in:

```text
data/raw/optimuskg/
├── nodes/  drug.parquet  disease.parquet  gene.parquet  pathway.parquet
└── edges/  drug_disease.parquet  drug_gene.parquet  disease_gene.parquet  pathway_gene.parquet
```

`src/data/download_optimuskg.py` can fetch them.

### 3. Configure Phase 5 (optional)

```bash
cp .env.example .env    # then set NCBI_EMAIL; defaults to a local Ollama model
```

### 4. Run the tests

```bash
pip install pytest
python -m pytest tests -q
cd ATHAR-web/backend && python -m pytest -q
```

---

## Reproducing the pipeline

Run from the repository root.

**Phase 2: data engineering** (validation scripts must print `PASS`):

```bash
python src/graph/inspect_optimuskg.py
python src/data/analyze_optimuskg_targets.py
python src/data/prepare_optimuskg_targets.py
python src/data/analyze_disease_gene_quality.py
python src/data/compare_disease_gene_filters.py
python src/data/analyze_indication_distribution.py
python src/data/create_indication_splits.py
python src/data/validate_indication_splits.py
python src/data/check_heldout_drug_connectivity.py
python src/data/build_model_graphs.py
python src/data/validate_model_graphs.py
python src/evaluation/prepare_evaluation_harness.py
python src/evaluation/ranking_metrics.py
```

**Phase 3: models.** See [`src/models/README.md`](src/models/README.md). Rank any disease with the final blend:

```bash
python -m src.models.blend rank --disease "<name or id>"
```

**Phase 4: explanations.** See [`src/explanation/README.md`](src/explanation/README.md).

**Phase 5: claim validation.** See [`src/phase5/README.md`](src/phase5/README.md).

```bash
python -m src.phase5.run --disease EFO_0000514 --limit 3   # pilot
python -m src.phase5.run --all
```

---

## Data and evaluation design

### Target dataset

Candidates are restricted to approved, non-withdrawn drugs; conflicted
drug-disease edges are excluded.

| Relation | Clean count | Use |
| --- | ---: | --- |
| INDICATION | 39,196 | Prediction target (3,366 drugs, 2,191 diseases) |
| CONTRAINDICATION | 9,311 | Separate safety relation in the graph |
| OFF_LABEL_USE | 679 | Excluded from training; kept for repurposing evaluation |

### Frozen transductive split (seed 42)

| Split | Edges | Share |
| --- | ---: | ---: |
| Train | 35,276 | 90% |
| Validation | 1,960 | 5% |
| Test | 1,960 | 5% |

Every disease stays represented in training, every held-out drug stays
connected, and validation/test edges are absent from the training graph.

```text
Train SHA256       70b70d1fa88a6572b2492993980426e27efa03c928a0eabd1029ede5b6939385
Validation SHA256  ef2259a156984fc51e379bb9156fa30c6bd21975f3049f8b74e62eba2143160e
Test SHA256        0022e447d4c2cc2d0cf286fd8bb85d867045c0cac1d1d5c51d35bfca5eb3eae8
```

### Graph variants

Three disease-gene evidence thresholds were compared experimentally. All share the
same split and pass duplicate, dangling-edge and leakage checks.

| Variant | Nodes | Edges | Disease-Gene edges |
| --- | ---: | ---: | ---: |
| `full` | 45,239 | 4,110,494 | 3,982,321 |
| `score_001` | 40,606 | 2,369,197 | 2,241,024 |
| `score_005` (selected) | 35,581 | 1,326,590 | 1,198,417 |

### Metrics

Filtered ranking over 3,700 candidate drugs: MRR, Hits@1/3/10, mean and median
rank, with average-rank tie handling. Models and variants were selected on
validation only; the test set use is disclosed in
[`docs/Phase3_to_Phase4_Handoff.md`](docs/Phase3_to_Phase4_Handoff.md).

Hetionet was used for the initial feasibility study (47,031 nodes, 2.25M edges)
before OptimusKG was chosen for its richer drug-disease supervision.

---

## Web application (ATHAR-web)

A researcher picks one of the 100 explained diseases, reviews the top-10 ranked
candidates, and inspects each candidate's shared-gene evidence, validated claims,
literature and confidence level. It includes sign-in with Argon2id password
hashing, admin and user roles, account lockout, an activity log, and strict input
validation. The app only reads model outputs; it never retrains the model.

```bash
cd ATHAR-web/backend
pip install -r requirements.txt
python -m app.create_admin          # first time only
uvicorn app.main:app --reload --port 8000

cd ATHAR-web/frontend
npm install
npm run dev                          # http://localhost:5173
```

Full details: [`ATHAR-web/README.md`](ATHAR-web/README.md).

---

## Limitations

- Predictions are hypotheses for research triage, not clinical evidence.
- An unknown drug-disease pair is not a confirmed negative.
- Phase 5 claim validation reduces but does not eliminate wrongly accepted claims.
