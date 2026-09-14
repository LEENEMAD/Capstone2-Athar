from pathlib import Path
import polars as pl


def main():

    project_root = Path(__file__).resolve().parents[2]

    disease_gene_path = (
        project_root
        / "data"
        / "raw"
        / "optimuskg"
        / "edges"
        / "disease_gene.parquet"
    )

    indications_path = (
        project_root
        / "data"
        / "processed"
        / "optimuskg"
        / "indications.parquet"
    )

    print("ATHAR - Disease-Gene Filter Comparison")
    print("---------------------------------------")

    # -------------------------------------------------
    # ATHAR target diseases
    # -------------------------------------------------

    indications = pl.read_parquet(indications_path)

    target_diseases = (
        indications
        .select("disease_id")
        .unique()
    )

    target_ids = target_diseases["disease_id"].to_list()

    total_target_diseases = len(target_ids)

    print(
        f"\nATHAR indication diseases: "
        f"{total_target_diseases:,}"
    )

    # -------------------------------------------------
    # Load only useful Disease-Gene fields
    # -------------------------------------------------

    disease_gene = (
        pl.scan_parquet(disease_gene_path)
        .select(
            [
                pl.col("from").alias("disease_id"),
                pl.col("to").alias("gene_id"),

                pl.col("properties")
                .struct.field("evidence_score")
                .alias("evidence_score"),

                pl.col("properties")
                .struct.field("evidence_count")
                .alias("evidence_count"),
            ]
        )
        .filter(
            pl.col("disease_id").is_in(target_ids)
        )
    )

    # -------------------------------------------------
    # Candidate filters
    # -------------------------------------------------

    filters = [
        (
            "FULL",
            None
        ),
        (
            "SCORE >= 0.01",
            pl.col("evidence_score") >= 0.01
        ),
        (
            "SCORE >= 0.05",
            pl.col("evidence_score") >= 0.05
        ),
        (
            "SCORE >= 0.10",
            pl.col("evidence_score") >= 0.10
        ),
        (
            "EVIDENCE COUNT >= 5",
            pl.col("evidence_count") >= 5
        ),
    ]

    # -------------------------------------------------
    # Compare
    # -------------------------------------------------

    for name, condition in filters:

        current = disease_gene

        if condition is not None:
            current = current.filter(condition)

        basic_stats = (
            current
            .select(
                [
                    pl.len().alias("edges"),

                    pl.col("disease_id")
                    .n_unique()
                    .alias("diseases"),

                    pl.col("gene_id")
                    .n_unique()
                    .alias("genes"),
                ]
            )
            .collect()
        )

        edges = basic_stats["edges"][0]
        diseases = basic_stats["diseases"][0]
        genes = basic_stats["genes"][0]

        missing_diseases = (
            total_target_diseases - diseases
        )

        coverage_percentage = (
            diseases
            / total_target_diseases
            * 100
        )

        # ---------------------------------------------
        # Number of genes available per disease
        # ---------------------------------------------

        per_disease = (
            current
            .group_by("disease_id")
            .agg(
                pl.len().alias("gene_edges")
            )
            .select(
                [
                    pl.col("gene_edges")
                    .mean()
                    .alias("mean"),

                    pl.col("gene_edges")
                    .median()
                    .alias("median"),

                    pl.col("gene_edges")
                    .min()
                    .alias("min"),

                    pl.col("gene_edges")
                    .max()
                    .alias("max"),
                ]
            )
            .collect()
        )

        print("\n" + "=" * 50)
        print(name)
        print("=" * 50)

        print(
            f"Edges: {edges:,}"
        )

        print(
            f"Unique genes: {genes:,}"
        )

        print(
            f"ATHAR diseases covered: "
            f"{diseases:,} / "
            f"{total_target_diseases:,} "
            f"({coverage_percentage:.2f}%)"
        )

        print(
            f"ATHAR diseases with no genes: "
            f"{missing_diseases:,}"
        )

        if diseases > 0:

            print(
                f"Gene edges per disease - "
                f"mean: {per_disease['mean'][0]:.2f}"
            )

            print(
                f"Gene edges per disease - "
                f"median: {per_disease['median'][0]:.2f}"
            )

            print(
                f"Gene edges per disease - "
                f"minimum: {per_disease['min'][0]}"
            )

            print(
                f"Gene edges per disease - "
                f"maximum: {per_disease['max'][0]}"
            )

    print("\nComparison completed.")


if __name__ == "__main__":
    main()