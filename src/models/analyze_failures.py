"""
ATHAR Phase 3 - Where does a model rank the true drug badly? (validation only)

Joins a run's validation ranks with how well-connected each query's drug
and disease are in the training graph, then reports ranking quality per
connectivity bucket and the worst queries. Uses validation ranks only, so
the test set stays untouched.

    python -m src.models.analyze_failures --run <run-name>
"""

import argparse

import polars as pl

from src.models.common import read_json, resolve_run_dir
from src.models.graph_data import (
    DEFAULT_EXPERIMENT_DIR,
    DEFAULT_PROCESSED_DIR,
    graph_dir,
)

INDICATION = "DRUG_DISEASE::INDICATION"
BAD_RANK = 100


def degree_counts(edges, entity_type, relation_filter, name):
    """Count training edges per entity of one type, matching either end."""

    selected = edges.filter(relation_filter)

    ends = pl.concat(
        [
            selected.filter(pl.col("source_type") == entity_type).select(
                pl.col("source_raw_id").alias("raw_id")
            ),
            selected.filter(pl.col("target_type") == entity_type).select(
                pl.col("target_raw_id").alias("raw_id")
            ),
        ]
    )

    return ends.group_by("raw_id").len(name=name)


def bucket(column, edges, labels):
    return pl.col(column).cut(edges, labels=labels, left_closed=True).alias(f"{column}_bucket")


def summarize(ranks, by):
    return (
        ranks.group_by(by)
        .agg(
            pl.len().alias("queries"),
            (1.0 / pl.col("filtered_rank")).mean().round(4).alias("MRR"),
            (pl.col("filtered_rank") <= 10).mean().mul(100).round(1).alias("Hits@10_%"),
            pl.col("filtered_rank").median().alias("median_rank"),
            pl.col("filtered_rank").mean().round(1).alias("mean_rank"),
            (pl.col("filtered_rank") > BAD_RANK).mean().mul(100).round(1).alias(f"rank>{BAD_RANK}_%"),
        )
        .sort(by)
    )


def main(argv=None):

    parser = argparse.ArgumentParser(description="ATHAR failure analysis (validation)")
    parser.add_argument("--run", required=True)
    parser.add_argument("--processed-dir", default=str(DEFAULT_PROCESSED_DIR))
    parser.add_argument("--experiment-dir", default=str(DEFAULT_EXPERIMENT_DIR))
    args = parser.parse_args(argv)

    run_dir = resolve_run_dir(args.run, args.experiment_dir)
    config = read_json(run_dir / "config.json")

    ranks = pl.read_parquet(run_dir / "validation_ranks.parquet")
    edges = pl.read_parquet(graph_dir(args.processed_dir, config["variant"]) / "edges.parquet")

    drug_indications = degree_counts(edges, "DRUG", pl.col("relation") == INDICATION, "drug_train_indications")
    drug_genes = degree_counts(edges, "DRUG", pl.col("target_type") == "GENE", "drug_gene_edges")
    disease_indications = degree_counts(edges, "DISEASE", pl.col("relation") == INDICATION, "disease_train_indications")
    disease_genes = degree_counts(edges, "DISEASE", pl.col("target_type") == "GENE", "disease_gene_edges")

    ranks = (
        ranks.join(drug_indications, left_on="true_drug_id", right_on="raw_id", how="left")
        .join(drug_genes, left_on="true_drug_id", right_on="raw_id", how="left")
        .join(disease_indications, left_on="disease_id", right_on="raw_id", how="left")
        .join(disease_genes, left_on="disease_id", right_on="raw_id", how="left")
        .with_columns(
            pl.col(
                "drug_train_indications", "drug_gene_edges",
                "disease_train_indications", "disease_gene_edges",
            ).fill_null(0)
        )
        .with_columns(
            bucket("drug_train_indications", [1, 3, 10, 30], ["0", "1-2", "3-9", "10-29", "30+"]),
            bucket("drug_gene_edges", [1, 5, 20], ["0", "1-4", "5-19", "20+"]),
            bucket("disease_train_indications", [3, 10, 30], ["1-2", "3-9", "10-29", "30+"]),
            bucket("disease_gene_edges", [1, 50, 500], ["0", "1-49", "50-499", "500+"]),
        )
    )

    output_dir = run_dir / "failure_analysis"
    output_dir.mkdir(exist_ok=True)

    pl.Config.set_tbl_rows(30)
    pl.Config.set_tbl_cols(12)

    print(f"ATHAR - failure analysis, {config['model']} on {config['variant']} (validation)")
    print("-" * 60)

    total = ranks["filtered_rank"].sum()
    tail = ranks.filter(pl.col("filtered_rank") > BAD_RANK)
    print(f"\nQueries: {ranks.height:,}")
    print(f"Ranked worse than {BAD_RANK}: {tail.height:,} ({tail.height / ranks.height:.1%}), "
          f"responsible for {tail['filtered_rank'].sum() / total:.1%} of the summed rank")

    for column in [
        "drug_train_indications", "drug_gene_edges",
        "disease_train_indications", "disease_gene_edges",
    ]:
        table = summarize(ranks, f"{column}_bucket")
        print(f"\nBy {column}:")
        print(table)
        table.write_csv(output_dir / f"by_{column}.csv")

    worst = ranks.sort("filtered_rank", descending=True).select(
        "drug_name", "disease_name", "filtered_rank",
        "drug_train_indications", "drug_gene_edges",
        "disease_train_indications", "disease_gene_edges",
    )
    print("\nWorst 15 queries:")
    print(worst.head(15))
    worst.write_csv(output_dir / "queries_by_rank.csv")

    print(f"\nSaved: {output_dir}")


if __name__ == "__main__":
    main()
