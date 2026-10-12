
from pathlib import Path
import polars as pl

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "experiments/explanations"

summary = pl.read_csv(
    OUTPUT_DIR / "all_50_diseases_summary.csv"
)

# Name-based screening only.
# These substitutions do not establish chemical equivalence.
salt_pattern = (
    r"\b(HYDROCHLORIDE|HCL|S-MALATE|MESYLATE|"
    r"SODIUM|POTASSIUM|SULFATE|PHOSPHATE|"
    r"ACETATE|TARTRATE)\b"
)

candidates = summary.with_columns(
    pl.col("drug_name")
    .str.to_uppercase()
    .str.replace_all(salt_pattern, "")
    .str.replace_all(r"[^A-Z0-9]", "")
    .alias("normalized_name")
)

duplicate_groups = (
    candidates
    .group_by(["disease_id", "normalized_name"])
    .agg(
        pl.col("drug_id").alias("drug_ids"),
        pl.col("drug_name").alias("drug_names")
    )
    .filter(pl.col("drug_ids").list.len() > 1)
)

# Export one row per candidate to make manual review easier.
duplicate_review = (
    candidates.join(
        duplicate_groups.select(
            ["disease_id", "normalized_name"]
        ),
        on=["disease_id", "normalized_name"],
        how="inner"
    )
    .select([
        "disease_id",
        "disease_name",
        "rank",
        "drug_id",
        "drug_name",
        "normalized_name"
    ])
    .sort(["disease_id", "normalized_name", "rank"])
    .with_columns(
        pl.lit("Possible duplicate form - manual review required")
        .alias("review_status")
    )
)

output_file = OUTPUT_DIR / "possible_duplicate_drug_forms.csv"

duplicate_review.write_csv(output_file)

print("ATHAR - Candidate Review")
print("------------------------")
print(f"Candidates screened: {summary.height}")
print(f"Possible duplicate groups: {duplicate_groups.height}")
print(f"Candidate records flagged: {duplicate_review.height}")
print(f"Saved to: {output_file}")
