
from pathlib import Path
import json
import polars as pl

ROOT = Path(__file__).resolve().parents[2]

OUTPUT_DIR = ROOT / "experiments/explanations"

RANKINGS_DIR = (
    ROOT
    / "experiments/runs/rgcn_score_005_s42_20260930-161436"
    / "rankings"
)

summary = pl.read_csv(
    OUTPUT_DIR / "all_50_diseases_summary.csv"
)

paths = pl.read_csv(
    OUTPUT_DIR / "all_50_diseases_enriched_paths.csv"
)

duplicate_file = (
    OUTPUT_DIR / "possible_duplicate_drug_forms.csv"
)

duplicate_review = pl.read_csv(duplicate_file)

duplicate_lookup = {
    (row["disease_id"], row["drug_id"])
    for row in duplicate_review.iter_rows(named=True)
}

# ---------------------------------------------------------
# 1. Load training indication counts from Phase 3 rankings
# ---------------------------------------------------------

selected_diseases = pl.read_csv(
    RANKINGS_DIR / "selected_diseases.csv"
)

indication_lookup = {}

for disease_id in selected_diseases["disease_id"].to_list():

    ranking = pl.read_csv(
        RANKINGS_DIR / f"{disease_id}.csv"
    )

    # Phase 4 explains the top 10 candidates per disease
    top_candidates = ranking.sort("rank").head(10)

    for candidate in top_candidates.iter_rows(named=True):

        key = (disease_id, candidate["drug_id"])

        if key in indication_lookup:
            raise ValueError(
                f"Duplicate ranking candidate: {key}"
            )

        indication_lookup[key] = int(
            candidate["training_indications"]
        )

# ---------------------------------------------------------
# 2. Group biological evidence by drug-disease pair
# ---------------------------------------------------------

evidence_lookup = {}

for row in paths.iter_rows(named=True):

    key = (row["disease_id"], row["drug_id"])

    evidence_lookup.setdefault(key, []).append({
        "gene_id": row["target_raw_id"],
        "gene_symbol": row["gene_symbol"],
        "gene_name": row["gene_name"],
        "drug_gene_relation": row["drug_gene_relation"],
        "disease_gene_relation": row["disease_gene_relation"],
        "disease_gene_evidence_score": row[
            "disease_gene_evidence_score"
        ],
        "disease_gene_evidence_count": row[
            "disease_gene_evidence_count"
        ],
        "mechanisms_of_action": (
            json.loads(row["mechanisms_of_action"])
            if row["mechanisms_of_action"] is not None
            else None
        ),
        "drug_direct_sources": (
            json.loads(row["drug_direct_sources"])
            if row["drug_direct_sources"] is not None
            else None
        ),
        "disease_direct_sources": (
            json.loads(row["disease_direct_sources"])
            if row["disease_direct_sources"] is not None
            else None
        ),
        "relation_conflict": row["relation_conflict"]
    })

# ---------------------------------------------------------
# 3. Build structured explanation records
# ---------------------------------------------------------

explanations = []

for candidate in summary.iter_rows(named=True):

    key = (
        candidate["disease_id"],
        candidate["drug_id"]
    )

    if key not in indication_lookup:
        raise ValueError(
            f"Missing training indication count for {key}"
        )

    evidence = evidence_lookup.get(key, [])

    training_indications = indication_lookup[key]

    if training_indications <= 2:
        indication_warning = (
            "This drug has only 1-2 known indications in "
            "the training graph. Phase 3 validation showed "
            "that drugs with few training indications "
            "generally ranked less reliably. Interpret "
            "this candidate with additional caution."
        )
    else:
        indication_warning = None

    explanations.append({
        "disease_id": candidate["disease_id"],
        "disease_name": candidate["disease_name"],
        "confidence_tier": candidate["confidence_tier"],
        "drug_id": candidate["drug_id"],
        "drug_name": candidate["drug_name"],
        "prediction_rank": candidate["rank"],
        "rank_all": candidate["rank_all"],
        "model_score": candidate["model_score"],
        "training_indications": training_indications,
        "indication_history_warning": indication_warning,
        "possible_duplicate_form": key in duplicate_lookup,
        "duplicate_review_warning": (
            "This candidate may represent a different form "
            "of another drug in the same disease ranking. "
            "The match is based on drug-name normalization "
            "only and requires chemical identity review."
            if key in duplicate_lookup
            else None
        ),
        "shared_gene_paths": len(evidence),
        "evidence": evidence,
        "limitation": (
            "Shared-gene paths provide supporting graph "
            "context, not proof of clinical effectiveness "
            "or direct attribution of the R-GCN prediction. "
            "Model scores are not calibrated probabilities "
            "and should only be compared within the same "
            "disease ranking. Confidence tiers describe "
            "disease-level validation performance, not "
            "individual drug reliability."
        )
    })

# ---------------------------------------------------------
# 4. Export JSON
# ---------------------------------------------------------

output_file = OUTPUT_DIR / "athar_explanations.json"

with output_file.open("w", encoding="utf-8") as f:
    json.dump(
        explanations,
        f,
        indent=2,
        ensure_ascii=False
    )

print("ATHAR - Phase 4 JSON Export")
print("---------------------------")

print(f"Candidates exported: {len(explanations)}")

print(
    "Candidates with evidence:",
    sum(bool(x["evidence"]) for x in explanations)
)

print(
    "Total evidence paths:",
    sum(len(x["evidence"]) for x in explanations)
)

print(
    "Low-indication warnings:",
    sum(
        x["indication_history_warning"] is not None
        for x in explanations
    )
)

print(
    "Possible duplicate-form flags:",
    sum(
        x["possible_duplicate_form"]
        for x in explanations
    )
)

print(f"Saved to: {output_file}")
