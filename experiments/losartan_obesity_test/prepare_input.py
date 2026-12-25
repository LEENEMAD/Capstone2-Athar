
import json
from pathlib import Path
import polars as pl

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = ROOT / "experiments/losartan_obesity_test"
GRAPH = ROOT / "data/processed/optimuskg/model_graphs/score_005"
RAW = ROOT / "data/raw/optimuskg"
RANKING = ROOT / "experiments/blends/rankings"

DISEASE_ID = "EFO_0001073"
DRUG_ID = "CHEMBL191"

def plain(value):
    """Convert Polars values to JSON-compatible Python objects."""
    if isinstance(value, pl.Series):
        return [plain(v) for v in value.to_list()]
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value

print("ATHAR - Losartan / Obesity isolated test")

# 1. Read the original model ranking.
ranking = pl.read_csv(RANKING / f"{DISEASE_ID}.csv")
matches = ranking.filter(pl.col("drug_id") == DRUG_ID)
if matches.height != 1:
    raise ValueError("Expected exactly one Losartan ranking.")

drug = matches.row(0, named=True)

# 2. Read the disease metadata.
diseases = pl.read_csv(RANKING / "selected_diseases.csv")
selected = diseases.filter(pl.col("disease_id") == DISEASE_ID)
if selected.height != 1:
    raise ValueError("Obesity disease metadata not found.")

disease = selected.row(0, named=True)

# 3. Extract shared-gene paths using Phase 4 rules.
edges = pl.read_parquet(GRAPH / "edges.parquet")
genes = pl.read_parquet(RAW / "nodes/gene.parquet")

drug_genes = edges.filter(
    (pl.col("source_raw_id") == DRUG_ID)
    & (pl.col("source_type") == "DRUG")
    & (pl.col("target_type") == "GENE")
)

disease_genes = edges.filter(
    (pl.col("source_raw_id") == DISEASE_ID)
    & (pl.col("source_type") == "DISEASE")
    & (pl.col("target_type") == "GENE")
)

shared = drug_genes.join(
    disease_genes, on="target_raw_id", suffix="_disease"
)

gene_info = genes.select(
    pl.col("id").alias("target_raw_id"),
    pl.col("properties").struct.field("symbol").alias("gene_symbol"),
    pl.col("properties").struct.field("name").alias("gene_name"),
)

paths = shared.join(
    gene_info, on="target_raw_id", how="left"
).select(
    "target_raw_id", "gene_symbol", "gene_name",
    pl.col("relation").alias("drug_gene_relation"),
    pl.col("relation_disease").alias("disease_gene_relation"),
)

print(f"Shared-gene paths found: {paths.height}")

# 4. Enrich evidence using the original raw graph datasets.
drug_raw = pl.read_parquet(RAW / "edges/drug_gene.parquet")
disease_raw = pl.read_parquet(RAW / "edges/disease_gene.parquet")

drug_evidence = drug_raw.select(
    pl.col("from").alias("drug_id"),
    pl.col("to").alias("target_raw_id"),
    pl.concat_str(
        [pl.lit("DRUG_GENE::"), pl.col("relation")]
    ).alias("drug_gene_relation"),
    pl.col("properties").struct.field(
        "mechanisms_of_action"
    ).alias("mechanisms_of_action"),
    pl.col("properties").struct.field(
        "relation_conflict"
    ).alias("relation_conflict"),
    pl.col("properties").struct.field("sources")
      .struct.field("direct").alias("drug_direct_sources"),
).filter(pl.col("drug_id") == DRUG_ID)

disease_evidence = disease_raw.select(
    pl.col("from").alias("disease_id"),
    pl.col("to").alias("target_raw_id"),
    pl.concat_str(
        [pl.lit("DISEASE_GENE::"), pl.col("relation")]
    ).alias("disease_gene_relation"),
    pl.col("properties").struct.field(
        "evidence_score"
    ).alias("disease_gene_evidence_score"),
    pl.col("properties").struct.field(
        "evidence_count"
    ).alias("disease_gene_evidence_count"),
    pl.col("properties").struct.field("sources")
      .struct.field("direct").alias("disease_direct_sources"),
).filter(pl.col("disease_id") == DISEASE_ID)

enriched = (
    paths
    .with_columns(
        pl.lit(DRUG_ID).alias("drug_id"),
        pl.lit(DISEASE_ID).alias("disease_id"),
    )
    .join(
        drug_evidence,
        on=["drug_id", "target_raw_id", "drug_gene_relation"],
        how="left",
    )
    .join(
        disease_evidence,
        on=["disease_id", "target_raw_id", "disease_gene_relation"],
        how="left",
    )
)

if enriched.height != paths.height:
    raise ValueError("Enrichment changed path count.")

# 5. Build the exact Phase 4 candidate structure.
evidence = []
for row in enriched.iter_rows(named=True):
    evidence.append({
        "gene_id": row["target_raw_id"],
        "gene_symbol": row["gene_symbol"],
        "gene_name": row["gene_name"],
        "drug_gene_relation": row["drug_gene_relation"],
        "disease_gene_relation": row["disease_gene_relation"],
        "disease_gene_evidence_score":
            row["disease_gene_evidence_score"],
        "disease_gene_evidence_count":
            row["disease_gene_evidence_count"],
        "mechanisms_of_action":
            plain(row["mechanisms_of_action"]),
        "drug_direct_sources":
            plain(row["drug_direct_sources"]),
        "disease_direct_sources":
            plain(row["disease_direct_sources"]),
        "relation_conflict":
            plain(row["relation_conflict"]),
    })

candidate = {
    "disease_id": DISEASE_ID,
    "disease_name": disease["disease_name"],
    "confidence_tier": disease["confidence_tier"],
    "drug_id": DRUG_ID,
    "drug_name": drug["drug_name"],
    "prediction_rank": int(drug["rank"]),
    "rank_all": int(drug["rank_all"]),
    "model_score": float(drug["score"]),
    "training_indications": int(drug["training_indications"]),
    "indication_history_warning": None,
    "possible_duplicate_form": False,
    "duplicate_review_warning": None,
    "shared_gene_paths": len(evidence),
    "evidence": evidence,
    "limitation": (
        "Shared-gene paths provide biological context, "
        "not proof of clinical effectiveness. Model scores "
        "are not probabilities. This is a research hypothesis."
    ),
}

# 6. Save only the isolated test input.
TEST_DIR.mkdir(parents=True, exist_ok=True)
output = TEST_DIR / "input.json"
output.write_text(
    json.dumps([candidate], indent=2, ensure_ascii=False),
    encoding="utf-8",
)

print(f"Drug: {candidate['drug_name']}")
print(f"Disease: {candidate['disease_name']}")
print(f"Rank: {candidate['prediction_rank']}")
print(f"Evidence paths: {len(evidence)}")
print(f"Saved: {output}")
