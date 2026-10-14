"""
ATHAR Phase 3 - Final blended model: R-GCN seeds + DistMult seeds + the
"similar diseases" rule (similarity.disease_by_drugs).

Each member's scores are standardised per query, seed runs of one model are
averaged, and the members are mixed with weights chosen on VALIDATION only.

    python -m src.models.blend fit                      # choose weights, lock config
    python -m src.models.blend test --confirm-locked    # test set, ONCE
    python -m src.models.blend validation-ranks         # per-query validation ranks
    python -m src.models.blend rank --disease "glaucoma" --top-k 25
    python -m src.models.blend rank --diseases-file experiments/blends/rankings/selected_diseases.csv

The locked configuration lives in experiments/blends/final_blend.json.
"""

import argparse
import itertools
from datetime import datetime

import numpy as np
import polars as pl
import torch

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
from src.models.ensemble import standardise
from src.models.graph_data import (
    DEFAULT_EXPERIMENT_DIR,
    DEFAULT_PROCESSED_DIR,
    EvaluationData,
    load_evaluation,
    load_graph,
    training_positive_counts,
)
from src.models.rank_candidates import find_disease
from src.models.similarity import similarity_scores

VARIANT = "score_005"
RGCN_SEEDS = [42, 43, 44]
DISTMULT_SEEDS = [42, 43, 44, 45, 46]
RULE = "disease_by_drugs"

WEIGHT_GRID = {
    "rgcn": [0.1, 0.2, 0.3, 0.5],
    "distmult": [0.1, 0.2, 0.3, 0.5],
    "rule": [0.0, 0.02, 0.05, 0.1],
}


def blend_dir(experiment_dir):
    return experiment_dir / "blends"


def find_runs(experiment_dir, model, seeds):
    """The run of each seed; for R-GCN, the 100-epoch runs."""
    runs = []
    for seed in seeds:
        matches = []
        for path in sorted((experiment_dir / "runs").glob(f"{model}_{VARIANT}_s{seed}_*")):
            config = read_json(path / "config.json")
            standard_rgcn = config["epochs"] == 100 and config["rgcn_graph_edges"] == 50_000
            finished = (path / "metrics.json").exists() and (path / "model.pt").exists()
            if finished and config.get("target_loss", "sampled") == "sampled" and (
                model != "rgcn" or standard_rgcn
            ):
                matches.append(path)
        if len(matches) != 1:
            raise SystemExit(f"Expected one {model} run for seed {seed}, found {len(matches)}.")
        runs.append(matches[0])
    return runs


def member_scores(graph, evaluation, run_dirs, device):
    total = 0
    for run_dir in run_dirs:
        model, _ = load_trained_model(run_dir, graph, device)
        scores = score_queries(
            model, graph, evaluation, device, full_message_graph(model, graph, device)
        )
        total = total + standardise(scores)
    return standardise(total)


def all_member_scores(graph, evaluation, config, device):
    return {
        "rgcn": member_scores(graph, evaluation, [resolve_run_dir(r) for r in config["rgcn_runs"]], device),
        "distmult": member_scores(graph, evaluation, [resolve_run_dir(r) for r in config["distmult_runs"]], device),
        "rule": standardise(similarity_scores(graph, evaluation)[RULE]),
    }


def blend(members, weights):
    return sum(weights[name] * members[name] for name in weights if weights[name])


def mrr(scores, evaluation):
    metrics, _ = evaluate_scores(scores, evaluation)
    return metrics["MRR"]


def fit(args, graph, device):
    experiment_dir = args.experiment_dir
    config = {
        "variant": VARIANT,
        "rgcn_runs": [p.name for p in find_runs(experiment_dir, "rgcn", RGCN_SEEDS)],
        "distmult_runs": [p.name for p in find_runs(experiment_dir, "distmult", DISTMULT_SEEDS)],
        "rule": RULE,
    }

    validation = load_evaluation(graph, "validation", args.processed_dir)
    members = all_member_scores(graph, validation, config, device)

    grid = [dict(zip(WEIGHT_GRID, w)) for w in itertools.product(*WEIGHT_GRID.values())]
    results = [(mrr(blend(members, w), validation), w) for w in grid]
    best_mrr, best_weights = max(results, key=lambda item: item[0])

    metrics, _ = evaluate_scores(blend(members, best_weights), validation)
    config.update({
        "weights": best_weights,
        "validation": metrics,
        "validation_note": "Weights chosen on all of validation, so this MRR is slightly "
                           "optimistic; the 2-fold cross-validated estimate was 0.239.",
        "locked_at": datetime.now().isoformat(timespec="seconds"),
    })

    path = blend_dir(experiment_dir) / "final_blend.json"
    path.parent.mkdir(exist_ok=True)
    write_json(path, config)

    print(f"Weights: {best_weights}")
    print(f"Validation MRR {metrics['MRR']:.4f} | Hits@1 {metrics['Hits@1']:.4f} | "
          f"Hits@10 {metrics['Hits@10']:.4f} | median rank {metrics['MedianRank']:.1f}")
    print(f"Saved: {path}")


