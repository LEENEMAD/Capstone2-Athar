"""
ATHAR Phase 3 - Choose diseases for the Phase 4 hand-off (validation only).

Keeps diseases where the locked model has a track record on validation
and the graph has biology for Phase 4 to explain with, drops listed
near-duplicates, and labels each with a confidence tier. The test set
is never read.

    python -m src.models.select_diseases --run <run-name>

Tiers (from the disease's own validation queries):
    A  median rank <= 20 and at least half of the true drugs in the top 10
    B  median rank <= 60
    C  passes the bar on MRR, but the typical true drug ranked worse than 60
"""

import argparse
from pathlib import Path

import polars as pl

from src.models.common import read_json, resolve_run_dir
from src.models.graph_data import (
    DEFAULT_EXPERIMENT_DIR,
    DEFAULT_PROCESSED_DIR,
    graph_dir,
)

MIN_VALIDATION_QUERIES = 3
MIN_DISEASE_GENES = 50
MIN_MRR = 0.15

# Narrower or broader duplicates of a disease that is already kept.
NEAR_DUPLICATES = {
    "EFO_0000365",    # colorectal adenocarcinoma  -> colorectal neoplasm
    "EFO_0004190",    # open-angle glaucoma        -> glaucoma
    "MONDO_0005149",  # pulmonary hypertension     -> pulmonary arterial hypertension
    "MONDO_0011962",  # endometrial cancer         -> endometrial carcinoma
    "MONDO_0005184",  # pancreatic ductal adeno.   -> pancreatic neoplasm
    "MONDO_0100342",  # malignant glioma           -> glioblastoma multiforme
}


def main(argv=None):

    parser = argparse.ArgumentParser(description="ATHAR Phase 4 disease selection")
    parser.add_argument("--run", help="A training run; uses its validation ranks.")
    parser.add_argument("--ranks-file", help="Validation ranks of another model (e.g. the blend).")
    parser.add_argument("--output-dir", help="Where rankings/selected_diseases.csv goes "
                                             "(default: the run's rankings folder).")
    parser.add_argument("--variant", default="score_005")
    parser.add_argument("--processed-dir", default=str(DEFAULT_PROCESSED_DIR))
    parser.add_argument("--experiment-dir", default=str(DEFAULT_EXPERIMENT_DIR))
    args = parser.parse_args(argv)

    if args.run:
        run_dir = resolve_run_dir(args.run, args.experiment_dir)
        variant = read_json(run_dir / "config.json")["variant"]
        ranks_file = run_dir / "validation_ranks.parquet"
        output_dir = run_dir / "rankings"
    elif args.ranks_file and args.output_dir:
        variant = args.variant
        ranks_file = Path(args.ranks_file)
        output_dir = Path(args.output_dir)
    else:
        raise SystemExit("Pass --run, or --ranks-file with --output-dir.")

    ranks = pl.read_parquet(ranks_file)
    edges = pl.read_parquet(graph_dir(args.processed_dir, variant) / "edges.parquet")

    disease_genes = (
        edges.filter((pl.col("source_type") == "DISEASE") & (pl.col("target_type") == "GENE"))
        .group_by("source_raw_id")
        .len(name="disease_genes")
    )

    per_disease = (
        ranks.group_by("disease_id", "disease_name")
        .agg(
            pl.len().alias("validation_queries"),
            (1.0 / pl.col("filtered_rank")).mean().round(3).alias("validation_MRR"),
            pl.col("filtered_rank").median().alias("median_rank"),
            (pl.col("filtered_rank") <= 10).sum().alias("in_top10"),
        )
        .join(disease_genes, left_on="disease_id", right_on="source_raw_id", how="left")
        .with_columns(pl.col("disease_genes").fill_null(0))
    )

    selected = (
        per_disease.filter(
            (pl.col("validation_queries") >= MIN_VALIDATION_QUERIES)
            & (pl.col("disease_genes") >= MIN_DISEASE_GENES)
            & (pl.col("validation_MRR") >= MIN_MRR)
            & ~pl.col("disease_id").is_in(list(NEAR_DUPLICATES))
        )
        .with_columns(
            pl.when(
                (pl.col("median_rank") <= 20)
                & (pl.col("in_top10") * 2 >= pl.col("validation_queries"))
            )
            .then(pl.lit("A"))
            .when(pl.col("median_rank") <= 60)
            .then(pl.lit("B"))
            .otherwise(pl.lit("C"))
            .alias("confidence_tier")
        )
        .sort(
            "confidence_tier", "validation_MRR", "disease_id",
            descending=[False, True, False],
        )
    )

    output_path = output_dir / "selected_diseases.csv"
    output_path.parent.mkdir(exist_ok=True)
    selected.write_csv(output_path)

    pl.Config.set_tbl_rows(100)
    print(f"Selected {selected.height} diseases "
          f"(validation queries >= {MIN_VALIDATION_QUERIES}, disease genes >= {MIN_DISEASE_GENES}, "
          f"validation MRR >= {MIN_MRR}, {len(NEAR_DUPLICATES)} near-duplicates removed)\n")
    print(selected.group_by("confidence_tier").len().sort("confidence_tier"))
    print(selected)
    print(f"\nSaved: {output_path}")


if __name__ == "__main__":
    main()
