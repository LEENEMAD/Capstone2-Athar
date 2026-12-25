
from pathlib import Path
import polars as pl

ROOT = Path(__file__).resolve().parents[2]

RAW_EDGES = ROOT / "data/raw/optimuskg/edges"
EXPLANATIONS = ROOT / "experiments/explanations"

# Load the validated Phase 4 paths
paths = pl.read_csv(
    EXPLANATIONS / "all_diseases_paths.csv"
)

# Load original evidence
drug_gene = pl.read_parquet(
    RAW_EDGES / "drug_gene.parquet"
)

disease_gene = pl.read_parquet(
    RAW_EDGES / "disease_gene.parquet"
)

print("ATHAR - Phase 4 Evidence Enrichment")
print("-----------------------------------")
print(f"Original explanation paths: {paths.height:,}")

# Extract drug-gene evidence
drug_evidence = drug_gene.select(
    pl.col("from").alias("drug_id"),
    pl.col("to").alias("target_raw_id"),
    pl.concat_str(
        [pl.lit("DRUG_GENE::"), pl.col("relation")],
    ).alias("raw_drug_gene_relation"),
    pl.col("properties")
      .struct.field("mechanisms_of_action")
      .alias("mechanisms_of_action"),
    pl.col("properties")
      .struct.field("relation_conflict")
      .alias("relation_conflict"),
    pl.col("properties")
      .struct.field("sources")
      .struct.field("direct")
      .alias("drug_direct_sources"),
    pl.col("properties")
      .struct.field("sources")
      .struct.field("indirect")
      .alias("drug_indirect_sources")
)

# Extract disease-gene evidence
disease_evidence = disease_gene.select(
    pl.col("from").alias("disease_id"),
    pl.col("to").alias("target_raw_id"),
    pl.concat_str(
        [pl.lit("DISEASE_GENE::"), pl.col("relation")],
    ).alias("raw_disease_gene_relation"),
    pl.col("properties")
      .struct.field("evidence_score")
      .alias("disease_gene_evidence_score"),
    pl.col("properties")
      .struct.field("evidence_count")
      .alias("disease_gene_evidence_count"),
    pl.col("properties")
      .struct.field("disgenet_score")
      .alias("disgenet_score"),
    pl.col("properties")
      .struct.field("number_of_pmids")
      .alias("number_of_pmids"),
    pl.col("properties")
      .struct.field("sources")
      .struct.field("direct")
      .alias("disease_direct_sources"),
    pl.col("properties")
      .struct.field("sources")
      .struct.field("indirect")
      .alias("disease_indirect_sources")
)

# Attach evidence using the exact relationships
enriched = (
    paths
    .join(
        drug_evidence,
        left_on=[
            "drug_id",
            "target_raw_id",
            "drug_gene_relation"
        ],
        right_on=[
            "drug_id",
            "target_raw_id",
            "raw_drug_gene_relation"
        ],
        how="left"
    )
    .join(
        disease_evidence,
        left_on=[
            "disease_id",
            "target_raw_id",
            "disease_gene_relation"
        ],
        right_on=[
            "disease_id",
            "target_raw_id",
            "raw_disease_gene_relation"
        ],
        how="left"
    )
)

# Check that the joins did not change the path count
if enriched.height != paths.height:
    raise ValueError(
        "Path count changed during enrichment. "
        "Check for duplicate evidence relationships."
    )

# Save a separate enriched dataset
output = EXPLANATIONS / "all_diseases_enriched_paths.csv"


# Convert nested evidence fields into JSON strings for CSV
enriched_csv = enriched.with_columns(
    pl.col(pl.List).list.to_struct
) if False else enriched

import json

nested_columns = [
    name
    for name, dtype in enriched_csv.schema.items()
    if isinstance(dtype, (pl.List, pl.Struct, pl.Array))
]

def to_plain(value):
    # map_elements passes List cells as a pl.Series. json.dumps(default=str)
    # would then store the printed Series repr ("shape: (1,) ...") and cut
    # long strings with "...". Convert to plain Python lists first.
    if isinstance(value, pl.Series):
        return [to_plain(v) for v in value.to_list()]
    if isinstance(value, dict):
        return {k: to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    return value


enriched_csv = enriched_csv.with_columns([
    pl.col(name)
    .map_elements(
        lambda value: json.dumps(to_plain(value), default=str),
        return_dtype=pl.String
    )
    .alias(name)
    for name in nested_columns
])

enriched_csv.write_csv(output)


print(f"Enriched explanation paths: {enriched.height:,}")
print(
    "Paths with disease-gene scores:",
    enriched.filter(
        pl.col("disease_gene_evidence_score").is_not_null()
    ).height
)
print(
    "Paths with drug-gene source information:",
    enriched.filter(
        pl.col("drug_direct_sources").is_not_null()
    ).height
)
print(f"Saved to: {output}")
