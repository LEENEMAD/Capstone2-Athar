
# ATHAR - Phase 4: Explainability and Validation

## 1. Overview

Phase 4 provides biological context for drug-repurposing
candidates predicted by ATHAR's final Phase 3 model (the blend).

The system identifies shared genes connecting predicted
drugs and diseases in the OptimusKG knowledge graph,
enriches those connections with available evidence,
and generates structured explanations.

These explanations support research interpretation.
They are not clinical treatment recommendations.

This module does not implement the user interface.

## 2. Phase 3 Inputs

Locked model:
Final blend (v2): R-GCN x3 seeds (0.5) + DistMult x5 seeds (0.3)
+ "similar diseases" rule (0.05), score_005 graph.
Test MRR 0.231. See README_PHASE4.md for details.

Run:
experiments/blends/  (rankings in experiments/blends/rankings/)

Prediction inputs:
- rankings/selected_diseases.csv
- rankings/<disease_id>.csv

The 100 diseases were selected using validation results,
not test results.

Phase 4 processes the top 10 ranked candidates for
each selected disease.

Knowledge graph:
- data/processed/optimuskg/model_graphs/score_005/nodes.parquet
- data/processed/optimuskg/model_graphs/score_005/edges.parquet

Additional biological evidence comes from the
OptimusKG drug-gene and disease-gene datasets.

The locked model and its evaluation results are
not modified during Phase 4.

## 3. Explanation Methodology

### 3.1 Path Extraction

For each predicted drug-disease pair, ATHAR identifies
genes connected to both the drug and disease.

The path structure is:

Drug -> Gene <- Disease

These paths represent shared biological associations.

The extraction uses the same score_005 graph that
was used during model training.

### 3.2 Evidence Enrichment

Extracted paths are enriched with available metadata,
including:

- Gene identifiers, symbols, and names
- Drug-gene relationship types
- Disease-gene relationship types
- Disease-gene evidence scores
- Disease-gene evidence counts
- Available mechanisms of action
- Available source information
- Recorded relationship-conflict flags

Evidence scores describe source-level associations.
They are not probabilities of treatment success.

### 3.3 Explanation Generation

Each candidate explanation contains:

- Drug and disease identifiers and names
- Candidate prediction rank
- Model score (final blend)
- Disease-level validation confidence tier
- Number of training indications
- Shared-gene evidence paths
- Biological evidence and source metadata
- Applicable warnings
- Scientific limitations

Candidates without shared-gene paths still receive
an explanation stating that no matching path was
identified in the selected graph.

### 3.4 Candidate Review

Phase 4 includes additional screening for:

1. Drugs with very few training indications
2. Possible duplicate drug forms
3. Selected diagnostic and imaging-agent names

Possible duplicate forms are identified using
drug-name normalization. These matches require
manual chemical-identity verification.

The diagnostic-agent check is a limited name-based
screen and does not establish therapeutic status.

No candidates are automatically removed or merged.

## 4. Results

| Metric | Result |
| --- | ---: |
| Selected diseases | 100 |
| Candidates explained | 1,000 |
| Candidates with shared-gene paths | 753 |
| Candidates without shared-gene paths | 247 |
| Total biological evidence paths | 4,338 |
| Duplicate evidence paths found | 0 |
| Missing gene IDs or symbols | 0 |
| Missing disease-gene evidence scores | 0 |
| Candidates with 1-2 training indications | 3 |
| Possible duplicate-form groups | 16 |
| Candidate records flagged as possible duplicates | 32 |
| Matches in the initial diagnostic-agent name screen | 0 (v1; not re-run in v2, the screen is not part of the scripts) |
| Automated Phase 4 tests passed | 15 |

These results describe the selected 1,000 candidates,
not the performance of the model on all diseases.

## 5. Python Modules

- extract_paths.py
  Extracts shared-gene paths and candidate summaries.

- enrich_paths.py
  Adds biological evidence and source metadata.

- review_candidates.py
  Identifies possible duplicate drug forms.

- export_explanations.py
  Produces structured JSON explanations and warnings.

- generate_explanations.py
  Generates human-readable text reports from the JSON.

