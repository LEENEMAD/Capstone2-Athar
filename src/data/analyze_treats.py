from pathlib import Path
import pandas as pd


def main():

    project_root = Path(__file__).resolve().parents[2]

    treats_path = (
        project_root
        / "data"
        / "processed"
        / "treats_edges.csv"
    )

    print("ATHAR - Treatment Relationship Analysis")
    print("---------------------------------------")

    # Load extracted treatment relationships
    df = pd.read_csv(treats_path)

    # -------------------------------------------------
    # Basic information
    # -------------------------------------------------

    total_edges = len(df)

    unique_compounds = df["compound_id"].nunique()
    unique_diseases = df["disease_id"].nunique()

    duplicate_edges = df.duplicated(
        subset=["compound_id", "disease_id"]
    ).sum()

    print("\nBASIC STATISTICS")
    print("----------------")

    print(f"Total treatment relationships: {total_edges:,}")
    print(f"Unique compounds with treatments: {unique_compounds:,}")
    print(f"Unique diseases with treatments: {unique_diseases:,}")
    print(f"Duplicate treatment relationships: {duplicate_edges:,}")

    # -------------------------------------------------
    # Treatments per disease
    # -------------------------------------------------

    disease_counts = (
        df.groupby(
            ["disease_id", "disease_name"]
        )
        .size()
        .reset_index(name="treatment_count")
        .sort_values(
            "treatment_count",
            ascending=False
        )
    )

    print("\nTREATMENTS PER DISEASE")
    print("----------------------")

    print(
        f"Minimum: {disease_counts['treatment_count'].min()}"
    )

    print(
        f"Maximum: {disease_counts['treatment_count'].max()}"
    )

    print(
        f"Mean: {disease_counts['treatment_count'].mean():.2f}"
    )

    print(
        f"Median: {disease_counts['treatment_count'].median():.2f}"
    )

    # -------------------------------------------------
    # Diseases with very few treatments
    # -------------------------------------------------

    one_treatment = disease_counts[
        disease_counts["treatment_count"] == 1
    ]

    two_treatments = disease_counts[
        disease_counts["treatment_count"] == 2
    ]

    print("\nLOW-FREQUENCY DISEASES")
    print("----------------------")

    print(
        f"Diseases with exactly 1 treatment: "
        f"{len(one_treatment)}"
    )

    print(
        f"Diseases with exactly 2 treatments: "
        f"{len(two_treatments)}"
    )

    # -------------------------------------------------
    # Treatment-count distribution
    # -------------------------------------------------

    def category(count):

        if count == 1:
            return "1"

        elif count == 2:
            return "2"

        elif count <= 5:
            return "3-5"

        elif count <= 10:
            return "6-10"

        elif count <= 20:
            return "11-20"

        else:
            return "21+"

    disease_counts["group"] = (
        disease_counts["treatment_count"].apply(category)
    )

    distribution = (
        disease_counts["group"]
        .value_counts()
        .reindex(
            ["1", "2", "3-5", "6-10", "11-20", "21+"],
            fill_value=0
        )
    )

    print("\nDISEASE DISTRIBUTION")
    print("--------------------")

    for group, count in distribution.items():
        print(
            f"{group} treatments: "
            f"{count} diseases"
        )

    # -------------------------------------------------
    # Compounds
    # -------------------------------------------------

    compound_counts = (
        df.groupby(
            ["compound_id", "compound_name"]
        )
        .size()
        .reset_index(name="disease_count")
        .sort_values(
            "disease_count",
            ascending=False
        )
    )

    print("\nDISEASES TREATED PER COMPOUND")
    print("-----------------------------")

    print(
        f"Minimum: {compound_counts['disease_count'].min()}"
    )

    print(
        f"Maximum: {compound_counts['disease_count'].max()}"
    )

    print(
        f"Mean: {compound_counts['disease_count'].mean():.2f}"
    )

    print(
        f"Median: {compound_counts['disease_count'].median():.2f}"
    )

    # -------------------------------------------------
    # Show highest-frequency diseases
    # -------------------------------------------------

    print("\nTOP 10 DISEASES BY NUMBER OF TREATMENTS")
    print("---------------------------------------")

    for _, row in disease_counts.head(10).iterrows():

        print(
            f"{row['disease_name']}: "
            f"{row['treatment_count']}"
        )

    # -------------------------------------------------
    # Show diseases with one treatment
    # -------------------------------------------------

    print("\nDISEASES WITH ONLY ONE KNOWN TREATMENT")
    print("--------------------------------------")

    if len(one_treatment) == 0:

        print("None")

    else:

        for _, row in one_treatment.iterrows():

            print(
                f"{row['disease_name']} "
                f"({row['disease_id']})"
            )


if __name__ == "__main__":
    main()