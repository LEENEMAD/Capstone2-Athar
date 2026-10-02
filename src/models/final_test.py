"""
ATHAR Phase 3 - FINAL test evaluation of the locked configuration.

Run this ONCE, after the model and graph variant have been chosen from
validation results only. It refuses to run twice for the same run
folder unless --force is given, so test performance cannot quietly
drive further tuning.

    python -m src.models.final_test --run <best-run-name> --confirm-locked
"""

import argparse
from datetime import datetime

from src.models.common import (
    evaluate_scores,
    full_message_graph,
    load_trained_model,
    pick_device,
    read_json,
    resolve_run_dir,
    score_queries,
    write_json,
)
from src.models.graph_data import (
    DEFAULT_EXPERIMENT_DIR,
    DEFAULT_PROCESSED_DIR,
    load_evaluation,
    load_graph,
)


BASELINE_MODELS = {"random", "popularity", "degree"}


def main(argv=None):

    parser = argparse.ArgumentParser(description="ATHAR final test evaluation")
    parser.add_argument("--run", required=True)
    parser.add_argument("--confirm-locked", action="store_true",
                        help="Confirm that model selection is finished.")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--device", default="auto")
    parser.add_argument("--processed-dir", default=str(DEFAULT_PROCESSED_DIR))
    parser.add_argument("--experiment-dir", default=str(DEFAULT_EXPERIMENT_DIR))
    args = parser.parse_args(argv)

    if not args.confirm_locked:
        raise SystemExit(
            "Refusing to touch the test set. Select the model on validation "
            "first, then re-run with --confirm-locked."
        )

    run_dir = resolve_run_dir(args.run, args.experiment_dir)
    output_path = run_dir / "test_metrics.json"

    if output_path.exists() and not args.force:
        raise SystemExit(
            f"{output_path} already exists. The test set has already been "
            "used for this run; pass --force only if you really mean it."
        )

    config = read_json(run_dir / "config.json")

    if config["model"] in BASELINE_MODELS:
        raise SystemExit(
            "Baselines are reported on validation only; use this script "
            "for the selected trained model."
        )

    device = pick_device(args.device)

    graph = load_graph(config["variant"], args.processed_dir)
    test = load_evaluation(graph, "test", args.processed_dir)
    model, _ = load_trained_model(run_dir, graph, device)

    scores = score_queries(
        model, graph, test, device, full_message_graph(model, graph, device)
    )
    metrics, results = evaluate_scores(scores, test)

    results.write_parquet(run_dir / "test_ranks.parquet")
    write_json(
        output_path,
        {
            "run_name": config["run_name"],
            "model": config["model"],
            "variant": config["variant"],
            "split": "test",
            "evaluated_at": datetime.now().isoformat(timespec="seconds"),
            "test": metrics,
        },
    )

    print("\nATHAR - FINAL TEST RESULT")
    print("-------------------------")
    print(f"{config['model']} on {config['variant']} ({config['run_name']})\n")

    for name, value in metrics.items():
        print(f"{name}: {value:.4f}" if isinstance(value, float) else f"{name}: {value}")

    print(f"\nSaved: {output_path}")


if __name__ == "__main__":
    main()
