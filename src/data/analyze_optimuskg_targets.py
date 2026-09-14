from pathlib import Path
import polars as pl


def main():

    project_root = Path(__file__).resolve().parents[2]

    optimuskg_dir = (
        project_root
        / "data"
        / "raw"
        / "optimuskg"
    )

    drug_path = (
        optimuskg_dir
        / "nodes"
        / "drug.parquet"
    )

    disease_path = (
        optimuskg_dir
        / "nodes"
        / "disease.parquet"
    )

    drug_disease_path = (
        optimuskg_dir
        / "edges"
        / "drug_disease.parquet"
    )

    print("ATHAR - OptimusKG Drug-Disease Target Analysis")
    print("------------------------------------------------")

    # =================================================
    # Load files
    # =================================================

    drugs = pl.read_parquet(drug_path)

    diseases = pl.read_parquet(disease_path)

    edges = pl.read_parquet(drug_disease_path)

    # =================================================
    # Extract useful drug properties
    # =================================================

    drugs_clean = drugs.select(
        [
            pl.col("id"),
            pl.col("properties")
            .struct.field("name")
            .alias("drug_name"),

            pl.col("properties")
            .struct.field("is_approved")
            .alias("is_approved"),

            pl.col("properties")
            .struct.field("has_been_withdrawn")
            .alias("has_been_withdrawn"),

            pl.col("properties")
            .struct.field("year_of_first_approval")
            .alias("year_of_first_approval"),
        ]
    )

    diseases_clean = diseases.select(
        [
            pl.col("id"),

            pl.col("properties")
            .struct.field("name")
            .alias("disease_name"),
        ]
    )

    # =================================================
    # Drug statistics
    # =================================================

    total_drugs = drugs_clean.height

    approved_drugs = drugs_clean.filter(
        pl.col("is_approved") == True
    ).height

    withdrawn_drugs = drugs_clean.filter(
        pl.col("has_been_withdrawn") == True
    ).height

    print("\nDRUG STATISTICS")
    print("----------------")

    print(f"Total drugs: {total_drugs:,}")
    print(f"Approved drugs: {approved_drugs:,}")
    print(f"Withdrawn drugs: {withdrawn_drugs:,}")

    # =================================================
    # Relationship counts
    # =================================================

    relation_counts = (
        edges
        .group_by("relation")
        .len()
        .sort("len", descending=True)
    )

    print("\nDRUG-DISEASE RELATIONSHIPS")
    print("--------------------------")

    for row in relation_counts.iter_rows(named=True):

        print(
            f"{row['relation']}: "
            f"{row['len']:,}"
        )

    # =================================================
    # Unique drugs and diseases per relationship
    # =================================================

    coverage = (
        edges
        .group_by("relation")
        .agg(
            [
                pl.col("from")
                .n_unique()
                .alias("unique_drugs"),

                pl.col("to")
                .n_unique()
                .alias("unique_diseases"),
            ]
        )
        .sort("relation")
    )

    print("\nRELATIONSHIP COVERAGE")
    print("---------------------")

    for row in coverage.iter_rows(named=True):

        print(
            f"{row['relation']}: "
            f"{row['unique_drugs']:,} drugs, "
            f"{row['unique_diseases']:,} diseases"
        )

    # =================================================
    # Relation conflicts
    # =================================================

    edges_with_conflict = edges.with_columns(

        pl.col("properties")
        .struct.field("relation_conflict")
        .alias("relation_conflict")
    )

    conflict_count = edges_with_conflict.filter(
        pl.col("relation_conflict") == True
    ).height

    print("\nRELATION CONFLICTS")
    print("------------------")

    print(
        f"Edges marked with relation conflicts: "
        f"{conflict_count:,}"
    )

    # =================================================
    # Exact duplicate edges
    # =================================================

    duplicate_count = (
        edges
        .select(
            [
                "from",
                "to",
                "relation"
            ]
        )
        .is_duplicated()
        .sum()
    )

    print("\nDUPLICATE CHECK")
    print("---------------")

    print(
        f"Duplicate from/to/relation rows: "
        f"{duplicate_count:,}"
    )

    # =================================================
    # Drug-disease pairs with multiple relation labels
    # =================================================

    pair_relations = (
        edges
        .group_by(
            [
                "from",
                "to"
            ]
        )
        .agg(
            pl.col("relation")
            .n_unique()
            .alias("relation_count")
        )
    )

    multi_relation_pairs = pair_relations.filter(
        pl.col("relation_count") > 1
    )

    print("\nMULTI-RELATION PAIRS")
    print("--------------------")

    print(
        "Drug-disease pairs with more than one "
        f"relationship type: {multi_relation_pairs.height:,}"
    )

    # =================================================
    # Join approved-drug status onto edges
    # =================================================

    approved_lookup = drugs_clean.select(
        [
            pl.col("id").alias("drug_id"),
            "drug_name",
            "is_approved",
            "has_been_withdrawn",
        ]
    )

    approved_edges = (
        edges
        .join(
            approved_lookup,
            left_on="from",
            right_on="drug_id",
            how="left"
        )
        .filter(
            pl.col("is_approved") == True
        )
    )

    approved_relation_counts = (
        approved_edges
        .group_by("relation")
        .len()
        .sort("len", descending=True)
    )

    print("\nRELATIONSHIPS FOR APPROVED DRUGS ONLY")
    print("------------------------------------")

    for row in approved_relation_counts.iter_rows(named=True):

        print(
            f"{row['relation']}: "
            f"{row['len']:,}"
        )

    # =================================================
    # Approved, non-withdrawn drugs
    # =================================================

    active_approved_edges = approved_edges.filter(

        (
            pl.col("has_been_withdrawn") == False
        )
        |
        (
            pl.col("has_been_withdrawn").is_null()
        )
    )

    active_counts = (
        active_approved_edges
        .group_by("relation")
        .len()
        .sort("len", descending=True)
    )

    print("\nAPPROVED + NON-WITHDRAWN DRUG RELATIONSHIPS")
    print("------------------------------------------")

    for row in active_counts.iter_rows(named=True):

        print(
            f"{row['relation']}: "
            f"{row['len']:,}"
        )

    # =================================================
    # Source audit
    # =================================================

    source_counts = (
        edges
        .select(
            pl.col("properties")
            .struct.field("sources")
            .struct.field("direct")
            .alias("source")
        )
        .explode("source")
        .drop_nulls()
        .group_by("source")
        .len()
        .sort("len", descending=True)
    )

    print("\nDIRECT SOURCES")
    print("--------------")

    for row in source_counts.iter_rows(named=True):

        print(
            f"{row['source']}: "
            f"{row['len']:,}"
        )

    # =================================================
    # Example indication relationships
    # =================================================

    examples = (
        approved_edges
        .filter(
            pl.col("relation") == "INDICATION"
        )
        .join(
            diseases_clean,
            left_on="to",
            right_on="id",
            how="left"
        )
        .select(
            [
                "from",
                "drug_name",
                "to",
                "disease_name",
                "relation",
            ]
        )
        .head(10)
    )

    print("\nEXAMPLE APPROVED-DRUG INDICATIONS")
    print("---------------------------------")

    print(examples)

    print("\nAnalysis completed.")


if __name__ == "__main__":
    main()