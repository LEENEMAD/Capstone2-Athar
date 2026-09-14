from pathlib import Path
import json

import polars as pl


VARIANTS = {
    "full": None,
    "score_001": 0.01,
    "score_005": 0.05,
}


def typed_id(entity_type, column_name):

    return pl.concat_str(
        [
            pl.lit(f"{entity_type}::"),
            pl.col(column_name),
        ]
    )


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

    output_root = (
        processed_dir
        / "model_graphs"
    )

    output_root.mkdir(
        parents=True,
        exist_ok=True
    )

    print("ATHAR - Build Model Graph Variants")
    print("----------------------------------")

    # =================================================
    # Training INDICATION edges
    # =================================================

    train_indications = (
        pl.scan_parquet(
            split_dir / "train.parquet"
        )
        .select(
            [
                pl.col("drug_id")
                .alias("source_raw_id"),

                pl.lit("DRUG")
                .alias("source_type"),

                typed_id(
                    "DRUG",
                    "drug_id"
                )
                .alias("source_id"),

                pl.lit(
                    "DRUG_DISEASE::INDICATION"
                )
                .alias("relation"),

                pl.col("disease_id")
                .alias("target_raw_id"),

                pl.lit("DISEASE")
                .alias("target_type"),

                typed_id(
                    "DISEASE",
                    "disease_id"
                )
                .alias("target_id"),

                pl.lit(False)
                .alias("undirected"),
            ]
        )
    )

    # =================================================
    # Clean CONTRAINDICATION edges
    # =================================================

    contraindications = (
        pl.scan_parquet(
            processed_dir
            / "contraindications.parquet"
        )
        .select(
            [
                pl.col("drug_id")
                .alias("source_raw_id"),

                pl.lit("DRUG")
                .alias("source_type"),

                typed_id(
                    "DRUG",
                    "drug_id"
                )
                .alias("source_id"),

                pl.lit(
                    "DRUG_DISEASE::CONTRAINDICATION"
                )
                .alias("relation"),

                pl.col("disease_id")
                .alias("target_raw_id"),

                pl.lit("DISEASE")
                .alias("target_type"),

                typed_id(
                    "DISEASE",
                    "disease_id"
                )
                .alias("target_id"),

                pl.lit(False)
                .alias("undirected"),
            ]
        )
    )

    # =================================================
    # Clean Drug-Gene edges
    # =================================================

    drug_gene = (
        pl.scan_parquet(
            raw_dir
            / "edges"
            / "drug_gene.parquet"
        )
        .with_columns(

            pl.col("properties")
            .struct.field(
                "relation_conflict"
            )
            .alias(
                "relation_conflict"
            )
        )
        .filter(

            (
                pl.col(
                    "relation_conflict"
                )
                == False
            )

            |

            pl.col(
                "relation_conflict"
            )
            .is_null()
        )
        .select(
            [
                pl.col("from")
                .alias("source_raw_id"),

                pl.lit("DRUG")
                .alias("source_type"),

                typed_id(
                    "DRUG",
                    "from"
                )
                .alias("source_id"),

                pl.concat_str(
                    [
                        pl.lit(
                            "DRUG_GENE::"
                        ),
                        pl.col("relation"),
                    ]
                )
                .alias("relation"),

                pl.col("to")
                .alias("target_raw_id"),

                pl.lit("GENE")
                .alias("target_type"),

                typed_id(
                    "GENE",
                    "to"
                )
                .alias("target_id"),

                pl.col("undirected"),
            ]
        )
    )

    # =================================================
    # Pathway-Gene edges
    # =================================================

    pathway_gene = (
        pl.scan_parquet(
            raw_dir
            / "edges"
            / "pathway_gene.parquet"
        )
        .select(
            [
                pl.col("from")
                .alias("source_raw_id"),

                pl.lit("PATHWAY")
                .alias("source_type"),

                typed_id(
                    "PATHWAY",
                    "from"
                )
                .alias("source_id"),

                pl.lit(
                    "PATHWAY_GENE::INTERACTS_WITH"
                )
                .alias("relation"),

                pl.col("to")
                .alias("target_raw_id"),

                pl.lit("GENE")
                .alias("target_type"),

                typed_id(
                    "GENE",
                    "to"
                )
                .alias("target_id"),

                pl.col("undirected"),
            ]
        )
    )

    # =================================================
    # ATHAR target diseases
    # =================================================

    indication_master = pl.read_parquet(
        processed_dir
        / "indications.parquet"
    )

    target_disease_ids = (
        indication_master[
            "disease_id"
        ]
        .unique()
        .to_list()
    )

    print(
        f"\nTarget diseases: "
        f"{len(target_disease_ids):,}"
    )

    # =================================================
    # Disease-Gene base
    # =================================================

    disease_gene_base = (
        pl.scan_parquet(
            raw_dir
            / "edges"
            / "disease_gene.parquet"
        )
        .select(
            [
                "from",
                "to",
                "undirected",

                pl.col("properties")
                .struct.field(
                    "evidence_score"
                )
                .alias(
                    "evidence_score"
                ),
            ]
        )
        .filter(
            pl.col("from")
            .is_in(
                target_disease_ids
            )
        )
    )

    # =================================================
    # Build graph variants
    # =================================================

    for variant_name, threshold in VARIANTS.items():

        print(
            "\n======================================"
        )

        print(
            f"Building variant: "
            f"{variant_name}"
        )

        print(
            "======================================"
        )

        variant_dir = (
            output_root
            / variant_name
        )

        variant_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        disease_gene = (
            disease_gene_base
        )

        if threshold is not None:

            disease_gene = (
                disease_gene
                .filter(
                    pl.col(
                        "evidence_score"
                    )
                    >= threshold
                )
            )

        disease_gene_edges = (
            disease_gene
            .select(
                [
                    pl.col("from")
                    .alias(
                        "source_raw_id"
                    ),

                    pl.lit("DISEASE")
                    .alias(
                        "source_type"
                    ),

                    typed_id(
                        "DISEASE",
                        "from"
                    )
                    .alias(
                        "source_id"
                    ),

                    pl.lit(
                        "DISEASE_GENE::ASSOCIATED_WITH"
                    )
                    .alias(
                        "relation"
                    ),

                    pl.col("to")
                    .alias(
                        "target_raw_id"
                    ),

                    pl.lit("GENE")
                    .alias(
                        "target_type"
                    ),

                    typed_id(
                        "GENE",
                        "to"
                    )
                    .alias(
                        "target_id"
                    ),

                    pl.col(
                        "undirected"
                    ),
                ]
            )
        )

        # =============================================
        # Combine graph
        # =============================================

        graph = pl.concat(
            [
                train_indications,
                contraindications,
                drug_gene,
                pathway_gene,
                disease_gene_edges,
            ],
            how="vertical_relaxed"
        )

        edge_path = (
            variant_dir
            / "edges.parquet"
        )

        if edge_path.exists():
            edge_path.unlink()

        graph.sink_parquet(
            edge_path
        )

        # =============================================
        # Create node table
        # =============================================

        saved_edges = (
            pl.scan_parquet(
                edge_path
            )
        )

        source_nodes = (
            saved_edges
            .select(
                [
                    pl.col(
                        "source_id"
                    )
                    .alias(
                        "entity_id"
                    ),

                    pl.col(
                        "source_raw_id"
                    )
                    .alias(
                        "raw_id"
                    ),

                    pl.col(
                        "source_type"
                    )
                    .alias(
                        "entity_type"
                    ),
                ]
            )
        )

        target_nodes = (
            saved_edges
            .select(
                [
                    pl.col(
                        "target_id"
                    )
                    .alias(
                        "entity_id"
                    ),

                    pl.col(
                        "target_raw_id"
                    )
                    .alias(
                        "raw_id"
                    ),

                    pl.col(
                        "target_type"
                    )
                    .alias(
                        "entity_type"
                    ),
                ]
            )
        )

        nodes = (
            pl.concat(
                [
                    source_nodes,
                    target_nodes,
                ]
            )
            .unique()
        )

        node_path = (
            variant_dir
            / "nodes.parquet"
        )

        if node_path.exists():
            node_path.unlink()

        nodes.sink_parquet(
            node_path
        )

        # =============================================
        # Statistics
        # =============================================

        edge_stats = (
            pl.scan_parquet(
                edge_path
            )
            .select(
                [
                    pl.len()
                    .alias(
                        "edge_count"
                    ),

                    pl.col(
                        "relation"
                    )
                    .n_unique()
                    .alias(
                        "relation_count"
                    ),
                ]
            )
            .collect()
        )

        node_stats = (
            pl.scan_parquet(
                node_path
            )
            .select(
                [
                    pl.len()
                    .alias(
                        "node_count"
                    ),

                    pl.col(
                        "entity_type"
                    )
                    .n_unique()
                    .alias(
                        "node_type_count"
                    ),
                ]
            )
            .collect()
        )

        relation_counts = (
            pl.scan_parquet(
                edge_path
            )
            .group_by(
                "relation"
            )
            .len()
            .sort(
                "len",
                descending=True
            )
            .collect()
        )

        edge_count = int(
            edge_stats[
                "edge_count"
            ][0]
        )

        relation_count = int(
            edge_stats[
                "relation_count"
            ][0]
        )

        node_count = int(
            node_stats[
                "node_count"
            ][0]
        )

        node_type_count = int(
            node_stats[
                "node_type_count"
            ][0]
        )

        print(
            f"Nodes: "
            f"{node_count:,}"
        )

        print(
            f"Node types: "
            f"{node_type_count:,}"
        )

        print(
            f"Edges: "
            f"{edge_count:,}"
        )

        print(
            f"Relations: "
            f"{relation_count:,}"
        )

        # =============================================
        # Manifest
        # =============================================

        manifest = {
            "variant":
                variant_name,

            "disease_gene_evidence_threshold":
                threshold,

            "target_diseases":
                len(
                    target_disease_ids
                ),

            "nodes":
                node_count,

            "node_types":
                node_type_count,

            "edges":
                edge_count,

            "relations":
                relation_count,

            "includes": [
                "training INDICATION",
                "clean CONTRAINDICATION",
                "clean Drug-Gene",
                "Pathway-Gene",
                "Disease-Gene",
            ],

            "excluded": [
                "validation INDICATION",
                "test INDICATION",
                "OFF_LABEL_USE",
                "conflicted drug-disease edges",
            ],

            "split_random_seed":
                42,
        }

        with open(
            variant_dir
            / "manifest.json",
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(
                manifest,
                file,
                indent=4
            )

        print(
            "\nTop relationship counts:"
        )

        print(
            relation_counts.head(15)
        )

    print(
        "\nAll model graph variants created."
    )


if __name__ == "__main__":
    main()