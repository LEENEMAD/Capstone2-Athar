from pathlib import Path
import json

import polars as pl


GRAPH_VARIANTS = [
    "full",
    "score_001",
    "score_005",
]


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

    graph_root = (
        processed_dir
        / "model_graphs"
    )

    output_dir = (
        processed_dir
        / "evaluation"
        / "transductive"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    print("ATHAR - Prepare Evaluation Harness")
    print("----------------------------------")

    # =================================================
    # Load approved + non-withdrawn drugs
    # =================================================

    drugs = pl.read_parquet(
        raw_dir
        / "nodes"
        / "drug.parquet"
    )

    eligible_drugs = (
        drugs
        .select(
            [
                pl.col("id")
                .alias("drug_id"),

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
        .filter(
            (pl.col("is_approved") == True)
            &
            (
                (pl.col("has_been_withdrawn") == False)
                |
                (
                    pl.col("has_been_withdrawn")
                    .is_null()
                )
            )
        )
    )

    print("\nCANDIDATE DRUG PREPARATION")
    print("--------------------------")

    print(
        f"Approved + non-withdrawn drugs: "
        f"{eligible_drugs.height:,}"
    )

    # =================================================
    # Find Drug nodes appearing in every graph variant
    # =================================================

    graph_drug_sets = {}

    for variant in GRAPH_VARIANTS:

        nodes = pl.read_parquet(
            graph_root
            / variant
            / "nodes.parquet"
        )

        drug_ids = set(
            nodes
            .filter(
                pl.col("entity_type") == "DRUG"
            )
            ["raw_id"]
            .unique()
            .to_list()
        )

        graph_drug_sets[variant] = drug_ids

        print(
            f"{variant} Drug nodes: "
            f"{len(drug_ids):,}"
        )

    common_graph_drugs = set.intersection(
        *graph_drug_sets.values()
    )

    print(
        "\nDrug nodes common to all graph variants: "
        f"{len(common_graph_drugs):,}"
    )

    # =================================================
    # Final candidate set
    #
    # Candidate must be:
    # - approved
    # - non-withdrawn
    # - present in every graph variant
    # =================================================

    candidate_drugs = (
        eligible_drugs
        .filter(
            pl.col("drug_id")
            .is_in(
                list(common_graph_drugs)
            )
        )
        .select(
            [
                "drug_id",
                "drug_name",

                pl.concat_str(
                    [
                        pl.lit("DRUG::"),
                        pl.col("drug_id"),
                    ]
                )
                .alias("entity_id"),
            ]
        )
        .sort("drug_id")
    )

    print(
        "\nFinal transductive candidate drugs: "
        f"{candidate_drugs.height:,}"
    )

    candidate_drugs.write_parquet(
        output_dir
        / "candidate_drugs.parquet"
    )

    # =================================================
    # Load all known clean INDICATION positives
    # =================================================

    indications = (
        pl.read_parquet(
            processed_dir
            / "indications.parquet"
        )
        .select(
            [
                "drug_id",
                "disease_id",
            ]
        )
        .unique()
    )

    indications.write_parquet(
        output_dir
        / "known_indications.parquet"
    )

    print(
        f"Known INDICATION positives used "
        f"for filtered evaluation: "
        f"{indications.height:,}"
    )

    # =================================================
    # Load frozen validation and test sets
    # =================================================

    validation = pl.read_parquet(
        split_dir
        / "validation.parquet"
    )

    test = pl.read_parquet(
        split_dir
        / "test.parquet"
    )

    candidate_set = set(
        candidate_drugs[
            "drug_id"
        ].to_list()
    )

    # =================================================
    # Ensure every held-out target drug can be ranked
    # =================================================

    validation_target_drugs = set(
        validation[
            "drug_id"
        ].unique().to_list()
    )

    test_target_drugs = set(
        test[
            "drug_id"
        ].unique().to_list()
    )

    missing_validation_drugs = (
        validation_target_drugs
        - candidate_set
    )

    missing_test_drugs = (
        test_target_drugs
        - candidate_set
    )

    print("\nTARGET COVERAGE")
    print("---------------")

    print(
        "Validation target drugs missing "
        f"from candidate set: "
        f"{len(missing_validation_drugs):,}"
    )

    print(
        "Test target drugs missing "
        f"from candidate set: "
        f"{len(missing_test_drugs):,}"
    )

    # =================================================
    # Number of known positive drugs per disease
    # =================================================

    positive_counts = (
        indications
        .group_by("disease_id")
        .agg(
            pl.col("drug_id")
            .n_unique()
            .alias(
                "known_positive_drugs"
            )
        )
    )

    # =================================================
    # Prepare query files
    # =================================================

    def prepare_queries(df, split_name):

        return (
            df
            .select(
                [
                    pl.col("drug_id")
                    .alias("true_drug_id"),

                    "drug_name",

                    "disease_id",

                    "disease_name",
                ]
            )
            .join(
                positive_counts,
                on="disease_id",
                how="left"
            )
            .with_columns(
                [
                    pl.lit(
                        split_name
                    )
                    .alias("split"),

                    pl.concat_str(
                        [
                            pl.lit("DRUG::"),
                            pl.col(
                                "true_drug_id"
                            ),
                        ]
                    )
                    .alias(
                        "true_drug_entity_id"
                    ),

                    pl.concat_str(
                        [
                            pl.lit(
                                "DISEASE::"
                            ),
                            pl.col(
                                "disease_id"
                            ),
                        ]
                    )
                    .alias(
                        "disease_entity_id"
                    ),

                    pl.lit(
                        "DRUG_DISEASE::INDICATION"
                    )
                    .alias("relation"),
                ]
            )
            .select(
                [
                    "split",
                    "true_drug_id",
                    "true_drug_entity_id",
                    "drug_name",
                    "disease_id",
                    "disease_entity_id",
                    "disease_name",
                    "relation",
                    "known_positive_drugs",
                ]
            )
        )

    validation_queries = prepare_queries(
        validation,
        "validation"
    )

    test_queries = prepare_queries(
        test,
        "test"
    )

    validation_queries.write_parquet(
        output_dir
        / "validation_queries.parquet"
    )

    test_queries.write_parquet(
        output_dir
        / "test_queries.parquet"
    )

    # =================================================
    # Evaluation statistics
    # =================================================

    print("\nQUERY STATISTICS")
    print("----------------")

    print(
        f"Validation queries: "
        f"{validation_queries.height:,}"
    )

    print(
        f"Test queries: "
        f"{test_queries.height:,}"
    )

    print(
        "Validation diseases: "
        f"{validation_queries['disease_id'].n_unique():,}"
    )

    print(
        "Test diseases: "
        f"{test_queries['disease_id'].n_unique():,}"
    )

    # =================================================
    # Final check
    # =================================================

    passed = (
        len(
            missing_validation_drugs
        ) == 0
        and
        len(
            missing_test_drugs
        ) == 0
    )

    print("\nFINAL RESULT")
    print("------------")

    if passed:

        print(
            "PASS - Evaluation candidate set "
            "covers every held-out target drug."
        )

    else:

        print(
            "FAIL - Some held-out target drugs "
            "cannot be ranked."
        )

    # =================================================
    # Manifest
    # =================================================

    manifest = {
        "task":
            "drug_indication_link_prediction",

        "prediction_direction":
            "head_prediction",

        "relation":
            "DRUG_DISEASE::INDICATION",

        "protocol":
            "filtered_transductive_ranking",

        "candidate_policy":
            (
                "approved_and_non_withdrawn_drugs_"
                "present_in_all_graph_variants"
            ),

        "candidate_drugs":
            candidate_drugs.height,

        "known_indication_positives":
            indications.height,

        "validation_queries":
            validation_queries.height,

        "test_queries":
            test_queries.height,

        "filtering_policy":
            (
                "remove other known clean INDICATION "
                "positives for the query disease, "
                "while retaining the current target"
            ),

        "primary_metrics": [
            "MRR",
            "Hits@1",
            "Hits@3",
            "Hits@10",
            "Mean Rank",
        ],

        "tie_policy":
            "average_rank",

        "graph_variants": (
            GRAPH_VARIANTS
        ),

        "passed":
            passed,
    }

    with open(
        output_dir
        / "evaluation_manifest.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            manifest,
            file,
            indent=4
        )

    print("\nEvaluation files saved to:")
    print(output_dir)


if __name__ == "__main__":
    main()