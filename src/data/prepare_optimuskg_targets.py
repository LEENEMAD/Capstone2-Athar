from pathlib import Path
import polars as pl


def main():

    project_root = Path(__file__).resolve().parents[2]

    raw_dir = (
        project_root
        / "data"
        / "raw"
        / "optimuskg"
    )

    output_dir = (
        project_root
        / "data"
        / "processed"
        / "optimuskg"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    drug_path = (
        raw_dir
        / "nodes"
        / "drug.parquet"
    )

    disease_path = (
        raw_dir
        / "nodes"
        / "disease.parquet"
    )

    edge_path = (
        raw_dir
        / "edges"
        / "drug_disease.parquet"
    )

    print("ATHAR - Prepare OptimusKG Target Dataset")
    print("-----------------------------------------")

    # =================================================
    # Load data
    # =================================================

    drugs = pl.read_parquet(drug_path)

    diseases = pl.read_parquet(disease_path)

    edges = pl.read_parquet(edge_path)

    # =================================================
    # Prepare drug lookup
    # =================================================

    drugs_clean = drugs.select(
        [
            pl.col("id").alias("drug_id"),

            pl.col("properties")
            .struct.field("name")
            .alias("drug_name"),

            pl.col("properties")
            .struct.field("is_approved")
            .alias("is_approved"),

            pl.col("properties")
            .struct.field("has_been_withdrawn")
            .alias("has_been_withdrawn"),
        ]
    )

    # =================================================
    # Prepare disease lookup
    # =================================================

    diseases_clean = diseases.select(
        [
            pl.col("id").alias("disease_id"),

            pl.col("properties")
            .struct.field("name")
            .alias("disease_name"),
        ]
    )

    # =================================================
    # Extract conflict flag
    # =================================================

    edges_clean = edges.with_columns(

        pl.col("properties")
        .struct.field("relation_conflict")
        .alias("relation_conflict")
    )

    # =================================================
    # Join names/status
    # =================================================

    edges_clean = (
        edges_clean
        .join(
            drugs_clean,
            left_on="from",
            right_on="drug_id",
            how="left"
        )
        .join(
            diseases_clean,
            left_on="to",
            right_on="disease_id",
            how="left"
        )
    )

    # =================================================
    # Restrict to ATHAR candidate drugs
    # =================================================

    candidate_edges = edges_clean.filter(

        (pl.col("is_approved") == True)

        &

        (
            (pl.col("has_been_withdrawn") == False)
            |
            (pl.col("has_been_withdrawn").is_null())
        )
    )

    print(
        f"\nApproved + non-withdrawn relationships: "
        f"{candidate_edges.height:,}"
    )

    # =================================================
    # Separate conflicting relationships
    # =================================================

    conflicts = candidate_edges.filter(
        pl.col("relation_conflict") == True
    )

    clean_edges = candidate_edges.filter(

        (pl.col("relation_conflict") == False)
        |
        (pl.col("relation_conflict").is_null())
    )

    print(
        f"Conflicted relationships excluded: "
        f"{conflicts.height:,}"
    )

    print(
        f"Clean relationships remaining: "
        f"{clean_edges.height:,}"
    )

    # =================================================
    # Select useful output columns
    # =================================================

    output_columns = [
        pl.col("from").alias("drug_id"),
        "drug_name",

        pl.col("to").alias("disease_id"),
        "disease_name",

        "relation",
        "relation_conflict",
    ]

    clean_edges = clean_edges.select(
        output_columns
    )

    conflicts = conflicts.select(
        output_columns
    )

    # =================================================
    # Separate relation types
    # =================================================

    indications = clean_edges.filter(
        pl.col("relation") == "INDICATION"
    )

    contraindications = clean_edges.filter(
        pl.col("relation") == "CONTRAINDICATION"
    )

    off_label = clean_edges.filter(
        pl.col("relation") == "OFF_LABEL_USE"
    )

    # =================================================
    # Save outputs
    # =================================================

    clean_edges.write_parquet(
        output_dir / "drug_disease_clean.parquet"
    )

    indications.write_parquet(
        output_dir / "indications.parquet"
    )

    contraindications.write_parquet(
        output_dir / "contraindications.parquet"
    )

    off_label.write_parquet(
        output_dir / "off_label_use.parquet"
    )

    conflicts.write_parquet(
        output_dir / "relation_conflicts.parquet"
    )

    # =================================================
    # Summary
    # =================================================

    print("\nFINAL TARGET DATA")
    print("-----------------")

    print(
        f"INDICATION: "
        f"{indications.height:,}"
    )

    print(
        f"CONTRAINDICATION: "
        f"{contraindications.height:,}"
    )

    print(
        f"OFF_LABEL_USE: "
        f"{off_label.height:,}"
    )

    print("\nCOVERAGE")

    print(
        f"Indication drugs: "
        f"{indications['drug_id'].n_unique():,}"
    )

    print(
        f"Indication diseases: "
        f"{indications['disease_id'].n_unique():,}"
    )

    print("\nSaved to:")
    print(output_dir)


if __name__ == "__main__":
    main()