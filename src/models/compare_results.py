"""
ATHAR Phase 3 - Model Evaluation & Comparison (validation only).

Collects every experiments/runs/*/metrics.json into one leaderboard,
sorted by validation MRR, and saves it as CSV and Markdown.

    python -m src.models.compare_results
"""

import argparse
from pathlib import Path

import polars as pl

from src.models.common import read_json
from src.models.graph_data import DEFAULT_EXPERIMENT_DIR


def collect_runs(experiment_dir):

    rows = []

    for path in sorted(Path(experiment_dir).glob("runs/*/metrics.json")):

        run = read_json(path)
        validation = run["validation"]

        rows.append(
            {
                "run": run["run_name"],
                "model": run["model"],
                "variant": run["variant"],
                "seed": run["seed"],
                "MRR": validation["MRR"],
                "Hits@1": validation["Hits@1"],
                "Hits@3": validation["Hits@3"],
                "Hits@10": validation["Hits@10"],
                "MeanRank": validation["MeanRank"],
                "MedianRank": validation["MedianRank"],
                "best_epoch": run["best_epoch"],
                "minutes": run["training_seconds"] / 60,
                "tested": (path.parent / "test_metrics.json").exists(),
            }
        )

    return pl.DataFrame(rows)


def main(argv=None):

    parser = argparse.ArgumentParser(description="ATHAR validation leaderboard")
    parser.add_argument("--experiment-dir", default=str(DEFAULT_EXPERIMENT_DIR))
    args = parser.parse_args(argv)

    runs = collect_runs(args.experiment_dir)

    if runs.is_empty():
        print("No runs found. Train a model or run the baselines first.")
        return

    leaderboard = runs.sort("MRR", descending=True)

    # Best run per (model, variant): the table for the report.
    best_per_model = (
        leaderboard
        .group_by(["model", "variant"], maintain_order=True)
        .first()
    )

    output_dir = Path(args.experiment_dir)
    leaderboard.write_csv(output_dir / "leaderboard.csv")

    with open(output_dir / "leaderboard.md", "w", encoding="utf-8") as file:
        file.write("# ATHAR validation leaderboard\n\n")
        file.write("Best run per model and graph variant, sorted by validation MRR.\n\n")
        file.write(to_markdown(best_per_model))

    print("ATHAR - Validation Leaderboard")
    print("------------------------------\n")

    with pl.Config(tbl_rows=50, tbl_cols=20, float_precision=4, tbl_width_chars=200):
        print(best_per_model.drop("run", "tested"))

    top = leaderboard.row(0, named=True)

    print(
        f"\nBest so far: {top['model']} on {top['variant']} "
        f"(validation MRR {top['MRR']:.4f}) -> run {top['run']}"
    )
    print(f"\nSaved {output_dir / 'leaderboard.csv'} and leaderboard.md")


def to_markdown(df):

    columns = ["model", "variant", "MRR", "Hits@1", "Hits@3", "Hits@10",
               "MeanRank", "MedianRank", "best_epoch", "minutes", "run"]

    lines = [
        "| " + " | ".join(columns) + " |",
        "|" + "|".join("---" for _ in columns) + "|",
    ]

    for row in df.select(columns).iter_rows():
        cells = [f"{v:.4f}" if isinstance(v, float) else str(v) for v in row]
        lines.append("| " + " | ".join(cells) + " |")

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
