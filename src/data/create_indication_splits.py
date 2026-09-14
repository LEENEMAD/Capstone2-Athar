from pathlib import Path
import json
import numpy as np
import polars as pl


RANDOM_SEED = 42

VALIDATION_RATIO = 0.05
TEST_RATIO = 0.05


def main():

    project_root = Path(__file__).resolve().parents[2]

    processed_dir = (
        project_root
        / "data"
        / "processed"
        / "optimuskg"
    )

    raw_dir = (
        project_root
        / "data"
        / "raw"
        / "optimuskg"
    )

    input_path = (
        processed_dir
        / "indications.parquet"
    )

    output_dir = (
        processed_dir
        / "splits"
        / "transductive"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    print("ATHAR - Create Indication Splits")
    print("--------------------------------")

    # =================================================
    # Load INDICATION edges
    # =================================================

    df = (
        pl.read_parquet(input_path)
        .with_row_index("row_id")
    )

    total_edges = df.height

    target_validation = round(
        total_edges * VALIDATION_RATIO
    )

    target_test = round(
        total_edges * TEST_RATIO
    )

    print(
        f"\nTotal INDICATION edges: "
        f"{total_edges:,}"
    )

    print(
        f"Target validation edges: "
        f"{target_validation:,}"
    )

    print(
        f"Target test edges: "
        f"{target_test:,}"
    )

    # =================================================
    # Load auxiliary Drug-Gene connectivity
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
    # Load auxiliary CONTRAINDICATION connectivity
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

    auxiliary_connected_drugs = (
        drug_gene_drugs
        | contraindication_drugs
    )

    print(
        "\nDrugs with auxiliary training connectivity: "
        f"{len(auxiliary_connected_drugs):,}"
    )

    # =================================================
    # Initial counts
    # =================================================

    disease_counts_df = (
        df
        .group_by("disease_id")
        .len()
    )

    drug_counts_df = (
        df
        .group_by("drug_id")
        .len()
    )

    remaining_disease_counts = {
        row["disease_id"]: row["len"]
        for row in disease_counts_df.iter_rows(
            named=True
        )
    }

    remaining_drug_counts = {
        row["drug_id"]: row["len"]
        for row in drug_counts_df.iter_rows(
            named=True
        )
    }

    # Make row lookup efficient
    row_lookup = {
        row["row_id"]: row
        for row in df.select(
            [
                "row_id",
                "drug_id",
                "disease_id",
            ]
        ).iter_rows(named=True)
    }

    rng = np.random.default_rng(
        RANDOM_SEED
    )

    all_row_ids = (
        df["row_id"]
        .to_numpy()
    )

    # =================================================
    # Function deciding whether an edge can be hidden
    # =================================================

    def can_hold_out(row_id):

        row = row_lookup[int(row_id)]

        drug_id = row["drug_id"]
        disease_id = row["disease_id"]

        # Disease must retain at least one
        # INDICATION in training.
        disease_safe = (
            remaining_disease_counts[
                disease_id
            ] > 1
        )

        # Drug is safe if it either:
        # 1. retains another INDICATION in train, or
        # 2. has another biological/safety edge
        #    in the training graph.
        drug_safe = (
            remaining_drug_counts[
                drug_id
            ] > 1
            or
            drug_id
            in auxiliary_connected_drugs
        )

        return disease_safe and drug_safe

    # =================================================
    # Validation
    # =================================================

    shuffled_ids = (
        all_row_ids.copy()
    )

    rng.shuffle(
        shuffled_ids
    )

    validation_ids = set()

    for row_id in shuffled_ids:

        if (
            len(validation_ids)
            >= target_validation
        ):
            break

        if not can_hold_out(row_id):
            continue

        row = row_lookup[int(row_id)]

        validation_ids.add(
            int(row_id)
        )

        remaining_disease_counts[
            row["disease_id"]
        ] -= 1

        remaining_drug_counts[
            row["drug_id"]
        ] -= 1

    # =================================================
    # Test
    # =================================================

    remaining_ids = np.array(
        [
            row_id
            for row_id in all_row_ids
            if int(row_id)
            not in validation_ids
        ]
    )

    rng.shuffle(
        remaining_ids
    )

    test_ids = set()

    for row_id in remaining_ids:

        if (
            len(test_ids)
            >= target_test
        ):
            break

        if not can_hold_out(row_id):
            continue

        row = row_lookup[int(row_id)]

        test_ids.add(
            int(row_id)
        )

        remaining_disease_counts[
            row["disease_id"]
        ] -= 1

        remaining_drug_counts[
            row["drug_id"]
        ] -= 1

    # =================================================
    # Assign split labels
    # =================================================

    validation_list = list(
        validation_ids
    )

    test_list = list(
        test_ids
    )

    split_df = df.with_columns(

        pl.when(
            pl.col("row_id")
            .is_in(validation_list)
        )
        .then(
            pl.lit("validation")
        )

        .when(
            pl.col("row_id")
            .is_in(test_list)
        )
        .then(
            pl.lit("test")
        )

        .otherwise(
            pl.lit("train")
        )
        .alias("split")
    )

    train_df = (
        split_df
        .filter(
            pl.col("split") == "train"
        )
        .drop(
            [
                "row_id",
                "split",
            ]
        )
    )

    validation_df = (
        split_df
        .filter(
            pl.col("split")
            == "validation"
        )
        .drop(
            [
                "row_id",
                "split",
            ]
        )
    )

    test_df = (
        split_df
        .filter(
            pl.col("split") == "test"
        )
        .drop(
            [
                "row_id",
                "split",
            ]
        )
    )

    # =================================================
    # Save
    # =================================================

    train_df.write_parquet(
        output_dir
        / "train.parquet"
    )

    validation_df.write_parquet(
        output_dir
        / "validation.parquet"
    )

    test_df.write_parquet(
        output_dir
        / "test.parquet"
    )

    # =================================================
    # Results
    # =================================================

    print("\nSPLIT RESULTS")
    print("-------------")

    print(
        f"Train:      "
        f"{train_df.height:,} "
        f"({train_df.height / total_edges * 100:.2f}%)"
    )

    print(
        f"Validation: "
        f"{validation_df.height:,} "
        f"({validation_df.height / total_edges * 100:.2f}%)"
    )

    print(
        f"Test:       "
        f"{test_df.height:,} "
        f"({test_df.height / total_edges * 100:.2f}%)"
    )

    print(
        f"\nTotal: "
        f"{train_df.height + validation_df.height + test_df.height:,}"
    )

    # =================================================
    # Disease coverage
    # =================================================

    all_diseases = (
        df["disease_id"]
        .n_unique()
    )

    train_diseases = (
        train_df["disease_id"]
        .n_unique()
    )

    print("\nDISEASE COVERAGE")
    print("----------------")

    print(
        f"All indication diseases: "
        f"{all_diseases:,}"
    )

    print(
        f"Train diseases: "
        f"{train_diseases:,}"
    )

    print(
        "Diseases missing from training: "
        f"{all_diseases - train_diseases:,}"
    )

    # =================================================
    # Manifest
    # =================================================

    manifest = {
        "random_seed":
            RANDOM_SEED,

        "split_type":
            "entity_safe_transductive",

        "validation_ratio":
            VALIDATION_RATIO,

        "test_ratio":
            TEST_RATIO,

        "total_edges":
            total_edges,

        "train_edges":
            train_df.height,

        "validation_edges":
            validation_df.height,

        "test_edges":
            test_df.height,

        "total_diseases":
            all_diseases,

        "train_diseases":
            train_diseases,

        "constraints": {
            "minimum_train_indication_per_disease":
                1,

            "heldout_drug_requires_training_connectivity":
                True,

            "allowed_auxiliary_drug_relations": [
                "drug_gene",
                "contraindication",
            ]
        }
    }

    with open(
        output_dir
        / "split_manifest.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            manifest,
            file,
            indent=4
        )

    print(
        "\nUpdated split manifest saved."
    )


if __name__ == "__main__":
    main()