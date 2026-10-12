
from pathlib import Path
import polars as pl

# ATHAR project root
ROOT = Path(__file__).resolve().parents[2]

# Dataset paths
GRAPH_DIR = ROOT / "data/processed/optimuskg/model_graphs/score_005"
GENE_FILE = ROOT / "data/raw/optimuskg/nodes/gene.parquet"

# Load graph data
nodes = pl.read_parquet(GRAPH_DIR / "nodes.parquet")
edges = pl.read_parquet(GRAPH_DIR / "edges.parquet")
genes = pl.read_parquet(GENE_FILE)

print("ATHAR - Phase 4 Explainability")
print("------------------------------")
print(f"Nodes loaded: {nodes.height:,}")
print(f"Edges loaded: {edges.height:,}")
print(f"Gene records loaded: {genes.height:,}")


def extract_shared_gene_paths(drug_id, disease_id):
    """Find shared-gene paths between a drug and a disease."""

    drug_genes = edges.filter(
        (pl.col("source_raw_id") == drug_id)
        & (pl.col("source_type") == "DRUG")
        & (pl.col("target_type") == "GENE")
    )

    disease_genes = edges.filter(
        (pl.col("source_raw_id") == disease_id)
        & (pl.col("source_type") == "DISEASE")
        & (pl.col("target_type") == "GENE")
    )

    shared = drug_genes.join(
        disease_genes,
        on="target_raw_id",
        suffix="_disease"
    )

    gene_info = genes.select(
        pl.col("id").alias("target_raw_id"),
        pl.col("properties").struct.field("symbol").alias("gene_symbol"),
        pl.col("properties").struct.field("name").alias("gene_name")
    )

    return shared.join(
        gene_info,
        on="target_raw_id",
        how="left"
    ).select(
        "target_raw_id",
        "gene_symbol",
        "gene_name",
        pl.col("relation").alias("drug_gene_relation"),
        pl.col("relation_disease").alias("disease_gene_relation")
    )


# Phase 3 locked model ranking directory
RANKINGS_DIR = (
    ROOT
    / "experiments/runs/rgcn_score_005_s42_20260930-161436/rankings"
)


# Load the 50 selected diseases
selected_diseases = pl.read_csv(
    RANKINGS_DIR / "selected_diseases.csv"
)

# Save Phase 4 outputs separately from Phase 3
OUTPUT_DIR = ROOT / "experiments/explanations"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

all_summaries = []
all_paths = []

for disease in selected_diseases.iter_rows(named=True):

    disease_id = disease["disease_id"]
    disease_name = disease["disease_name"]

    rankings = (
        pl.read_csv(RANKINGS_DIR / f"{disease_id}.csv")
        .sort("rank")
        .head(10)
    )

    summary_rows = []
    disease_paths = []

    for candidate in rankings.iter_rows(named=True):

        drug_id = candidate["drug_id"]
        drug_name = candidate["drug_name"]

        paths = extract_shared_gene_paths(
            drug_id,
            disease_id
        )

        summary_rows.append({
            "disease_id": disease_id,
            "disease_name": disease_name,
            "confidence_tier": disease["confidence_tier"],
            "rank": candidate["rank"],
            "rank_all": candidate["rank_all"],
            "drug_id": drug_id,
            "drug_name": drug_name,
            "model_score": candidate["score"],
            "shared_gene_paths": paths.height
        })

        if paths.height > 0:
            paths = paths.with_columns(
                pl.lit(disease_id).alias("disease_id"),
                pl.lit(disease_name).alias("disease_name"),
                pl.lit(drug_id).alias("drug_id"),
                pl.lit(drug_name).alias("drug_name"),
                pl.lit(candidate["rank"]).alias("rank")
            )

            disease_paths.append(paths)

    # Save summary for this disease
    summary = pl.DataFrame(summary_rows)

    summary.write_csv(
        OUTPUT_DIR / f"{disease_id}_top10_summary.csv"
    )

    all_summaries.append(summary)

    # Save detailed paths if any were found
    if disease_paths:
        detailed = pl.concat(disease_paths)

        detailed.write_csv(
            OUTPUT_DIR / f"{disease_id}_top10_paths.csv"
        )

        all_paths.append(detailed)

    print(
        f"Processed: {disease_name} "
        f"({disease_id}) - "
        f"{sum(r['shared_gene_paths'] > 0 for r in summary_rows)}/10 "
        "candidates with paths"
    )

# Combine results from all diseases
combined_summary = pl.concat(all_summaries)

combined_summary.write_csv(
    OUTPUT_DIR / "all_50_diseases_summary.csv"
)

if all_paths:
    combined_paths = pl.concat(all_paths)

    combined_paths.write_csv(
        OUTPUT_DIR / "all_50_diseases_paths.csv"
    )

    print(f"\nTotal shared-gene paths: {combined_paths.height}")

print("\nPHASE 4 EXTRACTION COMPLETE")
print("---------------------------")
print(f"Diseases processed: {selected_diseases.height}")
print(f"Candidates processed: {combined_summary.height}")
print(
    "Candidates with paths:",
    combined_summary.filter(
        pl.col("shared_gene_paths") > 0
    ).height
)
print(f"Results saved to: {OUTPUT_DIR}")
