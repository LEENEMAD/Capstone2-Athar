from pathlib import Path
import json
import polars as pl


VARIANTS = {
    "full": {
        "disease_gene_edges": 3_982_321,
    },
    "score_001": {
        "disease_gene_edges": 2_241_024,
    },
    "score_005": {
        "disease_gene_edges": 1_198_417,
    },
}

EXPECTED_TRAIN_INDICATIONS = 35_276
EXPECTED_CONTRAINDICATIONS = 9_311

INDICATION_RELATION = "DRUG_DISEASE::INDICATION"
CONTRAINDICATION_RELATION = "DRUG_DISEASE::CONTRAINDICATION"
OFF_LABEL_RELATION = "DRUG_DISEASE::OFF_LABEL_USE"


def typed_drug(value):
    return f"DRUG::{value}"


def typed_disease(value):
    return f"DISEASE::{value}"


def prepare_target_pairs(df):

    return df.select(
        [
            pl.col("drug_id")
            .map_elements(
                typed_drug,
                return_dtype=pl.String
            )
            .alias("source_id"),

            pl.col("disease_id")
            .map_elements(
                typed_disease,
                return_dtype=pl.String
            )
            .alias("target_id"),
        ]
    )


def main():

    project_root = Path(__file__).resolve().parents[2]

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

    print("ATHAR - Validate Model Graphs")
    print("------------------------------")

    # =================================================
    # Load frozen target splits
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

    validation_pairs = prepare_target_pairs(
        validation
    )

    test_pairs = prepare_target_pairs(
        test
    )

    overall_pass = True

    validation_report = {}

    # =================================================
    # Check each graph variant
    # =================================================

    for variant_name, expected in VARIANTS.items():

        print("\n" + "=" * 60)
        print(f"VARIANT: {variant_name}")
        print("=" * 60)

        variant_dir = (
            graph_root
            / variant_name
        )

        edge_path = (
            variant_dir
            / "edges.parquet"
        )

        node_path = (
            variant_dir
            / "nodes.parquet"
        )

        edges = pl.read_parquet(
            edge_path
        )

        nodes = pl.read_parquet(
            node_path
        )

        variant_pass = True

        # =============================================
        # Basic counts
        # =============================================

        print("\nBASIC GRAPH STATISTICS")
        print("----------------------")

        print(
            f"Nodes: {nodes.height:,}"
        )

        print(
            f"Edges: {edges.height:,}"
        )

        relation_count = (
            edges["relation"]
            .n_unique()
        )

        print(
            f"Relations: {relation_count:,}"
        )

        # =============================================
        # Duplicate node IDs
        # =============================================

        duplicate_nodes = (
            nodes.height
            -
            nodes.unique(
                subset=["entity_id"]
            ).height
        )

        print("\nNODE INTEGRITY")
        print("--------------")

        print(
            f"Duplicate entity IDs: "
            f"{duplicate_nodes:,}"
        )

        if duplicate_nodes != 0:
            variant_pass = False

        # =============================================
        # Entity type collision check
        # =============================================

        type_collisions = (
            nodes
            .group_by("entity_id")
            .agg(
                pl.col("entity_type")
                .n_unique()
                .alias("type_count")
            )
            .filter(
                pl.col("type_count") > 1
            )
            .height
        )

        print(
            f"Entity IDs with multiple types: "
            f"{type_collisions:,}"
        )

        if type_collisions != 0:
            variant_pass = False

        # =============================================
        # Dangling edge references
        # =============================================

        node_ids = (
            nodes
            .select("entity_id")
            .unique()
        )

        missing_sources = (
            edges
            .select(
                pl.col("source_id")
                .alias("entity_id")
            )
            .unique()
            .join(
                node_ids,
                on="entity_id",
                how="anti"
            )
            .height
        )

        missing_targets = (
            edges
            .select(
                pl.col("target_id")
                .alias("entity_id")
            )
            .unique()
            .join(
                node_ids,
                on="entity_id",
                how="anti"
            )
            .height
        )

        print(
            f"Missing source nodes: "
            f"{missing_sources:,}"
        )

        print(
            f"Missing target nodes: "
            f"{missing_targets:,}"
        )

        if (
            missing_sources != 0
            or missing_targets != 0
        ):
            variant_pass = False

        # =============================================
        # Exact duplicate triples
        # =============================================

        edge_keys = [
            "source_id",
            "relation",
            "target_id",
        ]

        duplicate_edges = (
            edges.height
            -
            edges.unique(
                subset=edge_keys
            ).height
        )

        print("\nEDGE INTEGRITY")
        print("--------------")

        print(
            f"Duplicate triples: "
            f"{duplicate_edges:,}"
        )

        if duplicate_edges != 0:
            variant_pass = False

        # =============================================
        # Training INDICATION count
        # =============================================

        indication_edges = (
            edges
            .filter(
                pl.col("relation")
                == INDICATION_RELATION
            )
        )

        indication_count = (
            indication_edges.height
        )

        print(
            f"Training INDICATION edges: "
            f"{indication_count:,}"
        )

        if (
            indication_count
            != EXPECTED_TRAIN_INDICATIONS
        ):
            variant_pass = False

        # =============================================
        # CONTRAINDICATION count
        # =============================================

        contraindication_count = (
            edges
            .filter(
                pl.col("relation")
                == CONTRAINDICATION_RELATION
            )
            .height
        )

        print(
            f"CONTRAINDICATION edges: "
            f"{contraindication_count:,}"
        )

        if (
            contraindication_count
            != EXPECTED_CONTRAINDICATIONS
        ):
            variant_pass = False

        # =============================================
        # OFF_LABEL_USE exclusion
        # =============================================

        off_label_count = (
            edges
            .filter(
                pl.col("relation")
                == OFF_LABEL_RELATION
            )
            .height
        )

        print(
            f"OFF_LABEL_USE edges: "
            f"{off_label_count:,}"
        )

        if off_label_count != 0:
            variant_pass = False

        # =============================================
        # Disease-Gene count
        # =============================================

        disease_gene_count = (
            edges
            .filter(
                pl.col("relation")
                == "DISEASE_GENE::ASSOCIATED_WITH"
            )
            .height
        )

        expected_dg = (
            expected["disease_gene_edges"]
        )

        print(
            f"Disease-Gene edges: "
            f"{disease_gene_count:,}"
        )

        print(
            f"Expected Disease-Gene edges: "
            f"{expected_dg:,}"
        )

        if (
            disease_gene_count
            != expected_dg
        ):
            variant_pass = False

        # =============================================
        # Validation leakage
        # =============================================

        graph_indication_pairs = (
            indication_edges
            .select(
                [
                    "source_id",
                    "target_id",
                ]
            )
        )

        validation_leakage = (
            graph_indication_pairs
            .join(
                validation_pairs,
                on=[
                    "source_id",
                    "target_id",
                ],
                how="inner"
            )
            .height
        )

        test_leakage = (
            graph_indication_pairs
            .join(
                test_pairs,
                on=[
                    "source_id",
                    "target_id",
                ],
                how="inner"
            )
            .height
        )

        print("\nLEAKAGE CHECK")
        print("-------------")

        print(
            "Validation INDICATION edges "
            f"found in training graph: "
            f"{validation_leakage:,}"
        )

        print(
            "Test INDICATION edges "
            f"found in training graph: "
            f"{test_leakage:,}"
        )

        if (
            validation_leakage != 0
            or test_leakage != 0
        ):
            variant_pass = False

        # =============================================
        # Held-out entity representation
        # =============================================

        validation_drugs = (
            validation_pairs
            .select(
                pl.col("source_id")
                .alias("entity_id")
            )
            .unique()
        )

        validation_diseases = (
            validation_pairs
            .select(
                pl.col("target_id")
                .alias("entity_id")
            )
            .unique()
        )

        test_drugs = (
            test_pairs
            .select(
                pl.col("source_id")
                .alias("entity_id")
            )
            .unique()
        )

        test_diseases = (
            test_pairs
            .select(
                pl.col("target_id")
                .alias("entity_id")
            )
            .unique()
        )

        missing_validation_drugs = (
            validation_drugs
            .join(
                node_ids,
                on="entity_id",
                how="anti"
            )
            .height
        )

        missing_validation_diseases = (
            validation_diseases
            .join(
                node_ids,
                on="entity_id",
                how="anti"
            )
            .height
        )

        missing_test_drugs = (
            test_drugs
            .join(
                node_ids,
                on="entity_id",
                how="anti"
            )
            .height
        )

        missing_test_diseases = (
            test_diseases
            .join(
                node_ids,
                on="entity_id",
                how="anti"
            )
            .height
        )

        print("\nHELD-OUT ENTITY COVERAGE")
        print("------------------------")

        print(
            "Missing validation drugs: "
            f"{missing_validation_drugs:,}"
        )

        print(
            "Missing validation diseases: "
            f"{missing_validation_diseases:,}"
        )

        print(
            "Missing test drugs: "
            f"{missing_test_drugs:,}"
        )

        print(
            "Missing test diseases: "
            f"{missing_test_diseases:,}"
        )

        if any(
            [
                missing_validation_drugs,
                missing_validation_diseases,
                missing_test_drugs,
                missing_test_diseases,
            ]
        ):
            variant_pass = False

        # =============================================
        # Variant result
        # =============================================

        print("\nVARIANT RESULT")
        print("--------------")

        if variant_pass:

            print(
                "PASS - Graph integrity and "
                "leakage checks successful."
            )

        else:

            print(
                "FAIL - Graph requires review."
            )

        if not variant_pass:
            overall_pass = False

        validation_report[
            variant_name
        ] = {
            "passed":
                variant_pass,

            "nodes":
                nodes.height,

            "edges":
                edges.height,

            "relations":
                relation_count,

            "duplicate_nodes":
                duplicate_nodes,

            "type_collisions":
                type_collisions,

            "missing_sources":
                missing_sources,

            "missing_targets":
                missing_targets,

            "duplicate_triples":
                duplicate_edges,

            "train_indications":
                indication_count,

            "contraindications":
                contraindication_count,

            "off_label_edges":
                off_label_count,

            "disease_gene_edges":
                disease_gene_count,

            "validation_leakage":
                validation_leakage,

            "test_leakage":
                test_leakage,

            "missing_validation_drugs":
                missing_validation_drugs,

            "missing_validation_diseases":
                missing_validation_diseases,

            "missing_test_drugs":
                missing_test_drugs,

            "missing_test_diseases":
                missing_test_diseases,
        }

    # =================================================
    # Overall report
    # =================================================

    print("\n" + "=" * 60)
    print("FINAL RESULT")
    print("=" * 60)

    if overall_pass:

        print(
            "PASS - All model graph variants are valid "
            "and leakage-free."
        )

    else:

        print(
            "FAIL - At least one graph variant "
            "requires review."
        )

    output_path = (
        graph_root
        / "validation_report.json"
    )

    with open(
        output_path,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            {
                "overall_pass":
                    overall_pass,

                "variants":
                    validation_report,
            },
            file,
            indent=4
        )

    print(
        "\nValidation report saved to:"
    )

    print(
        output_path
    )


if __name__ == "__main__":
    main()