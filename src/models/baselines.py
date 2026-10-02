"""
ATHAR Phase 3 - simple validation baselines.

    random      uniform random score per (disease, drug)
    popularity  number of training INDICATION edges of the drug
    degree      total degree of the drug in the training graph

Any learned model has to beat these to be worth keeping.

    python -m src.models.baselines --variant score_005
"""

import argparse
import time

import numpy as np

from src.models.common import (
    default_run_name,
    evaluate_scores,
    new_run_dir,
    write_json,
)
from src.models.graph_data import (
    DEFAULT_EXPERIMENT_DIR,
    DEFAULT_PROCESSED_DIR,
    GRAPH_VARIANTS,
    load_evaluation,
    load_graph,
    training_positive_counts,
)


BASELINES = ["random", "popularity", "degree"]


def baseline_scores(name, graph, validation, seed):

    num_queries = validation.queries.height
    candidates = validation.candidate_index.numpy()

    if name == "random":
        rng = np.random.default_rng(seed)
        return rng.random((num_queries, candidates.size))

    if name == "popularity":
        per_drug = training_positive_counts(graph, validation.candidate_index)

    elif name == "degree":
        degree = np.bincount(
            graph.triples[:, [0, 2]].reshape(-1).numpy(),
            minlength=graph.num_entities,
        )
        per_drug = degree[candidates]

    else:
        raise ValueError(f"Unknown baseline {name!r}.")

    # Same ranking for every disease.
    return np.tile(per_drug.astype(np.float64), (num_queries, 1))


def main(argv=None):

    parser = argparse.ArgumentParser(description="ATHAR simple baselines")
    parser.add_argument("--variant", default="score_005", choices=GRAPH_VARIANTS)
    parser.add_argument("--baselines", nargs="+", default=BASELINES, choices=BASELINES)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--processed-dir", default=str(DEFAULT_PROCESSED_DIR))
    parser.add_argument("--experiment-dir", default=str(DEFAULT_EXPERIMENT_DIR))
    args = parser.parse_args(argv)

    print("ATHAR - Simple Baselines")
    print("------------------------")

    graph = load_graph(args.variant, args.processed_dir)
    validation = load_evaluation(graph, "validation", args.processed_dir)

    for name in args.baselines:

        start = time.time()
        scores = baseline_scores(name, graph, validation, args.seed)
        metrics, results = evaluate_scores(scores, validation)

        run_name = default_run_name(name, args.variant, args.seed)
        run_dir = new_run_dir(args.experiment_dir, run_name)

        write_json(
            run_dir / "config.json",
            {"model": name, "variant": args.variant, "seed": args.seed},
        )
        results.write_parquet(run_dir / "validation_ranks.parquet")
        write_json(
            run_dir / "metrics.json",
            {
                "run_name": run_name,
                "model": name,
                "variant": args.variant,
                "seed": args.seed,
                "split": "validation",
                "best_epoch": None,
                "epochs_run": 0,
                "training_seconds": time.time() - start,
                "parameters": 0,
                "validation": metrics,
            },
        )

        print(
            f"\n{name:<11} MRR {metrics['MRR']:.4f} "
            f"| Hits@1 {metrics['Hits@1']:.4f} "
            f"| Hits@3 {metrics['Hits@3']:.4f} "
            f"| Hits@10 {metrics['Hits@10']:.4f} "
            f"| median rank {metrics['MedianRank']:.1f}"
        )

    print("\nBaseline runs saved under:", f"{args.experiment_dir}/runs")


if __name__ == "__main__":
    main()
