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

    processed_dir = (
        project_root
        / "data"
        / "processed"
        / "optimuskg"
    )

    split_dir = (
        processed_dir
        / "splits"
        / "transductive"
    )

    print("ATHAR - Held-Out Drug Connectivity Check")
    print("-----------------------------------------")

    # =================================================
    # Load split files
    # =================================================

    train = pl.read_parquet(
        split_dir / "train.parquet"
    )

    validation = pl.read_parquet(
        split_dir / "validation.parquet"
    )

    test = pl.read_parquet(
        split_dir / "test.parquet"
    )

    # =================================================
    # Drugs appearing in training INDICATION edges
    # =================================================

    train_drugs = set(
        train["drug_id"].unique().to_list()
    )

    validation_drugs = set(
        validation["drug_id"].unique().to_list()
    )

    test_drugs = set(
        test["drug_id"].unique().to_list()
    )

    validation_without_train_indication = (
        validation_drugs - train_drugs
    )

    test_without_train_indication = (
        test_drugs - train_drugs
    )

    print("\nWITHOUT TRAIN INDICATION")
    print("------------------------")

    print(
        "Validation drugs: "
        f"{len(validation_without_train_indication):,}"
    )

    print(
        "Test drugs: "
        f"{len(test_without_train_indication):,}"
    )

    # =================================================
    # Clean Drug-Gene relationships
    # =================================================

    drug_gene = pl.read_parquet(
        raw_dir
        / "edges"
        / "drug_gene.parquet"
    )

    drug_gene = drug_gene.with_columns(

        pl.col("properties")
        .struct.field("relation_conflict")
        .alias("relation_conflict")
    )

    drug_gene_clean = drug_gene.filter(

        (pl.col("relation_conflict") == False)
        |
        (pl.col("relation_conflict").is_null())
    )

    drug_gene_drugs = set(
        drug_gene_clean["from"]
        .unique()
        .to_list()
    )

    # =================================================
    # Clean contraindication relationships
    # =================================================

    contraindications = pl.read_parquet(
        processed_dir
        / "contraindications.parquet"
    )

    contraindication_drugs = set(
        contraindications["drug_id"]
        .unique()
        .to_list()
    )

    # =================================================
    # Training graph connectivity
    # =================================================

    connected_training_drugs = (
        train_drugs
        | drug_gene_drugs
        | contraindication_drugs
    )

    # =================================================
    # Validation analysis
    # =================================================

    validation_connected_gene = (
        validation_without_train_indication
        & drug_gene_drugs
    )

    validation_connected_contra = (
        validation_without_train_indication
        & contraindication_drugs
    )

    validation_disconnected = (
        validation_without_train_indication
        - connected_training_drugs
    )

    # =================================================
    # Test analysis
    # =================================================

    test_connected_gene = (
        test_without_train_indication
        & drug_gene_drugs
    )

    test_connected_contra = (
        test_without_train_indication
        & contraindication_drugs
    )

    test_disconnected = (
        test_without_train_indication
        - connected_training_drugs
    )

    # =================================================
    # Results
    # =================================================

    print("\nVALIDATION DRUG CONNECTIVITY")
    print("----------------------------")

    print(
        "Connected through Drug-Gene: "
        f"{len(validation_connected_gene):,}"
    )

    print(
        "Connected through CONTRAINDICATION: "
        f"{len(validation_connected_contra):,}"
    )

    print(
        "Completely disconnected from training graph: "
        f"{len(validation_disconnected):,}"
    )

    print("\nTEST DRUG CONNECTIVITY")
    print("----------------------")

    print(
        "Connected through Drug-Gene: "
        f"{len(test_connected_gene):,}"
    )

    print(
        "Connected through CONTRAINDICATION: "
        f"{len(test_connected_contra):,}"
    )

    print(
        "Completely disconnected from training graph: "
        f"{len(test_disconnected):,}"
    )

    # =================================================
    # Display disconnected drugs
    # =================================================

    if validation_disconnected:

        print("\nDISCONNECTED VALIDATION DRUGS")
        print("-----------------------------")

        disconnected = (
            validation
            .filter(
                pl.col("drug_id").is_in(
                    list(validation_disconnected)
                )
            )
            .select(
                [
                    "drug_id",
                    "drug_name"
                ]
            )
            .unique()
        )

        print(disconnected)

    if test_disconnected:

        print("\nDISCONNECTED TEST DRUGS")
        print("-----------------------")

        disconnected = (
            test
            .filter(
                pl.col("drug_id").is_in(
                    list(test_disconnected)
                )
            )
            .select(
                [
                    "drug_id",
                    "drug_name"
                ]
            )
            .unique()
        )

        print(disconnected)

    # =================================================
    # Final result
    # =================================================

    print("\nFINAL RESULT")
    print("------------")

    if (
        len(validation_disconnected) == 0
        and
        len(test_disconnected) == 0
    ):

        print(
            "PASS - All held-out drugs are represented "
            "elsewhere in the training graph."
        )

    else:

        print(
            "REVIEW REQUIRED - Some held-out drugs have "
            "no usable training-graph relationships."
        )


if __name__ == "__main__":
    main()