- explanation_loader.py
  Provides reusable functions for retrieving explanations.

## 6. Main Outputs

All outputs are stored under:

experiments/explanations/

Important files:

- all_diseases_summary.csv
- all_diseases_paths.csv
- all_diseases_enriched_paths.csv
- possible_duplicate_drug_forms.csv
- athar_explanations.json

Additional outputs:

- <disease_id>_top10_summary.csv
- <disease_id>_top10_paths.csv
- reports/<disease_id>_<drug_id>.txt

The JSON file contains the structured explanations
for all 1,000 candidates.

The text reports are generated from this JSON.

## 7. Reproducing Phase 4

Run these commands from the ATHAR repository root
with the Python virtual environment activated.

Step 1 - Extract biological paths:

    python src\explanation\extract_paths.py

Step 2 - Enrich biological evidence:

    python src\explanation\enrich_paths.py

Step 3 - Review candidate drug forms:

    python src\explanation\review_candidates.py

Step 4 - Export JSON explanations:

    python src\explanation\export_explanations.py

Step 5 - Generate text reports:

    python src\explanation\generate_explanations.py

Step 6 - Run Phase 4 tests:

    python -m unittest discover -s tests -p "test_phase4.py" -v

These commands require the corresponding Phase 3
ranking files and local knowledge-graph datasets.

No model retraining is required.

## 8. Integration for Other Team Members

The explanation module can be used independently
of the user interface.

Example:

    from src.explanation.explanation_loader import ExplanationLoader

    loader = ExplanationLoader()

    diseases = loader.get_available_diseases()

    candidates = loader.get_disease_candidates("EFO_0000514")

    explanation = loader.get_explanation(
        "EFO_0000514",
        "CHEMBL3137343"
    )

The returned explanation is a Python dictionary.

The interface can display the explanation without
running path extraction or retraining the model.

The JSON file can also be consumed directly by
other application components.

## 9. Scientific Limitations

### Prediction scores

Model (blend) scores are ranking scores, not calibrated
probabilities of treatment success.

Scores should only be compared within the same
disease ranking.

### Validation confidence tiers

Confidence tiers A, B, and C describe the model's
validation performance for a disease.

They do not establish that an individual drug
prediction is clinically reliable.

### Path explanations

Shared-gene paths provide biological context,
but they do not prove that the model used those
specific paths internally.

A shared gene does not establish that a drug
will treat the associated disease.

### Evidence availability

Some paths do not have recorded mechanism-of-action
metadata or complete source information.

Missing metadata does not establish the absence
of a biological mechanism.

### Missing paths

Some predicted candidates have no shared-gene
paths in the selected graph.

This is a limitation of the available graph
and the chosen explanation method.

It does not establish that no biological
relationship exists.

### Training-indication bias

Phase 3 validation showed that drugs with fewer
training indications generally ranked less reliably.

Phase 4 flags candidates with 1-2 training
indications for additional caution.

### Duplicate drug forms

Drug-name normalization identifies possible
duplicate formulations but does not verify
chemical equivalence.

No predictions are merged or removed automatically.

### Diagnostic agents

The diagnostic-agent review uses a limited list
of name patterns.

No matches were found in the initial screen,
but additional drug classification and manual
review may still be necessary.

### Clinical interpretation

ATHAR predictions are research hypotheses.

They require further biological, literature-based,
and experimental validation.

They must not be presented as approved or
clinically validated treatments.

## 10. Validation

Automated tests are located in:

tests/test_phase4.py

The tests cover:

- Candidate and disease counts
- Unique drug-disease pairs
- Shared-gene evidence counts
- Required evidence fields
- Missing-path candidates
- Training-indication warnings
- Duplicate-form warnings
- Scientific limitations
- Report existence
- JSON and text-report consistency

The latest validation completed successfully:

15 tests passed.

The evidence-quality review also found no
duplicate paths, missing gene identifiers,
missing required evidence scores, or invalid
evidence counts.

## 11. Phase 4 Scope

Phase 4 delivers an explainability pipeline,
structured evidence outputs, candidate review
flags, automated tests, and documentation.

The user interface is developed separately
by another team member.

The locked Phase 3 model and test results
remain unchanged.
