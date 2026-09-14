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

    print("ATHAR - Disease-Gene Evidence Quality Analysis")
    print("-----------------------------------------------")

    # -------------------------------------------------
    # Read lazily because this file contains
    # nearly 10 million relationships
    # -------------------------------------------------

    df = (
        pl.scan_parquet(disease_gene_path)
        .select(
            [
                "from",
                "to",
                "relation",

                pl.col("properties")
                .struct.field("evidence_score")
                .alias("evidence_score"),

                pl.col("properties")
                .struct.field("evidence_count")
                .alias("evidence_count"),

                pl.col("properties")
                .struct.field("number_of_pmids")
                .alias("number_of_pmids"),

                pl.col("properties")
                .struct.field("number_of_snps")
                .alias("number_of_snps"),

                pl.col("properties")
                .struct.field("disgenet_score")
                .alias("disgenet_score"),
            ]
        )
    )

    # -------------------------------------------------
    # Total relationships
    # -------------------------------------------------

    total_edges = (
        df
        .select(pl.len())
        .collect()
        .item()
    )

    print("\nBASIC STATISTICS")
    print("----------------")

    print(
        f"Total disease-gene relationships: "
        f"{total_edges:,}"
    )

    # -------------------------------------------------
    # Coverage
    # -------------------------------------------------

    coverage = (
        df
        .select(
            [
                pl.col("from")
                .n_unique()
                .alias("diseases"),

                pl.col("to")
                .n_unique()
                .alias("genes"),
            ]
        )
        .collect()
    )

    print(
        f"Unique diseases: "
        f"{coverage['diseases'][0]:,}"
    )

    print(
        f"Unique genes: "
        f"{coverage['genes'][0]:,}"
    )

    # -------------------------------------------------
    # Null / available evidence
    # -------------------------------------------------

    evidence_fields = [
        "evidence_score",
        "evidence_count",
        "number_of_pmids",
        "number_of_snps",
        "disgenet_score",
    ]

    print("\nEVIDENCE AVAILABILITY")
    print("---------------------")

    for field in evidence_fields:

        result = (
            df
            .select(
                [
                    pl.col(field)
                    .is_not_null()
                    .sum()
                    .alias("available"),

                    pl.col(field)
                    .is_null()
                    .sum()
                    .alias("missing"),
                ]
            )
            .collect()
        )

        available = result["available"][0]
        missing = result["missing"][0]

        print(
            f"{field}: "
            f"{available:,} available, "
            f"{missing:,} missing"
        )

    # -------------------------------------------------
    # Evidence score statistics
    # -------------------------------------------------

    print("\nEVIDENCE SCORE")
    print("--------------")

    evidence_stats = (
        df
        .select(
            [
                pl.col("evidence_score").min().alias("min"),
                pl.col("evidence_score").max().alias("max"),
                pl.col("evidence_score").mean().alias("mean"),
                pl.col("evidence_score").median().alias("median"),

                pl.col("evidence_score")
                .quantile(0.25)
                .alias("q25"),

                pl.col("evidence_score")
                .quantile(0.50)
                .alias("q50"),

                pl.col("evidence_score")
                .quantile(0.75)
                .alias("q75"),

                pl.col("evidence_score")
                .quantile(0.90)
                .alias("q90"),

                pl.col("evidence_score")
                .quantile(0.95)
                .alias("q95"),
            ]
        )
        .collect()
    )

    for column in evidence_stats.columns:

        print(
            f"{column}: "
            f"{evidence_stats[column][0]}"
        )

    # -------------------------------------------------
    # Evidence count statistics
    # -------------------------------------------------

    print("\nEVIDENCE COUNT")
    print("--------------")

    count_stats = (
        df
        .select(
            [
                pl.col("evidence_count").min().alias("min"),
                pl.col("evidence_count").max().alias("max"),
                pl.col("evidence_count").mean().alias("mean"),
                pl.col("evidence_count").median().alias("median"),

                pl.col("evidence_count")
                .quantile(0.75)
                .alias("q75"),

                pl.col("evidence_count")
                .quantile(0.90)
                .alias("q90"),

                pl.col("evidence_count")
                .quantile(0.95)
                .alias("q95"),
            ]
        )
        .collect()
    )

    for column in count_stats.columns:

        print(
            f"{column}: "
            f"{count_stats[column][0]}"
        )

    # -------------------------------------------------
    # Number of publications
    # -------------------------------------------------

    print("\nPUBMED EVIDENCE")
    print("----------------")

    pmid_stats = (
        df
        .select(
            [
                pl.col("number_of_pmids").min().alias("min"),
                pl.col("number_of_pmids").max().alias("max"),
                pl.col("number_of_pmids").mean().alias("mean"),
                pl.col("number_of_pmids").median().alias("median"),
            ]
        )
        .collect()
    )

    for column in pmid_stats.columns:

        print(
            f"{column}: "
            f"{pmid_stats[column][0]}"
        )

    # -------------------------------------------------
    # Candidate evidence filters
    # -------------------------------------------------

    print("\nCANDIDATE FILTER COUNTS")
    print("-----------------------")

    filters = {
        "Evidence score > 0":
            pl.col("evidence_score") > 0,

        "Evidence score >= 0.01":
            pl.col("evidence_score") >= 0.01,

        "Evidence score >= 0.05":
            pl.col("evidence_score") >= 0.05,

        "Evidence score >= 0.10":
            pl.col("evidence_score") >= 0.10,

        "Evidence count >= 2":
            pl.col("evidence_count") >= 2,

        "Evidence count >= 5":
            pl.col("evidence_count") >= 5,

        "At least 1 PMID":
            pl.col("number_of_pmids") >= 1,
    }

    for name, condition in filters.items():

        count = (
            df
            .filter(condition)
            .select(pl.len())
            .collect()
            .item()
        )

        percentage = (
            count / total_edges * 100
        )

        print(
            f"{name}: "
            f"{count:,} "
            f"({percentage:.2f}%)"
        )

    print("\nAnalysis completed.")


if __name__ == "__main__":
    main()