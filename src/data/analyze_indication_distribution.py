from pathlib import Path
import polars as pl


def main():

    project_root = Path(__file__).resolve().parents[2]

    indication_path = (
        project_root
        / "data"
        / "processed"
        / "optimuskg"
        / "indications.parquet"
    )

    print("ATHAR - Indication Distribution Analysis")
    print("-----------------------------------------")

    df = pl.read_parquet(indication_path)

    # =================================================
    # Basic statistics
    # =================================================

    total_edges = df.height
    unique_drugs = df["drug_id"].n_unique()
    unique_diseases = df["disease_id"].n_unique()

    print("\nBASIC STATISTICS")
    print("----------------")

    print(f"INDICATION edges: {total_edges:,}")
    print(f"Unique drugs: {unique_drugs:,}")
    print(f"Unique diseases: {unique_diseases:,}")

    # =================================================
    # Indications per disease
    # =================================================

    disease_counts = (
        df
        .group_by(
            [
                "disease_id",
                "disease_name"
            ]
        )
        .len()
        .rename(
            {
                "len": "indication_count"
            }
        )
        .sort(
            "indication_count",
            descending=True
        )
    )

    print("\nINDICATIONS PER DISEASE")
    print("-----------------------")

    print(
        f"Minimum: "
        f"{disease_counts['indication_count'].min()}"
    )

    print(
        f"Maximum: "
        f"{disease_counts['indication_count'].max()}"
    )

    print(
        f"Mean: "
        f"{disease_counts['indication_count'].mean():.2f}"
    )

    print(
        f"Median: "
        f"{disease_counts['indication_count'].median():.2f}"
    )

    # =================================================
    # Low-frequency diseases
    # =================================================

    print("\nLOW-FREQUENCY DISEASES")
    print("----------------------")

    for n in [1, 2, 3, 4, 5]:

        count = disease_counts.filter(
            pl.col("indication_count") == n
        ).height

        print(
            f"Diseases with exactly {n} indication(s): "
            f"{count:,}"
        )

    # =================================================
    # Distribution buckets
    # =================================================

    distribution = (
        disease_counts
        .with_columns(

            pl.when(
                pl.col("indication_count") == 1
            )
            .then(pl.lit("1"))

            .when(
                pl.col("indication_count") == 2
            )
            .then(pl.lit("2"))

            .when(
                pl.col("indication_count") <= 5
            )
            .then(pl.lit("3-5"))

            .when(
                pl.col("indication_count") <= 10
            )
            .then(pl.lit("6-10"))

            .when(
                pl.col("indication_count") <= 20
            )
            .then(pl.lit("11-20"))

            .when(
                pl.col("indication_count") <= 50
            )
            .then(pl.lit("21-50"))

            .otherwise(
                pl.lit("51+")
            )
            .alias("group")
        )
        .group_by("group")
        .len()
    )

    print("\nDISEASE DISTRIBUTION")
    print("--------------------")

    groups = [
        "1",
        "2",
        "3-5",
        "6-10",
        "11-20",
        "21-50",
        "51+",
    ]

    for group in groups:

        result = distribution.filter(
            pl.col("group") == group
        )

        count = (
            result["len"][0]
            if result.height > 0
            else 0
        )

        print(
            f"{group} indications: "
            f"{count:,} diseases"
        )

    # =================================================
    # Diseases per drug
    # =================================================

    drug_counts = (
        df
        .group_by(
            [
                "drug_id",
                "drug_name"
            ]
        )
        .len()
        .rename(
            {
                "len": "disease_count"
            }
        )
    )

    print("\nDISEASES PER DRUG")
    print("-----------------")

    print(
        f"Minimum: "
        f"{drug_counts['disease_count'].min()}"
    )

    print(
        f"Maximum: "
        f"{drug_counts['disease_count'].max()}"
    )

    print(
        f"Mean: "
        f"{drug_counts['disease_count'].mean():.2f}"
    )

    print(
        f"Median: "
        f"{drug_counts['disease_count'].median():.2f}"
    )

    # =================================================
    # Top diseases
    # =================================================

    print("\nTOP 15 DISEASES BY INDICATION COUNT")
    print("-----------------------------------")

    for row in (
        disease_counts
        .head(15)
        .iter_rows(named=True)
    ):

        print(
            f"{row['disease_name']}: "
            f"{row['indication_count']}"
        )

    print("\nAnalysis completed.")


if __name__ == "__main__":
    main()