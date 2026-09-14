from pathlib import Path
import json
import hashlib
import polars as pl


KEY_COLUMNS = [
    "drug_id",
    "disease_id",
]


def logical_hash(df):

    rows = (
        df
        .select(KEY_COLUMNS)
        .sort(KEY_COLUMNS)
        .iter_rows()
    )

    hasher = hashlib.sha256()

    for drug_id, disease_id in rows:

        line = f"{drug_id}\t{disease_id}\n"

        hasher.update(
            line.encode("utf-8")
        )

    return hasher.hexdigest()


def main():

    project_root = Path(__file__).resolve().parents[2]

    base_dir = (
        project_root
        / "data"
        / "processed"
        / "optimuskg"
    )

    split_dir = (
        base_dir
        / "splits"
        / "transductive"
    )

    master = pl.read_parquet(
        base_dir / "indications.parquet"
    )

    train = pl.read_parquet(
        split_dir / "train.parquet"
    )

    validation = pl.read_parquet(
        split_dir / "validation.parquet"
    )

    test = pl.read_parquet(
        split_dir / "test.parquet"
    )

    print("ATHAR - Validate Indication Splits")
    print("-----------------------------------")

    # ================================================
    # Duplicate checks
    # ================================================

    train_duplicates = (
        train.height
        - train.unique(
            subset=KEY_COLUMNS
        ).height
    )

    validation_duplicates = (
        validation.height
        - validation.unique(
            subset=KEY_COLUMNS
        ).height
    )

    test_duplicates = (
        test.height
        - test.unique(
            subset=KEY_COLUMNS
        ).height
    )

    print("\nDUPLICATES")
    print("----------")

    print(
        f"Train duplicates: "
        f"{train_duplicates:,}"
    )

    print(
        f"Validation duplicates: "
        f"{validation_duplicates:,}"
    )

    print(
        f"Test duplicates: "
        f"{test_duplicates:,}"
    )

    # ================================================
    # Overlap checks
    # ================================================

    train_val_overlap = (
        train
        .select(KEY_COLUMNS)
        .join(
            validation.select(KEY_COLUMNS),
            on=KEY_COLUMNS,
            how="inner"
        )
        .height
    )

    train_test_overlap = (
        train
        .select(KEY_COLUMNS)
        .join(
            test.select(KEY_COLUMNS),
            on=KEY_COLUMNS,
            how="inner"
        )
        .height
    )

    val_test_overlap = (
        validation
        .select(KEY_COLUMNS)
        .join(
            test.select(KEY_COLUMNS),
            on=KEY_COLUMNS,
            how="inner"
        )
        .height
    )

    print("\nOVERLAP CHECK")
    print("-------------")

    print(
        f"Train ∩ Validation: "
        f"{train_val_overlap:,}"
    )

    print(
        f"Train ∩ Test: "
        f"{train_test_overlap:,}"
    )

    print(
        f"Validation ∩ Test: "
        f"{val_test_overlap:,}"
    )

    # ================================================
    # Completeness check
    # ================================================

    combined = (
        pl.concat(
            [
                train,
                validation,
                test
            ]
        )
        .select(KEY_COLUMNS)
        .unique()
    )

    master_keys = (
        master
        .select(KEY_COLUMNS)
        .unique()
    )

    missing_from_splits = (
        master_keys
        .join(
            combined,
            on=KEY_COLUMNS,
            how="anti"
        )
        .height
    )

    unexpected_edges = (
        combined
        .join(
            master_keys,
            on=KEY_COLUMNS,
            how="anti"
        )
        .height
    )

    print("\nCOMPLETENESS")
    print("------------")

    print(
        f"Master INDICATION edges: "
        f"{master_keys.height:,}"
    )

    print(
        f"Combined split edges: "
        f"{combined.height:,}"
    )

    print(
        f"Missing from splits: "
        f"{missing_from_splits:,}"
    )

    print(
        f"Unexpected split edges: "
        f"{unexpected_edges:,}"
    )

    # ================================================
    # Disease training coverage
    # ================================================

    train_per_disease = (
        train
        .group_by("disease_id")
        .len()
    )

    minimum_train_edges = (
        train_per_disease["len"].min()
    )

    master_diseases = (
        master["disease_id"]
        .n_unique()
    )

    train_diseases = (
        train["disease_id"]
        .n_unique()
    )

    print("\nDISEASE COVERAGE")
    print("----------------")

    print(
        f"Master diseases: "
        f"{master_diseases:,}"
    )

    print(
        f"Train diseases: "
        f"{train_diseases:,}"
    )

    print(
        f"Minimum train INDICATION edges "
        f"per represented disease: "
        f"{minimum_train_edges}"
    )

    # ================================================
    # Drug coverage information
    # ================================================

    validation_drugs_not_in_train = (
        validation
        .select("drug_id")
        .unique()
        .join(
            train
            .select("drug_id")
            .unique(),
            on="drug_id",
            how="anti"
        )
    )

    test_drugs_not_in_train = (
        test
        .select("drug_id")
        .unique()
        .join(
            train
            .select("drug_id")
            .unique(),
            on="drug_id",
            how="anti"
        )
    )

    print("\nDRUG COVERAGE")
    print("-------------")

    print(
        "Validation drugs with no INDICATION "
        f"edge in train: "
        f"{validation_drugs_not_in_train.height:,}"
    )

    print(
        "Test drugs with no INDICATION "
        f"edge in train: "
        f"{test_drugs_not_in_train.height:,}"
    )

    print(
        "\nNote: these drugs may still be connected "
        "through Drug-Gene or other training relations."
    )

    # ================================================
    # Logical hashes to freeze the split
    # ================================================

    train_hash = logical_hash(train)
    validation_hash = logical_hash(validation)
    test_hash = logical_hash(test)

    print("\nSPLIT HASHES")
    print("------------")

    print(
        f"Train SHA256: "
        f"{train_hash}"
    )

    print(
        f"Validation SHA256: "
        f"{validation_hash}"
    )

    print(
        f"Test SHA256: "
        f"{test_hash}"
    )

    # ================================================
    # Overall result
    # ================================================

    passed = all(
        [
            train_duplicates == 0,
            validation_duplicates == 0,
            test_duplicates == 0,

            train_val_overlap == 0,
            train_test_overlap == 0,
            val_test_overlap == 0,

            missing_from_splits == 0,
            unexpected_edges == 0,

            master_diseases
            == train_diseases,

            minimum_train_edges >= 1,
        ]
    )

    print("\nFINAL RESULT")
    print("------------")

    if passed:

        print(
            "PASS - Split integrity checks successful."
        )

    else:

        print(
            "FAIL - One or more split checks failed."
        )

    # ================================================
    # Save validation report
    # ================================================

    report = {
        "passed": passed,

        "duplicates": {
            "train": train_duplicates,
            "validation": validation_duplicates,
            "test": test_duplicates,
        },

        "overlaps": {
            "train_validation":
                train_val_overlap,

            "train_test":
                train_test_overlap,

            "validation_test":
                val_test_overlap,
        },

        "master_edges":
            master_keys.height,

        "combined_split_edges":
            combined.height,

        "missing_edges":
            missing_from_splits,

        "unexpected_edges":
            unexpected_edges,

        "master_diseases":
            master_diseases,

        "train_diseases":
            train_diseases,

        "minimum_train_edges_per_disease":
            minimum_train_edges,

        "validation_drugs_without_train_indication":
            validation_drugs_not_in_train.height,

        "test_drugs_without_train_indication":
            test_drugs_not_in_train.height,

        "hashes": {
            "train": train_hash,
            "validation": validation_hash,
            "test": test_hash,
        }
    }

    with open(
        split_dir
        / "split_validation.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=4
        )

    print(
        "\nValidation report saved."
    )


if __name__ == "__main__":
    main()