def test(args, graph, device):
    folder = blend_dir(args.experiment_dir)
    config = read_json(folder / "final_blend.json")
    output = folder / "final_blend_test_metrics.json"

    if not args.confirm_locked:
        raise SystemExit("Refusing: pass --confirm-locked once the blend is final.")
    if output.exists() and not args.force:
        raise SystemExit(f"Refusing: the test set was already used ({output}).")

    evaluation = load_evaluation(graph, "test", args.processed_dir)
    members = all_member_scores(graph, evaluation, config, device)
    metrics, results = evaluate_scores(blend(members, config["weights"]), evaluation)

    results.write_parquet(folder / "final_blend_test_ranks.parquet")
    write_json(output, {
        "blend": "final_blend.json",
        "split": "test",
        "evaluated_at": datetime.now().isoformat(timespec="seconds"),
        "note": "Second use of the test set; the first was the single R-GCN (MRR 0.1436).",
        "test": metrics,
    })

    print("ATHAR - FINAL BLEND TEST RESULT")
    for name, value in metrics.items():
        print(f"{name}: {value:.4f}" if isinstance(value, float) else f"{name}: {value}")
    print(f"Saved: {output}")


def validation_ranks(args, graph, device):
    """Per-query validation ranks of the LOCKED blend (weights are not refitted)."""
    folder = blend_dir(args.experiment_dir)
    config = read_json(folder / "final_blend.json")

    validation = load_evaluation(graph, "validation", args.processed_dir)
    members = all_member_scores(graph, validation, config, device)
    metrics, results = evaluate_scores(blend(members, config["weights"]), validation)

    path = folder / "final_blend_validation_ranks.parquet"
    results.write_parquet(path)
    print(f"Validation MRR {metrics['MRR']:.4f} (locked weights {config['weights']})")
    print(f"Saved: {path}")


def disease_queries(graph, validation, diseases):
    """An EvaluationData whose queries are the given diseases (one row each)."""
    return EvaluationData(
        candidate_drugs=validation.candidate_drugs,
        candidate_index=validation.candidate_index,
        known_indications=validation.known_indications,
        queries=diseases.select("disease_id", "disease_name"),
        query_disease_index=torch.tensor(
            [graph.entity_to_index[f"DISEASE::{d}"] for d in diseases["disease_id"]]
        ),
        split="rank",
    )


def rank(args, graph, device):
    """
    Ranked candidate lists from the locked blend, in the same CSV format as
    rank_candidates.py (rank, rank_all, drug_id, drug_name, score,
    training_indications, known_indication, in_training_graph).
    """
    folder = blend_dir(args.experiment_dir)
    config = read_json(folder / "final_blend.json")

    if args.diseases_file:
        diseases = pl.read_csv(args.diseases_file).select("disease_id", "disease_name")
    elif args.disease:
        found = find_disease(args.disease, args.processed_dir)
        diseases = pl.DataFrame({"disease_id": [found["disease_id"]],
                                 "disease_name": [found["disease_name"]]})
    else:
        raise SystemExit("Pass --disease or --diseases-file.")

    validation = load_evaluation(graph, "validation", args.processed_dir)
    queries = disease_queries(graph, validation, diseases)
    scores = blend(all_member_scores(graph, queries, config, device), config["weights"])

    drug_counts = training_positive_counts(graph, validation.candidate_index)
    target = graph.triples[graph.triples[:, 1] == graph.target_relation_index]

    output_dir = folder / "rankings"
    output_dir.mkdir(exist_ok=True)

    for row, disease in enumerate(diseases.iter_rows(named=True)):
        disease_id = disease["disease_id"]
        disease_index = graph.entity_to_index[f"DISEASE::{disease_id}"]

        known = set(
            validation.known_indications.filter(pl.col("disease_id") == disease_id)["drug_id"]
        )
        train_known = {
            graph.entity_ids[h][len("DRUG::"):]
            for h in target[target[:, 2] == disease_index][:, 0].tolist()
        }

        ranking = (
            validation.candidate_drugs.select("drug_id", "drug_name")
            .with_columns(
                pl.Series("score", scores[row]),
                pl.Series("training_indications", drug_counts),
                pl.col("drug_id").is_in(list(known)).alias("known_indication"),
                pl.col("drug_id").is_in(list(train_known)).alias("in_training_graph"),
            )
            .sort("score", descending=True)
            .with_row_index("rank_all", offset=1)
            .filter(~pl.col("known_indication"))
            .head(args.top_k)
            .with_row_index("rank", offset=1)
        )

        safe_id = disease_id.replace(":", "_")
        ranking.write_csv(output_dir / f"{safe_id}.csv")

        if diseases.height == 1:
            print(f"Final blend - {disease['disease_name']} ({disease_id}), "
                  f"{len(known)} known drugs excluded")
            print(ranking.select("rank", "drug_name", "drug_id", "score", "training_indications"))

    print(f"Saved {diseases.height} ranking(s) to: {output_dir}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="ATHAR final blended model")
    parser.add_argument("command", choices=["fit", "test", "validation-ranks", "rank"])
    parser.add_argument("--disease")
    parser.add_argument("--diseases-file",
                        help="CSV with disease_id and disease_name; ranks every row.")
    parser.add_argument("--top-k", type=int, default=25)
    parser.add_argument("--confirm-locked", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--device", default="auto")
    parser.add_argument("--processed-dir", default=str(DEFAULT_PROCESSED_DIR))
    parser.add_argument("--experiment-dir", default=str(DEFAULT_EXPERIMENT_DIR))
    args = parser.parse_args(argv)

    from pathlib import Path
    args.experiment_dir = Path(args.experiment_dir)

    device = pick_device(args.device)
    graph = load_graph(VARIANT, args.processed_dir, verbose=False)

    commands = {"fit": fit, "test": test, "validation-ranks": validation_ranks, "rank": rank}
    commands[args.command](args, graph, device)


if __name__ == "__main__":
    main()
